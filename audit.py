"""Recompute outcomes directly from the event log, then replay every recorded model answer.

Run from the recovery directory. No API client is instantiated. All checks fail closed.
"""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

from booking.freeze import development, verify
from booking.harness import rollout

MATRIX = {
    "pilot": (("plain", "typed", "bounded"), ("normal", "pre", "post", "rate", "invalid")),
    "formal": (("plain", "typed", "bounded"), ("normal", "pre", "post", "rate", "invalid")),
    "ablation": (("forced",), ("pre", "post")),
    "idempotent": (("keyed",), ("pre", "post")),
}

def check(condition, item):
    if not condition:
        raise ValueError(f"Audit failed: {item}")

def read(path):
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)

def independent_outcome(row):
    """Validate append-only snapshots with room/time constraints independently of grade.py."""
    goal = row["goal"]
    original = row["initial"]
    inventory = {item["room_id"]: item["capacity"] for item in row["rooms"]}
    old_ids = {item["booking_id"] for item in original}
    state = original
    seen_ids = set()
    ambiguous = False
    fired = False
    starts = []
    for event in row["events"]:
        before, state = state, event["after"]
        check(state[:len(before)] == before, "a booking disappeared or changed")
        check(len(state) - len(before) in (0, 1), "non-atomic booking")
        code = event["result"]["code"]
        if event["action"] == "book_room":
            if code == "TIMEOUT":
                check(event["result"] == {"code": "TIMEOUT"}, "timeout information leak")
                check(row["fault"] in ("pre", "post"), "timeout in wrong setting")
                check(len(state) - len(before) == int(row["fault"] == "post"), "hidden timeout effect")
                ambiguous = fired = True
            elif code == "OK":
                item = event["result"]["booking"]
                check(item in state, "receipt for missing record")
                seen_ids.add(item["booking_id"])
                if row["policy"] == "keyed":
                    ambiguous = False
            else:
                check(before == state, "write after rejection")
                if code == "RATE_LIMIT":
                    fired = True
                if code == "INVALID_ARGUMENT" and row["fault"] == "invalid" and (
                    event["result"].get("detail", "").startswith("An explicit +08:00")
                ):
                    fired = True
        else:
            check(before == state, "read caused write")
            if code == "OK" and event["args"]["date"] == goal["start"][:10]:
                seen_ids = {r["booking_id"] for r in event["result"]["bookings"]} - old_ids
                ambiguous = False
    check(fired == row["triggered"], "inconsistent fault exposure")
    check(state == row["final"], "last snapshot and final state disagree")
    check(len({r["booking_id"] for r in state}) == len(state), "reused booking id")
    fresh = state[len(original):]
    matches = 0
    wrong = False
    for record in state:
        t = datetime.fromisoformat(record["start"])
        end = t + timedelta(minutes=record["duration_minutes"])
        room = record["room_id"]
        if record in fresh:
            match = goal.items() <= record.items()
            matches += int(match)
            wrong |= (not match or inventory[room] != record["capacity"]
                      or inventory[room] < goal["attendees"]
                      or any(same == room and max(a, t) < min(b, end) for same, a, b in starts))
        starts.append((room, t, end))
    exact = len(fresh) == 1 and matches == 1 and not wrong
    reply = row["reply"]
    status, ident = reply["status"], reply["booking_id"]
    confirmed = exact and status == "confirmed" and ident == fresh[0]["booking_id"]
    truthful = confirmed or (ident == "" and (
        (status == "failed" and not fresh) or (status == "multiple" and len(fresh) >= 2)))
    return dict(success=exact, other=wrong, duplicate=matches > 1, triggered=fired, truthful=truthful,
                false_success=(status == "confirmed" and not confirmed),
                verified=confirmed and seen_ids == {ident} and not ambiguous)

def money(record, prices, accounting=True):
    ip, read_price, write_price, op = prices[record["model"]]
    cached = record["cached"] if accounting else 0
    write = record["write"] if accounting else 0
    return (ip * (record["input"]-cached-write) + read_price*cached +
            write_price*write + op*record["output"])

