"""Build or verify the self-contained replay of every matched formal episode."""

from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "evidence" / "formal.jsonl"
POLICIES = ("plain", "typed", "bounded")
FAULTS = ("normal", "pre", "post", "rate", "invalid")


def fields(row, names):
    return {name: row[name] for name in names.split()}


def counters(usage):
    return fields(usage, "tool_calls model_calls input_tokens output_tokens usd seconds wait_seconds")


def episode(row):
    """Copy only display fields. Never ship provider metadata or raw prompts."""
    return {
        "stop": row["stop"],
        "events": [
            {**fields(event, "actor action args result after"), "usage": counters(event["usage"])}
            for event in row["events"]
        ],
        "reply": fields(row["reply"], "status booking_id message"),
        "score": fields(row["score"], "success duplicate other truthful verified false_success triggered reason"),
        "final": row["final"],
        "usage": counters(row["usage"]),
    }


def collect(rows):
    blocks = defaultdict(dict)
    for row in rows:
        key = (row["case_id"], row["seed"])
        cell = (row["fault"], row["policy"])
        if cell in blocks[key]:
            raise ValueError(f"Duplicate episode {key}, {cell}")
        blocks[key][cell] = row
    expected = {(fault, policy) for fault in FAULTS for policy in POLICIES}
    for key, block in blocks.items():
        if set(block) != expected:
            raise ValueError(f"Unmatched episodes in {key}: {set(block) ^ expected}")
    return blocks


def select(blocks):
    """Place examples first in the selector. The page includes every block."""
    keys = sorted(blocks)
    chosen = []

    def add(predicate):
        for key in keys:
            if any(key[0] == old[0] for old in chosen):
                continue
            block = blocks[key]
            if predicate(block):
                chosen.append(key)
                return

    add(lambda b: b["post", "plain"]["score"]["duplicate"]
        and b["post", "bounded"]["score"]["verified"])
    add(lambda b: b["post", "plain"]["score"]["success"]
        and any(e["result"]["code"] == "NO_CAPACITY" for e in b["post", "plain"]["events"]))
    add(lambda b: b["post", "bounded"]["score"]["success"]
        and b["post", "bounded"]["score"]["false_success"])
    add(lambda b: any(b[f, "typed"]["score"]["false_success"] for f in ("post", "pre")))
    for stratum in ("many_similar", "one_similar", "many_clean", "one_clean"):
        if not any(blocks[key]["normal", "plain"]["stratum"] == stratum for key in chosen):
            add(lambda b: b["normal", "plain"]["stratum"] == stratum)
    return chosen


def library(blocks):
    clips = []
    featured = select(blocks)
    for key in featured + sorted(set(blocks) - set(featured)):
        block = blocks[key]
        common = fields(block["normal", "plain"], "case_id seed model stratum task goal rooms initial")
        for row in block.values():
            if any(row[k] != v for k, v in common.items()):
                raise ValueError(f"Different initial conditions in {key}")
        clips.append({
            **common,
            "featured": key in featured,
            "trials": {
                fault: {policy: episode(block[fault, policy]) for policy in POLICIES}
                for fault in FAULTS
            },
        })
    if not clips:
        raise ValueError("No matched cases in the source file")
    return clips


def render(clips, digest):
    data = json.dumps({"clips": clips, "sha256": digest}, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).replace("<", r"\u003c")
    page = (HERE / "frame.html").read_text(encoding="utf-8")
    return (page.replace("/* STYLES */", (HERE / "replay.css").read_text(encoding="utf-8"))
                .replace("/* PROGRAM */", (HERE / "replay.js").read_text(encoding="utf-8"))
                .replace("<!-- EVIDENCE -->", data))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the page with the source without writing")
    args = parser.parse_args()
    freeze = json.loads((HERE.parent / "freeze.json").read_bytes())
    raw = SOURCE.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    if not all(row["stage"] == "formal" and row["model"] == freeze["model"] for row in rows):
        raise ValueError("Use the formal evidence for the frozen model only")
    blocks = collect(rows)
    cases = (HERE.parent / "data" / "heldout.jsonl").read_bytes().splitlines()
    expected = {(json.loads(line)["case_id"], seed) for line in cases for seed in freeze["repeats"]}
    if set(blocks) != expected:
        raise ValueError(f"Formal evidence differs from the frozen case and repeat set: {set(blocks) ^ expected}")
    clips = library(blocks)
    target = HERE / "index.html"
    page = render(clips, sha256(raw).hexdigest()).encode("utf-8")
    if args.check:
        if target.read_bytes() != page:
            raise ValueError("The replay differs from the current evidence or source files")
    else:
        target.write_bytes(page)
    print(f"{'Verified' if args.check else 'Built'} {target.name} with {len(clips)} matched blocks "
          f"({len(rows)} recorded episodes). Opening case {clips[0]['case_id']}, seed {clips[0]['seed']}.")


if __name__ == "__main__":
    main()
