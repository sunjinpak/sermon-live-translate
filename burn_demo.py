"""Burn live captions onto a sermon clip (no libass here, so PNG overlays).

usage: burn_demo.py VIDEO FROM_SEC TO_SEC OUT.mp4
Times are relative to the video start (= live_sim START). Shows the English
caption at the moment it would appear live, plus the recognised Korean line
and which path produced it (manuscript vs. live Haiku) for review.
"""
import json
import os
import subprocess
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFont

from common import WORK

video, t0, t1, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
W, H = 1280, 720
EN = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 38)
KO = ImageFont.truetype("/System/Library/Fonts/AppleSDGothicNeo.ttc", 22)
TAG = {"fuzzy": "manuscript", "haiku-match": "manuscript (Haiku pick)", "haiku-new": "live Haiku translation"}

log = json.load(open(f"{WORK}/live_log.json"))["units"]
caps = [r for r in log if not r.get("repeat") and r.get("en")]
for i, r in enumerate(caps):
    nxt = caps[i + 1]["shown_at"] if i + 1 < len(caps) else r["shown_at"] + 6
    r["hide_at"] = min(nxt, r["shown_at"] + 8)
caps = [r for r in caps if r["hide_at"] > t0 and r["shown_at"] < t1]

d = f"{WORK}/demo_png"
os.makedirs(d, exist_ok=True)


def frame(r, path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if r:
        g = ImageDraw.Draw(im)
        lines = textwrap.wrap(r["en"], 52)
        y = H - 40 - 48 * len(lines)
        g.rectangle([60, y - 52, W - 60, H - 28], fill=(0, 0, 0, 170))
        g.text((80, y - 44), f"[{TAG[r['path']]}]  {r['ko'][:48]}", font=KO, fill=(200, 200, 200, 255))
        for k, ln in enumerate(lines):
            g.text((W // 2, y + 48 * k), ln, font=EN, fill=(255, 255, 255, 255), anchor="ma")
    im.save(path)


# timeline of (png, duration) covering t0..t1, blanks between captions
frame(None, f"{d}/blank.png")
seq, cur = [], t0
for i, r in enumerate(caps):
    s, e = max(r["shown_at"], t0), min(r["hide_at"], t1)
    if s > cur:
        seq.append((f"{d}/blank.png", s - cur))
    frame(r, f"{d}/c{i}.png")
    seq.append((f"{d}/c{i}.png", e - s))
    cur = e
if cur < t1:
    seq.append((f"{d}/blank.png", t1 - cur))
with open(f"{d}/list.txt", "w") as f:
    for p, dur in seq:
        f.write(f"file '{p}'\nduration {dur:.3f}\n")
    f.write(f"file '{seq[-1][0]}'\n")

subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t0), "-t", str(t1 - t0), "-i", video,
                "-f", "concat", "-safe", "0", "-i", f"{d}/list.txt",
                "-filter_complex", "[0:v]scale=1280:720[v];[1:v]format=rgba[s];[v][s]overlay=0:0:eof_action=pass[o]",
                "-map", "[o]", "-map", "0:a", "-c:v", "libx264", "-crf", "22", "-preset", "fast",
                "-c:a", "aac", out], check=True)
print(f"captions={len(caps)} -> {out}")
