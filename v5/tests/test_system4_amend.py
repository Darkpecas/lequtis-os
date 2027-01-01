"""System 4 v5.6 follow-up: regression tests from the independent verifier's report
(anomalies A1-A4) and from the Oracle's rule 7 (keyed on approval_id: a legitimate retry
consumes two approvals for one goal and must still verify). Kept in a separate file so
tests/test_system4.py keeps its recorded sha256 c3145797...b49be unchanged."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402

APPROVER = "uid:4242:approver"
FLAKY = {"left": 0}


def _register(name, risk):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    lequtis.ACTION_RISK[name] = risk


class AmendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        os.environ.pop("LEQUTIS_APPROVALS", None)
        self._saved = dict(lequtis.ACTIONS)
        self._saved_risk = dict(lequtis.ACTION_RISK)
        _register("amber", "amber")
        lequtis.init()

    def tearDown(self):
        lequtis.ACTIONS.clear()
        lequtis.ACTIONS.update(self._saved)
        lequtis.ACTION_RISK.clear()
        lequtis.ACTION_RISK.update(self._saved_risk)
        self.tmp.cleanup()

    def _events(self, etype=None):
        with lequtis.connect() as db:
            rows = db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall()
        out = [(r["event_type"], json.loads(r["payload"])) for r in rows]
        return [e for e in out if etype is None or e[0] == etype]

    def _approve(self, gid, principal=APPROVER):
        return operator_tool.record_approval(gid, "approved for the test", principal=principal, by="alan-test")

    def _goal_row(self, gid):
        return [x for x in lequtis.status()["goals"] if x["id"] == gid][0]

    # Oracle rule 7, corrected wording: consumption is per approval_id, not per agenda_id.
    def test_legitimate_retry_with_a_fresh_approval_verifies_ok(self):
        def flaky_act(exec_id, corr, args):
            text = args["text"] if FLAKY["left"] <= 0 else "deliberately wrong on the first attempt"
            FLAKY["left"] -= 1
            memory_id, ts = str(lequtis.uuid.uuid4()), lequtis.now()
            with lequtis.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES (?,?,?,?,?,?)",
                           (memory_id, exec_id, "memory:" + corr, "semantic", text, ts))
                lequtis._append_event(db, "execution.acted", {"execution_id": exec_id, "staged_memory_id": memory_id,
                                                              "correlation_id": corr, "action": "flaky"})
                db.execute("COMMIT")
            lequtis._sync_anchor()
            return {"memory_id": memory_id, "artifact": {"correlation_id": corr, "execution_id": exec_id,
                    "memory_id": memory_id, "content": text, "evidence_label": lequtis.EVIDENCE_LABEL}}
        lequtis.ACTIONS["flaky"] = {"parse": lequtis.ACTIONS["amber"]["parse"], "act": flaky_act,
                                    "accept": lequtis._accept_remember}
        lequtis.ACTION_RISK["flaky"] = "amber"
        FLAKY["left"] = 1
        g = lequtis.add_goal("amber: send the report")  # title parses under "amber", registered act is flaky below
        lequtis.ACTIONS["amber"] = lequtis.ACTIONS["flaky"]
        lequtis.run_once()
        self._approve(g["id"])
        r1 = lequtis.run_once()
        self.assertEqual(r1["status"], "failed")  # first approved attempt rejected by the verifier; approval spent
        self.assertEqual(lequtis.verify_chain()["ok"], True)
        self.assertEqual(self._goal_row(g["id"])["status"], "open")
        self._approve(g["id"])
        r2 = lequtis.run_once()
        self.assertEqual(r2["status"], "succeeded")
        cons = self._events("approval.consumed")
        self.assertEqual(len(cons), 2)
        self.assertNotEqual(cons[0][1]["approval_id"], cons[1][1]["approval_id"])
        self.assertEqual(cons[0][1]["agenda_id"], cons[1][1]["agenda_id"])
        with lequtis.connect() as db:
            ids = [r["approval_id"] for r in db.execute("SELECT approval_id FROM executions WHERE agenda_id=?", (g["id"],))]
        self.assertEqual(sorted(ids), sorted(c[1]["approval_id"] for c in cons))
        self.assertTrue(lequtis.verify_chain()["ok"])

    # A2: reanchor must not bless a chain that verify rejects for a replayed approval.
    def test_reanchor_refuses_a_replayed_approval_chain(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = self._events("approval.consumed")[0][1]
        lequtis.event("approval.consumed", cons)
        self.assertEqual(lequtis.verify_chain()["reason"], "approval_replay")
        r = lequtis.reanchor(operator=True, reason="test: try to bless a replay")
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "approval_replay")

    # A4: the chained goal.claimed event carries approval_id when an approval was consumed.
    def test_goal_claimed_event_carries_approval_id_only_when_approved(self):
        lequtis.add_goal("remember: green goal")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        green = self._events("goal.claimed")[0][1]
        self.assertNotIn("approval_id", green)
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        claimed = [p for p in self._events("goal.claimed") if p[1].get("agenda_id") == g["id"]]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0][1]["approval_id"], rec["approval_id"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # A3: status() applies the same validity rule as the kernel (principal check included).
    def test_status_does_not_report_a_same_principal_approval_on_file(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"], principal=lequtis.os_principal())
        self.assertFalse(self._goal_row(g["id"])["approval_on_file"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(r["reason"], "approval_same_principal")

    # C4 edge (second verifier, r5): status() must use the live title as run_once does.
    def test_status_after_a_title_edit_does_not_show_the_old_approval_on_file(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertTrue(self._goal_row(g["id"])["approval_on_file"])
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET title='amber: send it to everyone' WHERE id=?", (g["id"],))
        self.assertFalse(self._goal_row(g["id"])["approval_on_file"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(r["reason"], "approval_goal_mismatch")

    # A1: a database labelled 5.6 with the earlier draft's shape is refused, not crashed on later.
    def test_init_refuses_a_56_labelled_database_without_approval_id(self):
        fresh = tempfile.TemporaryDirectory()
        try:
            os.environ["LEQUTIS_STATE"] = fresh.name
            old_shape = lequtis.SCHEMA.replace("    approval_id TEXT, verdict TEXT", "    verdict TEXT")
            self.assertNotEqual(old_shape, lequtis.SCHEMA)
            conn = sqlite3.connect(str(Path(fresh.name) / "lequtis.db"))
            conn.executescript(old_shape)
            conn.execute("INSERT INTO identity(key,value) VALUES('schema_revision','lequtis-os-kernel-5.6')")
            conn.commit()
            conn.close()
            with self.assertRaises(SystemExit) as cm:
                lequtis.init()
            self.assertIn("shape", str(cm.exception))
        finally:
            os.environ["LEQUTIS_STATE"] = self.tmp.name
            fresh.cleanup()

    # Oracle rule 7: one approval_id carried by two executions rows is a replay even if the
    # chain shows one consumption.
    def test_verify_rejects_two_executions_rows_carrying_one_approval_id(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        with lequtis.connect() as db:
            ex = dict(db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone())
            db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,worker_principal,approval_id,started) VALUES (?,?,?,?,?,?,?,?)",
                       ("forged-exec", ex["task_id"], ex["agenda_id"], "forged-corr", "succeeded", ex["worker_principal"],
                        rec["approval_id"], ex["started"]))
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_replay")


if __name__ == "__main__":
    unittest.main()
