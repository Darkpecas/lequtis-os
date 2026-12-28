"""System 4 acceptance tests (B1-B8), DESIGN.md section 4. Written red first.

Amber and Red actions do not exist in the shipped registry (system 4 adds no external
action), so the tests register two test-only actions in ACTIONS: `amber: <text>` and
`red: <text>`, each staging an ordinary memory row so a successful run is observable.
The positive branch of B3 injects a distinct recorded approver principal, as DESIGN.md
section 4 requires: on a single-user host it is not reachable in production.
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
try:  # absent on the v5.5.x base: the red run then fails per test, not at import
    import operator_tool  # noqa: E402
except ModuleNotFoundError:
    operator_tool = None

APPROVER = "uid:4242:approver"
TS_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _parse_ts(s):
    return datetime.strptime(s, TS_FMT).replace(tzinfo=timezone.utc)


def _register(name, risk, with_risk=True):
    def parse(title):
        prefix = name + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[name] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember}
    if with_risk:
        lequtis.ACTION_RISK[name] = risk


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["LEQUTIS_STATE"] = self.tmp.name
        os.environ.pop("LEQUTIS_APPROVALS", None)
        self._saved = dict(lequtis.ACTIONS)
        self._saved_risk = dict(lequtis.ACTION_RISK)
        _register("amber", "amber")
        _register("red", "red")
        lequtis.init()

    def tearDown(self):
        lequtis.ACTIONS.clear()
        lequtis.ACTIONS.update(self._saved)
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
            return [dict(r) for r in conn.execute("SELECT * FROM approvals ORDER BY created")]
        finally:
            conn.close()

    def _approve(self, gid, reason="approved for the test", **kw):
        kw.setdefault("principal", APPROVER)
        kw.setdefault("by", "alan-test")
        return operator_tool.record_approval(gid, reason, **kw)

    # ---- B1 ------------------------------------------------------------------
    def test_b1_amber_goal_awaits_approval_and_green_goal_behind_it_succeeds(self):
        amber = lequtis.add_goal("amber: send the report")
        green = lequtis.add_goal("note todo: buy milk")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(r["agenda_id"], green["id"])
        self.assertEqual(self._goal(amber["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("tasks", "agenda_id=?", (amber["id"],)), 0)
        self.assertEqual(self._count("executions", "agenda_id=?", (amber["id"],)), 0)
        self.assertEqual(self._count("memory", "content=?", ("send the report",)), 0)
        ev = self._events("goal.awaiting_approval")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0][1]["risk"], "amber")
        self.assertEqual(ev[0][1]["goal_sha256"], self._goal(amber["id"])["goal_sha256"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_b1_run_once_returns_awaiting_approval_when_only_gated_goals_are_open(self):
        amber = lequtis.add_goal("amber: send the report")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(r["agenda_id"], amber["id"])
        self.assertEqual(r["risk"], "amber")
        red = lequtis.add_goal("red: sign the contract")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._goal(red["id"])["status"], "awaiting_approval")
        self.assertEqual(lequtis.run_once()["status"], "idle")

    # ---- B2 ------------------------------------------------------------------
    def test_b2_direct_run_once_never_executes_amber_or_red_without_approval(self):
        amber = lequtis.add_goal("amber: send the report")
        red = lequtis.add_goal("red: sign the contract")
        for _ in range(lequtis.MAX_ATTEMPTS + 2):
            lequtis.run_once()
        for g in (amber, red):
            self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
            self.assertEqual(self._count("tasks", "agenda_id=?", (g["id"],)), 0)
            self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("memory"), 0)

    # ---- B3 ------------------------------------------------------------------
    def test_b3_approval_by_the_workers_own_principal_is_refused(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"], principal=lequtis.os_principal())
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        ref = self._events("approval.refused")
        self.assertEqual([e[1]["reason"] for e in ref], ["approval_same_principal"])
        self.assertEqual(self._approvals()[0]["consumed_execution_id"], None)

    def test_b3_approval_by_a_distinct_recorded_principal_runs_once_and_is_consumed(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        rec = self._approve(g["id"])
        rows = self._approvals()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["approver_principal"], APPROVER)
        self.assertEqual(rows[0]["goal_sha256"], self._goal(g["id"])["goal_sha256"])
        self.assertEqual(self._goal(g["id"])["status"], "open")  # approve puts it back in the queue
        r = lequtis.run_once()
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(r["agenda_id"], g["id"])
        with lequtis.connect() as db:
            ex = db.execute("SELECT * FROM executions WHERE agenda_id=?", (g["id"],)).fetchone()
        self.assertEqual(ex["worker_principal"], lequtis.os_principal())
        # consumption lives in the main DB: the execution carries the approval id; the store is untouched
        self.assertEqual(ex["approval_id"], rec["approval_id"])
        self.assertIsNone(self._approvals()[0]["consumed_execution_id"])
        self.assertEqual([e[0] for e in self._events()].count("approval.recorded"), 1)
        cons = self._events("approval.consumed")
        self.assertEqual(len(cons), 1)
        self.assertEqual(cons[0][1]["approval_id"], rec["approval_id"])
        self.assertTrue(lequtis.verify_chain()["ok"])
        # approvals live in their own store, not in the main database
        with lequtis.connect() as db:
            names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("approvals", names)

    # ---- B4 ------------------------------------------------------------------
    def test_b4_an_approval_for_goal_a_does_not_run_goal_b(self):
        a = lequtis.add_goal("amber: send the report")
        b = lequtis.add_goal("amber: send the invoice")
        lequtis.run_once()
        self._approve(a["id"])
        r = lequtis.run_once()
        self.assertEqual(r["agenda_id"], a["id"])
        self.assertEqual(r["status"], "succeeded")
        self.assertEqual(self._goal(b["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (b["id"],)), 0)

    def test_b4_editing_the_goal_title_after_approval_gives_goal_mismatch(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET title='amber: send it to everyone' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        self.assertEqual([e[1]["reason"] for e in self._events("approval.refused")], ["approval_goal_mismatch"])

    def test_b4_expired_approval_gives_approval_expired(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        past = (datetime.now(timezone.utc) - timedelta(seconds=1)).strftime(TS_FMT)
        conn = sqlite3.connect(str(lequtis.approvals_path()))
        conn.execute("UPDATE approvals SET expires=? WHERE agenda_id=?", (past, g["id"]))
        conn.commit()
        conn.close()
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        self.assertEqual([e[1]["reason"] for e in self._events("approval.refused")], ["approval_expired"])

    def test_b4_expiry_defaults_are_24h_amber_and_1h_red_and_longer_needs_a_reason(self):
        a = lequtis.add_goal("amber: send the report")
        r = lequtis.add_goal("red: sign the contract")
        ra = self._approve(a["id"], hours=2)  # shorter than the default is allowed
        rr = self._approve(r["id"])
        self.assertAlmostEqual((_parse_ts(ra["expires"]) - _parse_ts(ra["created"])).total_seconds(), 2 * 3600, delta=2)
        self.assertAlmostEqual((_parse_ts(rr["expires"]) - _parse_ts(rr["created"])).total_seconds(), 3600, delta=2)
        with self.assertRaises(SystemExit):
            self._approve(r["id"], hours=5)
        ok = self._approve(r["id"], hours=5, longer_reason="board meeting runs late")
        self.assertAlmostEqual((_parse_ts(ok["expires"]) - _parse_ts(ok["created"])).total_seconds(), 5 * 3600, delta=2)
        rec = [e[1] for e in self._events("approval.recorded") if e[1]["approval_id"] == ok["approval_id"]][0]
        self.assertEqual(rec["longer_expiry_reason"], "board meeting runs late")

    def test_b4_approval_needs_a_reason_and_only_applies_to_gated_goals(self):
        g = lequtis.add_goal("amber: send the report")
        with self.assertRaises(SystemExit):
            operator_tool.record_approval(g["id"], "  ", principal=APPROVER)
        rem = lequtis.add_goal("remember: the sky is blue")
        with self.assertRaises(SystemExit):
            self._approve(rem["id"])
        self.assertEqual(self._approvals(), [])

    # ---- B5 ------------------------------------------------------------------
    def test_b5_a_consumed_approval_cannot_be_used_a_second_time(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        # the same goal is put back in the queue (e.g. reopened) without a fresh approval
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET status='open' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 1)
        self.assertEqual([e[1]["reason"] for e in self._events("approval.refused")], ["approval_already_consumed"])
        # a fresh approval lets it run again
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 2)

    # ---- B6 ------------------------------------------------------------------
    def test_b6_the_worker_interface_has_no_way_to_write_an_approval(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        before = len(self._approvals())
        # the kernel exposes no approval-recording function
        self.assertFalse(hasattr(lequtis, "record_approval"))
        self.assertFalse(hasattr(lequtis, "approve"))
        # and the kernel's own handle on the store is read-only
        conn = lequtis._approvals_ro()
        self.assertIsNotNone(conn)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("INSERT INTO approvals(id,agenda_id,goal_sha256,action,risk,approved_by,approver_principal,method,reason,created,expires) VALUES ('forged',?,?,?,?,?,?,?,?,?,?)",
                             (g["id"], "0" * 64, "amber", "amber", "worker", lequtis.os_principal(), "forged", "x", lequtis.now(), lequtis.now()))
        finally:
            conn.close()
        self.assertEqual(len(self._approvals()), before)
        # running the gate many times creates no approval row
        for _ in range(3):
            lequtis.run_once()
        self.assertEqual(len(self._approvals()), before)

    # ---- B7 ------------------------------------------------------------------
    def test_b7_every_registered_action_declares_a_risk_level(self):
        for name in lequtis.ACTIONS:
            self.assertIn(lequtis.ACTION_RISK.get(name), ("green", "amber", "red"), name)
        self.assertEqual(set(lequtis.ACTION_RISK), set(lequtis.ACTIONS))
        self.assertEqual(lequtis.ACTION_RISK["remember"], "green")  # recorded ruling (b)
        self.assertEqual(lequtis.ACTION_RISK["note"], "green")
        self.assertEqual(lequtis.ACTION_RISK["recall"], "green")

    def test_b7_an_action_registered_without_a_risk_is_not_executed(self):
        _register("norisk", None, with_risk=False)
        g = lequtis.add_goal("norisk: something")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")

    def test_b7_an_unregistered_action_is_still_unsupported_action(self):
        lequtis.add_goal("frobnicate the widget")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["reason"], "unsupported_action")

    # ---- B8 ------------------------------------------------------------------
    def test_b8_all_gate_events_are_chained_and_awaiting_does_not_consume_the_attempt_cap(self):
        g = lequtis.add_goal("amber: send the report")
        for _ in range(lequtis.MAX_ATTEMPTS + 2):
            lequtis.run_once()
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self.assertEqual(self._count("tasks", "agenda_id=?", (g["id"],)), 0)
        self._approve(g["id"], principal=lequtis.os_principal())  # refused: same principal
        lequtis.run_once()
        self.assertEqual(self._goal(g["id"])["status"], "awaiting_approval")
        self._approve(g["id"])  # accepted
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        types = [e[0] for e in self._events()]
        for needed in ("goal.awaiting_approval", "approval.recorded", "approval.consumed", "approval.refused"):
            self.assertIn(needed, types)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_b8_status_lists_awaiting_goals_with_risk_age_and_approval_on_file(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        s = lequtis.status()
        row = [x for x in s["goals"] if x["id"] == g["id"]][0]
        self.assertEqual(row["status"], "awaiting_approval")
        self.assertEqual(row["risk"], "amber")
        self.assertFalse(row["approval_on_file"])
        self.assertIsInstance(row["age_seconds"], int)
        self.assertGreaterEqual(row["age_seconds"], 0)
        self._approve(g["id"])
        s = lequtis.status()
        row = [x for x in s["goals"] if x["id"] == g["id"]][0]
        self.assertTrue(row["approval_on_file"])
        self.assertEqual(row["status"], "open")

    # ---- schema --------------------------------------------------------------
    def test_schema_bump_to_56_carries_a_55_state_dir_forward_additively(self):
        fresh = tempfile.TemporaryDirectory()
        try:
            os.environ["LEQUTIS_STATE"] = fresh.name
            conn = sqlite3.connect(str(Path(fresh.name) / "lequtis.db"))
            conn.executescript(lequtis.SCHEMA_55)
            conn.execute("INSERT INTO identity(key,value) VALUES('schema_revision','lequtis-os-kernel-5.5')")
            ts = lequtis.now()
            conn.execute("INSERT INTO agenda(id,title,status,idempotency_key,created,updated) VALUES ('g-old','remember: old goal','complete','k-old',?,?)", (ts, ts))
            conn.commit()
            conn.close()
            lequtis._write_anchor(0, lequtis.GENESIS)
            out = lequtis.init()
            self.assertEqual(out["schema"], lequtis.SCHEMA_REVISION)
            # FINDING (Q ruling 28 Dec 18:07 UTC, system 6): the hard pin on 5.6 becomes the
            # chain 5.5 -> 5.6 -> 5.7 ending at lequtis.SCHEMA_REVISION (was: SCHEMA_REVISION
            # == lequtis-os-kernel-5.6 and one additive step). No other line changed.
            with lequtis.connect() as db:
                cols = {r["name"] for r in db.execute("PRAGMA table_info(agenda)")}
                ecols = {r["name"] for r in db.execute("PRAGMA table_info(executions)")}
                row = db.execute("SELECT * FROM agenda WHERE id='g-old'").fetchone()
                mig = [json.loads(r["payload"]) for r in db.execute("SELECT payload FROM events WHERE event_type='schema.migrated' ORDER BY seq")]
            self.assertTrue({"risk", "action", "goal_sha256"} <= cols)
            self.assertIn("worker_principal", ecols)
            self.assertIn("approval_id", ecols)
            self.assertIn("executions.approval_id", mig[0]["added"])
            self.assertEqual((row["action"], row["risk"]), ("remember", "green"))
            self.assertEqual(len(row["goal_sha256"]), 64)
            self.assertEqual([(m["from"], m["to"], m["kind"]) for m in mig],
                             [("lequtis-os-kernel-5.5", "lequtis-os-kernel-5.6", "additive"),
                              ("lequtis-os-kernel-5.6", lequtis.SCHEMA_REVISION, "additive")])
            self.assertTrue(lequtis.verify_chain()["ok"])
            lequtis.add_goal("note todo: after migration")
            self.assertEqual(lequtis.run_once()["status"], "succeeded")
            self.assertTrue(lequtis.verify_chain()["ok"])
        finally:
            os.environ["LEQUTIS_STATE"] = self.tmp.name
            fresh.cleanup()

    def test_tampering_the_stored_risk_or_status_does_not_bypass_the_gate(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET risk='green', status='open' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        # the registry's declared risk governs; the operator tool refuses the edited row too
        with self.assertRaises(SystemExit):
            self._approve(g["id"])

    def test_cli_operator_tool_refuses_a_green_goal_and_requires_a_reason(self):
        import subprocess
        env = dict(os.environ, LEQUTIS_STATE=self.tmp.name)
        env.pop("LEQUTIS_APPROVALS", None)
        g = lequtis.add_goal("note todo: buy milk")
        tool = str(ROOT / "core" / "operator_tool.py")
        p = subprocess.run([sys.executable, tool, "approve", g["id"], "--reason", "x"], env=env, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("green action needs no approval", p.stdout + p.stderr)
        p = subprocess.run([sys.executable, tool, "approve", g["id"], "--reason", "  "], env=env, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(lequtis.approvals_path().exists())

    def test_remember_note_and_recall_stay_green_without_any_approval(self):
        lequtis.add_goal("remember: the sky is blue")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        lequtis.add_goal("recall: the sky is blue")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        self.assertEqual(self._approvals(), [])
        self.assertEqual(self._events("goal.awaiting_approval"), [])

    # ---- follow-up, Q ruling 28 Dec: consumption in the main DB; Oracle's ghost row ----
    def test_followup_a_valid_approval_claims_and_succeeds_with_a_read_only_store(self):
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
        self.assertEqual(len(self._events("approval.consumed")), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_followup_resetting_the_store_stamp_does_not_make_an_approval_reusable(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        conn = sqlite3.connect(str(lequtis.approvals_path()))
        conn.execute("UPDATE approvals SET consumed_execution_id=NULL WHERE agenda_id=?", (g["id"],))
        conn.commit()
        conn.close()
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET status='open' WHERE id=?", (g["id"],))
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 1)
        self.assertEqual([e[1]["reason"] for e in self._events("approval.refused")], ["approval_already_consumed"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_followup_a_row_inserted_straight_into_the_store_is_refused_as_unrecorded(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()  # the goal now waits for approval
        goal = self._goal(g["id"])
        operator_tool._ensure_store()
        created = lequtis.now()
        expires = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime(TS_FMT)
        conn = sqlite3.connect(str(lequtis.approvals_path()))
        conn.execute(
            "INSERT INTO approvals(id,agenda_id,goal_sha256,action,risk,approved_by,approver_principal,method,reason,created,expires,consumed_execution_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
            ("ghost-approval", g["id"], goal["goal_sha256"], "amber", "amber", "mallory", APPROVER, "sql", "typed in", created, expires))
        conn.commit()
        conn.close()
        # a forger also puts the goal back in the queue, as the operator tool would
        with lequtis.connect() as db:
            db.execute("UPDATE agenda SET status='open' WHERE id=?", (g["id"],))
        s = lequtis.status()
        row = [x for x in s["goals"] if x["id"] == g["id"]][0]
        self.assertFalse(row["approval_on_file"])
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval")
        self.assertEqual(self._count("executions", "agenda_id=?", (g["id"],)), 0)
        self.assertEqual([e[1]["reason"] for e in self._events("approval.refused")], ["approval_unrecorded"])
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_followup_verify_rejects_a_replayed_approval_consumption(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = self._events("approval.consumed")[0][1]
        lequtis.event("approval.consumed", cons)  # a second consumption of the same approval, chained
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_replay")

    def test_followup_verify_rejects_a_consumption_with_no_recorded_approval(self):
        g = lequtis.add_goal("amber: send the report")
        lequtis.run_once()
        self._approve(g["id"])
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        cons = dict(self._events("approval.consumed")[0][1])
        cons["approval_id"] = "never-recorded"
        lequtis.event("approval.consumed", cons)
        v = lequtis.verify_chain()
        self.assertFalse(v["ok"])
        self.assertEqual(v["reason"], "approval_unrecorded")


if __name__ == "__main__":
    unittest.main()
