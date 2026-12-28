#!/usr/bin/env python3
"""Operator tool for the LeQutis approval gate (system 4, DESIGN.md section 4).

This is the only code that writes an approval row. The kernel (`lequtis.py`) never
calls anything here and never writes to the approvals store: `run_once` holds a
read-only handle, reads the store as the operator's declaration, requires the approval
to have a chained `approval.recorded` event, and records consumption in the main
database (`executions.approval_id` plus an `approval.consumed` event). The
`consumed_execution_id` column is kept only for legacy rows.

An approval is bound to one goal by `goal_sha256` and expires: Amber after 24 h, Red
after 1 h by default; a longer expiry needs a recorded reason. The approver principal
is the OS user running this tool (`uid:<uid>:<name>`), recorded here, never passed on
the command line. On a single-user host the approver and the worker share that
principal, so the kernel refuses the approval as `approval_same_principal`: that is
the gate working as designed (fail closed), not a bug.

System 8b: `deliver(outbox_id)` is the operator-run step that sends one pending outbox row
through the one registered adapter (lequtis.OUTBOX_ADAPTERS[action]). It is the only code
that calls an adapter; the kernel's run_once never does. At-most-once with a recorded gap
(DESIGN.md sections 5.5 and 5.5a): deliver first commits state='attempt_recorded' and
attempts + 1, then calls the adapter, then stores the provider's receipt and appends
outbox.delivered in one transaction. A second deliver of an attempt_recorded row consults
the provider's signed ledger: an entry for the key is reconciled without calling the adapter
again; a ledger that clearly has no entry means the send never happened, so it resends once
with the same key; a ledger or key that is missing, unreadable or badly signed is
delivery_in_doubt and nothing is called.

CLI:
  python3 core/operator_tool.py approve <agenda_id> --reason <text>
          [--hours N] [--longer-reason <text>] [--by <name>]
  python3 core/operator_tool.py deliver <outbox_id>
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lequtis  # noqa: E402

APPROVALS_DDL = """
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY, agenda_id TEXT NOT NULL, goal_sha256 TEXT NOT NULL,
    action TEXT NOT NULL, risk TEXT NOT NULL, approved_by TEXT NOT NULL,
    approver_principal TEXT NOT NULL, method TEXT NOT NULL, reason TEXT NOT NULL,
    created TEXT NOT NULL, expires TEXT NOT NULL, consumed_execution_id TEXT);
