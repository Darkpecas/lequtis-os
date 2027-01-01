"""Frozen system 8b acceptance tests O1-O6 and O7, DESIGN.md sections "System 8b acceptance
tests O1-O6 (FROZEN before the system 8b build)" (section sha256
aabb5c6e303507e9460bd9525efa6dfc92dd500eeb8d77ed47507c3c5891d8f2; lines 750-802 of DESIGN
9956740f at Q's tip 577913c) and 5.5a "O7 (frozen here)" (lines 731-748). Written by Kimi K3
from Q's frozen text. Any change to this file after its sha256 is posted is a logged FINDING.
Red first: on the system 7 tip (4e9efa4) this file fails or errors before any system 8b
implementation commit exists.

Conventions the frozen text leaves to the test file, disclosed to the group before the first
run:
  - External test action: `external:` registered in ACTIONS with "external": True, parse
    returning {"text": ...}, act/accept the remember pair, ACTION_RISK "amber" (as the frozen
    system 4, 5, 7 and 8a files register `amber:`). The shipped registry carries no external
    action; O1 checks that before registering.
  - Fake provider (test only, never in the runtime path): a closure registered as
    lequtis.OUTBOX_ADAPTERS["external"] with the signature adapter(idempotency_key, payload)
    -> receipt dict, where payload is the outbox row's stored payload string. It keeps its
    own signed ledger at LEQUTIS_PROVIDER_LEDGER (key file LEQUTIS_PROVIDER_KEY_FILE), both
    outside the state dir, as JSON Lines: one canonical JSON object per line
    {idempotency_key, payload_sha256, receipt_id, ts, sig}. payload_sha256 is the sha256 hex
    of the payload string; sig is the HMAC-SHA256 hex, under the key file's bytes (stripped),
    of the canonical JSON of the entry without sig. The provider deduplicates on
    idempotency_key (DESIGN 5.5a): a repeat key returns the recorded receipt and appends
    nothing. Receipt = {"receipt_id", "idempotency_key", "ts"}.
  - Receipt storage: the outbox row's receipt column holds the canonical JSON of that receipt
    dict; the outbox.delivered payload's "receipt" is that dict.
  - deliver: operator_tool.deliver(outbox_id) in process. On success it returns ok True (and
    reconciled True when it reconciled from the ledger); on refusal ok False with a reason.
  - O3: the review report lists a gap as an item {"kind": "outbox_gap", "outbox_id",
    "agenda_id", "idempotency_key"}; review runs as a subprocess of core/lequtis.py (`review`)
    with the provider env set, stdout one JSON object, exit 0, no Traceback. A gap event due
    at review.closed is appended before review.closed.
  - O5 event edit: the outbox.delivered payload's receipt.receipt_id is changed to an id the
    ledger does not confirm; the hash chain is recomputed from that row on and the unsigned
    anchor file rewritten to match, so the chain and anchor are sound and only the receipt is
    wrong. The forged case appends outbox.delivered through lequtis.event (the kernel's own
    appender, which syncs the anchor) and marks the row delivered by SQL.
  - O6: the nested full-suite run skips inside a child run (LEQUTIS_S8B_CHILD, and the
    existing child flags are set for the nested run so the other frozen files' nested runs
    skip too); the clean-tree scan uses the G12 patterns, skipping DESIGN.md, the other
    frozen files that name machine paths, and itself.
"""
import hashlib
import hmac
import json
import os
import re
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
PROVIDER_VARS = ("LEQUTIS_PROVIDER_LEDGER", "LEQUTIS_PROVIDER_KEY_FILE")


def _sha_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _register_external():
    def parse(title):
        prefix = EXT + ": "
        if title.startswith(prefix) and title[len(prefix):].strip():
            return {"text": title[len(prefix):].strip()}
        return None
    lequtis.ACTIONS[EXT] = {"parse": parse, "act": lequtis._act_remember, "accept": lequtis._accept_remember,
                            "external": True}
    lequtis.ACTION_RISK[EXT] = "amber"