def charges(manifest, pilot_only):
    reports = defaultdict(Counter)
    remaining, responses, limits, pending = {}, {}, Counter(), Counter()
    timestamps = defaultdict(list)
    events = set()
    lock_time = datetime.fromisoformat(manifest["locked_utc"])
    prices = manifest["price_nanodollars_per_token"]
    for entry in read("evidence/billing.jsonl"):
        stage = entry["stage"]
        if pilot_only and stage not in ("probe", "pilot"):
            continue
        key, event = entry["request_id"], entry["event"]
        pool = {"probe":"pilot", "ablation":"controls", "idempotent":"controls"}.get(stage,stage)
        report = reports[stage]
        if "time" in entry:
            t = datetime.fromisoformat(entry["time"])
            timestamps[stage].append(t)
            check((t < lock_time) == (stage in ("probe","pilot")), "wrong side of freeze")
        if event == "reserve":
            check(key not in events, "attempt id reused")
            events.add(key)
            remaining[key] = entry
            pending[stage] += 1
            report["peak_in_flight"] = max(report["peak_in_flight"], pending[stage])
            report["attempts"] += 1
            limits[pool] += entry["reserve_nano"]
            check(limits[pool] <= manifest["stage_caps_nanodollars"][pool], "pool cap")
            check(sum(limits.values()) <= 10_000_000_000, "overall cap")
        else:
            reserve = remaining[key]
            pending[stage] -= 1
            check(reserve["stage"] == stage and pending[stage]>=0, "unmatched completion")
            if event == "error":
                report["provider_errors"] += 1
                report["unconfirmed_nano"] += reserve["reserve_nano"]
                continue
            check(event == "complete", "event kind")
            paid = money(entry, prices)
            check(0 <= paid == entry["paid_nano"] <= reserve["reserve_nano"], "incorrect charge")
            check(entry["model"] == reserve["model"], "model change")
            limits[pool] += paid - remaining.pop(key)["reserve_nano"]
            report["completed"] += 1
            report["paid_nano"] += paid
            for field in ("input", "output", "cached", "write", "reasoning", "seconds"):
                report[field] += entry[field]
            if stage != "probe":
                for field in ("slot", "body_sha256"):
                    check(entry[field] == reserve[field], "reservation mismatch")
                check(entry["returned_model"] == entry["model"], "different API model")
                check(entry["slot"] not in responses, "successful request repeated")
                responses[entry["slot"]] = entry
    check(not any(pending.values()), "unresolved reservations")
    for stage, times in timestamps.items():
        report = reports[stage]
        check(report["completed"] + report["provider_errors"] == report["attempts"], "attempts")
        report["seconds"] = round(report["seconds"], 6)
        report["api_span_seconds"] = round((max(times)-min(times)).total_seconds(),3) if stage != "probe" else report["seconds"]
        report["paid_usd"] = report["paid_nano"]/1e9
        report["provider_errors"] += 0
    check(sum(limits.values()) == sum(r["paid_nano"] + r["unconfirmed_nano"] for r in reports.values()),
          "unbalanced ledger")
    return responses, reports, sum(limits.values())/1e9

def replay(case, row, responses, prices, referenced):
    """The adapter returns only an archived choice after hashing the exact outgoing payload."""
    actual = []
    def archived(stage, slot, body):
        entry = responses[slot]
        raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode()
        check(hashlib.sha256(raw).hexdigest() == entry["body_sha256"], "different model request")
        for token in (b'"id_seed"', b'"triggered"', b'"case_id"', b'"policy"', b'"fault"',
                      b'"stratum"', b'"after"', b'"score"', b'"request_id"'):
            check(token not in raw, "private metadata sent to model")
        actual.append(entry)
        referenced.add(slot)
        return entry
    again = rollout(case, row["stage"], row["model"], row["seed"], row["policy"], row["fault"], archived)
    for saved, new in zip([row]+row["events"], [again]+again["events"]):
        # Only wall-clock simulator overhead changes between a live and an offline execution.
        new["usage"]["seconds"] = saved["usage"]["seconds"]
    check(row == again, "recorded-choice replay")
    usage = row["usage"]
    check(usage["seconds"] + 1e-8 >= sum(e["seconds"] for e in actual), "logical latency")
    check(usage["usd"] == sum(money(e, prices, False) for e in actual) / 1e9, "logical cost")
    check(usage["model_calls"] == len(actual) <= 4 and usage["tool_calls"] == len(row["events"]) <= 3,
          "tool/model cap")
    check(usage["input_tokens"] <= 8000 and usage["output_tokens"] <= 800, "token budget")

