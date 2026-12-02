"""Second pass over the extracted candidates: keep every non-generic term, no line cap."""
import json, re, sys
sys.path.insert(0, ".")
from common import client
r = json.load(open("test/glossary_build/glossary_new.txt.report.json"))
listing = "\n".join(f"{k} | {' / '.join(sorted(v['en'], key=lambda e: -v['en'][e]))} | preachers {len(v['preachers'])}" for k, v in r.items())
P = """Candidate terms from 35 sermons by 7 preachers at ANC Onnuri Church (Korean-American church), with
proposed English renderings. Build a complete glossary for live English sermon captions.
Keep every term a caption translator could get wrong or render inconsistently: names of people, places,
Bible books and passages, church ministries/programs/rooms/events, church titles, theological and liturgical
vocabulary, Korean church idioms and set phrases. Drop only ordinary words any translator handles.
Merge spelling variants into one Korean headword. One English rendering each: NIV conventions for Bible
names and books, Pastor for 목사, family-name-first romanization for Korean people (e.g. Pastor Lee Sung-eun).
Never include a headword that is also a common Korean particle or word (e.g. 에서).
Group lines under these comment headers in this order: # 교회·사역, # 직분·사람, # 성경 책, # 성경 인물·지명, # 신학·예배 용어, # 표현.
Output only the headers and `Korean = English` lines."""
from concurrent.futures import ThreadPoolExecutor
c = client()
rows = listing.splitlines()
chunks = ["\n".join(rows[i:i + 150]) for i in range(0, len(rows), 150)]
def run(chunk):  # judged in chunks so the model looks at every candidate instead of summarizing
    m = c.messages.create(model="claude-opus-5-5", max_tokens=16000, messages=[{"role": "user", "content": P + "\n\n" + chunk}],
                          extra_body={"output_config": {"effort": "medium"}})
    return "".join(b.text for b in m.content if b.type == "text")
with ThreadPoolExecutor(8) as ex:
    outs = list(ex.map(run, chunks))
HEAD = ["# 교회·사역", "# 직분·사람", "# 성경 책", "# 성경 인물·지명", "# 신학·예배 용어", "# 표현"]
groups, seen = {h: [] for h in HEAD}, set()
for out in outs:
    cur = HEAD[-1]
    for l in out.splitlines():
        l = l.strip()
        if l in groups:
            cur = l
        elif re.match(r"^[^=#]+ = .+", l):
            k = l.split(" = ")[0].strip()
            if k not in seen and k != "에서":
                seen.add(k); groups[cur].append(l)
lines = [x for h in HEAD for x in ([h] + groups[h] + [""])]
open("test/glossary_build/glossary_full.txt", "w").write("\n".join(lines))
print(len(seen), "terms", {h: len(groups[h]) for h in HEAD})
