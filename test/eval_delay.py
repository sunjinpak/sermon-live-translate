"""Speech-to-caption delay of replay runs: caption time minus when the segment's last words were spoken."""
import json, re, sys, time, statistics as S
from difflib import SequenceMatcher
T0, DUR = 2296, 300
ref = json.load(open("/tmp/slt/ref/audio.json"))
chars, ends = [], []
for seg in ref["segments"]:
    for w in seg["words"]:
        if T0 <= w["start"] < T0 + DUR:
            for ch in re.sub(r"[^가-힣A-Za-z0-9]", "", w["word"]):
                chars.append(ch); ends.append(w["end"] - T0)
R = "".join(chars)
for f in sys.argv[1:]:
    start = time.mktime(time.strptime(f.split("/")[-1][:15], "%Y%m%d-%H%M%S"))
    rows = [json.loads(l) for l in open(f)]
    d, pos = [], 0
    for r in rows:
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", r["ko"])[-8:]
        if len(k) < 4: continue
        win = R[max(0, pos - 50): pos + 400]
        m = SequenceMatcher(None, win, k, autojunk=False).find_longest_match(0, len(win), 0, len(k))
        base = max(0, pos - 50)
        if m.size < 5:  # lost: search the whole clip
            win, base = R, 0
            m = SequenceMatcher(None, win, k, autojunk=False).find_longest_match(0, len(win), 0, len(k))
        if m.size < 5: continue
        idx = base + m.a + m.size - 1
        pos = idx
        d.append(r["t"] - start - ends[idx])
    paths = [r["path"] for r in rows]
    print(f"{f.split('/')[-1]}: captions {len(rows)}, ko len med {S.median(len(r['ko']) for r in rows):.0f}, "
          f"delay med {S.median(d):.1f}s p90 {sorted(d)[int(len(d)*.9)]:.1f}s (n={len(d)}), manuscript {paths.count('manuscript')}")
