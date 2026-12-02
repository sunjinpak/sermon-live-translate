"""Live Korean -> English sermon captions.

Speech: macOS on-device SpeechAnalyzer via ./live-stt (free).
Translation: Claude Haiku 5.5; manuscript lines pre-translated by Opus are shown instantly.
Display: http://localhost:8765 (fullscreen in a browser, or an OBS/ProPresenter browser source;
add ?bg=transparent for overlay, ?ko=0 to hide the Korean line).

usage:
  .venv/bin/python live_translate.py                       # microphone
  .venv/bin/python live_translate.py --manuscript sermon.txt
  .venv/bin/python live_translate.py --file test.wav       # replay audio as if live
"""
import argparse
import json
import os
import queue
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common import bigrams, client, containment, norm

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--file")
ap.add_argument("--manuscript")
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--model", default="claude-opus-5-5", help="model whose captions are shown")
ap.add_argument("--shadow", default="", help="comma-separated models that translate the same segments for comparison (logged, not shown)")
ap.add_argument("--ko-model", default="", help="model that cleans up the recognised Korean line (default: same as --model)")
ap.add_argument("--cut", type=int, default=25, help="cut run-on speech at a clause ending after this many chars")
opt = ap.parse_args()

SENT_END = re.compile(r"(?<=[.?!])\s+")
c = client()
glossary, man, tr = "", [], {}

# ---------- manuscript pre-translation (cached next to the manuscript) ----------
if opt.manuscript:
    raw = open(opt.manuscript).read()
    man = [s.strip() for s in SENT_END.split(re.sub(r"\s*\n\s*", " ", raw)) if len(s.strip()) >= 4]
    cache = opt.manuscript + ".en.json"
    if os.path.exists(cache) and json.load(open(cache)).get("ko") == man:
        d = json.load(open(cache))
    else:
        print(f"pre-translating {len(man)} manuscript sentences with Opus...", flush=True)
        numbered = "\n".join(f"{i}|{s}" for i, s in enumerate(man))
        with c.beta.messages.stream(
            model="claude-opus-5-5", max_tokens=64000, betas=["server-side-fallback-2026-07-01"],
            system="""You translate a Korean Sunday sermon manuscript into English for live on-screen
captions at ANC Onnuri Church (Korean-American; many second-generation listeners).
One output line per input line, same id: `id|English`. Natural spoken English, short enough to read.
Bible quotations use NIV wording. Keep names and titles consistent (목사 = Pastor).
After all lines output `###GLOSSARY` then `Korean = English` lines for names, Bible terms and recurring phrases.""",
            messages=[{"role": "user", "content": numbered}],
            extra_body={"output_config": {"effort": "medium"}, "fallbacks": "default"},
        ) as s:
            msg = s.get_final_message()
        text = "".join(b.text for b in msg.content if b.type == "text")
        body, _, g = text.partition("###GLOSSARY")
        d = {"ko": man, "glossary": g.strip(), "tr": {}}
        for line in body.splitlines():
            k, _, v = line.partition("|")
            if k.strip().isdigit():
                d["tr"][k.strip()] = v.strip()
        json.dump(d, open(cache, "w"), ensure_ascii=False, indent=1)
    glossary = d["glossary"]
    tr = {int(k): v for k, v in d["tr"].items()}
    print(f"manuscript ready: {len(tr)} sentences", flush=True)

GLOSSARY_FILE = os.path.join(HERE, "glossary.txt")


def glossary_terms(text):
    """Glossary lines whose Korean term occurs in text. Re-read every call so edits apply live;
    only matching terms are sent so a long glossary does not slow every request."""
    if not os.path.exists(GLOSSARY_FILE):
        return []
    t = norm(text)
    out = []
    for l in open(GLOSSARY_FILE):
        if "=" in l and not l.lstrip().startswith("#"):
            k = norm(l.split("=")[0])
            if k and k in t:
                out.append(l.strip())
    return out


def user_glossary(text):
    lines = glossary_terms(text)
    return "Required terms (always use these English renderings):\n" + "\n".join(lines) if lines else ""


MISHEARD_FILE = os.path.join(HERE, "glossary_misheard.json")


def misheard_hints(text):
    if not os.path.exists(MISHEARD_FILE):
        return ""
    t = norm(text)
    hits = [f"'{m}' may be a misrecognition of '{k}'" for m, k in json.load(open(MISHEARD_FILE)).items() if norm(m) in t]
    return "\nKnown recognition errors:\n" + "\n".join(hits) if hits else ""


