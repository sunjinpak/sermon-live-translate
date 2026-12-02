"""Pre-translate manuscript sentences with Claude Opus 5.5 (done mid-week)."""
import json
import time

from common import WORK, client

sents = [s for s in json.load(open(f"{WORK}/sentences.json")) if not s["adlib"]]
numbered = "\n".join(f"{s['id']}|{s['ko']}" for s in sents)

SYSTEM = """You translate Korean Sunday sermons into English for live on-screen captions
in a Korean-American church (ANC Onnuri Church). Audience: English-speaking
congregants, including second-generation Korean Americans.

Rules:
- One output line per input line, same id: `id|English`. No other text.
- Natural spoken English, short enough to read on a screen.
- Bible quotations: use NIV wording when a verse is quoted.
- Keep names and titles consistent across the whole sermon (목사 = Pastor).
- The input is a speech transcript and may contain recognition errors; translate the intended meaning.
After all lines, output a line `###GLOSSARY` followed by `Korean = English` lines for
names, Bible terms and recurring phrases you used, so live translation stays consistent."""

t0 = time.time()
c = client()
with c.beta.messages.stream(
    model="claude-opus-5-5",
    max_tokens=64000,
    betas=["server-side-fallback-2026-07-01"],
    system=SYSTEM,
    messages=[{"role": "user", "content": numbered}],
    extra_body={"output_config": {"effort": "medium"}, "fallbacks": "default"},
) as stream:
    msg = stream.get_final_message()
if msg.stop_reason == "refusal":
    raise SystemExit(f"refusal: {msg.stop_details}")
text = "".join(b.text for b in msg.content if b.type == "text")
body, _, glossary = text.partition("###GLOSSARY")
tr = {}
for line in body.splitlines():
    if "|" in line:
        k, v = line.split("|", 1)
        if k.strip().isdigit():
            tr[int(k)] = v.strip()
json.dump({"tr": tr, "glossary": glossary.strip()},
          open(f"{WORK}/pretranslated.json", "w"), ensure_ascii=False, indent=1)
u = msg.usage
cost = u.input_tokens / 1e6 * 4 + u.output_tokens / 1e6 * 20
print(f"translated={len(tr)}/{len(sents)} secs={time.time() - t0:.0f} "
      f"in={u.input_tokens} out={u.output_tokens} cost=${cost:.3f} model={msg.model}")
