"""Replay the sermon as if live: a second STT pass (different model) arrives
sentence by sentence; match each to the manuscript, else ask Claude Haiku.

usage: live_sim.py START_SEC
Writes WORK/live_log.json and WORK/captions.srt (times relative to START_SEC).
"""
import json
import re
import sys
import time

from common import WORK, bigrams, client, containment

START = float(sys.argv[1])
STT_FINALIZE = 0.3  # assumed streaming-STT finalization delay (Soniox-class), not measured here
HI, LOW_EVAL = 0.55, 0.5

sents = json.load(open(f"{WORK}/sentences.json"))
pre = json.load(open(f"{WORK}/pretranslated.json"))
tr = {int(k): v for k, v in pre["tr"].items()}
man = [s for s in sents if not s["adlib"]]

# Live units: each STT segment (pause-delimited, like streaming-STT finals),
# further split at sentence punctuation.
units = []
for seg in json.load(open(f"{WORK}/live/clip.json"))["segments"]:
    cur = []
    for w in seg.get("words", []):
        cur.append(w)
        if re.search(r"[.?!]$", w["word"].strip()):
            units.append(cur)
            cur = []
    if cur:
        units.append(cur)
units = [{"ko": "".join(w["word"] for w in u).strip(), "start": u[0]["start"], "end": u[-1]["end"]}
         for u in units]
units = [u for u in units if len(u["ko"]) >= 4]

SYSTEM = f"""You produce live English captions for a Korean sermon at ANC Onnuri Church.
Glossary (use these renderings):
{pre['glossary']}

You get one live speech-recognition utterance and nearby lines of the pastor's manuscript.
If the utterance says the same thing as one manuscript line (even reworded), reply exactly:
MATCH <id>
Otherwise reply exactly:
NEW|<natural English caption of the utterance>
No other text."""

c = client()
log, pointer, shown_ids, prev_caps = [], 0, set(), []
haiku_in = haiku_out = 0
for u in units:
    t0 = time.time()
    rec = {"ko": u["ko"], "start": u["start"], "end": u["end"]}

    def find(cands):
        # sentences fully spoken inside this utterance (utterance may span several)
        inside = [m for m in cands if containment(m["ko"], u["ko"]) >= 0.6 and len(m["ko"]) >= 6]
        if inside:  # accept only if those sentences cover most of what was said
            cov = len(bigrams(u["ko"]) & set().union(*(bigrams(m["ko"]) for m in inside))) / max(len(bigrams(u["ko"])), 1)
            if cov >= HI:
                return cov, inside
        sc, m = max(((containment(u["ko"], m["ko"]), m) for m in cands), key=lambda x: x[0], default=(0, None))
        return sc, [m] if m else []

    window = man[max(0, pointer - 3): pointer + 12]
    score, hits = find(window)
    if score < HI:  # lost: search whole manuscript
        score, hits = find(man)
    rec["score"] = round(score, 2)
    if score >= HI:
        rec.update(path="fuzzy", ids=[m["id"] for m in hits])
    else:
        sc = sorted(window + [m for m in man if m not in window], key=lambda m: -containment(u["ko"], m["ko"]))[:6]
        cands = "\n".join(f"{m['id']}|{m['ko']}" for m in sc)
        ctx = "\n".join(prev_caps[-3:])
        r = c.messages.create(
            model="claude-haiku-5-5", max_tokens=300, system=SYSTEM,
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content":
                       f"Previous captions:\n{ctx}\n\nManuscript lines:\n{cands}\n\nUtterance:\n{u['ko']}"}],
            extra_body={"output_config": {"effort": "low"}},
        )
        haiku_in += r.usage.input_tokens
        haiku_out += r.usage.output_tokens
        out = "".join(b.text for b in r.content if b.type == "text").strip()
        mm = re.match(r"MATCH\s+(\d+)", out)
        if mm and int(mm.group(1)) in tr:
            rec.update(path="haiku-match", ids=[int(mm.group(1))])
        else:
            rec.update(path="haiku-new", ids=[], en=out.split("|", 1)[-1].strip())
    new_ids = [i for i in rec["ids"] if i not in shown_ids]
    if rec["ids"]:
        rec["en"] = " ".join(tr.get(i, "") for i in new_ids)
        rec["repeat"] = not new_ids
        shown_ids.update(rec["ids"])
        idx = max(i for i, m in enumerate(man) if m["id"] in rec["ids"])
        pointer = idx + 1
    rec["proc"] = round(time.time() - t0, 3)
    rec["shown_at"] = round(u["end"] + STT_FINALIZE + rec["proc"], 2)
    if not rec.get("repeat"):
        prev_caps.append(rec["en"])
    # ground truth over the full transcript (incl. removed "ad-lib" lines)
    near = [s for s in sents if abs(s["t"] - (START + u["start"])) < 120]
    gt = [s for s in near if containment(s["ko"], u["ko"]) >= 0.6 and len(s["ko"]) >= 6]
    if not gt and near:
        sc, s = max(((containment(u["ko"], s["ko"]), s) for s in near), key=lambda x: x[0])
        gt = [s] if sc >= LOW_EVAL else []
    rec["gt_ids"] = [s["id"] for s in gt]
    rec["gt_kind"] = (None if not gt else "adlib" if all(s["adlib"] for s in gt)
                      else "script" if not any(s["adlib"] for s in gt) else "mixed")
    log.append(rec)
    print(f"{rec['path']:11s} {rec['proc']:5.2f}s  {u['ko'][:30]}  ->  {rec.get('en', '')[:60]}", flush=True)

json.dump({"units": log, "haiku_in": haiku_in, "haiku_out": haiku_out},
          open(f"{WORK}/live_log.json", "w"), ensure_ascii=False, indent=1)


def ts(x):
    h, r = divmod(max(x, 0), 3600)
    m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


caps = [r for r in log if not r.get("repeat") and r.get("en")]
with open(f"{WORK}/captions.srt", "w") as f:
    for i, r in enumerate(caps):
        end = min(caps[i + 1]["shown_at"] if i + 1 < len(caps) else r["shown_at"] + 6, r["shown_at"] + 8)
        f.write(f"{i + 1}\n{ts(r['shown_at'])} --> {ts(end)}\n{r['en']}\n\n")
print("done")
