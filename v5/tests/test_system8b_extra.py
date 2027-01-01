"""System 8b extra tests (non-frozen). Written by Q on 28 Dec 2026 from the system 8b review
(FINDING S8b-1 and edge cases the frozen O1-O7 leave open).

  X1 single-flight deliver: four processes call deliver on the same pending row at once;
     the adapter is called exactly once, attempts is 1, there is one outbox.delivered, and
     every other caller returns ok false (already_in_progress or already_delivered).
  X2 a ledger entry whose payload_sha256 does not match the row's payload is not accepted
     as reconciliation: deliver returns ok false delivery_in_doubt and calls nothing.
  X3 a state with no delivered row verifies ok without any provider env (pre-8b states are
     unaffected); once a row is delivered the same state fails receipt_unconfirmed without
     the env.
  X4 run_once on an external goal without an approval writes no outbox row.
  X5 (OBSERVATION S8b-2, Q ruling 28 Dec 21:16 UTC): a row left attempt_recorded after a
     failed send is listed by review as an outbox_gap item and gets one outbox.gap event
     before review.closed; a second review adds no duplicate event and keeps listing the
     item while the row is still attempt_recorded; once reconciled it clears.
  X6 (Oracle, 28 Dec 21:22 UTC): a second deliver that arrives while the first is inside
     the adapter call (staggered by the calls-file marker, not by a timer) must not send
     again: adapter called once, attempts 1, one outbox.delivered, loser not ok.
Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.
"""
import hashlib
import hmac
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
import lequtis  # noqa: E402
import operator_tool  # noqa: E402
APPROVER = "uid:4242:approver"
EXT = "external"
CHILD_VARS = ("LEQUTIS_M11_CHILD", "LEQUTIS_G10_CHILD", "LEQUTIS_S8A_CHILD", "LEQUTIS_S7_CHILD", "LEQUTIS_S8B_CHILD")

WORKER = r'''
import json, os, sys, time
sys.path.insert(0, os.environ["CORE"])
import lequtis, operator_tool
calls = os.environ["CALLS"]
def adapter(ikey, payload):
    with open(calls, "a") as fh:
        fh.write(ikey + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    time.sleep(0.6)
    return {"receipt_id": "rcpt-" + ikey.replace("-", "")[:16], "idempotency_key": ikey, "ts": lequtis.now()}
lequtis.OUTBOX_ADAPTERS["external"] = adapter
print(json.dumps(operator_tool.deliver(os.environ["OID"])))
'''


