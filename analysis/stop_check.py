"""Post hoc sensitivity. Truncate Plain Retry at the first capacity rejection, without new calls."""
from collections import Counter
import json
from math import sqrt
from pathlib import Path
from .mixture import switches

def evaluate(file=Path("evidence/formal.jsonl")):
    counts = {key:Counter() for key in ("pre","post")}
    with file.open(encoding="utf-8") as stream:
        for line in stream:
            r = json.loads(line)
            if r["fault"] not in counts or r["policy"] not in ("plain","bounded"):
                continue
            cell = counts[r["fault"]]
            events = r["events"]
            p = r["policy"]
            cell[p] += len(events)
            cell[p+"_success"] += int(r["score"]["success"])
            cell[p+"_n"] += 1
            if p == "plain":
                keep = next((i+1 for i,step in enumerate(events)
                            if step["result"]["code"] == "NO_CAPACITY"),len(events))
                if any(step["after"]!=r["final"] or step["result"]["code"]!="NO_CAPACITY"
                       for step in events[keep:]) or events[keep-1]["after"]!=r["final"]:
                    raise ValueError("A discarded retry could change the outcome")
                cell["stop"] += keep
    for cell in counts.values():
        if cell["plain_n"]!=160 or cell["bounded_n"]!=160:
            raise ValueError("Check the frozen timeout design")
    def values(key,policy):
        return tuple(c[f] for f in (key,policy+"_success") for c in counts.values())
    def cross(key):
        direction,roots = switches(values("bounded","bounded"),values(key,"plain"))
        if direction!="left_lower_above" or len(roots)!=1:
            raise ValueError("The relative costs do not match this sensitivity analysis")
        return roots[0]
    return {"recorded_tools":counts,"observed_policy_crossing":cross("plain"),
            "early_stop_projection":cross("stop"),"analytical_projection":(5-sqrt(17))/2}

if __name__ == "__main__":
    print(json.dumps(evaluate(),indent=2,sort_keys=True))
