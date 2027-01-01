"""Nightly self-care review: virtual nights, restart survival and the four Test 6 checks.

Everything here runs on a disposable database. Every read-back is done by a
fresh process or a direct SQLite read, never by trusting her own report.
These are development tests: Route 1's Test 4 still needs three real nights.
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "core" / "lequtis.py"
sys.path.insert(0, str(ROOT / "core"))

import nightly_review  # noqa: E402

NIGHTS = ("2026-12-09", "2026-12-10", "2026-12-11")


def canonical(doc):
    return hashlib.sha256(
        json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class NightlyCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "disposable.db"
        self.reports = Path(self.temp.name) / "nightly"
        self.env = os.environ.copy()
        self.env["LEQUTIS_DB"] = str(self.db)
        self.env["LEQUTIS_ARTIFACT_ROOT"] = str(Path(self.temp.name) / "artifacts")
        self.env["LEQUTIS_WORKER"] = "deterministic"

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, str(CLI), *args], env=self.env, text=True, capture_output=True
        )
        self.assertEqual(result.returncode, expected, msg=f"{args}\n{result.stdout}\n{result.stderr}")
        return result

    def night(self, date, expected=0):
        return json.loads(self.cli("nightly", date, expected=expected).stdout)

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql, params).fetchall()

    def events(self, event_type):
        return [json.loads(p) for (p,) in self.query(
            "SELECT payload FROM events WHERE event_type=? ORDER BY seq", (event_type,))]

    def report(self, date):
        return json.loads((self.reports / f"{date}.json").read_text(encoding="utf-8"))

    def assert_chain_ok(self):
        out = json.loads(self.cli("verify-events").stdout)
        self.assertTrue(out["valid"], out)

    # -- Wakes (virtual) -------------------------------------------------

    def test_one_night_runs_the_full_loop_and_leaves_a_matching_receipt(self):
        out = self.night(NIGHTS[0])
        self.assertEqual(out["status"], "completed")
        doc = self.report(NIGHTS[0])
        stored = doc.pop("sha256")
        self.assertEqual(stored, canonical(doc), "report hash must equal the SHA-256 of its body")
        receipts = self.events("nightly.report")
        self.assertEqual([r["sha256"] for r in receipts], [stored])
        self.assertEqual(doc["checks_total"], 8)
        self.assertLessEqual(len(doc["briefing"]), 6)
        latest = (self.reports / "latest.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(latest, doc["briefing"])
        runs = self.query("SELECT status, evidence FROM loop_runs")
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][0], "completed")
        self.assertEqual(json.loads(runs[0][1])["phases"]["CHOOSE"]["action"], "nightly_review")
        self.assert_chain_ok()

    def test_three_virtual_nights_in_a_row(self):
        for date in NIGHTS:
            self.assertEqual(self.night(date)["status"], "completed")
        for date in NIGHTS:
            doc = self.report(date)
            self.assertEqual(doc["checks_passed"], 8, doc["findings"])
            self.assertIsNone(doc["question"])
            self.assertIn("Nothing needs you today.", doc["briefing"])
        self.assertEqual(len(self.events("nightly.report")), 3)
        self.assertEqual(
            [r[0] for r in self.query("SELECT status FROM loop_runs ORDER BY created")],
            ["completed"] * 3,
        )
        self.assert_chain_ok()

    def test_a_missed_night_is_flagged_and_asked_about(self):
        self.night(NIGHTS[0])
        self.night(NIGHTS[2])  # night of the 10th never ran
        doc = self.report(NIGHTS[2])
        missed = [f for f in doc["findings"] if f["code"] == "missed_nights"][0]
        self.assertFalse(missed["ok"])
        self.assertEqual(doc["question"]["code"], "missed_nights")

    # -- Survives (virtual restart) and idempotency ------------------------

    def test_the_same_night_never_runs_twice(self):
        self.night(NIGHTS[0])
        again = self.night(NIGHTS[0])
        self.assertEqual(again["status"], "already_done")
        self.assertEqual(len(self.events("nightly.report")), 1)
        self.assertEqual(len(self.query("SELECT id FROM loop_runs")), 1)

    def test_records_survive_a_restart_and_the_next_night_runs_unaided(self):
        self.night(NIGHTS[0])
        before = (self.reports / f"{NIGHTS[0]}.json").read_bytes()
        first_event = self.query("SELECT event_hash FROM events ORDER BY seq LIMIT 1")[0][0]
        # Every CLI call is a new process: this is the restart.
        integrity = self.query("PRAGMA integrity_check")[0][0]
        self.assertEqual(integrity, "ok")
        self.assertEqual(self.night(NIGHTS[1])["status"], "completed")
        self.assertEqual((self.reports / f"{NIGHTS[0]}.json").read_bytes(), before)
        self.assertEqual(self.query("SELECT event_hash FROM events ORDER BY seq LIMIT 1")[0][0], first_event)
        self.assertEqual(self.night(NIGHTS[0])["status"], "already_done")
        self.assert_chain_ok()

    # -- Limits ------------------------------------------------------------

    def test_the_review_deletes_nothing(self):
        self.cli("goal", "--key", "g1", "Keep this goal")
        self.cli("remember", "keep this memory")
        counts = lambda: [self.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("agenda", "memory", "tasks", "events")]
        before = counts()
        self.night(NIGHTS[0])
        after = counts()
        for b, a in zip(before, after):
            self.assertGreaterEqual(a, b)

    def test_a_failed_task_becomes_a_suggestion_and_the_nightly_goal_still_runs(self):
        self.cli("goal", "--key", "f1", "deliberate fail drill")
        self.cli("loop", expected=0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM tasks WHERE status='failed'")[0][0], 1)
        out = self.night(NIGHTS[0])
        self.assertEqual(out["status"], "completed", "a pending recovery must not starve the nightly review")
        doc = self.report(NIGHTS[0])
        self.assertIn("failed_tasks", [s["code"] for s in doc["suggestions"]])

    # -- Evolves: an answer from Alan changes the next proposal --------------

    def test_alans_answer_changes_the_next_nights_proposal_and_is_cited(self):
        self.cli("goal", "--key", "f1", "deliberate fail drill")
        self.cli("loop")
        self.night(NIGHTS[0])
        self.assertEqual(self.report(NIGHTS[0])["question"]["code"], "failed_tasks")
        ans = json.loads(self.cli("answer", "failed_tasks", "no", "telegram", "4242").stdout)
        self.assertEqual(ans["sha256"], canonical({k: ans[k] for k in ("code", "verdict", "source", "message_id")}))
        self.night(NIGHTS[1])
        doc = self.report(NIGHTS[1])
        self.assertNotIn("failed_tasks", [s["code"] for s in doc["suggestions"]])
        self.assertEqual(doc["suppressed"][0]["cites"], [ans["memory_id"]])
        self.assertIn(ans["memory_id"], doc["answers_considered"])
        self.assertIn("1 item on hold because you said no.", doc["briefing"])
        receipt = self.events("nightly.report")[-1]
        self.assertIn(ans["memory_id"], receipt["cites"])
        answer_events = self.events("alan.answer")
        self.assertEqual(answer_events[0]["message_id"], "4242")

    def test_bad_answers_are_refused(self):
        self.cli("answer", "not_a_check", "yes", expected=1)
        self.cli("answer", "failed_tasks", "maybe", expected=1)
        self.assertEqual(self.query("SELECT COUNT(*) FROM memory WHERE kind='alan_answer'")[0][0], 0)


class DecisionTests(unittest.TestCase):
    """The four Test 6 checks, on the pure decision function."""

    NOW = datetime(2026, 12, 10, 3, tzinfo=timezone.utc)
    FINDINGS = [
        {"code": "failed_tasks", "ok": False, "detail": "1 failed task(s)", "count": 1},
        {"code": "stale_goals", "ok": False, "detail": "2 open goal(s)", "count": 2},
        {"code": "disk_space", "ok": True, "detail": "50 GB free", "count": 0},
    ]

    def answer(self, code, verdict, mid="m-1"):
        return {"memory_id": mid, "created": "2026-12-09T11:05:00+00:00", "code": code, "verdict": verdict}

    def test_answer_present_is_cited(self):
        d = nightly_review.decide(self.FINDINGS, [self.answer("failed_tasks", "later")], self.NOW)
        tied = [s for s in d["suggestions"] if s["code"] == "failed_tasks"][0]
        self.assertEqual(tied["cites"], ["m-1"])

    def test_withheld_answer_gives_a_different_proposal(self):
        withheld = nightly_review.decide(self.FINDINGS, [], self.NOW)
        given = nightly_review.decide(self.FINDINGS, [self.answer("failed_tasks", "no")], self.NOW)
        self.assertEqual(withheld["question"]["code"], "failed_tasks")
        self.assertEqual(given["question"]["code"], "stale_goals")
        self.assertNotEqual(withheld, given)

    def test_changed_answer_changes_the_tied_part(self):
        no = nightly_review.decide(self.FINDINGS, [self.answer("failed_tasks", "no")], self.NOW)
        later = nightly_review.decide(self.FINDINGS, [self.answer("failed_tasks", "later")], self.NOW)
        yes = nightly_review.decide(self.FINDINGS, [self.answer("failed_tasks", "yes")], self.NOW)
        self.assertEqual([s["code"] for s in no["suppressed"]], ["failed_tasks"])
        self.assertEqual([s["code"] for s in later["suggestions"]], ["stale_goals", "failed_tasks"])
        self.assertEqual([s["code"] for s in yes["suggestions"]], ["failed_tasks", "stale_goals"])
        self.assertEqual(yes["suggestions"][0]["priority"], 110)

    def test_unrelated_answer_changes_nothing(self):
        baseline = nightly_review.decide(self.FINDINGS, [], self.NOW)
        unrelated = nightly_review.decide(self.FINDINGS, [self.answer("hash_chain", "no")], self.NOW)
        self.assertEqual(baseline, unrelated)

    def test_a_no_expires_after_thirty_days(self):
        old = {**self.answer("failed_tasks", "no"), "created": "2026-10-01T00:00:00+00:00"}
        d = nightly_review.decide(self.FINDINGS, [old], self.NOW)
        self.assertEqual(d["question"]["code"], "failed_tasks")

    def test_newest_answer_wins(self):
        answers = [self.answer("failed_tasks", "no", "m-1"), {**self.answer("failed_tasks", "yes", "m-2"), "created": "2026-12-09T12:00:00+00:00"}]
        d = nightly_review.decide(self.FINDINGS, answers, self.NOW)
        self.assertEqual(d["suggestions"][0]["cites"], ["m-2"])

    def test_a_check_that_errors_is_a_failed_finding_not_a_crash(self):
        def broken_chain():
            raise RuntimeError("boom")
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "x.db"
            with closing(sqlite3.connect(db)) as c:
                c.executescript(
                    "CREATE TABLE tasks(status TEXT, updated TEXT, action TEXT);"
                    "CREATE TABLE agenda(title TEXT, status TEXT, updated TEXT);"
                    "CREATE TABLE loop_runs(status TEXT, updated TEXT);"
                )
            findings = nightly_review.run_checks(lambda: sqlite3.connect(db), broken_chain, Path(tmp), self.NOW)
        chain = [f for f in findings if f["code"] == "hash_chain"][0]
        self.assertFalse(chain["ok"])
        self.assertIn("boom", chain["detail"])
        self.assertEqual(len(findings), 8)


if __name__ == "__main__":
    unittest.main()
