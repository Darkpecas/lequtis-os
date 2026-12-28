import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _count(self, table):
        with lequtis.connect() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_full_chain_in_one_path(self):
        lequtis.init()
        g = lequtis.add_goal("remember: the sky is blue")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(r["agenda_id"], g["id"])
        s = lequtis.status()
        c = s["counts"]
        self.assertEqual((c["agenda"], c["tasks"], c["executions"], c["memory"], c["verifier_observations"]), (1, 1, 1, 1, 1))
        self.assertTrue(s["chain"]["ok"])
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions").fetchone()
            self.assertEqual(ex["status"], "succeeded")
            self.assertEqual(ex["verdict"], "accepted")
            t = db.execute("SELECT * FROM tasks").fetchone()
            self.assertEqual(t["status"], "completed")
            a = db.execute("SELECT * FROM agenda").fetchone()
            self.assertEqual(a["status"], "complete")
            types = [row["event_type"] for row in db.execute("SELECT event_type FROM events ORDER BY seq")]
        for needed in ("goal.created", "goal.claimed", "criterion.sealed", "task.created", "execution.started",
                       "execution.acted", "execution.verified", "state.updated", "audit.closed"):
            self.assertIn(needed, types)

    def test_idle_when_no_open_goal(self):
        lequtis.init()
        self.assertEqual(lequtis.run_once()["status"], "idle")

    def test_unsupported_goal_is_parked_not_blocking_head(self):
        lequtis.init()
        lequtis.add_goal("do something vague")
        good = lequtis.add_goal("remember: the sky is blue")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["reason"], "unsupported_action")
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM agenda WHERE id=?", (r["agenda_id"],)).fetchone()[0], "parked")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM memory").fetchone()[0], 0)
        r2 = lequtis.run_once()
        self.assertEqual(r2["status"], "succeeded")
        self.assertEqual(r2["agenda_id"], good["id"])

    def test_rejected_work_leaves_no_memory(self):
        lequtis.init()
        lequtis.add_goal("remember: alpha")
        forced = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}
        with mock.patch.object(lequtis, "_verify", return_value=forced):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self._count("memory"), 0)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM agenda").fetchone()[0], "open")

    def test_verifier_rejects_tampered_artifact(self):
        lequtis.init()
        lequtis.add_goal("remember: alpha")
        real = lequtis._verify

        def tamper(exec_id, challenge):
            for f in lequtis.artifact_root().iterdir():
                f.chmod(0o600)
                f.write_text(json.dumps({"correlation_id": "x", "content": "TAMPERED"}))
            return real(exec_id, challenge)

        with mock.patch.object(lequtis, "_verify", side_effect=tamper):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("verifier_rejected", r["reason"])
        self.assertEqual(self._count("memory"), 0)

    def test_verifier_rejects_wrong_challenge(self):
        lequtis.init()
        lequtis.add_goal("remember: alpha")
        real = lequtis._verify
        with mock.patch.object(lequtis, "_verify", side_effect=lambda e, c: real(e, "wrong-" + c)) as _:
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("challenge_mismatch", r["reason"])

    def test_forged_verifier_stdout_without_observation_row_is_rejected(self):
        lequtis.init()
        fake = subprocess.CompletedProcess([], 0, stdout=json.dumps(
            {"execution_id": "e", "correlation_id": "c", "verdict": "accepted", "reason": "ok",
             "verifier_pid": 424242, "worker_self_report_consulted": False}), stderr="")
        with mock.patch.object(lequtis.subprocess, "run", return_value=fake):
            out = lequtis._verify("e", "ch")
        self.assertEqual(out["verdict"], "rejected")
        self.assertEqual(out["reason"], "verifier_observation_missing")

    def test_criterion_cannot_be_rewritten_to_match_bad_work(self):
        lequtis.init()
        lequtis.add_goal("remember: alpha")
        real = lequtis._verify

        def attack(exec_id, challenge):
            with lequtis.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                t = db.execute("SELECT * FROM tasks").fetchone()
                p = json.loads(t["payload"])
                p["accept"]["text"] = "EVIL"
                db.execute("UPDATE tasks SET payload=? WHERE id=?", (json.dumps(p), t["id"]))
                db.execute("COMMIT")
            for f in lequtis.artifact_root().iterdir():
                f.write_text(json.dumps({"correlation_id": "c", "content": "EVIL"}))
            return real(exec_id, challenge)

        with mock.patch.object(lequtis, "_verify", side_effect=attack):
            r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertIn("verifier_rejected", r["reason"])
        self.assertEqual(self._count("memory"), 0)

    def test_chain_detects_edit(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        self.assertTrue(lequtis.verify_chain()["ok"])
        with lequtis.connect() as db:
            db.execute("UPDATE events SET payload='{}' WHERE seq=1")
        self.assertFalse(lequtis.verify_chain()["ok"])

    def test_chain_detects_truncation(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        with lequtis.connect() as db:
            db.execute("DELETE FROM events WHERE seq=(SELECT MAX(seq) FROM events)")
        self.assertFalse(lequtis.verify_chain()["ok"])

    def test_status_on_missing_state_creates_nothing(self):
        fresh = Path(self.tmp.name) / "never-created"
        os.environ["LEQUTIS_STATE"] = str(fresh)
        s = lequtis.status()
        self.assertFalse(s.get("initialised", True))
        self.assertFalse(fresh.exists())

    def test_cli_exit_codes(self):
        env = dict(os.environ, LEQUTIS_STATE=self.tmp.name)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "init"], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "goal", "remember: cli"], env=env, capture_output=True, text=True)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "run-once"], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "goal", "nonsense"], env=env, capture_output=True, text=True)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "run-once"], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "verify"], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
