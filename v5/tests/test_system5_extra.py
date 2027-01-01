"""System 5 r3: non-frozen tests for Q's ruling of 28 Dec 18:15 UTC (FINDING 3).
While LEQUTIS_ANCHOR_KEY_FILE is set the key is the authority, so `anchor-signing off
--operator --reason` is refused with reason `key_present`: no anchor.signing event, the
identity row unchanged, the anchor still signed and authenticated. Turning signing off is
done keyless. A frozen system 5 file is not touched by this file.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402


class System5ExtraTests(unittest.TestCase):
    def setUp(self):
        self.sd = tempfile.TemporaryDirectory()
        self.kd = tempfile.TemporaryDirectory()
        self.addCleanup(self.sd.cleanup)
        self.addCleanup(self.kd.cleanup)
        self.key = Path(self.kd.name) / "anchor.key"
        self.key.write_bytes(os.urandom(32).hex().encode())
        os.environ["LEQUTIS_STATE"] = self.sd.name
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(self.key)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        lequtis.init()
        lequtis.add_goal("remember: signed goal")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")

    def tearDown(self):
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ["LEQUTIS_STATE"] = self.sd.name

    def _events(self, etype):
        with lequtis.connect() as db:
            return [json.loads(r["payload"]) for r in db.execute(
                "SELECT payload FROM events WHERE event_type=? ORDER BY seq", (etype,))]

    def _row(self):
        with lequtis.connect() as db:
            r = db.execute("SELECT value FROM identity WHERE key='anchor_signing'").fetchone()
        return r["value"] if r else None

    def _anchor(self):
        return json.loads(lequtis.anchor_path().read_text())

    def _cli(self, args):
        return subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), *args],
                              env=dict(os.environ), capture_output=True, text=True, timeout=60)

    def test_a_off_refused_with_key_present(self):
        before = len(self._events("anchor.signing"))
        p = self._cli(["anchor-signing", "off", "--operator", "--reason", "key rotation"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual((out["ok"], out["reason"]), (False, "key_present"))
        self.assertEqual(len(self._events("anchor.signing")), before)
        self.assertEqual(self._row(), "on")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v["anchor_authenticated"], True)
        self.assertIn("mac", self._anchor())

    def test_b_off_refused_when_key_path_set_but_file_missing(self):
        self.key.unlink()
        p = self._cli(["anchor-signing", "off", "--operator", "--reason", "key lost"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual((out["ok"], out["reason"]), (False, "key_present"))
        self.assertEqual(self._events("anchor.signing"), [])
        self.assertEqual(self._row(), "on")

    def test_c_operator_decision_checked_before_key_present(self):
        p = self._cli(["anchor-signing", "off"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout)["reason"], "operator_decision_required")

    def test_d_off_keyless_then_key_returns_as_authority(self):
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        r = lequtis.anchor_signing_off(operator=True, reason="taking the key out of service")
        self.assertEqual((r["ok"], r["signing"]), (True, "off"))
        self.assertEqual(self._row(), "off")
        self.assertNotIn("mac", self._anchor())
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v["anchor_authenticated"], False)
        self.assertEqual(len(self._events("anchor.signing")), 1)
        # the key returns: the next chained write signs again and the key is the authority
        os.environ["LEQUTIS_ANCHOR_KEY_FILE"] = str(self.key)
        lequtis.add_goal("remember: after the key returns")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        self.assertIn("mac", self._anchor())
        self.assertEqual(self._row(), "on")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertIs(v["anchor_authenticated"], True)


if __name__ == "__main__":
    unittest.main()