SYSTEM = f"""You produce live English captions for a Korean sermon at ANC Onnuri Church.
Input is speech recognition of the preacher and may contain recognition errors: translate the intended meaning.
Natural spoken English, concise enough for a screen. Bible quotations use NIV wording. 목사 = Pastor.
{('Glossary:\n' + glossary) if glossary else ''}
Segments are cut mid-sentence for speed and shown one after another like subtitles.
Translate ONLY the words in the new segment. If it is an incomplete clause, give an incomplete English
clause that the next caption will continue; never guess or add what has not been said yet.
If the segment only finishes the previous segment's sentence, give just the English words that finish it,
without repeating what the previous caption already said. No ellipses.
Reply with the English caption only: never explain, comment on the translation, or mention Korean words."""

# ---------- display server (Server-Sent Events) ----------
clients, clients_lock = [], threading.Lock()


def broadcast(ev):
    data = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode()
    with clients_lock:
        for q in list(clients):
            q.put(data)




class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/events"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            q = queue.Queue()
            with clients_lock:
                clients.append(q)
            try:
                while True:
                    try:
                        data = q.get(timeout=5)
                    except queue.Empty:
                        data = b'data: {"type": "ping"}\n\n'  # heartbeat so the page can tell the link is alive
                    self.wfile.write(data)
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                with clients_lock:
                    clients.remove(q)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(open(os.path.join(HERE, "display.html"), "rb").read())  # re-read so page edits need only a reload


threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", opt.port), H).serve_forever, daemon=True).start()

# ---------- translation worker ----------
os.makedirs(os.path.join(HERE, "sessions"), exist_ok=True)
logf = open(os.path.join(HERE, "sessions", time.strftime("%Y%m%d-%H%M%S") + ".jsonl"), "w")
work = queue.Queue()
recent, pointer, shown_ids = [], 0, set()
tok_in = tok_out = 0


def match_manuscript(ko):
    """Return (id to show, or None). The pointer follows the sermon even on loose matches;
    a pre-translated line is shown only when the spoken words are nearly the manuscript's."""
    global pointer
    if len(bigrams(ko)) < 6:
        return None
    win = range(max(0, pointer - 3), min(len(man), pointer + 12))
    best = max(win, key=lambda i: containment(ko, man[i]), default=None)
    sc = containment(ko, man[best]) if best is not None else 0
    if sc < 0.5 and len(bigrams(ko)) >= 12:  # lost: look everywhere, but only with a long segment
        alt = max(range(len(man)), key=lambda i: containment(ko, man[i]))
        if containment(ko, man[alt]) >= 0.6:
            best, sc = alt, containment(ko, man[alt])
    if best is None or sc < 0.5:
        return None
    pointer = best + 1
    return best if sc >= 0.75 and len(bigrams(ko)) >= 8 else None


def translate(model, msg):
    t = time.time()
    # each model turns thinking off differently: Haiku "disabled", Sonnet "between_tools", Opus by omitting it
    th = {"thinking": {"type": "disabled"}} if "haiku" in model else {"thinking": {"type": "between_tools"}} if "sonnet" in model else {}
    r = c.messages.create(
        model=model, max_tokens=300, system=SYSTEM + "\n" + user_glossary(msg), **th,
        messages=[{"role": "user", "content": msg}],
        extra_body={"output_config": {"effort": "low"}},
    )
    en = "".join(b.text for b in r.content if b.type == "text").strip()
    en = re.sub(r"^[\"'“]+|[\"'”]+$", "", en).strip()  # no wrapping quotes
    en = re.sub(r"^(\.\.\.|…)\s*|\s*(\.\.\.|…)$", "", en).strip()
    return en, time.time() - t, r


shadows = [m.strip() for m in opt.shadow.split(",") if m.strip()]
pool = ThreadPoolExecutor(max_workers=4)
shadow_log = open(os.path.join(HERE, "sessions", time.strftime("%Y%m%d-%H%M%S") + "-shadow.jsonl"), "w") if shadows else None
shadow_lock = threading.Lock()


def shadow_job(model, msg, ko, shown):
    try:
        en, secs, _ = translate(model, msg)
    except Exception as e:
        en, secs = f"ERROR {e}", 0
    with shadow_lock:
        shadow_log.write(json.dumps({"t": time.time(), "ko": ko, "shown": shown, "model": model,
                                     "en": en, "s": round(secs, 2)}, ensure_ascii=False) + "\n")
        shadow_log.flush()


KO_SYSTEM = """You clean up live Korean speech recognition of a sermon at ANC Onnuri Church for on-screen display.
Fix only misrecognized words (use the context and church/Bible vocabulary), spacing, and punctuation.
Keep the preacher's wording and word order; do not summarize, add, or complete unfinished clauses.
Reply with the corrected Korean segment only."""
ko_recent, ko_lock = [], threading.Lock()