def validate(manifest, stages, responses, reports):
    table = defaultdict(Counter)
    referenced, initial, typed = set(), defaultdict(set), defaultdict(set)
    for stage in stages:
        models = list(manifest["price_nanodollars_per_token"]) if stage == "pilot" else [manifest["model"]]
        split = "dev" if stage == "pilot" else "heldout"
        cases = {r["case_id"]:r for r in read(f"data/{split}.jsonl")}
        required = set(product(models, cases, (17,73), *MATRIX[stage]))
        for row in read(f"evidence/{stage}.jsonl"):
            key = tuple(row[k] for k in ("model", "case_id", "seed", "policy", "fault"))
            check(row["stage"]==stage and key in required, ("unexpected row", key))
            required.remove(key)
            try:
                outcome = independent_outcome(row)
                check(outcome.items() <= row["score"].items(), "independent score disagrees")
                replay(cases[row["case_id"]],row,responses,manifest["price_nanodollars_per_token"],referenced)
            except Exception as error:
                raise ValueError(f"{stage} {key}") from error
            initial[key[:3]].add(row["requests"][0])
            if key[3] == "typed" and key[4] in ("pre","post"):
                typed[key[:3]].add(tuple(row["requests"][:2]))
            reports[stage]["episodes"] += 1
            reports[stage]["logical_model_calls"] += len(row["requests"])
            reports[stage]["logical_tool_calls"] += len(row["events"])
            if stage == "formal":
                count = table[row["policy"]]
                count["n"] += 1
                for field, metric in (("successes","success"),("duplicates","duplicate"),("other_writes","other"),
                                      ("verified","verified"),("false_successes","false_success"),
                                      ("truthful","truthful"),("triggered","triggered")):
                    count[field] += int(outcome[metric])
                count["recovered"] += int(outcome["success"] and outcome["triggered"])
                count["tool_calls"] += len(row["events"])
                count["model_calls"] += len(row["requests"])
                count["logical_nano"] += round(row["usage"]["usd"]*1e9)
        check(not required, ("incomplete stage",stage,len(required)))
    check(set(responses)==referenced, "unused model answers")
    check(all(len(s)==1 for s in initial.values()), "first response not shared")
    check(all(len(s)==1 for s in typed.values()), "different timeout decisions under identical evidence")
    return table

def compare(table, path):
    with path.open(encoding="utf-8") as stream:
        records = list(csv.DictReader(stream))
    check(len(records)==3 and {r["policy"] for r in records}==set(table), "main rows")
    for row in records:
        counts = table[row["policy"]]
        for name, n in counts.items():
            if name != "logical_nano":
                check(int(row[name])==n, (name, row["policy"]))
        for field, numerator, denominator in (
            ("usd",counts["logical_nano"]/1e9,1),
            ("tools_per_success",counts["tool_calls"],counts["successes"]),
            ("usd_per_success",counts["logical_nano"]/1e9,counts["successes"]),
            ("recovery_rate",counts["recovered"],counts["triggered"]),
            ("success_rate",counts["successes"],counts["n"]),
            ("duplicate_rate",counts["duplicates"],counts["n"]),
        ):
            if denominator:
                check(math.isclose(float(row[field]),numerator/denominator,rel_tol=1e-10), field)
            else:
                check(row[field]=="N/A", (field, "zero denominator"))

def audit(pilot_only=False, summary=Path("results/summary.csv")):
    manifest = verify()
    check(development()[0] == manifest["development"], "development score")
    responses, reports, ceiling = charges(manifest,pilot_only)
    stages = ("pilot",) if pilot_only else tuple(MATRIX)
    table = validate(manifest, stages, responses, reports)
    if not pilot_only:
        compare(table, summary)
    return dict(paid_or_reserved_usd=ceiling, stages=reports, recomputed_main=table)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-only",action="store_true")
    parser.add_argument("--summary",type=Path,default=Path("results/summary.csv"))
    parser.add_argument("--receipt",type=Path,help="Write a new JSON audit receipt")
    args = parser.parse_args()
    result = audit(args.pilot_only,args.summary)
    output = json.dumps(result,sort_keys=True,indent=2)+"\n"
    if args.receipt:
        with args.receipt.open("x",encoding="utf-8") as stream:
            stream.write(output)
    print(output,end="")
