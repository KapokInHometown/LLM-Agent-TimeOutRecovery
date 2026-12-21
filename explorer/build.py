"""Generate an offline interactive cost curve from measured endpoints."""
from pathlib import Path
from itertools import product
from collections import defaultdict
import argparse
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
POLICIES = ("plain", "typed", "bounded")
CONDITIONS = ("pre","post")

def endpoints():
    data = {}
    seen = set()
    with (ROOT/"evidence/formal.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            r = json.loads(line)
            if r["fault"] not in CONDITIONS:
                continue
            key = tuple(r[k] for k in ("case_id","seed","policy","fault"))
            if key in seen or r["stage"]!="formal":
                raise ValueError("Duplicate or nonformal record")
            seen.add(key)
            for inventory in ("both", r["stratum"].split("_")[0]):
                totals = data.setdefault(inventory,{}).setdefault(r["policy"],{}).setdefault(r["fault"],defaultdict(int))
                totals["n"] += 1
                for field in ("success","duplicate","verified"):
                    totals[field] += r["score"][field]
                totals["writes"] += sum(e["action"]=="book_room" for e in r["events"])
                totals["reads"] += sum(e["action"]=="list_my_bookings" for e in r["events"])
                totals["nano"] += round(1e9*r["usage"]["usd"])
    with (ROOT/"data/heldout.jsonl").open(encoding="utf-8") as cases:
        ids = [json.loads(line)["case_id"] for line in cases]
    if seen != set(product(ids,(17,73),POLICIES,CONDITIONS)):
        raise ValueError("Incomplete matched timeout data")
    for inventory,n in (("both",160),("one",80),("many",80)):
        for policy,condition in product(POLICIES,CONDITIONS):
            if data[inventory][policy][condition]["n"] != n:
                raise ValueError("Unbalanced endpoints")
    return data

def build():
    source = (HERE/"page.html").read_text(encoding="utf-8")
    replacements = {"/*CSS*/":"theme.css", "/*ENGINE*/":"engine.js", "/*UI*/":"app.js"}
    for marker,filename in replacements.items():
        source = source.replace(marker,(HERE/filename).read_text(encoding="utf-8"))
    return source.replace("/*DATA*/",json.dumps(endpoints(),sort_keys=True,separators=(",",":")))

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    page = build()
    target = HERE/"index.html"
    if parser.parse_args().check:
        if target.read_text(encoding="utf-8") != page:
            raise ValueError("Page or source data changed")
        print("The interactive graph matches all 960 assigned main timeout trajectories.")
    else:
        target.write_text(page,encoding="utf-8")
