"""Frozen follow-up acceptance tests B9-B17, DESIGN.md section 4 at Q's commit 26b3ae7
(section lines 240-280, sha256 4f3aba1bfbaff8fdbff465e0c2d15c5b0ae27d01d0232acf976db996c3022c5b).
Written by Kimi K3 from Q's frozen text; each test names the rule it proves. Any change to this
file after the sha256 is posted is a logged FINDING."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
try:  # absent on 75521ed's base: red run then errors per test, not at import
    import operator_tool  # noqa: E402
except ModuleNotFoundError:
    operator_tool = None

APPROVER = "uid:4242:approver"
TS_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"
FLAKY = {"fail_left": 0}


def _register(name, risk):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    lequtis.ACTION_RISK[name] = risk


class FrozenFollowupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        os.environ.pop("LEQUTIS_APPROVALS", None)
        self._saved = dict(lequtis.ACTIONS)
        self._saved_risk = dict(getattr(lequtis, "ACTION_RISK", {}))
        _register("amber", "amber")
        lequtis.init()

    def tearDown(self):
        lequtis.ACTIONS.clear()
        lequtis.ACTIONS.update(self._saved)
        if hasattr(lequtis, "ACTION_RISK"):
            lequtis.ACTION_RISK.clear()
            lequtis.ACTION_RISK.update(self._saved_risk)
        self.tmp.cleanup()

    # ---- helpers -------------------------------------------------------------
    def _count(self, table, where="1=1", args=()):
        with lequtis.connect() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", args).fetchone()[0]

    def _goal(self, gid):
        with lequtis.connect() as db:
            return dict(db.execute("SELECT * FROM agenda WHERE id=?", (gid,)).fetchone())

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[0] == etype]

    def _approvals(self):
        p = lequtis.approvals_path()
        if not p.exists():
            return []
        conn = sqlite3.connect(str(p))
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY created, id")]
        finally:
            conn.close()

    def _approve(self, gid, principal=APPROVER):
        return operator_tool.record_approval(gid, "approved for the test", principal=principal, by="alan-test")

    def _insert_ghost(self, gid, created):
        """A valid-looking approval row typed straight into the store: no approval.recorded."""
        goal = self._goal(gid)
        expires = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime(TS_FMT)
        conn = sqlite3.connect(str(lequtis.approvals_path()))
        conn.execute(
            "INSERT INTO approvals(id,agenda_id,goal_sha256,action,risk,approved_by,approver_principal,method,reason,created,expires,consumed_execution_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
            ("ghost-approval", gid, goal["goal_sha256"], "amber", "amber", "mallory", APPROVER, "sql", "typed in", created, expires))
        conn.commit()
        conn.close()

    # ---- B9 ------------------------------------------------------------------
    def test_b9_read_only_store_still_claims_and_succeeds(self):
        # Q, 28 Dec: part of the frozen B9. chmod 0444 does not restrain root, so a root run
        # must fail loudly here instead of passing vacuously.
        self.assertNotEqual(os.geteuid(), 0, "B9 must run as a non-root uid: 0444 does not restrain root")
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        store = lequtis.approvals_path()
        os.chmod(store, 0o444)
        try:
            r = lequtis.run_once()
        finally:
            os.chmod(store, 0o600)
        self.assertEqual(r["status"], "succeeded")
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone()
        self.assertEqual(ex["approval_id"], rec["approval_id"])
        self.assertIsNone(self._approvals()[0]["consumed_execution_id"])
        cons = self._events("approval.consumed")
        self.assertEqual(len(cons), 1)
        self.assertEqual(cons[0][1]["approval_id"], rec["approval_id"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- B10 -----------------------------------------------------------------
    def test_b10_store_reset_cannot_replay(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        conn = sqlite3.connect(str(lequtis.approvals_path()))
        conn.execute("UPDATE approvals SET consumed_execution_id=NULL WHERE id=?", (rec["approval_id"],))
        conn.commit()
        conn.close()
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET status='open' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(r.get("reason"), "approval_already_consumed")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 1)
        self.assertEqual(len([c for c in self._events("approval.consumed") if c[1]["approval_id"] == rec["approval_id"]]), 1)

    # ---- B11 -----------------------------------------------------------------
    def test_b11_column_not_store(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone()
        self.assertEqual(ex["approval_id"], rec["approval_id"])
        # B3's old assertion (consumed_execution_id == execution id) no longer holds
        self.assertNotEqual(self._approvals()[0]["consumed_execution_id"], ex["id"])

    # ---- B12 -----------------------------------------------------------------
    def test_b12_ghost_row_refused(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        operator_tool._ensure_store()
        self._insert_ghost(g["id"], lequtis.now())
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET status='open' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(r.get("reason"), "approval_unrecorded")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        ref = self._events("approval.refused")
        self.assertEqual([(e[1]["approval_id"], e[1]["reason"]) for e in ref], [("ghost-approval", "approval_unrecorded")])

    def test_b12_ghost_is_not_chosen_even_when_a_recorded_approval_is_on_file(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        operator_tool._ensure_store()
        self._insert_ghost(g["id"], lequtis.now())  # created earlier than the recorded approval
        rec = self._approve(g["id"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        cons = self._events("approval.consumed")
        self.assertEqual([c[1]["approval_id"] for c in cons], [rec["approval_id"]])
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone()
        self.assertEqual(ex["approval_id"], rec["approval_id"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- B13 -----------------------------------------------------------------
    def test_b13_verify_rejects_consumption_with_no_matching_recorded_approval(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = dict(self._events("approval.consumed")[0][1])
        # (a) no approval.recorded at all for this id
        a = dict(cons, approval_id="never-recorded")
        lequtis.event("approval.consumed", a)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_unrecorded")

    def test_b13_verify_rejects_consumption_whose_recorded_goal_hash_differs(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = dict(self._events("approval.consumed")[0][1])
        cons["goal_sha256"] = "0" * 64  # recorded approval exists for this id, but not for this goal hash
        lequtis.event("approval.consumed", cons)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_unrecorded")

    # ---- B14 -----------------------------------------------------------------
    def test_b14_verify_rejects_two_consumptions_of_one_approval_id(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = self._events("approval.consumed")[0][1]
        lequtis.event("approval.consumed", cons)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_replay")

    def test_b14_verify_rejects_a_second_execution_carrying_a_consumed_approval_id(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            ex = dict(db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone())
            db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,worker_principal,approval_id,started) "
                       "VALUES (?,?,?,?,?,?,?,?)",
                       ("second-exec", ex["task_id"], ex["agenda_id"], "second-corr", "succeeded", ex["worker_principal"],
                        rec["approval_id"], ex["started"]))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_replay")

    # ---- B15 -----------------------------------------------------------------
    def test_b15_legitimate_retry_with_a_fresh_approval_verifies_ok(self):
        def flaky_act(exec_id, corr, args):
            text = args["text"] if FLAKY["fail_left"] <= 0 else "deliberately wrong on the first attempt"
            FLAKY["fail_left"] -= 1
            memory_id, ts = str(lequtis.uuid.uuid4()), lequtis.now()
            with lequtis.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES (?,?,?,?,?,?)",
                           (memory_id, exec_id, "memory:" + corr, "semantic", text, ts))
                lequtis._append_event(db, "execution.acted", {"execution_id": exec_id, "staged_memory_id": memory_id,
                                                              "correlation_id": corr, "action": "amber"})
                db.execute("COMMIT")
            lequtis._sync_anchor()
            return {"memory_id": memory_id, "artifact": {"correlation_id": corr, "execution_id": exec_id,
                    "memory_id": memory_id, "content": text, "evidence_label": lequtis.EVIDENCE_LABEL}}
        lequtis.ACTIONS["amber"]["act"] = flaky_act
        FLAKY["fail_left"] = 1
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        first = self._approve(g["id"])
        r1 = lequtis.run_once()
        self.assertEqual(r1["status"], "failed")  # rejected by the verifier; approval spent; goal back to open
        self.assertEqual(self._goal(g["id"])["status"], "open")
        second = self._approve(g["id"])
        r2 = lequtis.run_once()
        self.assertEqual(r2["status"], "succeeded")
        cons = self._events("approval.consumed")
        self.assertEqual(len(cons), 2)
        self.assertEqual({c[1]["approval_id"] for c in cons}, {first["approval_id"], second["approval_id"]})
        self.assertEqual({c[1]["agenda_id"] for c in cons}, {g["id"]})
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- B17 -----------------------------------------------------------------
    def test_b17_clean_tree(self):
        readme = (ROOT / "README.md").read_text()
        run_it = readme.split("## Run it", 1)[1].split("\n## ", 1)[0] if "## Run it" in readme else ""
        self.assertNotIn("/workspace/lequtis_v5", run_it)
        notes = (ROOT / "docs" / "system4_notes.md").read_text()
        self.assertNotIn("uid:1000:ubuntu", notes)
        pattern = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
                             r"xox[baprs]-|password\s*=\s*\S|api[_-]?key\s*[:=]\s*\S|secret\s*[:=]\s*\S|token\s*[:=]\s*\S|Bearer [A-Za-z0-9._-]{20,}")
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            text = path.read_text(errors="replace")
            self.assertIsNone(pattern.search(text), f"possible secret in {path.relative_to(ROOT)}")


if __name__ == "__main__":
    unittest.main()
