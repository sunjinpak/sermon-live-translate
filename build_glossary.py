"""Build a caption glossary from several preachers' sermons (YouTube Korean auto-captions).

usage: build_glossary.py SEL_JSON VTT_DIR OUT_TXT
SEL_JSON: {"preacher": [[video_id, title], ...]}. Writes `Korean = English` lines plus a
report (OUT_TXT + ".report.json") with how many sermons/preachers used each term.
"""
import glob
import json
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from common import client

sel_path, vtt_dir, out = sys.argv[1:4]
sel = json.load(open(sel_path))
c = client()


def vtt_text(vid):
    path = (glob.glob(f"{vtt_dir}/{vid}.ko-orig.vtt") + glob.glob(f"{vtt_dir}/{vid}.ko.vtt"))[0]
    lines, prev = [], ""
    for l in open(path):
        l = re.sub(r"<[^>]+>", "", l).strip()
        if not l or "-->" in l or l.startswith(("WEBVTT", "Kind:", "Language:")) or l.startswith("["):
            continue
        if l != prev:  # auto-captions repeat each line while it scrolls
            lines.append(l)
        prev = l
    return " ".join(lines)


EXTRACT = """This is YouTube auto-caption text (speech recognition, with errors) of a Korean church service
at ANC Onnuri Church (Korean-American church in Los Angeles). Preacher: {who}. Title: {title}

List the terms a live Korean-to-English sermon caption system must render consistently:
names of people (Bible and church), places, Bible books, church ministries and programs,
theological and church vocabulary, and phrases this preacher repeats.
Skip ordinary words any translator gets right. Where the auto-captions clearly misheard a term,
list the correct Korean term and put the misheard forms in "misheard".
Reply with JSON only: [{{"ko": "...", "en": "...", "misheard": ["..."]}}, ...]"""


def extract(job):
    who, vid, title = job
    text = vtt_text(vid)
    r = c.messages.create(
        model="claude-opus-5-5", max_tokens=8000,
        messages=[{"role": "user", "content": EXTRACT.format(who=who, title=title) + "\n\n" + text}],
        extra_body={"output_config": {"effort": "medium"}},
    )
    raw = "".join(b.text for b in r.content if b.type == "text")
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        items = []
    print(f"{who} {vid}: {len(text)} chars -> {len(items)} terms", flush=True)
    return who, vid, items


jobs = [(who, v, t) for who, lst in sel.items() for v, t in lst]
with ThreadPoolExecutor(8) as ex:
    results = list(ex.map(extract, jobs))

terms = defaultdict(lambda: {"en": defaultdict(int), "sermons": set(), "preachers": set(), "misheard": set()})
for who, vid, items in results:
    for it in items:
        ko = (it.get("ko") or "").strip()
        if not ko:
            continue
        d = terms[ko]
        d["en"][(it.get("en") or "").strip()] += 1
        d["sermons"].add(vid)
        d["preachers"].add(who)
        d["misheard"].update(x for x in it.get("misheard") or [] if x and x != ko)

cands = sorted(terms.items(), key=lambda kv: (-len(kv[1]["preachers"]), -len(kv[1]["sermons"])))
listing = "\n".join(
    f"{ko} | {' / '.join(sorted(d['en'], key=lambda e: -d['en'][e]))} | preachers {len(d['preachers'])} sermons {len(d['sermons'])}"
    for ko, d in cands)

FINAL = """Below are candidate terms extracted from 35 sermons by 7 preachers at ANC Onnuri Church
(Korean-American church), with English renderings proposed and how widely each was used.
Build the final glossary for live English captions:
- Keep terms used by 2+ preachers, plus church-specific names (ministries, programs, pastors, staff titles) and
  Bible names/books even if used once. Drop generic words a translator renders correctly anyway.
- Merge spelling variants into one Korean headword. One English rendering each: NIV conventions for
  Bible names and books, the church's own English names for its ministries, Pastor for 목사.
- At most 200 lines, most important first. Output lines `Korean = English` only, nothing else."""

r = c.messages.create(
    model="claude-opus-5-5", max_tokens=16000,
    messages=[{"role": "user", "content": FINAL + "\n\n" + listing}],
    extra_body={"output_config": {"effort": "high"}},
)
final = [l.strip() for l in "".join(b.text for b in r.content if b.type == "text").splitlines()
         if re.match(r"^[^=#]+ = .+", l.strip())]
open(out, "w").write("\n".join(final) + "\n")
json.dump({ko: {"en": dict(d["en"]), "preachers": sorted(d["preachers"]), "sermons": sorted(d["sermons"]),
                "misheard": sorted(d["misheard"])} for ko, d in cands},
          open(out + ".report.json", "w"), ensure_ascii=False, indent=1)
print(f"candidates {len(cands)} -> final {len(final)} lines: {out}")