class FakeProvider:
    """Test-only provider with its own signed ledger (JSON Lines), outside the state dir."""
    def __init__(self, ledger, key_file, mode="ok"):
        self.ledger = Path(ledger)
        self.key_file = Path(key_file)
        self.mode = mode  # "ok", "raise_after" (accepted, then crash), "raise_before" (nothing recorded)
        self.calls = 0
        self.key_file.write_text("s8b-fake-provider-key\n")
        self.ledger.write_text("")

    def _key(self):
        return self.key_file.read_text().strip().encode()

    def entries(self):
        text = self.ledger.read_text() if self.ledger.exists() else ""
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def sign(self, body):
        return hmac.new(self._key(), lequtis.canonical(body).encode(), hashlib.sha256).hexdigest()

    def adapter(self, idempotency_key, payload):
        self.calls += 1
        if self.mode == "raise_before":
            raise RuntimeError("simulated provider failure before any record")
        for e in self.entries():
            if e["idempotency_key"] == idempotency_key:
                if self.mode == "raise_after":
                    raise RuntimeError("simulated crash after the provider accepted")
                return {"receipt_id": e["receipt_id"], "idempotency_key": e["idempotency_key"], "ts": e["ts"]}
        body = {"idempotency_key": idempotency_key, "payload_sha256": _sha_text(payload),
                "receipt_id": "rcpt-" + idempotency_key.replace("-", "")[:16], "ts": lequtis.now()}
        entry = dict(body)
        entry["sig"] = self.sign(body)
        with open(self.ledger, "a", encoding="utf-8") as fh:
            fh.write(lequtis.canonical(entry) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        if self.mode == "raise_after":
            raise RuntimeError("simulated crash after the provider accepted")
        return dict(body)


class FrozenSystem8bTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state"
        self.ledger = self.root / "provider" / "ledger.jsonl"
        self.keyfile = self.root / "provider" / "key.txt"
        self.ledger.parent.mkdir()
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        self._saved_actions = dict(lequtis.ACTIONS)
        self._saved_risk = dict(lequtis.ACTION_RISK)
        self._saved_adapters = dict(lequtis.OUTBOX_ADAPTERS)
        self.provider = FakeProvider(self.ledger, self.keyfile)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.keyfile)
        lequtis.init()
        _register_external()
        lequtis.OUTBOX_ADAPTERS[EXT] = self.provider.adapter

    def tearDown(self):
        lequtis.ACTIONS.clear()
        lequtis.ACTIONS.update(self._saved_actions)
        lequtis.ACTION_RISK.clear()
        lequtis.ACTION_RISK.update(self._saved_risk)
        lequtis.OUTBOX_ADAPTERS.clear()
        lequtis.OUTBOX_ADAPTERS.update(self._saved_adapters)
        os.environ.pop("LEQUTIS_APPROVALS", None)
        os.environ.pop("LEQUTIS_ANCHOR_KEY_FILE", None)
        os.environ["LEQUTIS_STATE"] = str(self.state)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.keyfile)

    # ---- helpers -------------------------------------------------------------
    def _rows(self, sql, args=()):
        with lequtis.connect() as db:
            return [dict(r) for r in db.execute(sql, args).fetchall()]

    def _events(self, etype=None):
        out = []
        for r in self._rows("SELECT seq, event_type, payload FROM events ORDER BY seq"):
            if etype is None or r["event_type"] == etype:
                out.append((r["seq"], json.loads(r["payload"])))
        return out

    def _outbox(self):
        return self._rows("SELECT * FROM outbox ORDER BY created, id")

    def _approve(self, gid):
        return operator_tool.record_approval(gid, "approved for the test", principal=APPROVER, by="alan-test")

    def _claimed(self, text):
        """An approved external goal run once. Returns (goal, run result, approval, outbox row)."""
        g = lequtis.add_goal(EXT + ": " + text)
        r = lequtis.run_once()
        self.assertEqual(r["status"], "awaiting_approval", r)
        ap = self._approve(g["id"])
        r = lequtis.run_once()
        self.assertNotEqual(r.get("status"), "delivered", r)
        self.assertIsNot(r.get("delivered"), True)
        rows = [x for x in self._outbox() if x["agenda_id"] == g["id"]]
        self.assertEqual(len(rows), 1, rows)
        g = dict(g, goal_sha256=self._rows("SELECT goal_sha256 FROM agenda WHERE id=?", (g["id"],))[0]["goal_sha256"])
        return g, r, ap, rows[0]

    def _delivered(self):
        g, r, ap, row = self._claimed("deliver me")
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), True, d)
        row = [x for x in self._outbox() if x["id"] == row["id"]][0]
        return g, r, ap, row, d

    def _review(self):
        env = {k: v for k, v in os.environ.items() if k not in ("LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE") + CHILD_VARS}
        env["LEQUTIS_STATE"] = str(self.state)
        env["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        env["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.keyfile)
        p = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "review"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertNotIn("Traceback", p.stderr, p.stderr)
        self.assertEqual(p.returncode, 0, (p.stdout[-500:], p.stderr[-500:]))
        payload = json.loads(p.stdout)
        self.assertIsInstance(payload, dict)
        return payload

    def _rehash_from(self, seq, new_payload):
        """Rewrite one event payload, recompute the chain from that row on, and rewrite the
        unsigned anchor to match. The chain and anchor are then sound; only the receipt is not."""
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
            prev = rows[0]["previous_hash"]
            for r in rows:
                payload = new_payload if r["seq"] == seq else json.loads(r["payload"])
                body = lequtis.canonical({"event_id": r["event_id"], "ts": r["ts"],
                                          "event_type": r["event_type"], "payload": payload})
                h = hashlib.sha256((prev + body).encode()).hexdigest()
                if r["seq"] == seq:
                    db.execute("UPDATE events SET payload=?, previous_hash=?, event_hash=? WHERE seq=?",
                               (json.dumps(payload, sort_keys=True), prev, h, r["seq"]))
                else:
                    db.execute("UPDATE events SET previous_hash=?, event_hash=? WHERE seq=?", (prev, h, r["seq"]))
                prev = h
            db.execute("COMMIT")
            count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        lequtis.anchor_path().write_text(json.dumps({"events": count, "tip": prev}, sort_keys=True) + "\n")

    # ---- O1 ------------------------------------------------------------------
    def test_o1_approved_external_goal_writes_one_pending_row_and_sends_nothing(self):
        shipped = {k: v for k, v in self._saved_actions.items() if v.get("external")}
        self.assertEqual(shipped, {}, "the shipped registry must carry no external action")
        self.assertEqual(lequtis.action_risk(EXT), "amber")
        g, r, ap, row = self._claimed("O1 first")
        rows = self._outbox()
        self.assertEqual(len(rows), 1)
        self.assertEqual(row["state"], "pending")
        self.assertEqual(row["attempts"], 0)
        self.assertEqual(row["agenda_id"], g["id"])
        self.assertEqual(row["action"], EXT)
        self.assertEqual(row["goal_sha256"], g["goal_sha256"])
        self.assertEqual(row["idempotency_key"], r["correlation_id"])
        self.assertEqual(json.loads(row["payload"]), {"text": "O1 first"})
        self.assertEqual(row["payload"], lequtis.canonical({"text": "O1 first"}))
        self.assertIsNone(row["delivered_at"])
        self.assertIsNone(row["receipt"])
        # the approval is consumed, in the chain and on the execution row
        ex = self._rows("SELECT * FROM executions WHERE correlation_id=?", (r["correlation_id"],))
        self.assertEqual(len(ex), 1)
        self.assertEqual(ex[0]["approval_id"], ap["approval_id"])
        consumed = [p for _, p in self._events("approval.consumed") if p.get("approval_id") == ap["approval_id"]]
        self.assertEqual(len(consumed), 1)
        self.assertEqual(consumed[0]["execution_id"], ex[0]["id"])
        # nothing was sent
        self.assertEqual(self._events("outbox.delivered"), [])
        self.assertEqual(self.provider.entries(), [])
        self.assertEqual(self.provider.calls, 0)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- O2 ------------------------------------------------------------------
    def test_o2_deliver_sends_once_and_a_second_deliver_is_refused(self):
        g, r, ap, row = self._claimed("O2 send once")
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), True, d)
        row = self._outbox()[0]
        self.assertEqual(row["state"], "delivered")
        self.assertIsNotNone(row["delivered_at"])
        receipt = json.loads(row["receipt"])
        entries = self.provider.entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(receipt["receipt_id"], entries[0]["receipt_id"])
        self.assertEqual(receipt["idempotency_key"], row["idempotency_key"])
        self.assertEqual(receipt["ts"], entries[0]["ts"])
        delivered = self._events("outbox.delivered")
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0][1], {"outbox_id": row["id"], "agenda_id": g["id"],
                                           "idempotency_key": r["correlation_id"], "receipt": receipt})
        calls = self.provider.calls
        d2 = operator_tool.deliver(row["id"])
        self.assertIs(d2.get("ok"), False, d2)
        self.assertEqual(d2.get("reason"), "already_delivered")
        self.assertEqual(len(self.provider.entries()), 1)
        self.assertEqual(self.provider.calls, calls)
        self.assertEqual(len(self._events("outbox.delivered")), 1)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- O3 ------------------------------------------------------------------
    def test_o3_pending_row_gap_at_next_approved_external_claim(self):
        g1, r1, ap1, row1 = self._claimed("O3 first")
        self.assertEqual(self._events("outbox.gap"), [])
        self.assertTrue(lequtis.verify_chain()["ok"])
        before = len(self._events())
        g2, r2, ap2, row2 = self._claimed("O3 second")
        gaps = [(s, p) for s, p in self._events("outbox.gap") if p.get("outbox_id") == row1["id"]]
        self.assertEqual(len(gaps), 1, gaps)
        self.assertEqual(gaps[0][1], {"outbox_id": row1["id"], "agenda_id": g1["id"],
                                      "idempotency_key": r1["correlation_id"]})
        self.assertEqual([p for _, p in self._events("outbox.gap") if p.get("outbox_id") == row2["id"]], [])
        self.assertEqual(self.provider.entries(), [])
        self.assertEqual(self.provider.calls, 0)
        rows = {x["id"]: x for x in self._outbox()}
        self.assertEqual(rows[row1["id"]]["state"], "pending")
        self.assertEqual(rows[row2["id"]]["state"], "pending")
        self.assertEqual(self._events("outbox.delivered"), [])
        self.assertGreater(len(self._events()), before)
        self.assertTrue(lequtis.verify_chain()["ok"])
        rep = self._review()
        items = [it for it in rep["items"] if it.get("kind") == "outbox_gap" and it.get("outbox_id") == row1["id"]]
        self.assertEqual(len(items), 1, rep["items"])
        self.assertEqual(items[0]["agenda_id"], g1["id"])
        self.assertEqual(items[0]["idempotency_key"], r1["correlation_id"])
        # exactly one gap for row1 even after review.closed
        gaps = [p for _, p in self._events("outbox.gap") if p.get("outbox_id") == row1["id"]]
        self.assertEqual(len(gaps), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_o3_pending_row_gap_at_review_closed(self):
        g1, r1, ap1, row1 = self._claimed("O3 review trigger")
        before = len(self._events())
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)
        self.assertEqual(len(self._events()), before)
        self.assertEqual(self._events("outbox.gap"), [])
        rep = self._review()
        gaps = [(s, p) for s, p in self._events("outbox.gap") if p.get("outbox_id") == row1["id"]]
        self.assertEqual(len(gaps), 1, gaps)
        self.assertEqual(gaps[0][1], {"outbox_id": row1["id"], "agenda_id": g1["id"],
                                      "idempotency_key": r1["correlation_id"]})
        items = [it for it in rep["items"] if it.get("kind") == "outbox_gap" and it.get("outbox_id") == row1["id"]]
        self.assertEqual(len(items), 1, rep["items"])
        self.assertEqual(items[0]["agenda_id"], g1["id"])
        self.assertEqual(items[0]["idempotency_key"], r1["correlation_id"])
        self.assertEqual(self._outbox()[0]["state"], "pending")
        self.assertEqual(self.provider.entries(), [])
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self._events("outbox.delivered"), [])
        self.assertTrue(lequtis.verify_chain()["ok"])
        # a second review does not add a second gap for the same row
        self._review()
        gaps = [p for _, p in self._events("outbox.gap") if p.get("outbox_id") == row1["id"]]
        self.assertEqual(len(gaps), 1)
        self.assertTrue(lequtis.verify_chain()["ok"])

    # ---- O4 ------------------------------------------------------------------
    def _insert_row(self, agenda_id, goal_sha256, key):
        oid = "outbox-direct-" + key[:8]
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO outbox(id,agenda_id,goal_sha256,action,payload,idempotency_key,state,attempts,created,delivered_at,receipt) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (oid, agenda_id, goal_sha256, EXT, lequtis.canonical({"text": "direct"}), key, "pending", 0,
                        lequtis.now(), None, None))
            db.execute("COMMIT")
        return oid

    def test_o4_direct_inserted_row_has_no_approval(self):
        oid = self._insert_row("agenda-with-no-approval", "0" * 64, "direct-key-0001")
        d = operator_tool.deliver(oid)
        self.assertIs(d.get("ok"), False, d)
        self.assertEqual(d.get("reason"), "no_approval")
        self.assertEqual(self.provider.entries(), [])
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self._events("outbox.delivered"), [])
        self.assertEqual([x for x in self._outbox() if x["id"] == oid][0]["state"], "pending")

    def test_o4_consumed_approval_with_no_execution_carrying_it_has_no_approval(self):
        g, r, ap, row = self._claimed("O4 orphan consumption")
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE executions SET approval_id=NULL WHERE correlation_id=?", (r["correlation_id"],))
            db.execute("COMMIT")
        self.assertEqual([p for _, p in self._events("approval.consumed") if p.get("approval_id") == ap["approval_id"]][0]["agenda_id"], g["id"])
        self.assertEqual(self._rows("SELECT id FROM executions WHERE approval_id=?", (ap["approval_id"],)), [])
        d = operator_tool.deliver(row["id"])
        self.assertIs(d.get("ok"), False, d)
        self.assertEqual(d.get("reason"), "no_approval")
        self.assertEqual(self.provider.entries(), [])
        self.assertEqual(self.provider.calls, 0)
        self.assertEqual(self._events("outbox.delivered"), [])

    # ---- O5 ------------------------------------------------------------------
    def test_o5_edited_stored_receipt_is_receipt_unconfirmed(self):
        g, r, ap, row, d = self._delivered()
        bad = dict(json.loads(row["receipt"]))
        bad["receipt_id"] = "rcpt-not-in-the-ledger-0001"
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE outbox SET receipt=? WHERE id=?", (json.dumps(bad, sort_keys=True), row["id"]))
            db.execute("COMMIT")
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)

    def test_o5_edited_delivered_event_receipt_is_receipt_unconfirmed(self):
        g, r, ap, row, d = self._delivered()
        self.assertTrue(lequtis.verify_chain()["ok"])
        seq, payload = self._events("outbox.delivered")[0]
        payload = json.loads(json.dumps(payload))
        payload["receipt"]["receipt_id"] = "rcpt-not-in-the-ledger-0002"
        self._rehash_from(seq, payload)
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)

    def test_o5_ledger_or_key_env_missing_with_a_delivered_row_is_receipt_unconfirmed(self):
        g, r, ap, row, d = self._delivered()
        self.assertTrue(lequtis.verify_chain()["ok"])
        os.environ.pop("LEQUTIS_PROVIDER_LEDGER", None)
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        os.environ.pop("LEQUTIS_PROVIDER_KEY_FILE", None)
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.keyfile)
        self.assertTrue(lequtis.verify_chain()["ok"])

    def test_o5_receipt_only_the_outbox_stored_is_receipt_unconfirmed(self):
        g, r, ap, row = self._claimed("O5 forged")
        forged = {"receipt_id": "rcpt-forged-by-outbox-0003", "idempotency_key": r["correlation_id"], "ts": lequtis.now()}
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE outbox SET state='delivered', delivered_at=?, receipt=? WHERE id=?",
                       (lequtis.now(), json.dumps(forged, sort_keys=True), row["id"]))
            db.execute("COMMIT")
        lequtis.event("outbox.delivered", {"outbox_id": row["id"], "agenda_id": g["id"],
                                           "idempotency_key": r["correlation_id"], "receipt": forged})
        self.assertEqual(self.provider.entries(), [])
        v = lequtis.verify_chain()
        self.assertIs(v["ok"], False, v)
        self.assertEqual(v.get("reason"), "receipt_unconfirmed", v)

    # ---- O7 (DESIGN 5.5a) ----------------------------------------------------
    def test_o7_reconciles_from_the_ledger_without_calling_the_adapter_again(self):
        self.provider.mode = "raise_after"
        g, r, ap, row = self._claimed("O7 accepted then crash")
        d1 = operator_tool.deliver(row["id"])
        self.assertIs(d1.get("ok"), False, d1)
        self.assertTrue(d1.get("reason"), d1)
        row = self._outbox()[0]
        self.assertEqual(row["state"], "attempt_recorded")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(len(self.provider.entries()), 1)
        self.assertEqual(self.provider.calls, 1)
        self.assertEqual(self._events("outbox.delivered"), [])
        d2 = operator_tool.deliver(row["id"])
        self.assertIs(d2.get("ok"), True, d2)
        self.assertIs(d2.get("reconciled"), True, d2)
        self.assertEqual(self.provider.calls, 1)
        self.assertEqual(len(self.provider.entries()), 1)
        row = self._outbox()[0]
        self.assertEqual(row["state"], "delivered")
        self.assertEqual(row["attempts"], 1)
        receipt = json.loads(row["receipt"])
        self.assertEqual(receipt["receipt_id"], self.provider.entries()[0]["receipt_id"])
        self.assertEqual(receipt["idempotency_key"], row["idempotency_key"])
        delivered = self._events("outbox.delivered")
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0][1]["receipt"], receipt)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    def test_o7_resends_once_when_the_ledger_clearly_has_no_entry(self):
        self.provider.mode = "raise_before"
        g, r, ap, row = self._claimed("O7 failed before record")
        d1 = operator_tool.deliver(row["id"])
        self.assertIs(d1.get("ok"), False, d1)
        row = self._outbox()[0]
        self.assertEqual(row["state"], "attempt_recorded")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(self.provider.entries(), [])
        self.provider.mode = "ok"
        d2 = operator_tool.deliver(row["id"])
        self.assertIs(d2.get("ok"), True, d2)
        self.assertIsNot(d2.get("reconciled"), True)
        row = self._outbox()[0]
        self.assertEqual(row["state"], "delivered")
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(len(self.provider.entries()), 1)
        self.assertEqual(json.loads(row["receipt"])["receipt_id"], self.provider.entries()[0]["receipt_id"])
        self.assertEqual(len(self._events("outbox.delivered")), 1)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    def test_o7_unreadable_ledger_or_key_is_delivery_in_doubt_and_calls_nothing(self):
        self.provider.mode = "raise_after"
        g, r, ap, row = self._claimed("O7 doubt")
        d1 = operator_tool.deliver(row["id"])
        self.assertIs(d1.get("ok"), False, d1)
        self.assertEqual(len(self.provider.entries()), 1)
        calls = self.provider.calls
        good_ledger = self.ledger.read_text()
        # key env removed
        os.environ.pop("LEQUTIS_PROVIDER_KEY_FILE", None)
        d2 = operator_tool.deliver(row["id"])
        self.assertIs(d2.get("ok"), False, d2)
        self.assertEqual(d2.get("reason"), "delivery_in_doubt", d2)
        self.assertEqual(self.provider.calls, calls)
        self.assertEqual(len(self.provider.entries()), 1)
        self.assertEqual(self._outbox()[0]["state"], "attempt_recorded")
        # ledger path missing
        os.environ["LEQUTIS_PROVIDER_KEY_FILE"] = str(self.keyfile)
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.root / "provider" / "no-such-ledger.jsonl")
        d3 = operator_tool.deliver(row["id"])
        self.assertIs(d3.get("ok"), False, d3)
        self.assertEqual(d3.get("reason"), "delivery_in_doubt", d3)
        self.assertEqual(self.provider.calls, calls)
        # signature invalid
        os.environ["LEQUTIS_PROVIDER_LEDGER"] = str(self.ledger)
        e = self.provider.entries()[0]
        e["sig"] = ("0" if e["sig"][0] != "0" else "1") + e["sig"][1:]
        self.ledger.write_text(lequtis.canonical(e) + "\n")
        d4 = operator_tool.deliver(row["id"])
        self.assertIs(d4.get("ok"), False, d4)
        self.assertEqual(d4.get("reason"), "delivery_in_doubt", d4)
        self.assertEqual(self.provider.calls, calls)
        self.assertEqual(self._events("outbox.delivered"), [])
        # the ledger is restored: a later deliver reconciles, still without calling the adapter
        self.ledger.write_text(good_ledger)
        d5 = operator_tool.deliver(row["id"])
        self.assertIs(d5.get("ok"), True, d5)
        self.assertIs(d5.get("reconciled"), True, d5)
        self.assertEqual(self.provider.calls, calls)
        self.assertEqual(len(self._events("outbox.delivered")), 1)
        v = lequtis.verify_chain()
        self.assertTrue(v["ok"], v)

    # ---- O6 ------------------------------------------------------------------
    def test_o6_full_suite_green_and_tree_clean(self):
        if any(os.environ.get(k) for k in CHILD_VARS):
            self.skipTest("child run of the full suite")
        self.assertTrue((ROOT / "tests").is_dir() and any((ROOT / "tests").glob("test_*.py")))
        self.assertTrue((ROOT / "docs").is_dir() and any((ROOT / "docs").glob("*.md")))
        allowed = {ROOT / "DESIGN.md", ROOT / "tests" / "test_system4_followup_frozen.py",
                   ROOT / "tests" / "test_system5_frozen.py", ROOT / "tests" / "test_system6_frozen.py",
                   ROOT / "tests" / "test_system8a_frozen.py", ROOT / "tests" / "test_system7_frozen.py",
                   Path(__file__).resolve()}
        path_re = re.compile(r"/(?:workspace|home|Users|root|mnt)/")
        secret_re = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
                               r"xox[baprs]-|password\s*=\s*\S|api[_-]?key\s*[:=]\s*\S|secret\s*[:=]\s*\S|"
                               r"token\s*[:=]\s*\S|Bearer [A-Za-z0-9._-]{20,}")
        bad = []
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if not path.is_file() or any(part in (".git", "__pycache__", "dist") for part in rel.parts) or path.suffix == ".pyc":
                continue
            if path.resolve() in allowed:
                continue
            text = path.read_text(errors="replace")
            if path_re.search(text):
                bad.append("machine path in %s" % rel)
            if secret_re.search(text):
                bad.append("possible secret in %s" % rel)
        self.assertEqual(bad, [])
        env = {k: v for k, v in os.environ.items()
               if k not in ("LEQUTIS_STATE", "LEQUTIS_APPROVALS", "LEQUTIS_ANCHOR_KEY_FILE") + CHILD_VARS + PROVIDER_VARS}
        for k in CHILD_VARS:
            env[k] = "1"
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=1200)
        self.assertEqual(p.returncode, 0, (p.stdout + p.stderr)[-4000:])


if __name__ == "__main__":
    unittest.main()
