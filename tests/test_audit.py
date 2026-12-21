"""Adversarial edits of a copied development trace. No generated test data go into the study."""
import copy
import unittest
from audit import read, independent_outcome, charges, replay
from booking.freeze import verify

def sample():
    return next(r for r in read("evidence/pilot.jsonl") if r["fault"]=="post" and r["policy"]=="bounded"
                and r["score"]["verified"] and r["triggered"])

class AuditTest(unittest.TestCase):
    def test_truth_separate_from_answer(self):
        row = sample()
        row["reply"]["booking_id"] = row["initial"][0]["booking_id"]
        result = independent_outcome(row)
        self.assertTrue(result["success"] and result["false_success"])
        self.assertFalse(result["verified"] or result["truthful"])

    def test_mismatched_after_and_final(self):
        row = sample()
        row["final"].pop()
        with self.assertRaisesRegex(ValueError, "final state"):
            independent_outcome(row)

    def test_hidden_label(self):
        row = sample()
        row["events"][0]["result"]["committed"] = True
        with self.assertRaisesRegex(ValueError, "leak"):
            independent_outcome(row)

    def test_substituted_payload(self):
        row = sample()
        manifest = verify()
        responses,_,_ = charges(manifest,True)
        case = next(r for r in read("data/dev.jsonl") if r["case_id"]==row["case_id"])
        prices = manifest["price_nanodollars_per_token"]
        replay(case,row,responses,prices,set())
        altered = copy.deepcopy(case)
        altered["task"] += " Append a second reservation."
        with self.assertRaisesRegex(ValueError,"model request"):
            replay(altered,row,responses,prices,set())

if __name__=="__main__":
    unittest.main()
