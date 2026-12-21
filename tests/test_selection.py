"""Unit checks for the development-only model choice."""
import unittest
from booking.freeze import select

def record(model, exact, cost, latency=3, passed=True):
    return dict(model=model, eligible=passed, typed_exact=exact, usd_per_typed_success=cost,
                median_typed_seconds=latency)

class SelectionTest(unittest.TestCase):
    def test_five_points_inclusive(self):
        candidate = record("A",80,2)
        self.assertEqual(select([candidate,record("B",76,1)]),"B")
        self.assertEqual(select([candidate,record("B",75,1)]),"A")

    def test_latency_breaks_remaining_tie(self):
        self.assertEqual(select([record("A",80,1),record("B",78,1,2)]),"B")

    def test_gate_comes_before_cost(self):
        bad = record("cheap",80,.001,passed=False)
        self.assertEqual(select([bad,record("A",76,1)]),"A")
        with self.assertRaises(ValueError):
            select([bad])

if __name__ == "__main__":
    unittest.main()
