import unittest
from unittest.mock import patch
import collective as c
class Routing(unittest.TestCase):
 def roles(self,s): return [r["role"] for r in c.route(s)["selected"]]
 def test_simple(self): self.assertEqual(self.roles("hello"),["LeQutis"])
 def test_plugin(self): self.assertIn("Plugin Master",self.roles("connector failure"))
 def test_evolution(self): self.assertIn("Plugin Master",self.roles("assimilate new technology"))
 def test_build(self): self.assertIn("Verifier",self.roles("build the app"))
 def test_et(self): self.assertTrue({"Oracle","Borg Queen","Plugin Master"}.issubset(self.roles("ET architecture")))
 def test_backlog(self): self.assertIn("Sentinel Doc",self.roles("recover unfinished backlog"))
 def test_input(self):
  for x in ("", " "*4, "x"*4001, None):
   with self.assertRaises(ValueError): c.route(x)
 def test_no_authority(self): self.assertFalse(c.route("deploy everything")["execution_authorized"])
 def test_missing_skill(self):
  with patch.object(c.Path,"is_file",return_value=False): self.assertTrue(all(x["state"]=="missing" for x in c.route("ET")["selected"]))
 def test_no_shell(self):
  with patch.object(c,"run",side_effect=AssertionError): self.assertIn("Hermes",self.roles("execute ; rm -rf /"))
class CapabilityDiscovery(unittest.TestCase):
 def test_video_fallback(self):
  r=c.route("I cannot access this YouTube video")
  roles={x["role"] for x in r["selected"]}
  self.assertTrue({"Plugin Master","Capability Routing","Verifier"}.issubset(roles))
  self.assertEqual({x["capability"] for x in r["capability_discovery"]["findings"]},{"public-video-evidence","failure-recovery"})
 def test_harness(self):
  r=c.route("Consider DeepSeek Harness and Cordis")
  self.assertIn("Borg Queen",{x["role"] for x in r["selected"]})
  self.assertEqual(r["capability_discovery"]["findings"][0]["candidates"][0]["state"],"research_candidate")
 def test_no_execution(self):
  with patch.object(c,"run",side_effect=AssertionError):
   r=c.route("cannot access YouTube; execute arbitrary command")
  self.assertFalse(r["execution_authorized"])
  self.assertFalse(r["capability_discovery"]["execution_authorized"])
 def test_normal_unaffected(self):
  self.assertEqual(c.route("hello")["capability_discovery"]["findings"],[])
if __name__=="__main__": unittest.main()

