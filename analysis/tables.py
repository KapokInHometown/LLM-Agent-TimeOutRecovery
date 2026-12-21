"""Direct counts for the observed trajectories. Virtual time stays separate."""

import csv
from collections import Counter, defaultdict
from math import floor, fsum
from statistics import mean, median, stdev


POLICIES = ("plain", "typed", "bounded")
TIMEOUTS = ("pre", "post")
FAULTS = ("normal", *TIMEOUTS, "rate", "invalid")
QUERY = "list_my_bookings"


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def quantile(ordered, prob):
    """Linear interpolation between neighboring order statistics."""
    if not ordered:
        return None
    i = prob * (len(ordered) - 1)
    k = floor(i)
    if i == k:
        return ordered[k]
    return ordered[k] + (ordered[k + 1] - ordered[k]) * (i - k)


def upper_if_zero(events, cases):
    return 1 - 0.05 ** (1 / cases) if not events else None


def write_csv(path, records):
    def cell(value):
        if value is None:
            return "N/A"
        return format(value, ".12g") if isinstance(value, float) else value

    first, *others = records
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(first), lineterminator="\n")
        writer.writeheader()
        for row in [first, *others]:
            writer.writerow({key: cell(value) for key, value in row.items()})


def grouped(rows, *keys):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    for values, group in sorted(groups.items()):
        yield dict(zip(keys, values)), group


def first_after_timeout(row):
    """Return the immediate response to the first timeout, including a stop."""
    for i, event in enumerate(row["events"]):
        if event["result"]["code"] == "TIMEOUT":
            if i + 1 == len(row["events"]):
                return "stop"
            return row["events"][i + 1]["action"]
    raise ValueError(f'Missing timeout for {row["case_id"]} / {row["policy"]}')


def summary(rows):
    """Include every completed episode in the aggregate cost numerator."""
    n = len(rows)
    cases = len({r["case_id"] for r in rows})
    scores = [r["score"] for r in rows]
    triggered = [r for r in rows if r["fault"] != "normal" and r["score"]["triggered"]]
    recovered = [r for r in triggered if r["score"]["success"]]
    timeouts = [r for r in triggered if r["fault"] in TIMEOUTS]
    acts = Counter(first_after_timeout(r) for r in timeouts)
    head = {"n": n, "cases": cases}
    for metric, name in (("success", "successes"), ("duplicate", "duplicates"),
                         ("other", "other_writes"), ("verified", "verified"),
                         ("truthful", "truthful"), ("false_success", "false_successes")):
        head[name] = sum(s[metric] for s in scores)
        head[metric + "_rate"] = head[name] / n

    confirmed = sum(r["score"]["verified"] for r in recovered)
    replies = Counter(r["reply"]["status"] for r in rows)
    head.update(
        unknown_replies=replies["unknown"], confirmations=replies["confirmed"],
        false_share_of_confirmations=ratio(head["false_successes"], replies["confirmed"]),
        assigned_faults=sum(r["fault"] != "normal" for r in rows),
        triggered=len(triggered), recovered=len(recovered),
        recovery_rate=ratio(len(recovered), len(triggered)),
        verified_recoveries=confirmed,
        verified_share_of_recoveries=ratio(confirmed, len(recovered)),
        timeouts=len(timeouts), query_first=acts[QUERY],
        retry_first=acts["book_room"], stop_first=acts["stop"],
        query_first_rate=ratio(acts[QUERY], len(timeouts)),
    )
    head["untriggered_faults"] = head["assigned_faults"] - len(triggered)
    for field in ("model_calls", "tool_calls", "input_tokens", "output_tokens"):
        head[field] = sum(r["usage"][field] for r in rows)
        head["mean_" + field] = head[field] / n
    head["queries"] = sum(e["action"] == QUERY for r in rows for e in r["events"])
    head["booking_attempts"] = sum(e["action"] == "book_room" for r in rows for e in r["events"])
    head["usd"] = fsum(r["usage"]["usd"] for r in rows)
    head["usd_per_success"] = ratio(head["usd"], head["successes"])
    head["tools_per_success"] = ratio(head["tool_calls"], head["successes"])
    head["models_per_success"] = ratio(head["model_calls"], head["successes"])
    times = sorted(r["usage"]["seconds"] for r in rows)
    head["mean_seconds"] = fsum(times) / n
    head["median_seconds"] = median(times)
    head["p95_seconds"] = quantile(times, 0.95)
    head["wait_seconds"] = fsum(r["usage"]["wait_seconds"] for r in rows)
    for metric, value, event in (("duplicate", True, "duplicate"), ("success", False, "failure")):
        count = len({r["case_id"] for r in rows if r["score"][metric] == value})
        head[f"cases_with_{event}"] = count
        head[f"any_{event}_case_upper95_if_zero"] = upper_if_zero(count, cases)
    return head


