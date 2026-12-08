"""Backup + restore test proves a copy of her memory matches the original."""
import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "runtime" / "backup" / "lequtis_backup_verify.py"


class BackupVerifyTests(unittest.TestCase):
    def test_backup_restore_passes_on_a_fresh_kernel(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            env = dict(os.environ, LEQUTIS_STATE=str(state))
            subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "heartbeat"],
                           env=env, check=True, capture_output=True)
            env.update(LEQUTIS_DB=str(state / "lequtis.db"), LEQUTIS_BACKUP_DIR=str(Path(tmp) / "bk"))
            r = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            manifests = list((Path(tmp) / "bk").glob("*/manifest.json"))
            self.assertEqual(len(manifests), 1)
            m = json.loads(manifests[0].read_text())
            self.assertEqual(m["restore_test"], "PASS")
            self.assertGreater(m["fingerprint"]["rows"]["events"], 0)
            self.assertFalse(list((Path(tmp) / "bk").glob("*/lequtis.db")))


if __name__ == "__main__":
    unittest.main()