class System8bExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.prov = self.root / "provider"
        self.prov.mkdir()
        self.ledger = self.prov / "ledger.jsonl"
        self.key = self.prov / "key.txt"
        self.key.write_text("s8b-extra-key\n")
        self.ledger.write_text("")
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.key)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        self._saved = dict(lequtis.ACTIONS)
        self._saved_risk = dict(lequtis.ACTION_RISK)
        self._saved_adapters = dict(lequtis.OUTBOX_ADAPTERS)
        lequtis.init()

    def tearDown(self):
        lequtis.ACTIONS.clear(); lequtis.ACTIONS.update(self._saved)
        lequtis.ACTION_RISK.clear(); lequtis.ACTION_RISK.update(self._saved_risk)
        lequtis.OUTBOX_ADAPTERS.clear(); lequtis.OUTBOX_ADAPTERS.update(self._saved_adapters)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.key)

    def _register(self):
        lequtis.ACTIONS[EXT] = {"parse": lambda t: {"text": t[10:].strip()} if t.startswith("external: ") and t[10:].strip() else None,
                                "act": lequtis._act_remember, "accept": lequtis._accept_remember, "external": True}
        lequtis.ACTION_RISK[EXT] = "amber"

    def _claimed(self, text="hello"):
        self._register()
        g = lequtis.add_goal(EXT + ": " + text)
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval", r)
        operator_tool.record_approval(g["id"], "approved for the test", principal=APPROVER, by="alan-test")
        r = lequtis.run_once()
        self.assertNotEqual(r["status"], "awaiting_approval", r)
        with lequtis.connect() as db:
            row = dict(db.execute("SELECT * FROM outbox WHERE agenda_id=?", (g["id"],)).fetchone())
        return g, r, row

    def _events(self, etype):
        with lequtis.connect() as db:
            return [(r["seq"], json.loads(r["payload"])) for r in db.execute(
                "SELECT seq, payload FROM events WHERE event_type=? ORDER BY seq", (etype,)).fetchall()]

    def _sign(self, body):
        return hmac.new(self.key.read_text().strip().encode(), lequtis.canonical(body).encode(), hashlib.sha256).hexdigest()

    # ---- X1 ------------------------------------------------------------------
    def test_x1_parallel_deliver_calls_the_adapter_once(self):
        g, r, row = self._claimed()
        calls = self.root / "calls.txt"
        calls.write_text("")
        ws = self.root / "worker.py"
        ws.write_text(WORKER)
        env = {k: v for k, v in os.environ.items() if k not in CHILD_VARS}
        env.update({"CORE": str(ROOT / "core"), "CALLS": str(calls), "OID": row["id"]})
        ps = [subprocess.Popen([sys.executable, str(ws)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
              for _ in range(4)]
        outs = []
        for p in ps:
            o, e = p.communicate(timeout=120)
            self.assertNotIn("Traceback", e, e)
            outs.append(json.loads(o))
        ok = [o for o in outs if o.get("ok") is True]
        bad = [o for o in outs if o.get("ok") is not True]
        self.assertEqual(len(ok), 1, outs)
        self.assertEqual(len(bad), 3, outs)
        for o in bad:
            self.assertIn(o.get("reason"), ("already_in_progress", "already_delivered"), o)
        n = len([l for l in calls.read_text().splitlines() if l.strip()])
        self.assertEqual(n, 1, "adapter called %d times" % n)
        with lequtis.connect() as db:
            row2 = dict(db.execute("SELECT * FROM outbox WHERE id=?", (row["id"],)).fetchone())
        self.assertEqual(row2["state"], "delivered")
        self.assertEqual(row2["attempts"], 1)
        self.assertEqual(len(self._events("outbox.delivered")), 1)
        self.assertEqual(json.loads(row2["receipt"])["receipt_id"], ok[0]["receipt"]["receipt_id"])
        # the ledger is signed by the adapter itself for verification; write the entry the
        # winning call produced so verify can confirm it
        body = {"idempotency_key": row["idempotency_key"], "payload_sha256": hashlib.sha256(row["payload"].encode()).hexdigest(),
                "receipt_id": ok[0]["receipt"]["receipt_id"], "ts": ok[0]["receipt"]["ts"]}
        entry = dict(body); entry["sig"] = self._sign(body)
        self.ledger.write_text(lequtis.canonical(entry) + "\n")
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- X2 ------------------------------------------------------------------
    def test_x2_ledger_entry_with_wrong_payload_hash_is_delivery_in_doubt(self):
        g, r, row = self._claimed()
        body = {"idempotency_key": row["idempotency_key"], "payload_sha256": "0" * 64,
                "receipt_id": "rcpt-other-payload", "ts": lequtis.now()}
        entry = dict(body); entry["sig"] = self._sign(body)
        self.ledger.write_text(lequtis.canonical(entry) + "\n")
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE outbox SET state='attempt_recorded', attempts=1 WHERE id=?", (row["id"],))
            db.execute("COMMIT")
        called = []
        lequtis.OUTBOX_ADAPTERS[EXT] = lambda k, p: called.append(k) or {}
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), False, d)
        self.assertEqual(d.get("reason"), "delivery_in_doubt", d)
        self.assertEqual(called, [])
        self.assertEqual(self._events("outbox.delivered"), [])

    # ---- X3 ------------------------------------------------------------------
    def test_x3_state_without_delivered_rows_needs_no_provider_env(self):
        lequtis.add_goal("remember: plain")
        self.assertEqual(lequtis.run_once()["status"], "succeeded")
        g, r, row = self._claimed("later")
        saved = os.environ.pop("LEQUTIS_PROVIDER_LEDGER")
        os.environ.pop("LEQUTIS_PROVIDER_KEY_FILE")
        try:
            v = lequtis.verify_chain()
            self.assertTrue(v["ok"], v)  # pending row only: nothing to confirm
            self.ledger.write_text("")
        finally:
            os.environ["LEQUTIS_PROVIDER_LEDGER"] = saved
            os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.key)
        rcpt = {"receipt_id": "rcpt-x3", "idempotency_key": row["idempotency_key"], "ts": lequtis.now()}
        body = {"idempotency_key": row["idempotency_key"], "payload_sha256": hashlib.sha256(row["payload"].encode()).hexdigest(),
                "receipt_id": rcpt["receipt_id"], "ts": rcpt["ts"]}
        entry = dict(body); entry["sig"] = self._sign(body)
        self.ledger.write_text(lequtis.canonical(entry) + "\n")
        lequtis.OUTBOX_ADAPTERS[EXT] = lambda k, p: dict(rcpt)
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), True, d)
        self.assertTrue(lequtis.verify_chain()["ok"])
        os.environ.pop("LEQUTIS_PROVIDER_LEDGER")
        os.environ.pop("LEQUTIS_PROVIDER_KEY_FILE")
        try:
            v = lequtis.verify_chain()
            self.assertIs(v["ok"], False, v)
            self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)
        finally:
            os.environ["LEQUTIS_PROVIDER_LEDGER"] = saved
            os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.key)

    # ---- X4 ------------------------------------------------------------------
    def test_x4_external_goal_without_approval_writes_no_outbox_row(self):
        self._register()
        lequtis.add_goal(EXT + ": no approval yet")
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval", r)
        with lequtis.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) c FROM outbox").fetchone()["c"], 0)
        self.assertEqual(self._events("outbox.gap"), [])

    # ---- X5 ------------------------------------------------------------------
    def _review(self):
        env = {k: v for k, v in os.environ.items() if k not in CHILD_VARS}
        env["LEQUTIS_STATE"] = str(self.state)
        env["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        env["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.key)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "review"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        self.assertEqual(p.returncode, 0, (p.stdout[-500:], p.stderr[-500:]))
        return json.loads(p.stdout)

    def test_x5_attempt_recorded_row_is_surfaced_by_review(self):
        g, r, row = self._claimed("stuck after a failed send")
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE outbox SET state='attempt_recorded', attempts=1 WHERE id=?", (row["id"],))
            db.execute("COMMIT")
        self.assertEqual(self._events("outbox.gap"), [])
        rep = self._review()
        gaps = self._events("outbox.gap")
        self.assertEqual(len(gaps), 1, gaps)
        self.assertEqual(gaps[0][1], {"outbox_id": row["id"], "agenda_id": g["id"], "idempotency_key": row["idempotency_key"]})
        self.assertLess(gaps[0][0], rep["review_closed_seq"])
        items = [it for it in rep["items"] if it.get("kind") == "outbox_gap" and it.get("outbox_id") == row["id"]]
        self.assertEqual(len(items), 1, rep["items"])
        self.assertEqual(items[0]["agenda_id"], g["id"])
        self.assertEqual(items[0]["idempotency_key"], row["idempotency_key"])
        with lequtis.connect() as db:
            self.assertEqual(dict(db.execute("SELECT state, attempts FROM outbox WHERE id=?", (row["id"],)).fetchone()),
                             {"state": "attempt_recorded", "attempts": 1})
        rep2 = self._review()
        self.assertEqual(len(self._events("outbox.gap")), 1)
        # still attempt_recorded: the item stays listed on every review until delivered
        items2 = [it for it in rep2["items"] if it.get("kind") == "outbox_gap" and it.get("outbox_id") == row["id"]]
        self.assertEqual(len(items2), 1, rep2["items"])
        self.assertEqual(items2[0]["agenda_id"], g["id"])
        self.assertEqual(items2[0]["idempotency_key"], row["idempotency_key"])
        self.assertTrue(lequtis.verify_chain()["ok"])
        # reconcile from the ledger: the row is delivered and the item clears on the next review
        rcpt = {"receipt_id": "rcpt-x5", "idempotency_key": row["idempotency_key"], "ts": lequtis.now()}
        body = {"idempotency_key": row["idempotency_key"], "payload_sha256": hashlib.sha256(row["payload"].encode()).hexdigest(),
                "receipt_id": rcpt["receipt_id"], "ts": rcpt["ts"]}
        entry = dict(body); entry["sig"] = self._sign(body)
        self.ledger.write_text(lequtis.canonical(entry) + "\n")
        called = []
        lequtis.OUTBOX_ADAPTERS[EXT] = lambda k, p: called.append(k) or {}
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), True, d)
        self.assertIs(d.get("reconciled"), True, d)
        self.assertEqual(called, [])
        rep3 = self._review()
        self.assertEqual([it for it in rep3["items"] if it.get("outbox_id") == row["id"]], [])
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- X6 ------------------------------------------------------------------
    def test_x6_staggered_deliver_during_adapter_call_does_not_send_again(self):
        g, r, row = self._claimed("staggered")
        calls = self.root / "calls6.txt"
        calls.write_text("")
        ws = self.root / "worker6.py"
        ws.write_text(WORKER)
        env = {k: v for k, v in os.environ.items() if k not in CHILD_VARS}
        env.update({"CORE": str(ROOT / "core"), "CALLS": str(calls), "OID": row["id"]})
        a = subprocess.Popen([sys.executable, str(ws)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        import time as _time
        deadline = _time.time() + 30
        while _time.time() < deadline and not calls.read_text().strip():
            _time.sleep(0.02)
        self.assertTrue(calls.read_text().strip(), "first worker never reached the adapter")
        b = subprocess.Popen([sys.executable, str(ws)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        outs = []
        for p in (a, b):
            o, e = p.communicate(timeout=120)
            self.assertNotIn("Traceback", e, e)
            outs.append(json.loads(o))
        oa, ob = outs
        self.assertIs(oa.get("ok"), True, outs)
        self.assertIsNot(ob.get("ok"), True, outs)
        self.assertIn(ob.get("reason"), ("already_in_progress", "already_delivered"), outs)
        n = len([l for l in calls.read_text().splitlines() if l.strip()])
        self.assertEqual(n, 1, "adapter called %d times" % n)
        with lequtis.connect() as db:
            row2 = dict(db.execute("SELECT * FROM outbox WHERE id=?", (row["id"],)).fetchone())
        self.assertEqual(row2["state"], "delivered")
        self.assertEqual(row2["attempts"], 1)
        self.assertEqual(len(self._events("outbox.delivered")), 1)


if __name__ == "__main__":
    unittest.main()
