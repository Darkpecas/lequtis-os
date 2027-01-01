import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.app_helpers import ROOT

SCRIPT = ROOT / "app" / "run-termux.sh"


class RunScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pin = Path(self.tmp.name) / "pin"
        self.env = os.environ.copy()
        self.env["LEQUTIS_APP_PIN_FILE"] = str(self.pin)

    def run_script(self, env_extra=None):
        env = {**self.env, **(env_extra or {})}
        return subprocess.run(["sh", str(SCRIPT)], env=env, cwd=ROOT, text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=30)

    def test_run_script_refuses_without_pin(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("no PIN set", r.stdout + r.stderr)

    def test_run_script_refuses_wildcard_host(self):
        subprocess.run([sys.executable, "-c",
                        f"from app.auth import set_pin; set_pin({str(self.pin)!r}, '123456')"],
                       cwd=ROOT, check=True)
        r = self.run_script({"LEQUTIS_APP_HOST": "0.0.0.0"})
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("refusing", r.stdout + r.stderr)

    def test_set_pin_cli_creates_private_hashed_file(self):
        r = subprocess.run([sys.executable, "-m", "app.set_pin"], cwd=ROOT, env=self.env,
                           input="482916\n482916\n", text=True, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(self.pin).st_mode), 0o600)
        self.assertNotIn("482916", self.pin.read_text())

    def test_set_pin_cli_rejects_mismatch_and_short(self):
        for stdin, message in (("482916\n111111\n", "do not match"),
                               ("123\n123\n", "at least 6 digits")):
            r = subprocess.run([sys.executable, "-m", "app.set_pin"], cwd=ROOT, env=self.env,
                               input=stdin, text=True, capture_output=True, timeout=30)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn(message, r.stdout + r.stderr)
            self.assertFalse(self.pin.exists())


if __name__ == "__main__":
    unittest.main()
