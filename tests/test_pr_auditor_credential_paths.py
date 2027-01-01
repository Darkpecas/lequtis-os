import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import pr_auditor  # noqa: E402


def _codes(path):
    verdict = pr_auditor.audit(files=[path], diff_text="", body="")
    return [f["code"] for f in verdict["findings"]]


class CredentialPathRuleTests(unittest.TestCase):
    def test_credential_named_data_files_are_flagged(self):
        for path in (
            "config/credentials.json",
            "aws_credentials.yaml",
            "credentials",
            "config/credentials/prod.yaml",
            "knowledge/handoffs/CREDENTIAL_LOCATIONS_2026-12-30.md",
        ):
            with self.subTest(path=path):
                self.assertIn("credentials", _codes(path))

    def test_python_source_named_after_its_subject_is_not_flagged(self):
        self.assertNotIn("credentials", _codes("tests/test_pr_auditor_credential_paths.py"))
        self.assertNotIn("credentials", _codes("integrations/credentials.py"))

    def test_unrelated_paths_are_not_flagged(self):
        self.assertNotIn("credentials", _codes("app/config.json"))

    def test_env_and_key_files_are_still_flagged(self):
        self.assertIn("credentials", _codes("app/.env"))
        self.assertIn("credentials", _codes("certs/server.pem"))


if __name__ == "__main__":
    unittest.main()
