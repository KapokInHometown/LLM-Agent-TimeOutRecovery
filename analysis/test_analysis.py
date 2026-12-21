"""Analytical checks, independent of the paid observations."""

import unittest
from math import sqrt

from .main import check_matrix
from .mixture import comparison, mixture, sensitivity_crossings, supported_pairs, switches
from .paired import CaseBootstrap, interval
from .tables import ratio, upper_if_zero


class Estimators(unittest.TestCase):
    def test_missing_or_duplicate_case_is_rejected(self):
        rows = [dict(case_id="x", seed=s, stage="formal", policy="plain", fault="pre",
                     stratum="one_clean") for s in (17, 73)]
        args = ({"x": "one_clean"}, "formal", ["plain"], ["pre"])
        check_matrix(rows, *args)
        with self.assertRaisesRegex(ValueError, "missing"):
            check_matrix(rows[:1], *args)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check_matrix(rows + rows[:1], *args)

    def test_exposure_conditioning_retains_the_whole_pair(self):
        rows = [dict(case_id="x", seed=s, fault=f, policy=p,
                     score={"triggered": (s, f, p) != (17, "post", "plain")})
                for s in (17, 73) for f in ("pre", "post") for p in ("plain", "typed")]
        self.assertEqual(supported_pairs(rows), rows[4:])

    def test_draws_preserve_strata_and_repeats(self):
        rows = [{"case_id": i, "stratum": i // 2} for i in range(4) for _ in range(2)]
        sampler = CaseBootstrap(rows, reps=50)
        self.assertEqual(sampler.totals({0: 0, 1: 0, 2: 1, 3: 1}), [2] * 51)
        self.assertGreater(len(set(sampler.draws)), 1)

    def test_no_finite_denominator(self):
        self.assertIsNone(ratio(2, 0))
        self.assertEqual(interval([None, None]), (None, None, 0))
        self.assertAlmostEqual(upper_if_zero(0, 80), 0.036754197779982345)
        self.assertIsNone(upper_if_zero(1, 80))

    def test_costs_mix_before_division(self):
        # The analytic retry policy always uses two calls, even on a duplicate.
        base = {"n": [1], "queries": [0], "tools": [2], "usd": [1]}
        endpoints = {
            "pre": {**base, "success": [1], "verified": [1], "duplicate": [0]},
            "post": {**base, "success": [0], "verified": [0], "duplicate": [1]},
        }
        rows = list(mixture({"plain": endpoints}))
        self.assertEqual(rows[10]["tools_per_success"], 4.0)
        self.assertIsNone(rows[-1]["tools_per_success"])
        self.assertEqual(rows[10]["duplicate_rate"], 0.5)


class SwitchingPoints(unittest.TestCase):
    def test_conditional_interval_excludes_absent_switches(self):
        out = comparison([(2, 3, 1, 1)] * 3,
                         [(3, 2, 1, 1), (3, 2, 1, 1), (4, 4, 1, 1)])
        self.assertEqual(out["status"], "unstable")
        self.assertEqual((out["bootstrap_crossings"], out["reps"]), (1, 2))
        self.assertEqual((out["lo"], out["hi"]), (0.5, 0.5))

    def test_cost_sensitivity_matches_ideal_analytic_solution(self):
        def endpoint(tools, reads, successes, duplicates):
            return dict(tools=[tools] * 2, queries=[reads] * 2,
                        success=[successes] * 2, duplicate=[duplicates] * 2)

        points = {
            "bounded": {"pre": endpoint(3, 1, 1, 0), "post": endpoint(2, 1, 1, 0)},
            "plain": {"pre": endpoint(2, 0, 1, 0), "post": endpoint(2, 0, 0, 1)},
        }
        grid = {(r["query_price"], r["duplicate_penalty"]): r
                for r in sensitivity_crossings(points)}
        self.assertEqual(grid[0, 0]["direction"], "left_lower")
        self.assertAlmostEqual(grid[1, 0]["p"], 2 - sqrt(3))
        self.assertLess(grid[1, 9]["p"], grid[1, 1]["p"])

    def test_ideal_retry_vs_verify(self):
        # A fraction m of requests have enough capacity to duplicate the booking.
        for m, p in ((0, .5), (.5, 3 - sqrt(7)), (1, 2 - sqrt(3))):
            bounded = (3, 2, 1, 1)
            plain = (2, 3 - m, 1, 1 - m)
            direction, roots = switches(bounded, plain)
            self.assertEqual(direction, "left_lower_above")
            self.assertAlmostEqual(roots[0], p)
            self.assertEqual(switches(plain, bounded)[0], "left_lower_below")

    def test_linear_tied_and_undefined(self):
        self.assertEqual(switches((2, 3, 1, 1), (3, 2, 1, 1))[1], (0.5,))
        self.assertEqual(switches((1, 1, 1, 0), (1, 1, 1, 0)), ("equal", ()))
        self.assertEqual(switches((1, 1, 1, 0), (1, 1, 0, 0)), ("undefined", ()))
        self.assertEqual(switches((1, 1, 1, 1), (1, 2, 1, 1)), ("left_lower", ()))

    def test_two_switches_and_tangency(self):
        # The cross products differ by (p - 0.25)(p - 0.75), then (p - 0.5)^2.
        status, roots = switches((1, 3, 1, 1), (0.3125, 2.8125, 0.5, 1))
        self.assertEqual(status, "multiple")
        self.assertAlmostEqual(roots[0], 0.25)
        self.assertAlmostEqual(roots[1], 0.75)
        self.assertEqual(switches((1, 3, 1, 1), (0.25, 2.75, 0.5, 1)), ("right_lower", ()))


if __name__ == "__main__":
    unittest.main()
