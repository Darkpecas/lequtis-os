"""Shared helpers for app tests: build a disposable kernel DB via the real CLI."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "core" / "lequtis.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class KernelFixture:
    """A throwaway kernel DB. Use as a context manager or call cleanup()."""

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.db = self.dir / "disposable.db"
        self.env = os.environ.copy()
        self.env["LEQUTIS_DB"] = str(self.db)
        self.env["LEQUTIS_ARTIFACT_ROOT"] = str(self.dir / "artifacts")

    def cli(self, *args, expected=0):
        r = subprocess.run([sys.executable, str(CLI), *args], env=self.env,
                           text=True, capture_output=True)
        assert r.returncode == expected, r.stdout + r.stderr
        return r

    def init(self):
        self.cli("init")
        return self

    def cleanup(self):
        self.temp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cleanup()
