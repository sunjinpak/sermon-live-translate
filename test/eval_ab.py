"""Compare speaker->mic runs: speech-to-caption delay (from afplay start) and caption count per model."""
import json, re, statistics as S
from difflib import SequenceMatcher
T0, DUR = 3000, 300
ref = json.load(open("/tmp/slt/ref/audio.json"))
chars, ends = [], []
for seg in ref["segments"]:
    for w in seg["words"]:
        if T0 <= w["start"] < T0 + DUR:
            for ch in re.sub(r"[^가-힣A-Za-z0-9]", "", w["word"]):
                chars.append(ch); ends.append(w["end"] - T0)
R = "".join(chars)
for m in ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]:
    start = float(open(f"test/ab_{m}.start").read())
    rows = [json.loads(l) for l in open(open(f"test/ab_{m}.session").read().strip())]
    d, pos = [], 0
    for r in rows:
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", r["ko"])[-8:]
        if len(k) < 4: continue
        win, base = R[max(0, pos - 50): pos + 400], max(0, pos - 50)
        mm = SequenceMatcher(None, win, k, autojunk=False).find_longest_match(0, len(win), 0, len(k))
        if mm.size < 5:
            win, base = R, 0
            mm = SequenceMatcher(None, win, k, autojunk=False).find_longest_match(0, len(win), 0, len(k))
        if mm.size < 5: continue
        pos = base + mm.a + mm.size - 1
        d.append(r["t"] - start - ends[pos])
    tr = [r["translate_s"] for r in rows]
    print(f"{m}: captions {len(rows)}, translate med {S.median(tr):.2f}s p90 {sorted(tr)[int(len(tr)*.9)]:.2f}s, "
          f"speech->screen med {S.median(d):.1f}s p90 {sorted(d)[int(len(d)*.9)]:.1f}s (n={len(d)})")
