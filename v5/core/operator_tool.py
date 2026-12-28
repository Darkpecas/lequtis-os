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

CLI:
  python3 core/operator_tool.py approve <agenda_id> --reason <text>
          [--hours N] [--longer-reason <text>] [--by <name>]
"""
from __future__ import annotations

import argparse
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


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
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
    print("usage: operator_tool.py approve <agenda_id> --reason <text> [--hours N] [--longer-reason <text>] [--by <name>]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
