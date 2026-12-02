"""From the reference transcript (sermon part only), build sentences and a
proxy manuscript with ~15% sentences removed (simulated ad-libs).

usage: build_manuscript.py START_SEC END_SEC
"""
import json
import random
import re
import sys

from common import WORK

start, end = float(sys.argv[1]), float(sys.argv[2])
segs = json.load(open(f"{WORK}/ref/audio.json"))["segments"]
segs = [s for s in segs if s["start"] >= start and s["end"] <= end]

# Split segment text into sentences on Korean sentence endings / punctuation.
sents = []
for s in segs:
    parts = re.split(r"(?<=[.?!])\s+", s["text"].strip())
    for p in parts:
        p = p.strip()
        if len(p) >= 4:
            sents.append({"ko": p, "t": s["start"]})

random.seed(1129)
for i, s in enumerate(sents):
    s["id"] = i
    s["adlib"] = random.random() < 0.15

json.dump(sents, open(f"{WORK}/sentences.json", "w"), ensure_ascii=False, indent=1)
man = [s for s in sents if not s["adlib"]]
open(f"{WORK}/manuscript.txt", "w").write("\n".join(s["ko"] for s in man))
print(f"sentences={len(sents)} manuscript={len(man)} adlib={len(sents) - len(man)}")
