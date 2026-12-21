"""Rebuild the numerical results offline with only the Python standard library."""

import argparse
import json
from itertools import product
from pathlib import Path

from .mixture import (
    crossings, endpoints, mixture, sensitivity, sensitivity_crossings, supported_pairs,
)
from .paired import CaseBootstrap, comparisons
from .tables import (
    FAULTS, POLICIES, TIMEOUTS, counts, exploratory_history, failure_reasons, seed_spread, write_csv,
)


def read_rows(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def check_matrix(rows, cases, stage, policies, faults):
    """Do not treat missing combinations as zero errors or as extra replicates."""
    expected = set(product(cases, (17, 73), policies, faults))
    observed = set()
    for r in rows:
        key = (r["case_id"], r["seed"], r["policy"], r["fault"])
        if r["stage"] != stage or key not in expected or cases[r["case_id"]] != r["stratum"]:
            raise ValueError(f"Unexpected {stage} episode {key}")
        if key in observed:
            raise ValueError(f"Duplicate {stage} episode {key}")
        observed.add(key)
    missing = expected - observed
    if missing:
        raise ValueError(f"{stage} is missing {len(missing)} episodes, starting at {min(missing)}")


def main_tables(rows, output):
    core = [r for r in rows if r["stage"] == "formal"]
    timeout = [r for r in rows if r["fault"] in TIMEOUTS]
    write_csv(output / "summary.csv", counts(core))
    write_csv(output / "timeouts.csv", counts(timeout))
    write_csv(output / "failure_reasons.csv", failure_reasons(rows))
    write_csv(output / "exploratory_history.csv", exploratory_history(timeout))
    write_csv(output / "seed_spread.csv", seed_spread(rows))
    for fields in (("fault",), ("seed",), ("stratum",), ("stratum", "fault"), ("seed", "fault")):
        write_csv(output / ("by_" + "_".join(fields) + ".csv"), counts(rows, *fields))

    all_cases = CaseBootstrap(core)
    many = CaseBootstrap([r for r in core if r["stratum"].startswith("many_")])
    write_csv(output / "paired.csv", comparisons(rows, all_cases, many))

    points = endpoints(timeout, all_cases)
    curves = list(mixture(points))
    write_csv(output / "mixture.csv", curves)
    write_csv(output / "crossings.csv", crossings(points))
    write_csv(output / "sensitivity.csv", sensitivity(curves))
    write_csv(output / "sensitivity_crossings.csv", sensitivity_crossings(points))

    matched = supported_pairs(timeout)
    if len(matched) < len(timeout) and matched:
        exposed = endpoints(matched, all_cases)
        write_csv(output / "mixture_triggered.csv", mixture(exposed))
        write_csv(output / "crossings_triggered.csv", crossings(exposed))

    inventory_curves, inventory_switches = [], []
    one = CaseBootstrap([r for r in core if r["stratum"].startswith("one_")])
    for amount, resampler in (("one", one), ("many", many)):
        estimates = endpoints(timeout, resampler)
        inventory_curves.extend({"inventory": amount, **row} for row in mixture(estimates))
        inventory_switches.extend({"inventory": amount, **row} for row in crossings(estimates))
    write_csv(output / "mixture_by_inventory.csv", inventory_curves)
    write_csv(output / "crossings_by_inventory.csv", inventory_switches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("results"), help="CSV output directory")
    parser.add_argument("--pilot", action="store_true", help="Only summarize observed pilot rows")
    args = parser.parse_args()
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    pilot_path = Path("evidence/pilot.jsonl")
    if args.pilot or pilot_path.exists():
        pilot = read_rows(pilot_path)
        write_csv(output / "pilot.csv", counts(pilot))
        write_csv(output / "pilot_by_fault.csv", counts(pilot, "fault"))
        print(f"Pilot: {len(pilot)} observations")
    if args.pilot:
        return
    cases = {r["case_id"]: r["stratum"] for r in read_rows(Path("data/heldout.jsonl"))}
    rows = read_rows(Path("evidence/formal.jsonl"))
    check_matrix(rows, cases, "formal", POLICIES, FAULTS)
    for stage, policy in (("ablation", "forced"), ("idempotent", "keyed")):
        path = Path(f"evidence/{stage}.jsonl")
        if path.exists():
            extra = read_rows(path)
            check_matrix(extra, cases, stage, [policy], TIMEOUTS)
            rows.extend(extra)
    if len({r["model"] for r in rows}) != 1:
        raise ValueError("All held-out observations must use one model")
    main_tables(rows, output)
    print(f"Analyzed {len(rows)} held-out episodes from {len(cases)} paired cases")
    print((output / "summary.csv").read_text(encoding="utf-8").strip())


if __name__ == "__main__":
    main()