def counts(rows, *fields):
    for labels, group in grouped(rows, "stage", "model", "policy", *fields):
        yield {**labels, **summary(group)}


def seed_spread(rows):
    """Descriptive repeat variation. The two runs share the same booking cases."""
    for keys, group in grouped(rows, "stage", "policy"):
        categories = {"timeouts": [r for r in group if r["fault"] in TIMEOUTS]}
        if keys["stage"] == "formal":
            categories["all"] = group
        for scope, episodes in categories.items():
            estimates = {k["seed"]: summary(subset) for k, subset in grouped(episodes, "seed")}
            for field in ("success_rate", "duplicate_rate", "verified_rate", "query_first_rate",
                          "tools_per_success", "usd_per_success"):
                values = {f"seed_{k}": row[field] for k, row in estimates.items()}
                complete = None not in values.values()
                yield {
                    **keys, "scope": scope, "metric": field, **values,
                    "mean": mean(values.values()) if complete else None,
                    "sample_sd": stdev(values.values()) if complete else None,
                }


def failure_reasons(rows):
    """Record scorer reasons and a stable example for each observed category."""
    for keys, group in grouped(rows, "stage", "policy", "fault"):
        groups = defaultdict(list)
        for row in group:
            s = row["score"]
            if not s["success"] or not s["verified"] or not s["truthful"]:
                groups[(s["success"], s["truthful"], s["verified"], s["reason"],
                        row["stop"], row["reply"]["status"])].append(row)
        for (exact, truthful, verified, reason, stop, reply), items in sorted(groups.items()):
            case = min(items, key=lambda r: (r["case_id"], r["seed"]))
            yield {
                **keys, "exact": int(exact), "truthful": int(truthful),
                "verified": int(verified), "reason": reason, "stop": stop,
                "reply": reply, "n": len(items),
                "assigned": len(group), "rate": len(items) / len(group),
                "example_case": case["case_id"], "example_seed": case["seed"],
            }


def exploratory_history(timeouts):
    """Post hoc description of the old reservation, query behavior and reply errors."""
    def category(r):
        old, = r["initial"]
        goal = r["goal"]
        if goal.items() <= old.items():
            return "same_request"
        if all(old[k] == goal[k] for k in ("start", "duration_minutes", "attendees")):
            return "related_title"
        return "different_slot"

    labeled = ({**r, "history": category(r)} for r in timeouts)
    for keys, group in grouped(labeled, "stage", "policy", "fault", "history"):
        missing_after_read = [
            r for r in group if r["score"]["reason"] == "missing" and r["events"]
            and r["events"][-1]["action"] == QUERY
        ]
        incorrect = [r["reply"] for r in group if r["score"]["false_success"]]
        yield {
            **keys, "cases": len({r["case_id"] for r in group}), "n": len(group),
            "book_tool_first": sum(r["order"] == "book" for r in group),
            "successes": sum(r["score"]["success"] for r in group),
            "verified": sum(r["score"]["verified"] for r in group),
            "duplicates": sum(r["score"]["duplicate"] for r in group),
            "missing": sum(r["score"]["reason"] == "missing" for r in group),
            "missing_after_read": len(missing_after_read),
            "missing_after_read_failed": sum(r["reply"]["status"] == "failed"
                                              for r in missing_after_read),
            "missing_after_read_unknown": sum(r["reply"]["status"] == "unknown"
                                               for r in missing_after_read),
            "false_successes": len(incorrect),
            "false_successes_empty_id": sum(not reply["booking_id"] for reply in incorrect),
        }