def fix_korean(ko):
    try:
        model = opt.ko_model or opt.model
        th = {"thinking": {"type": "disabled"}} if "haiku" in model else {"thinking": {"type": "between_tools"}} if "sonnet" in model else {}
        with ko_lock:
            ctx = "\n".join(ko_recent[-3:])
        terms = [l.split("=")[0].strip() for l in glossary_terms(ctx + ko)]
        r = c.messages.create(
            model=model, max_tokens=300, system=KO_SYSTEM + ("\nTerms that may appear: " + ", ".join(terms) if terms else "") + misheard_hints(ko), **th,
            messages=[{"role": "user", "content": (f"Previous corrected segments:\n{ctx}\n\n" if ctx else "") + f"New segment:\n{ko}"}],
            extra_body={"output_config": {"effort": "low"}},
        )
        fixed = "".join(b.text for b in r.content if b.type == "text").strip() or ko
    except Exception as e:
        print(f"ko fix error: {e}", flush=True)
        fixed = ko
    with ko_lock:
        ko_recent.append(fixed)
    broadcast({"type": "ko_fixed", "ko": fixed})
    logf.write(json.dumps({"t": time.time(), "ko_raw": ko, "ko_fixed": fixed}, ensure_ascii=False) + "\n")
    logf.flush()


def worker():
    global tok_in, tok_out
    while True:
        ko, t_spoken = work.get()
        pool.submit(fix_korean, ko)
        t0 = time.time()
        mid = match_manuscript(ko) if man else None
        if mid is not None and mid in shown_ids:
            continue  # fragment of a manuscript sentence already on screen
        if mid is not None:
            shown_ids.add(mid)
            en, path = tr.get(mid, ""), "manuscript"
        else:
            ctx = "\n".join(f"{k} => {e}" for k, e in recent[-3:])
            msg = (f"Previous segments (Korean => caption shown):\n{ctx}\n\n" if ctx else "") + f"New segment:\n{ko}"
            en, secs, r = translate(opt.model, msg)
            path = "live"
            for m in shadows:
                pool.submit(shadow_job, m, msg, ko, en)
            tok_in += r.usage.input_tokens
            tok_out += r.usage.output_tokens
        if not en or (recent and re.sub(r"\W", "", en.lower()) == re.sub(r"\W", "", recent[-1][1].lower())):
            continue  # empty, or the same caption again
        recent.append((ko, en))
        lag = time.time() - t_spoken
        broadcast({"type": "caption", "en": en, "ko": ko, "path": path})
        logf.write(json.dumps({"t": time.time(), "ko": ko, "en": en, "path": path,
                               "translate_s": round(time.time() - t0, 2), "lag_s": round(lag, 2)},
                              ensure_ascii=False) + "\n")
        logf.flush()
        print(f"[{path:10s} {lag:4.1f}s] {en}   (tokens in {tok_in} / out {tok_out})", flush=True)


threading.Thread(target=worker, daemon=True).start()

# ---------- speech: split live partials into sentences as soon as they complete ----------
cmd = [os.path.join(HERE, "live-stt")] + (["--file", opt.file] if opt.file else [])
print(f"display: http://localhost:{opt.port}   ({'file ' + opt.file if opt.file else 'microphone'})", flush=True)
stt = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
CUT_AT = opt.cut
CLAUSE = re.compile(r"(?:고|서|며|면|데|지만|니까|도록|려고|는데|은데)\s")
SENTENCE = re.compile(r".*?[.?!](?=\s|$)")


def skip_norm(text, n):
    """Index in text after its first n normalized (Hangul/alnum) characters."""
    for i, ch in enumerate(text):
        if n <= 0:
            return i
        if re.match(r"[가-힣A-Za-z0-9]", ch):
            n -= 1
    return len(text)


last_sent = ""
sent_n = 0  # normalized chars of the current utterance already sent for translation
for line in stt.stdout:
    ev = json.loads(line)
    text = ev["text"]
    rest = text[skip_norm(text, sent_n):]
    out = [m.group(0) for m in SENTENCE.finditer(rest)]
    tail = rest[sum(len(x) for x in out):] if out else rest
    if ev["t"] == "final":
        out.append(tail)
    elif len(tail.strip()) >= CUT_AT:  # long run-on sentence: cut at the last clause ending
        cuts = [m.end() for m in CLAUSE.finditer(tail) if m.end() >= 10]
        if cuts:
            out.append(tail[:cuts[-1]])
    if ev["t"] == "partial":
        broadcast({"type": "partial", "ko": rest.strip().lstrip(".?!, ")})
    for s in out:
        if len(re.sub(r"[^가-힣A-Za-z0-9]", "", s)) >= 2 and containment(s, last_sent) < 0.6:
            work.put((s.strip(), time.time()))
            last_sent = s
        sent_n += len(re.sub(r"[^가-힣A-Za-z0-9]", "", s))
    if ev["t"] == "final":
        sent_n = 0

time.sleep(5)  # let the last translations finish
print(f"session tokens: in {tok_in}, out {tok_out} ({opt.model})")
