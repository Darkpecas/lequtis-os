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
if __name__=="__main__": unittest.main()

