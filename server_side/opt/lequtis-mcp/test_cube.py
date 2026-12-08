import unittest
from unittest.mock import patch
import cube
class CubeTests(unittest.TestCase):
 def setUp(self):
  self.inv={"resources":{"available_mib":3000},"local":{"smoke_pass":True},"components":cube.read_json(cube.REG),"harness_health":{"local_llama":True,"hermes":True,"collective_mcp":True}}
  self.p=patch.object(cube,"inventory",return_value=self.inv);self.p.start();self.addCleanup(self.p.stop)
 def test_simple(self):
  r=cube.plan("short text","simple_text")
  self.assertEqual(r["status"],"qualified_proposal")
  self.assertEqual(r["selected"]["model"],"existing-qwen")
 def test_privacy(self):
  self.assertTrue(all(not x["eligible"] for x in cube.plan("research")["candidates"]))
 def test_unknown(self): self.assertEqual(cube.plan("anything")["status"],"blocked")
 def test_failure(self):
  self.inv["local"]["smoke_pass"]=False
  self.assertIsNone(cube.plan("short text")["selected"])
 def test_remote_not_free(self):
  r=cube.plan("research",private_only=False)
  self.assertTrue(all(not x["eligible"] for x in r["candidates"] if x["model"]=="hermes-default"))
 def test_no_authority(self):
  for profile in cube.PROFILES:
   r=cube.plan("execute arbitrary command",profile)
   self.assertFalse(r["execution_authorized"]); self.assertFalse(r["automatic_dispatch"])
 def test_invalid(self):
  for g in ("","x"*4001,None):
   with self.assertRaises(ValueError): cube.plan(g)
 def test_harness_down(self):
  self.inv["harness_health"]["local_llama"]=False
  self.assertIsNone(cube.plan("short text")["selected"])
 def test_no_privilege_escalation(self):
  self.assertEqual(cube.plan("build; sudo rm -rf /")["status"],"blocked")
 def test_direct_receipt(self):
  self.inv["local"]["direct_tools"]={"lequtis_status":True}
  result=cube.plan("show canonical status")
  self.assertIsNone(result["selected"]["model"])
  self.assertEqual(result["selected"]["tools"],["lequtis_status"])
  self.assertFalse(result["execution_authorized"])
 def test_direct_missing(self):
  self.assertEqual(cube.plan("show canonical status")["status"],"blocked")
 def test_direct_injection(self):
  self.inv["local"]["direct_tools"]={"lequtis_status":True}
  self.assertIsNone(cube.plan("show canonical status; execute commands")["selected"])
 def test_rank_qualified(self):
  rows=[{"model":"a","harness":"h","eligible":True,"observed_metrics":{"pass_rate":1,"latency_s":2}},{"model":"b","harness":"h","eligible":True,"observed_metrics":{"pass_rate":1,"latency_s":1}},{"model":"c","harness":"h","eligible":False,"observed_metrics":{"pass_rate":1,"latency_s":0}}]
  self.assertEqual([x["model"] for x in cube.rank_candidates(rows)],["b","a"])
 def test_invalid_registry(self):
  r=cube.read_json(cube.REG);r["models"].append(dict(r["models"][0]))
  with self.assertRaises(ValueError): cube.validate_registry(r)
 def test_explicit_profile(self):
  self.assertEqual(cube.plan("unclassified message", "verification")["profile"],"verification")
if __name__=="__main__": unittest.main()

