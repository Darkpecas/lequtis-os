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

    def test_anchor_lag_is_reported_and_reanchor_heals(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        full = lequtis.verify_chain()
        self.assertTrue(full["ok"])
        # Simulate a crash after commit but before the anchor file was written.
        lequtis._write_anchor(full["events"] - 2, json.loads(lequtis.anchor_path().read_text())["tip"])
        with lequtis.connect() as db:
            prev = db.execute("SELECT event_hash FROM events WHERE seq=?", (full["events"] - 2,)).fetchone()[0]
        lequtis._write_anchor(full["events"] - 2, prev)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "anchor_behind")
        # Without a recorded operator decision, reanchor refuses to bless unanchored events.
        r = lequtis.reanchor()
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "operator_decision_required")
        self.assertEqual(r["unauthenticated_events"], 2)
        self.assertEqual(lequtis.verify_chain()["reason"], "anchor_behind")
        r = lequtis.reanchor(operator=True, reason="test: simulated crash")
        self.assertTrue(r["ok"])
        self.assertEqual(r["reason"], "reanchored")
        self.assertTrue(lequtis.verify_chain()["ok"])
        self.assertEqual(lequtis.reanchor()["reason"], "already_anchored")
        types = [row[0] for row in lequtis.connect().execute("SELECT event_type FROM events ORDER BY seq")]
        self.assertIn("anchor.reanchored", types)

    def test_reanchor_refuses_tampered_chain_and_foreign_anchor(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        anchor = json.loads(lequtis.anchor_path().read_text())
        # Anchor pointing at a tip that is not a prefix of the chain.
        lequtis._write_anchor(anchor["events"], "f" * 64)
        self.assertEqual(lequtis.reanchor()["reason"], "anchor_not_a_prefix")
        lequtis._write_anchor(anchor["events"], anchor["tip"])
        with lequtis.connect() as db:
            db.execute("UPDATE events SET payload='{}' WHERE seq=2")
        self.assertEqual(lequtis.reanchor()["reason"], "hash_mismatch")

    def test_missing_anchor_is_not_reset_to_genesis(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        lequtis.anchor_path().unlink()
        lequtis.init()
        self.assertFalse(lequtis.anchor_path().exists())
        self.assertEqual(lequtis.verify_chain()["reason"], "anchor_missing")

    def test_recover_closes_dead_running_execution(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            g = db.execute("SELECT * FROM agenda WHERE status='open'").fetchone()
            ts = lequtis.now()
            db.execute("INSERT INTO tasks(id,agenda_id,idempotency_key,title,action,status,payload,created,updated) VALUES ('t','?','k','remember: one','remember','running','{}',?,?)".replace("'?'", "?"), (g["id"], ts, ts))
            db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,criterion_sha256,worker_pid,started) VALUES ('e','t',?,'c','running','x',999999,?)", (g["id"], ts))
            db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES ('m','e','memory:c','semantic','one',?)", (ts,))
            db.execute("UPDATE agenda SET status='running' WHERE id=?", (g["id"],))
            db.execute("COMMIT")
        r = lequtis.recover()
        self.assertEqual(r["recovered"], ["c"])
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT status, reason FROM executions WHERE id='e'").fetchone()[:], ("failed", "crashed"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM memory_staging").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM agenda").fetchone()[0], "open")
        types = [row[0] for row in lequtis.connect().execute("SELECT event_type FROM events ORDER BY seq")]
        self.assertIn("execution.recovered", types)

    def test_state_and_audit_commit_together(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        real = lequtis._append_event

        def boom(db, etype, payload):
            if etype == "audit.closed":
                raise RuntimeError("simulated crash before commit")
            return real(db, etype, payload)

        with mock.patch.object(lequtis, "_append_event", side_effect=boom):
            with self.assertRaises(RuntimeError):
                lequtis.run_once()
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM memory").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM executions").fetchone()[0], "running")
        # A later run recovers the dead execution (same pid is alive, so simulate death)
        with lequtis.connect() as db:
            db.execute("UPDATE executions SET worker_pid=999999")
        self.assertEqual(len(lequtis.recover()["recovered"]), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_pid_reuse_does_not_keep_a_dead_run_alive(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            g = db.execute("SELECT * FROM agenda WHERE status='open'").fetchone()
            ts = lequtis.now()
            db.execute("INSERT INTO tasks(id,agenda_id,idempotency_key,title,action,status,payload,created,updated) VALUES ('t',?,'k','remember: one','remember','running','{}',?,?)", (g["id"], ts, ts))
            db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,criterion_sha256,worker_pid,worker_start,started) VALUES ('e','t',?,'c','running','x',?, 'not-this-process', ?)", (g["id"], os.getpid(), ts))
            db.execute("UPDATE agenda SET status='running' WHERE id=?", (g["id"],))
            db.execute("COMMIT")
        # The pid is our own live pid, but its recorded start time does not match: treated as dead.
        self.assertEqual(lequtis.recover()["recovered"], ["c"])

    def test_repeated_crashes_park_the_goal(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        for i in range(lequtis.MAX_ATTEMPTS):
            with lequtis.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                g = db.execute("SELECT * FROM agenda WHERE status='open'").fetchone()
                ts = lequtis.now()
                db.execute("INSERT INTO tasks(id,agenda_id,idempotency_key,title,action,status,payload,created,updated) VALUES (?,?,?,'remember: one','remember','running','{}',?,?)", (f"t{i}", g["id"], f"k{i}", ts, ts))
                db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,criterion_sha256,worker_pid,worker_start,started) VALUES (?,?,?,?,'running','x',999999,'0',?)", (f"e{i}", f"t{i}", g["id"], f"c{i}", ts))
                db.execute("UPDATE agenda SET status='running' WHERE id=?", (g["id"],))
                db.execute("COMMIT")
            lequtis.recover()
        self.assertEqual(lequtis.connect().execute("SELECT status FROM agenda").fetchone()[0], "parked")
        self.assertEqual(lequtis.run_once()["status"], "idle")

    def test_repeated_rejections_park_the_goal(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        forced = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}
        with mock.patch.object(lequtis, "_verify", return_value=forced):
            for i in range(lequtis.MAX_ATTEMPTS):
                r = lequtis.run_once()
                self.assertEqual(r["status"], "failed")
                expected = "parked" if i == lequtis.MAX_ATTEMPTS - 1 else "open"
                self.assertEqual(r["goal_status"], expected)
        self.assertEqual(self._count("memory"), 0)
        self.assertEqual(lequtis.connect().execute("SELECT status FROM agenda").fetchone()[0], "parked")
        self.assertEqual(lequtis.run_once()["status"], "idle")

    def test_rejection_then_success_still_completes(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        forced = {"verdict": "rejected", "reason": "forced", "verifier_pid": 123, "worker_self_report_consulted": False}
        with mock.patch.object(lequtis, "_verify", return_value=forced):
            self.assertEqual(lequtis.run_once()["status"], "failed")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(lequtis.connect().execute("SELECT status FROM agenda").fetchone()[0], "complete")

    def test_init_refuses_to_relabel_a_mismatched_schema(self):
        lequtis.init()
        with lequtis.connect() as db:
            db.execute("DELETE FROM identity WHERE key='schema_revision'")
        self.assertEqual(lequtis.init()["schema"], lequtis.SCHEMA_REVISION)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             lequtis.SCHEMA_REVISION)
            db.execute("UPDATE identity SET value='lequtis-os-kernel-OLD' WHERE key='schema_revision'")
        with self.assertRaises(SystemExit):
            lequtis.init()
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             "lequtis-os-kernel-OLD")

    def test_54_state_dir_migrates_by_recorded_noop(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        # Simulate a v5.4 database: same schema shape, older revision string.
        with lequtis.connect() as db:
            db.execute("UPDATE identity SET value='lequtis-os-kernel-5.4' WHERE key='schema_revision'")
        r = lequtis.init()
        self.assertEqual(r["schema"], lequtis.SCHEMA_REVISION)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             lequtis.SCHEMA_REVISION)
            ev = [json.loads(x["payload"]) for x in db.execute("SELECT payload FROM events WHERE event_type='schema.migrated'")]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["kind"], "no-op")
        self.assertEqual(ev[0]["from"], "lequtis-os-kernel-5.4")
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_migration_refuses_a_truncated_chain_and_leaves_it_for_the_operator(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        with lequtis.connect() as db:
            db.execute("UPDATE identity SET value='lequtis-os-kernel-5.4' WHERE key='schema_revision'")
            db.execute("DELETE FROM events WHERE seq = (SELECT MAX(seq) FROM events)")
        anchor_before = lequtis._read_anchor()
        self.assertFalse(lequtis.verify_chain()["ok"])
        with self.assertRaises(SystemExit) as cm:
            lequtis.init()
        self.assertIn("anchor_mismatch", str(cm.exception))
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             "lequtis-os-kernel-5.4")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE event_type='schema.migrated'").fetchone()[0], 0)
        self.assertEqual(lequtis._read_anchor(), anchor_before)

    def test_migration_refuses_when_the_anchor_was_tampered(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        with lequtis.connect() as db:
            db.execute("UPDATE identity SET value='lequtis-os-kernel-5.4' WHERE key='schema_revision'")
        a = lequtis._read_anchor()
        lequtis._write_anchor(a["events"], "f" * 64)
        tampered = lequtis._read_anchor()
        with self.assertRaises(SystemExit) as cm:
            lequtis.init()
        self.assertIn("anchor_mismatch", str(cm.exception))
        self.assertEqual(lequtis._read_anchor(), tampered)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()[0],
                             "lequtis-os-kernel-5.4")

    def test_anchor_write_leaves_no_temp_and_survives_two_writers(self):
        lequtis.init()
        lequtis.add_goal("remember: one")
        lequtis.run_once()
        import threading
        errors = []
        def writer():
            try:
                for _ in range(25):
                    lequtis._write_anchor(1, "a" * 64)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        ts = [threading.Thread(target=writer) for _ in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errors, [])
        leftovers = list(lequtis.state_dir().glob("anchor.*.tmp"))
        self.assertEqual(leftovers, [])
        self.assertTrue(json.loads(lequtis.anchor_path().read_text())["tip"] == "a" * 64)


if __name__ == "__main__":
    unittest.main()
