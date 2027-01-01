import unittest
from integrations.pr_gate_final import enforce
class PrGateFinalTests(unittest.TestCase):
    def test_only_literal_true_empty_blocking_passes(self):
        self.assertTrue(enforce({"merge_allowed": True, "blocking": []})[0])
    def test_rejects_policy_and_malformed(self):
        cases=[{"merge_allowed":False,"blocking":["independent_review_missing"]},{"merge_allowed":False,"blocking":[]},{"blocking":[]},{"merge_allowed":"true","blocking":[]},{"merge_allowed":1,"blocking":[]},{"merge_allowed":None,"blocking":[]},{"merge_allowed":True},{"merge_allowed":True,"blocking":None},{"merge_allowed":True,"blocking":"tests_failed"},{"merge_allowed":True,"blocking":[1]},{"merge_allowed":True,"blocking":["tests_failed"]},None,[]]
        for c in cases:
            with self.subTest(c=c): self.assertFalse(enforce(c)[0])
    def test_workflow_uses_fail_closed_helper(self):
        s=open(".github/workflows/lequtis-pr-gate.yml",encoding="utf-8").read()
        self.assertIn("integrations/pr_gate_final.py",s)
        self.assertNotIn("Gate job conclusion ok",s)
if __name__=="__main__": unittest.main()
