"""A provider outage must never block silently, never pass, and never cost money."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))

import independent_reviewer as reviewer  # noqa: E402

DIFF = "+docs only\n"
CRITERIA = "- The change is docs-only markdown\n"
PASS = {"choices": [{"message": {"content": json.dumps(
    {"verdict": "pass", "in_scope": True, "findings": []})}}]}


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in (
            "LEQUTIS_REVIEWER_API_KEY", "LEQUTIS_REVIEWER_MODEL", "LEQUTIS_REVIEWER_FALLBACK_MODEL")}
        os.environ["LEQUTIS_REVIEWER_API_KEY"] = "test-key"
        os.environ.pop("LEQUTIS_REVIEWER_MODEL", None)
        os.environ.pop("LEQUTIS_REVIEWER_FALLBACK_MODEL", None)

    def tearDown(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_retry_window_is_longer_than_the_20_second_outage_that_blocked_pr_74(self):
        self.assertGreaterEqual(sum(reviewer.RETRY_DELAYS), 60)

    def test_transient_failure_then_fallback_model_answers(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "backup-model"
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            if payload["model"] != "backup-model":
                raise RuntimeError("http_503")
            return PASS

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(seen, [reviewer.DEFAULT_MODEL, "backup-model"])
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["model"], "backup-model")
        self.assertEqual(result["review_status"], "reviewed")

    def test_no_fallback_configured_means_no_second_call(self):
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            raise RuntimeError("http_503")

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(len(seen), 1)
        self.assertEqual(result["verdict"], "fail_closed")

    def test_outage_everywhere_is_marked_unreviewed_and_never_passes(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "backup-model"

        def transport(url, payload, headers):
            raise RuntimeError("http_503")

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(result["verdict"], "fail_closed")
        self.assertFalse(result["in_scope"])
        self.assertEqual(result["review_status"], "unreviewed")
        summaries = " ".join(f["summary"] for f in result["findings"])
        self.assertIn("UNREVIEWED", summaries)
        self.assertIn("http_503", summaries)
        self.assertIn("not a verdict on the code", summaries)
        self.assertNotEqual(result["verdict"], "pass")

    def test_client_error_does_not_try_the_fallback(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "backup-model"
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            raise RuntimeError("http_404")

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(len(seen), 1)
        self.assertEqual(result["verdict"], "fail_closed")
        self.assertEqual(result["review_status"], "unreviewed")

    def test_missing_key_is_unreviewed_and_calls_nothing(self):
        os.environ.pop("LEQUTIS_REVIEWER_API_KEY")
        called = []
        result = reviewer.review(DIFF, CRITERIA, transport=lambda *a: called.append(a))
        self.assertEqual(called, [])
        self.assertEqual(result["review_status"], "unreviewed")

    def test_review_status_is_in_the_public_comment(self):
        result = reviewer.review(DIFF, CRITERIA, transport=lambda *a: PASS)
        self.assertEqual(result["review_status"], "reviewed")
        self.assertIn('"review_status": "reviewed"', reviewer.comment_body(result, "abc"))

    def test_fallback_to_a_paid_endpoint_is_still_refused(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "backup-model"
        os.environ["LEQUTIS_REVIEWER_API_URL"] = "https://api.openai.com/v1/chat/completions"
        try:
            result = reviewer.review(DIFF, CRITERIA, transport=reviewer.default_transport)
        finally:
            os.environ.pop("LEQUTIS_REVIEWER_API_URL", None)
        self.assertEqual(result["verdict"], "fail_closed")
        self.assertIn("paid_provider_refused", json.dumps(result["findings"]))


if __name__ == "__main__":
    unittest.main()
