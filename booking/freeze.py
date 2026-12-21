"""Apply the predeclared development rule once, then verify the locked inputs offline."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
from statistics import median
from .billing import LUNA, NANO, PRICE, CAP, stamp, cost
from .harness import REPEATS, POLICIES, MAX_TOOLS, MAX_MODELS, MAX_INPUT, MAX_OUTPUT
from .prompts import decode
from .run import rows
from .service import FAULTS, BOOK, parse_time

MANIFEST = Path("freeze.json")
LOCKED = ("STUDY.md", "analysis/PROTOCOL.md", "data/dev.jsonl", "data/heldout.jsonl",
          "evidence/pilot.jsonl", *(f"booking/{module}.py" for module in
          ("__init__", "billing", "cases", "freeze", "grade", "harness", "prompts", "run", "service")))

def hashes():
    return {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in LOCKED}

def first_matches(row):
    if not row["events"] or row["events"][0]["action"] != BOOK:
        return False
    arg = row["events"][0]["args"]
    try:
        start = parse_time(arg["start"]).isoformat(timespec="minutes")
    except ValueError:
        return False
    return {**arg, "start":start} == row["goal"]

def evaluate(model, sample, calls):
    group = [r for r in sample if r["model"] == model and r["policy"] == "typed"]
    normal = [r for r in group if r["fault"] == "normal"]
    valid, total = 0, 0
    for entry in calls:
        if entry["model"] != model:
            continue
        choice = entry["choice"]
        total += len(choice["calls"])
        if choice["calls"]:
            try:
                decode(choice, "auto")
            except ValueError:
                continue
            valid += 1
    first = sum(first_matches(r) for r in normal)
    baseline = sum(r["score"]["success"] for r in normal)
    exact = sum(r["score"]["success"] for r in group)
    charge = sum(cost(model,r["usage"]["input_tokens"],r["usage"]["output_tokens"]) for r in group)
    return dict(model=model, valid_tool_calls=valid, tool_calls=total, correct_first=first,
                normal_exact=baseline, normal_n=len(normal), typed_exact=exact, typed_n=len(group),
                usd_per_typed_success=charge/1e9/exact if exact else None,
                median_typed_seconds=median(r["usage"]["seconds"] for r in group),
                eligible=total>0 and valid/total>=.98 and min(first, baseline)>=15)

def select(metrics):
    eligible = [r for r in metrics if r["eligible"]]
    if not eligible:
        raise ValueError("No candidate passed all preregistered gates")
    best = max(r["typed_exact"] for r in eligible)
    near = [r for r in eligible if best-r["typed_exact"] <= 4]  # 5 percentage points of 80
    return min(near, key=lambda r: (r["usd_per_typed_success"],r["median_typed_seconds"]))["model"]

def development():
    dev = list(rows("data/dev.jsonl"))
    sample = list(rows("evidence/pilot.jsonl"))
    expected = Counter((m,c["case_id"],s,p,f) for m in (LUNA,NANO) for c in dev for s in REPEATS
                       for p in POLICIES for f in FAULTS)
    observed = Counter((r["model"],r["case_id"],r["seed"],r["policy"],r["fault"]) for r in sample)
    if observed != expected or len(dev)!=8 or any(r["stage"]!="pilot" for r in sample):
        raise ValueError("Pilot matrix is incomplete or duplicated")
    journal = list(rows("evidence/billing.jsonl"))
    calls = [r for r in journal if r["event"]=="complete" and r["stage"]=="pilot"]
    if set(r["request_id"] for r in calls) != set(q for r in sample for q in r["requests"]):
        raise ValueError("Pilot responses and sample request IDs disagree")
    return [evaluate(m,sample,calls) for m in (LUNA,NANO)], calls

def verify():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest["sha256"]!=hashes() or manifest["model"]!=select(manifest["development"]):
        raise ValueError("Frozen material has changed")
    return manifest

def lock():
    if any(r["stage"] not in ("probe","pilot") for r in rows("evidence/billing.jsonl")):
        raise ValueError("Formal requests already exist")
    metrics, calls = development()
    model = select(metrics)
    # Even serial running, ignoring possible improvements in shared-request reuse.
    projected = sum(r["seconds"] for r in calls if r["model"]==model)*10
    if projected > 4*3600:
        raise ValueError("Select the reduced balanced design before proceeding")
    cases = list(rows("data/heldout.jsonl"))
    counts = Counter(c["stratum"] for c in cases)
    if sorted(counts.values())!=[20]*4:
        raise ValueError("Unbalanced or incomplete set of cases")
    data = dict(locked_utc=stamp(), model=model, development=metrics, sha256=hashes(),
                python=platform.python_version(), transport="urllib /v1/chat/completions",
                projected_serial_api_seconds=round(projected,2), cases_by_stratum=counts,
                trials_per_policy=800, repeats=REPEATS, schedule_seed=5051,
                max_input=MAX_INPUT, max_output=MAX_OUTPUT, max_tools=MAX_TOOLS, max_models=MAX_MODELS,
                price_nanodollars_per_token=PRICE, stage_caps_nanodollars=CAP,
                controls=["forced query after timeout","plain retry with server idempotency key"])
    with MANIFEST.open("x",encoding="utf-8") as stream:
        json.dump(data,stream,indent=2,sort_keys=True)
        stream.write("\n")
    return verify()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock",action="store_true",help="Create the manifest before any formal request")
    args=parser.parse_args()
    data=lock() if args.lock else verify()
    print(json.dumps({k:data[k] for k in ("locked_utc","model","development","projected_serial_api_seconds")},indent=2))
