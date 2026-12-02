// live-stt: streaming Korean speech-to-text with macOS SpeechAnalyzer (on-device, free).
// usage: live-stt [--file audio.wav] [--locale ko-KR]
//   no --file  -> microphone (default input device)
//   --file     -> plays the file into the recognizer in real time (for testing)
// stdout: one JSON per line {"t":"partial"|"final","text":...,"ts":unix_seconds}

import AVFoundation
import Foundation
import Speech

var args = CommandLine.arguments.dropFirst()
var filePath: String? = nil
var localeID = "ko-KR"
while let a = args.popFirst() {
    if a == "--file" { filePath = args.popFirst() }
    if a == "--locale" { localeID = args.popFirst() ?? localeID }
}

func emit(_ kind: String, _ text: String) {
    let obj: [String: Any] = ["t": kind, "text": text, "ts": Date().timeIntervalSince1970]
    let data = try! JSONSerialization.data(withJSONObject: obj)
    FileHandle.standardOutput.write(data + Data("\n".utf8))
}

func fail(_ m: String) -> Never {
    FileHandle.standardError.write(Data("live-stt: \(m)\n".utf8))
    exit(1)
}

@available(macOS 26.0, *)
func run() async throws {
    let locale = Locale(identifier: localeID)
    let installed = await SpeechTranscriber.installedLocales
    guard installed.contains(where: { $0.identifier(.bcp47) == locale.identifier(.bcp47) }) else {
        fail("locale \(localeID) not installed")
    }
    let transcriber = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                                        reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
    let analyzer = SpeechAnalyzer(modules: [transcriber])
    guard let fmt = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [transcriber]) else {
        fail("no audio format")
    }
    let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()

    Task {
        for try await r in transcriber.results {
            let text = String(r.text.characters).trimmingCharacters(in: .whitespacesAndNewlines)
            if text.isEmpty { continue }
            emit(r.isFinal ? "final" : "partial", text)
        }
    }
    try await analyzer.start(inputSequence: stream)

    func feeder(from src: AVAudioFormat) -> (AVAudioPCMBuffer) -> Void {
        let conv = AVAudioConverter(from: src, to: fmt)!
        return { buf in
            let cap = AVAudioFrameCount(Double(buf.frameLength) * fmt.sampleRate / src.sampleRate) + 64
            guard let out = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: cap) else { return }
            var done = false
            var err: NSError?
            conv.convert(to: out, error: &err) { _, status in
                if done { status.pointee = .noDataNow; return nil }
                done = true
                status.pointee = .haveData
                return buf
            }
            if out.frameLength > 0 { cont.yield(AnalyzerInput(buffer: out)) }
        }
    }

    if let path = filePath {
        let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
        let feed = feeder(from: file.processingFormat)
        let chunk = AVAudioFrameCount(file.processingFormat.sampleRate / 10)  // 100 ms
        let start = Date()
        var sent = 0.0
        while file.framePosition < file.length {
            let buf = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: chunk)!
            try file.read(into: buf, frameCount: chunk)
            feed(buf)
            sent += Double(buf.frameLength) / file.processingFormat.sampleRate
            let wait = sent - Date().timeIntervalSince(start)
            if wait > 0 { try await Task.sleep(nanoseconds: UInt64(wait * 1e9)) }
        }
        cont.finish()
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        try await Task.sleep(nanoseconds: 500_000_000)
        exit(0)
    } else {
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let src = input.outputFormat(forBus: 0)
        let feed = feeder(from: src)
        input.installTap(onBus: 0, bufferSize: 4096, format: src) { buf, _ in feed(buf) }
        try engine.start()
        FileHandle.standardError.write(Data("live-stt: listening (\(localeID))\n".utf8))
        while true { try await Task.sleep(nanoseconds: 3_600_000_000_000) }
    }
}

if #available(macOS 26.0, *) {
    Task {
        do { try await run() } catch { fail("\(error)") }
    }
    RunLoop.main.run()
} else {
    fail("requires macOS 26+")
}
