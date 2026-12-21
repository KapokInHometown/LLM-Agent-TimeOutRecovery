"""Project a fixed paired experiment to alternative timeout prevalences."""

from collections import defaultdict
from itertools import combinations
from math import copysign, sqrt

from .paired import interval
from .tables import QUERY, TIMEOUTS, grouped, ratio


GRID = tuple(i / 20 for i in range(21))
RATES = ("success", "duplicate", "verified")
COSTS = ("tools", "usd")
PRICES = (0, 0.25, 1, 2)
PENALTIES = (0, 1, 9)


def supported_pairs(timeouts):
    """Match each pre/post pair across policies before conditioning on exposure."""
    cells = defaultdict(list)
    for row in timeouts:
        cells[row["case_id"], row["seed"]].append(row)
    return [r for group in cells.values() if all(x["score"]["triggered"] for x in group)
            for r in group]


def endpoints(rows, resampler):
    """Paired pre and post totals for each policy, with the observed result first."""
    included = set(resampler.cases)
    points = {}
    for key, episodes in grouped(rows, "policy"):
        totals = {}
        for fault in TIMEOUTS:
            by_case = {c: defaultdict(float) for c in included}
            for r in episodes:
                if r["fault"] != fault or r["case_id"] not in included:
                    continue
                cell = by_case[r["case_id"]]
                cell["n"] += 1
                for metric in RATES:
                    cell[metric] += r["score"][metric]
                cell["tools"] += r["usage"]["tool_calls"]
                cell["usd"] += r["usage"]["usd"]
                cell["queries"] += sum(e["action"] == QUERY for e in r["events"])
            totals[fault] = {
                metric: resampler.totals({c: cell[metric] for c, cell in by_case.items()})
                for metric in ("n", *RATES, *COSTS, "queries")
            }
        points[key["policy"]] = totals
    return points


def mixture(points):
    """Mix numerators before division. Intervals are pointwise percentiles."""
    for policy, t in points.items():
        for p in GRID:
            projected = {
                field: [(1 - p) * a + p * b for a, b in zip(pre, t["post"][field])]
                for field, pre in t["pre"].items() if field != "n"
            }
            # Both histories use the same case-and-repeat pairs in each draw.
            projected["n"] = t["pre"]["n"]
            n = projected["n"][0]
            row = {
                "policy": policy, "p": p, "n_per_endpoint": int(n),
                "mean_tools": projected["tools"][0] / n,
                "mean_usd": projected["usd"][0] / n,
                "mean_queries": projected["queries"][0] / n,
            }
            for metric in (*RATES, *COSTS):
                if metric in COSTS:
                    key, den = metric + "_per_success", "success"
                else:
                    key, den = metric + "_rate", "n"
                sample = [ratio(a, b) for a, b in zip(projected[metric], projected[den])]
                row[key] = sample[0]
                row[key + "_lo"], row[key + "_hi"], row[key + "_reps"] = interval(sample[1:])
            yield row


def sensitivity(curves):
    """Simulated business losses in booking-attempt units, independent of API prices."""
    for row in curves:
        queries = row["mean_queries"]
        writes = row["mean_tools"] - queries
        for q in PRICES:
            for d in PENALTIES:
                loss = writes + q * queries + d * row["duplicate_rate"]
                yield {
                    "policy": row["policy"], "p": row["p"], "query_price": q,
                    "duplicate_penalty": d, "mean_writes": writes,
                    "mean_queries": queries, "duplicate_rate": row["duplicate_rate"],
                    "success_rate": row["success_rate"], "loss_per_task": loss,
                    "loss_per_success": ratio(loss, row["success_rate"]),
                }


def switches(left, right):
    """Find strict switches of (c0 + p Δc)/(s0 + p Δs), 0 < p < 1.

    Each argument is (cost_pre, cost_post, successes_pre, successes_post).
    The sign of the cross product gives the cheaper policy on either side.
    """
    c0, c1, s0, s1 = left
    d0, d1, t0, t1 = right
    if (s0 == s1 == 0) or (t0 == t1 == 0):
        return "undefined", ()
    # Normalize to protect comparisons of very small dollar costs.
    scale = max(c0, c1) * max(t0, t1) + max(d0, d1) * max(s0, s1)
    if scale == 0:
        return "equal", ()
    a = ((c1 - c0) * (t1 - t0) - (d1 - d0) * (s1 - s0)) / scale
    c = (c0 * t0 - d0 * s0) / scale
    b = (c1 * t1 - d1 * s1) / scale - a - c
    eps = 1e-12
    roots = ()
    if abs(a) < eps:
        if abs(b) >= eps:
            roots = (-c / b,)
        elif abs(c) < eps:
            return "equal", ()
    else:
        disc = b * b - 4 * a * c
        if disc > eps * (b * b + abs(4 * a * c)):
            # The product of both roots is c/a. Avoid subtracting near equals.
            k = -0.5 * (b + copysign(sqrt(disc), b))
            roots = (k / a, c / k)
    valid = tuple(sorted(x for x in roots if eps < x < 1 - eps))
    if len(valid) == 2:
        return "multiple", valid
    if valid:
        return ("left_lower_above" if 2 * a * valid[0] + b < 0 else "left_lower_below"), valid
    # Endpoint ties or a double root do not change the ordering.
    sign = max((c, a + b + c, a / 4 + b / 2 + c), key=abs)
    return ("left_lower" if sign < 0 else "right_lower"), ()


def comparison(left, right):
    """Report how often an interior switch exists before quoting its conditional CI."""
    draws = zip(left, right)
    direction, observed = switches(*next(draws))
    roots = []
    same_direction = reps = 0
    for a, b in draws:
        how, xs = switches(a, b)
        reps += 1
        if len(xs) == 1:
            roots.append(xs[0])
            same_direction += how == direction
    status = "no_switch"
    p = lo = hi = None
    if len(observed) == 1:
        status = "stable" if len(roots) >= 0.95 * reps else "unstable"
        p = observed[0]
        lo, hi, _ = interval(roots)
    elif direction in ("equal", "undefined", "multiple"):
        status = direction
    return {
        "p": p, "lo": lo, "hi": hi, "bootstrap_crossings": len(roots),
        "same_direction_crossings": same_direction, "reps": reps, "status": status,
        "direction": direction,
        "two_roots": " | ".join(f"{x:.10g}" for x in observed) if len(observed) == 2 else None,
    }


def crossings(points):
    order = [p for p in ("bounded", "typed", "plain", "forced", "keyed") if p in points]
    for metric in COSTS:
        for left, right in combinations(order, 2):
            def samples(policy):
                pre, post = points[policy]["pre"], points[policy]["post"]
                return zip(pre[metric], post[metric], pre["success"], post["success"])

            yield {
                "metric": metric + "_per_success", "left": left, "right": right,
                **comparison(samples(left), samples(right)),
            }


def sensitivity_crossings(points):
    """Apply the H3 comparison to the prespecified query and duplicate prices."""
    for q in PRICES:
        for d in PENALTIES:
            def samples(policy):
                pre, post = points[policy]["pre"], points[policy]["post"]
                def losses(cell):
                    for tools, reads, dupe in zip(cell["tools"], cell["queries"], cell["duplicate"]):
                        yield tools + (q - 1) * reads + d * dupe
                return zip(losses(pre), losses(post), pre["success"], post["success"])

            yield {
                "query_price": q, "duplicate_penalty": d,
                "metric": "loss_per_success", "left": "bounded", "right": "plain",
                **comparison(samples("bounded"), samples("plain")),
            }
