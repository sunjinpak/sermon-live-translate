"""Summarize live_sim results: path mix, latency, matching accuracy, cost."""
import json
import statistics as st

from common import WORK

d = json.load(open(f"{WORK}/live_log.json"))
u = d["units"]
n = len(u)
paths = {p: sum(r["path"] == p for r in u) for p in ("fuzzy", "haiku-match", "haiku-new")}
print(f"live utterances={n}  " + "  ".join(f"{k}={v} ({v / n:.0%})" for k, v in paths.items()))
for p in paths:
    xs = sorted(r["proc"] for r in u if r["path"] == p)
    if xs:
        print(f"  {p:11s} processing median={st.median(xs):.2f}s  p90={xs[int(len(xs) * .9) - 1]:.2f}s  max={xs[-1]:.2f}s")
lat = sorted(r["shown_at"] - r["end"] for r in u)
print(f"caption delay after speaker finishes: median={st.median(lat):.2f}s p90={lat[int(n * .9) - 1]:.2f}s")

script = [r for r in u if r["gt_kind"] == "script"]
adlib = [r for r in u if r["gt_kind"] == "adlib"]
exact = sum(bool(set(r["ids"]) & set(r["gt_ids"])) for r in script)
near = sum(any(abs(i - g) <= 1 for i in r["ids"] for g in r["gt_ids"]) for r in script)
missed = sum(not r["ids"] for r in script)
print(f"manuscript utterances: correct line {exact}/{len(script)} ({exact / len(script):.0%}), "
      f"within +-1 {near}/{len(script)} ({near / len(script):.0%}), translated fresh instead {missed}")
ok = sum(r["path"] == "haiku-new" for r in adlib)
print(f"ad-lib utterances translated fresh: {ok}/{len(adlib)} ({ok / max(len(adlib), 1):.0%})")
print(f"no ground truth (STT differs too much): {sum(r['gt_kind'] is None for r in u)}")
cost = d["haiku_in"] / 1e6 * 0.10 + d["haiku_out"] / 1e6 * 0.50
print(f"haiku tokens in={d['haiku_in']} out={d['haiku_out']} cost=${cost:.4f}")
