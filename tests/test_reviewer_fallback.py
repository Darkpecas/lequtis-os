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

    def test_backups_turned_off_means_no_second_call(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "none"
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

    def test_key_or_request_error_does_not_try_the_fallback(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "backup-model"
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            raise RuntimeError("http_403")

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

    # -- Built-in backups (9 Dec 2026: three 429s in one morning) ------------

    def test_with_no_repo_variable_the_built_in_backups_are_tried_in_order(self):
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            if payload["model"] != reviewer.DEFAULT_FALLBACK_MODELS[-1]:
                raise RuntimeError("http_429")
            return PASS

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(seen, [reviewer.DEFAULT_MODEL, *reviewer.DEFAULT_FALLBACK_MODELS])
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["model"], reviewer.DEFAULT_FALLBACK_MODELS[-1])

    def test_built_in_backups_are_free_gemini_models(self):
        for name in reviewer.DEFAULT_FALLBACK_MODELS:
            self.assertTrue(name.startswith("gemini-"), name)
            self.assertTrue(
                reviewer.resolve_endpoint(name, None).startswith("https://" + reviewer.GEMINI_HOST + "/"))

    def test_a_model_that_is_not_served_moves_on_to_the_next(self):
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            if payload["model"] == reviewer.DEFAULT_MODEL:
                raise RuntimeError("http_404")
            return PASS

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(len(seen), 2)
        self.assertEqual(result["verdict"], "pass")

    def test_every_model_busy_or_missing_still_fails_closed(self):
        errors = iter(["http_429", "http_404", "http_503"])

        def transport(url, payload, headers):
            raise RuntimeError(next(errors))

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(result["verdict"], "fail_closed")
        self.assertEqual(result["review_status"], "unreviewed")
        self.assertFalse(result["in_scope"])

    def test_a_backup_cannot_pass_a_block(self):
        block = {"choices": [{"message": {"content": json.dumps(
            {"verdict": "block", "in_scope": True, "findings": [{"severity": "blocking", "summary": "x"}]})}}]}

        def transport(url, payload, headers):
            if payload["model"] == reviewer.DEFAULT_MODEL:
                raise RuntimeError("http_429")
            return block

        self.assertEqual(reviewer.review(DIFF, CRITERIA, transport=transport)["verdict"], "block")

    def test_repo_variable_can_name_its_own_list_and_odd_names_are_dropped(self):
        os.environ["LEQUTIS_REVIEWER_FALLBACK_MODEL"] = "gemini-a, gemini-b ,../evil?x=1"
        self.assertEqual(reviewer.fallback_models(), ["gemini-a", "gemini-b"])


if __name__ == "__main__":
    unittest.main()


class FakeClock:
    """A clock the test moves by hand; sleeping advances it instantly."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TimeBudgetTests(unittest.TestCase):
    """All models share one budget, so the job can always post its verdict (Codex, #79)."""

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in (
            "LEQUTIS_REVIEWER_API_KEY", "LEQUTIS_REVIEWER_MODEL",
            "LEQUTIS_REVIEWER_FALLBACK_MODEL", "LEQUTIS_REVIEWER_BUDGET_SECONDS")}
        os.environ["LEQUTIS_REVIEWER_API_KEY"] = "test-key"
        for k in ("LEQUTIS_REVIEWER_MODEL", "LEQUTIS_REVIEWER_FALLBACK_MODEL",
                  "LEQUTIS_REVIEWER_BUDGET_SECONDS"):
            os.environ.pop(k, None)
        self.clock = FakeClock()
        self._time = (reviewer.time.monotonic, reviewer.time.sleep)
        reviewer.time.monotonic = self.clock.monotonic
        reviewer.time.sleep = self.clock.sleep

    def tearDown(self):
        reviewer.time.monotonic, reviewer.time.sleep = self._time
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_the_budget_leaves_time_to_post_before_the_job_limit(self):
        workflow = (ROOT / ".github" / "workflows" / "lequtis-independent-review.yml").read_text()
        limit = int(workflow.split("timeout-minutes:", 1)[1].split()[0]) * 60
        self.assertLessEqual(reviewer.REVIEW_BUDGET_SECONDS + 120, limit)
        os.environ["LEQUTIS_REVIEWER_BUDGET_SECONDS"] = "99999"
        self.assertLessEqual(reviewer.review_budget() + 120, limit)

    def test_slow_models_stop_at_the_budget_and_say_unreviewed(self):
        seen = []

        def transport(url, payload, headers):
            seen.append(payload["model"])
            self.clock.now += 305  # one model's worst case: 4 timeouts plus 65 s of waits
            raise RuntimeError("http_503")

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(seen, [reviewer.DEFAULT_MODEL, reviewer.DEFAULT_FALLBACK_MODELS[0]])
        self.assertEqual(result["verdict"], "fail_closed")
        self.assertEqual(result["review_status"], "unreviewed")
        self.assertIn("review_budget_exhausted", json.dumps(result["findings"]))

    def test_a_backup_still_answers_inside_the_budget(self):
        def transport(url, payload, headers):
            self.clock.now += 100
            if payload["model"] == reviewer.DEFAULT_MODEL:
                raise RuntimeError("http_429")
            return PASS

        result = reviewer.review(DIFF, CRITERIA, transport=transport)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["model"], reviewer.DEFAULT_FALLBACK_MODELS[0])

    def test_retries_inside_one_request_never_wait_past_the_budget(self):
        calls = []

        def busy(request, timeout):
            calls.append(timeout)
            self.clock.now += timeout
            raise reviewer.urllib.error.HTTPError(request.full_url, 503, "busy", {}, None)

        original = reviewer.urllib.request.urlopen
        reviewer.urllib.request.urlopen = busy
        reviewer._deadline = self.clock.now + 90
        try:
            request = reviewer.urllib.request.Request("https://example.invalid", data=b"{}")
            with self.assertRaises(RuntimeError) as ctx:
                reviewer._post_with_retries(request)
        finally:
            reviewer.urllib.request.urlopen = original
            reviewer._deadline = None
        self.assertLessEqual(self.clock.now, 1000.0 + 90)
        self.assertTrue(all(t <= 90 for t in calls), calls)
        self.assertIn(str(ctx.exception), {"http_503", "review_budget_exhausted"})

    def test_outside_a_review_there_is_no_budget(self):
        self.assertEqual(reviewer._remaining(), float("inf"))
