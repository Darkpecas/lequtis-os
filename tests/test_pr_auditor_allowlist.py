import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import pr_auditor  # noqa: E402

POINTER = "knowledge/handoffs/CREDENTIAL_LOCATIONS_2026-12-30.md"


def _codes(files):
    verdict = pr_auditor.audit(files=files, diff_text="", body="")
    return [f["code"] for f in verdict["findings"]]


class PointerNoteAllowlistTests(unittest.TestCase):
    def test_exact_pointer_note_is_not_flagged(self):
        self.assertNotIn("credentials", _codes([POINTER]))

    def test_other_credential_named_paths_are_still_flagged(self):
        for path in (
            "knowledge/handoffs/CREDENTIAL_NOTES_2027-01-01.md",
            "knowledge/handoffs/credential_locations_2026-12-30.md",
            "config/credentials.json",
            "secrets/api.key",
            "app/.env",
        ):
            with self.subTest(path=path):
                self.assertIn("credentials", _codes([path]))


if __name__ == "__main__":
    unittest.main()
