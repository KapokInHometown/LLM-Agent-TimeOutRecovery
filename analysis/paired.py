"""Matched differences and resampling at the independent booking-case level."""

import random
from collections import defaultdict
from math import fsum

from .tables import FAULTS, TIMEOUTS, quantile, upper_if_zero


REPS = 10_000
SEED = 5051


def interval(values):
    ordered = sorted(v for v in values if v is not None)
    return quantile(ordered, 0.025), quantile(ordered, 0.975), len(ordered)


class CaseBootstrap:
    """Reuse one draw of case IDs across all endpoints and policies."""

    def __init__(self, rows, reps=REPS):
        strata = defaultdict(set)
        for row in rows:
            strata[row["stratum"]].add(row["case_id"])
        self.cases = tuple(sorted({r["case_id"] for r in rows}))
        blocks = [sorted(strata[key]) for key in sorted(strata)]
        rng = random.Random(SEED)
        self.draws = [
            tuple(case for block in blocks for case in rng.choices(block, k=len(block)))
            for _ in range(reps)
        ]

    def totals(self, by_case):
        """The observed aggregate occupies index zero, followed by bootstrap totals."""
        return [fsum(by_case[c] for c in self.cases)] + [
            fsum(map(by_case.__getitem__, draw)) for draw in self.draws
        ]


def contrast(resampler, rows, name, metric, left, right, faults):
    pairs = defaultdict(dict)
    included = set(resampler.cases)
    for r in rows:
        if r["case_id"] in included and r["fault"] in faults and r["policy"] in (left, right):
            key = r["case_id"], r["seed"], r["fault"]
            pairs[key][r["policy"]] = int(r["score"][metric])

    differences = defaultdict(int)
    discordant = set()
    positive = negative = left_sum = right_sum = 0
    for (case, _, _), pair in pairs.items():
        delta = pair[left] - pair[right]
        differences[case] += delta
        left_sum += pair[left]
        right_sum += pair[right]
        if delta:
            discordant.add(case)
        positive += delta > 0
        negative += delta < 0

    n = len(pairs)
    # Every sampled case contributes equal numbers of repeats and assigned faults.
    lo, hi, reps = interval(v / n for v in resampler.totals(differences)[1:])
    wins, losses = (negative, positive) if metric == "duplicate" else (positive, negative)
    return {
        "contrast": name, "metric": metric, "left": left, "right": right,
        "cases": len(included), "pairs": n,
        "left_count": left_sum, "right_count": right_sum,
        "left_rate": left_sum / n, "right_rate": right_sum / n,
        "delta": (left_sum - right_sum) / n, "lo": lo, "hi": hi,
        "wins": wins, "losses": losses, "ties": n - wins - losses,
        "discordant_cases": len(discordant),
        "any_discordance_case_upper95_if_zero": upper_if_zero(len(discordant), len(included)),
        "reps": reps,
    }


def comparisons(rows, all_cases, many):
    yield contrast(all_cases, rows, "H1", "success", "bounded", "typed", TIMEOUTS)
    yield contrast(many, rows, "H2", "duplicate", "bounded", "plain", ("post",))
    for seed in sorted({r["seed"] for r in rows}):
        subset = [r for r in rows if r["seed"] == seed]
        yield contrast(all_cases, subset, f"H1_seed_{seed}", "success", "bounded", "typed", TIMEOUTS)
        yield contrast(many, subset, f"H2_seed_{seed}", "duplicate", "bounded", "plain", ("post",))
    for fault in FAULTS:
        yield contrast(all_cases, rows, fault, "success", "bounded", "typed", (fault,))
    policies = {r["policy"] for r in rows}
    pairs = [
        ("bounded", "typed"), ("bounded", "plain"), ("typed", "plain"),
        ("forced", "typed"), ("bounded", "forced"), ("keyed", "plain"),
    ]
    for left, right in pairs:
        if {left, right} <= policies:
            for metric in ("success", "verified", "duplicate"):
                if (left, right, metric) == ("bounded", "typed", "success"):
                    continue  # H1 already covers this contrast.
                yield contrast(all_cases, rows, "timeouts", metric, left, right, TIMEOUTS)