"""
TS_FMT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _ensure_store() -> Path:
    """Create the approvals store (mode 0600) on first use. Only this tool does this."""
    p = lequtis.approvals_path()
    if p.is_symlink():
        raise SystemExit("approval refused: the store path is a symlink")
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.parent.is_symlink() or (p.parent.stat().st_mode & 0o002):
        raise SystemExit("approval refused: the store's parent directory is world-writable")
    fresh = not p.exists()
    if fresh:
        fd = os.open(str(p), os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
    elif p.is_symlink():
        raise SystemExit("approval refused: the store path is a symlink")
    conn = sqlite3.connect(str(p), isolation_level=None, timeout=30)
    try:
        conn.executescript(APPROVALS_DDL)
    finally:
        conn.close()
    os.chmod(p, 0o600)
    return p


def record_approval(agenda_id: str, reason: str, *, principal: str | None = None,
                    by: str | None = None, hours: float | None = None,
                    longer_reason: str | None = None, method: str = "operator-cli") -> dict:
    """Record one approval for one gated goal. `principal` is for test injection only:
    on a real host the approver principal is the OS user running this tool."""
    reason = (reason or "").strip()
    if not reason:
        raise SystemExit("approval refused: a reason is required")
    lequtis.init()
    with lequtis.connect() as db:
        g = db.execute("SELECT * FROM agenda WHERE id=?", (agenda_id,)).fetchone()
    if g is None:
        raise SystemExit(f"approval refused: no goal {agenda_id}")
    action, args = lequtis._parse_action(g["title"])
    spec = lequtis.ACTIONS.get(action)
    risk = lequtis.action_risk(action)
    if spec is None or risk is None:
        raise SystemExit("approval refused: action is not registered")
    if risk == "green":
        raise SystemExit("approval refused: a green action needs no approval")
    live_hash = lequtis._goal_sha256(g["id"], g["title"], action, risk, spec["accept"](args))
    if live_hash != g["goal_sha256"] or g["action"] != action or g["risk"] != risk:
        raise SystemExit("approval refused: goal row does not match its sealed hash")
    if g["status"] not in ("open", "awaiting_approval"):
        raise SystemExit(f"approval refused: goal is {g['status']}")
    default_secs = lequtis.EXPIRY_SECONDS[risk]
    if hours is None:
        secs = default_secs
    else:
        if hours <= 0:
            raise SystemExit("approval refused: hours must be positive")
        secs = int(hours * 3600)
        if secs > default_secs and not (longer_reason or "").strip():
            raise SystemExit("approval refused: an expiry longer than the default needs a recorded reason")
    principal = principal or lequtis.os_principal()
    by = by or principal
    created = lequtis.now()
    created_dt = datetime.strptime(created, TS_FMT).replace(tzinfo=timezone.utc)
    expires = (created_dt + timedelta(seconds=secs)).strftime(TS_FMT)
    aid = str(uuid.uuid4())
    _ensure_store()
    conn = lequtis.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ATTACH DATABASE ? AS appr", (str(lequtis.approvals_path()),))
        conn.execute(
            "INSERT INTO appr.approvals(id,agenda_id,goal_sha256,action,risk,approved_by,approver_principal,method,reason,created,expires,consumed_execution_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
            (aid, agenda_id, live_hash, action, risk, by, principal, method, reason, created, expires))
        payload = {"approval_id": aid, "agenda_id": agenda_id, "goal_sha256": live_hash, "action": action,
                   "risk": risk, "approved_by": by, "approver_principal": principal, "method": method,
                   "reason": reason, "created": created, "expires": expires}
        if longer_reason:
            payload["longer_expiry_reason"] = longer_reason
        lequtis._append_event(conn, "approval.recorded", payload)
        if g["status"] == "awaiting_approval":
            conn.execute("UPDATE agenda SET status='open', updated=? WHERE id=? AND status='awaiting_approval'",
                         (created, agenda_id))
        conn.execute("COMMIT")
        conn.execute("DETACH DATABASE appr")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.DatabaseError:
            pass
        conn.close()
        raise
    conn.close()
    lequtis._sync_anchor()
    return {"approval_id": aid, "agenda_id": agenda_id, "goal_sha256": live_hash, "action": action, "risk": risk,
            "approver_principal": principal, "approved_by": by, "created": created, "expires": expires}


def _outbox_approval_ok(db: sqlite3.Connection, row) -> bool:
    """True when an execution carries a consumed, chained approval for the row's agenda_id
    and goal_sha256: a chained approval.consumed names an approval_id that has a chained
    approval.recorded with the same agenda_id and goal_sha256, and an executions row carries
    that approval_id for the same agenda_id."""
    recorded = lequtis._recorded_approvals(db)
    execs = db.execute("SELECT id, approval_id FROM executions WHERE agenda_id=? AND approval_id IS NOT NULL",
                       (row["agenda_id"],)).fetchall()
    carried = {e["approval_id"]: e["id"] for e in execs}
    for r in db.execute("SELECT payload FROM events WHERE event_type='approval.consumed' ORDER BY seq").fetchall():
        p = json.loads(r["payload"])
        aid = p.get("approval_id")
        if aid not in carried or p.get("agenda_id") != row["agenda_id"]:
            continue
        rec = recorded.get(aid)
        if rec is None or rec.get("agenda_id") != row["agenda_id"]:
            continue
        if rec.get("goal_sha256") != row["goal_sha256"]:
            continue
        return True
    return False


def deliver(outbox_id: str) -> dict:
    """System 8b: operator-run delivery of one outbox row. Returns {ok, reason?}."""
    try:
        return _deliver(outbox_id)
    except Exception as e:  # never a traceback on the CLI
        return {"ok": False, "reason": "error", "error": type(e).__name__}


def _deliver(outbox_id: str) -> dict:
    lequtis.init()
    with lequtis.connect() as db:
        row = db.execute("SELECT * FROM outbox WHERE id=?", (outbox_id,)).fetchone()
        if row is None:
            return {"ok": False, "reason": "unknown_outbox_row"}
        if row["state"] == "delivered":
            return {"ok": False, "reason": "already_delivered"}
        if not _outbox_approval_ok(db, row):
            return {"ok": False, "reason": "no_approval"}
        if lequtis.OUTBOX_ADAPTERS.get(row["action"]) is None:
            return {"ok": False, "reason": "no_adapter"}
    # FINDING S8b-1, second half (Oracle's staggered race): the guarded claim alone is not
    # enough, because while the winner is inside the adapter call the row is already
    # attempt_recorded and the provider ledger is still empty, so a second deliver would
    # win the resend claim. A per-row non-blocking exclusive file lock, held for the whole
    # send, closes that window: a concurrent deliver on the same row gets already_in_progress
    # and never calls the adapter. The OS releases the lock if the holder dies; the
    # attempt_recorded row and the provider ledger remain the durable record.
    locks = lequtis.state_dir() / "outbox_locks"
    locks.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(locks, 0o700)
    except OSError:
        pass
    lock_path = locks / (hashlib.sha256(outbox_id.encode()).hexdigest()[:32] + ".lock")
    lock_fd = os.open(str(lock_path), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"ok": False, "reason": "already_in_progress", "outbox_id": outbox_id}
        try:
            return _deliver_locked(outbox_id)
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)


def _deliver_locked(outbox_id: str) -> dict:
    # Re-read under the per-row lock: a previous holder may have finished the send.
    with lequtis.connect() as db:
        row = db.execute("SELECT * FROM outbox WHERE id=?", (outbox_id,)).fetchone()
        if row is None:
            return {"ok": False, "reason": "unknown_outbox_row"}
        if row["state"] == "delivered":
            return {"ok": False, "reason": "already_delivered"}
        adapter = lequtis.OUTBOX_ADAPTERS.get(row["action"])
        if adapter is None:
            return {"ok": False, "reason": "no_adapter"}
        key, payload = row["idempotency_key"], row["payload"]
        state, seen_attempts = row["state"], row["attempts"]

    def _current_state() -> str | None:
        with lequtis.connect() as db:
            r = db.execute("SELECT state FROM outbox WHERE id=?", (outbox_id,)).fetchone()
            return r["state"] if r is not None else None

    def _lost_claim() -> dict:
        # FINDING S8b-1 (Q r2 ruling): another deliver won the atomic claim. This caller must
        # NOT call the adapter. If the winner has already finished the row is delivered;
        # otherwise the send is in progress and the caller refuses with already_in_progress.
        st = _current_state()
        if st == "delivered":
            return {"ok": False, "reason": "already_delivered", "outbox_id": outbox_id}
        return {"ok": False, "reason": "already_in_progress", "outbox_id": outbox_id}

    def _commit_delivery(receipt: dict, from_attempt: bool) -> dict:
        ts = lequtis.now()
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute("SELECT state FROM outbox WHERE id=?", (outbox_id,)).fetchone()
            if cur is None or cur["state"] == "delivered":
                db.execute("ROLLBACK")
                return {"ok": False, "reason": "already_delivered"}
            db.execute("UPDATE outbox SET state='delivered', delivered_at=?, receipt=? WHERE id=?",
                       (ts, lequtis.canonical(receipt), outbox_id))
            lequtis._append_event(db, "outbox.delivered", {"outbox_id": outbox_id, "agenda_id": row["agenda_id"],
                                                           "idempotency_key": key, "receipt": receipt})
            db.execute("COMMIT")
        lequtis._sync_anchor()
        out = {"ok": True, "outbox_id": outbox_id, "idempotency_key": key, "receipt": receipt}
        if from_attempt:
            out["reconciled"] = True
        return out

    def _call_adapter() -> tuple[dict | None, dict | None]:
        """Call the adapter once. Returns (receipt, None) or (None, refusal)."""
        try:
            receipt = adapter(key, payload)
        except Exception:  # the adapter failed; the row stays attempt_recorded
            return None, {"ok": False, "reason": "adapter_failed", "outbox_id": outbox_id}
        if (not isinstance(receipt, dict) or not isinstance(receipt.get("receipt_id"), str)
                or receipt.get("idempotency_key") != key):
            return None, {"ok": False, "reason": "adapter_bad_receipt", "outbox_id": outbox_id}
        clean = {"receipt_id": receipt["receipt_id"], "idempotency_key": key, "ts": receipt.get("ts")}
        return clean, None

    def _claim(expected: str, expected_attempts: int | None) -> bool:
        """FINDING S8b-1: the transition to attempt_recorded is an atomic claim under
        BEGIN IMMEDIATE. Only the caller whose guarded UPDATE changed exactly one row may
        call the adapter; every other concurrent caller loses the claim."""
        with lequtis.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if expected_attempts is None:
                cur = db.execute("UPDATE outbox SET state='attempt_recorded', attempts=attempts+1 "
                                 "WHERE id=? AND state=?", (outbox_id, expected))
            else:
                cur = db.execute("UPDATE outbox SET state='attempt_recorded', attempts=attempts+1 "
                                 "WHERE id=? AND state=? AND attempts=?", (outbox_id, expected, expected_attempts))
            won = cur.rowcount == 1
            db.execute("COMMIT")
        return won

    if state == "pending":
        if not _claim("pending", None):
            return _lost_claim()
        receipt, refusal = _call_adapter()
        if refusal is not None:
            return refusal
        return _commit_delivery(receipt, from_attempt=False)

    if state == "attempt_recorded":
        entries = lequtis._provider_ledger_entries()
        if entries is None:
            return {"ok": False, "reason": "delivery_in_doubt", "outbox_id": outbox_id}
        hits = [e for e in entries if e.get("idempotency_key") == key]
        if hits:
            e = hits[0]
            if e.get("payload_sha256") != hashlib.sha256(payload.encode()).hexdigest():
                return {"ok": False, "reason": "delivery_in_doubt", "outbox_id": outbox_id}
            receipt = {"receipt_id": e["receipt_id"], "idempotency_key": key, "ts": e.get("ts")}
            return _commit_delivery(receipt, from_attempt=True)
        # The provider's ledger clearly has no entry: nothing was sent. Resend once, same key,
        # guarded on the attempt count that was read so two racers cannot both resend.
        if not _claim("attempt_recorded", seen_attempts):
            return _lost_claim()
        receipt, refusal = _call_adapter()
        if refusal is not None:
            return refusal
        return _commit_delivery(receipt, from_attempt=False)

    return {"ok": False, "reason": "unknown_outbox_row"}


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "deliver":
        if len(argv) != 3:
            print("usage: operator_tool.py deliver <outbox_id>", file=sys.stderr)
            return 2
        out = deliver(argv[2])
        print(json.dumps(out, indent=2))
        return 0 if out.get("ok") else 1
    if cmd == "approve":
        p = argparse.ArgumentParser(prog="operator_tool.py approve")
        p.add_argument("agenda_id")
        p.add_argument("--reason", required=True)
        p.add_argument("--hours", type=float, default=None)
        p.add_argument("--longer-reason", default=None)
        p.add_argument("--by", default=None)
        a = p.parse_args(argv[2:])
        out = record_approval(a.agenda_id, a.reason, by=a.by, hours=a.hours, longer_reason=a.longer_reason)
        print(json.dumps(out, indent=2))
        return 0
    print("usage: operator_tool.py approve <agenda_id> --reason <text> [--hours N] [--longer-reason <text>] [--by <name>] | deliver <outbox_id>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
