# Sermon Live Translate

Live English captions for Korean sermons. A microphone feeds Apple's on-device speech recognition, Claude translates each clause, and a browser page shows rolling captions (for a projector or an OBS browser source).

한국어 설교를 실시간 영어 자막으로 보여주는 프로그램입니다. 마이크 음성을 맥의 온디바이스 음성 인식(무료)으로 받아 쓰고, Claude가 구절 단위로 번역해 브라우저 화면에 띄웁니다. ANC 온누리교회 설교로 테스트했습니다.

## 구성

| 파일 | 역할 |
|---|---|
| `live-stt.swift` | macOS SpeechAnalyzer로 한국어 실시간 받아쓰기 (JSON 줄 출력) |
| `live_translate.py` | 문장·구절 끊기, Claude 번역, 한국어 인식 오류 교정, 자막 서버(SSE, 포트 8765) |
| `display.html` | 자막 화면: 4줄이 아래에서 위로 천천히 올라가며 사라짐, 아래에 교정된 한국어 |
| `glossary.txt` | 용어집 `한국어 = English`. 저장하면 다음 자막부터 반영. 문장에 나온 용어만 요청에 붙임 |
| `glossary_misheard.json` | 음성 인식이 자주 틀리는 형태 → 맞는 용어 (한국어 교정용) |
| `build_glossary.py` | 여러 설교자의 유튜브 자동자막에서 용어집 만들기 |
| `test/` | 스피커→마이크 모델 비교(`ab_models.sh`), 지연 측정 스크립트, 용어집 생성 기록 |

## 필요한 것

- macOS 26 이상 (SpeechAnalyzer), 시스템 설정에서 한국어 받아쓰기 모델 설치
- Python 3.11+, Anthropic API 키

## 설치·실행

```sh
swiftc -O live-stt.swift -o live-stt
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env
.venv/bin/python live_translate.py          # 마이크
open http://localhost:8765                  # 자막 화면
```

`start.command`를 더블클릭해도 됩니다.

옵션:
- `--model` 번역 모델 (기본 `claude-opus-5-5`), `--ko-model` 한국어 교정 모델 (기본 같은 모델)
- `--cut 25` 문장이 길게 이어지면 이 글자 수 넘은 뒤 구절 끝(~고, ~서, ~는데…)에서 끊기
- `--manuscript 원고.txt` 미리 번역해 둔 원고와 일치하는 문장은 그 번역을 바로 표시
- `--file audio.wav` 마이크 대신 파일로 테스트
- `--shadow claude-haiku-5-5,...` 같은 구절을 다른 모델로도 번역해 기록만 (비교용)

화면 주소 옵션: `?lines=4` 보이는 줄 수, `?ko=0` 한국어 줄 숨기기, `?bg=transparent` OBS용 투명 배경.

## 테스트에서 알게 된 것 (2026-12, 같은 설교 5분을 스피커로 틀어 마이크로 수음)

| 모델 | 번역 시간 | 말한 뒤 자막까지 (중앙값 / p90) |
|---|---|---|
| Haiku 5.5 | 0.57초 | 2.8초 / 3.9초 |
| Sonnet 5.5 | 0.63초 | 3.2초 / 4.5초 |
| Opus 5.5 | 0.84초 | 2.9초 / 4.3초 |

- 지연의 대부분은 번역이 아니라 문장 끝을 기다리는 시간. 구절 끊기를 40자→25자로 줄이니 중앙값 2.7→2.3초.
- 뜻 정확도는 Opus가 가장 좋았음 (Haiku는 인칭·시제 실수가 눈에 띔).
- 실제 설교 원고가 있으면 미리 번역해 두는 방식이 가장 빠르고 정확. 요약 원고로는 효과가 작았음.
- 모델마다 thinking 끄는 방법이 다름: Haiku `disabled`, Sonnet `between_tools`, Opus는 파라미터 생략.
