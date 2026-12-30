"""Human approval step for canonical intake records (#30 follow-up).

An intake written by an agent sits at ``awaiting_approval``. Only a human
decision moves it on: ``approved`` or ``rejected``. This module records that
decision as one hash-chained ``canonical.approved`` / ``canonical.rejected``
event and updates the bound task and agenda rows in the same transaction.

Rules:
- Reuses canonical_write's database open, schema check, chain verification,
  id derivation and intake binding check; nothing is re-implemented.
- Exactly one decision per intake. The decision event id is derived from the
  intake scope, so a second decision cannot be inserted even under a race.
- Unknown keys, and records already approved or rejected, are refused.
- No execution happens here: approval authorises, it does not run anything.
- Who decided and the authorising reference are supplied by the trusted caller
  (root CLI or the Hermes gateway sender check), never by a model tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

CORE = Path(__file__).resolve().parent
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))

import canonical_write as W  # noqa: E402
import lequtis as L  # noqa: E402

PENDING = "awaiting_approval"
DECISIONS = {"approved": "canonical.approved", "rejected": "canonical.rejected"}
CHANNELS = {"cli", "gateway-command"}
REF = re.compile(r"^[\x21-\x7e][\x20-\x7e]{0,199}$")  # printable ASCII, 1..200


def _decision_event_id(ids: dict[str, str]) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "lequtis:intake:" + ids["key"] + ":decision"))


def _check(name: str, value: Any, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(name + "_invalid")
    return value


def decide(principal: str, key: str, decision: str, *, by: str, authorized_by: str,
           channel: str, sender: str | None = None, reason: str | None = None) -> dict[str, Any]:
    _check("principal", principal, W.KEY)
    _check("idempotency_key", key, W.KEY)
    _check("by", by, W.KEY)
    _check("authorized_by", authorized_by, REF)
    if decision not in DECISIONS:
        raise ValueError("decision_invalid")
    if channel not in CHANNELS:
        raise ValueError("channel_invalid")
    if sender is not None:
        _check("sender", sender, REF)
    if reason is not None:
        _check("reason", reason, REF)
    ids = W._ids(principal, key)
    db = W._open()
    try:
        db.execute("BEGIN IMMEDIATE")
        W._schema(db)
        W._verify_chain(db)
        found = W._existing(db, ids)
        if found is None:
            db.rollback()
            return {"ok": False, "changed": False, "reason": "intake_not_found", "idempotency_key": key}
        prior = db.execute("SELECT seq,event_type,payload,event_hash FROM events WHERE event_id=?",
                           (_decision_event_id(ids),)).fetchone()
        status = found["task"]["status"]
        if prior is not None or status != PENDING:
            db.rollback()
            current = status if prior is None else json.loads(prior["payload"])["decision"]
            return {"ok": False, "changed": False, "reason": "already_" + current,
                    "idempotency_key": key, "status": current,
                    "decision_event_seq": prior["seq"] if prior else None}
        ts = L.now()
        for table, row_id in (("tasks", ids["task_id"]), ("agenda", ids["agenda_id"])):
            cur = db.execute(f"UPDATE {table} SET status=?, updated=? WHERE id=? AND status=?",
                             (decision, ts, row_id, PENDING))
            if cur.rowcount != 1:
                raise ValueError("canonical_state_changed_concurrently")
        payload = W._json({
            "principal": principal, "idempotency_key": key, "scope_key": ids["key"],
            "task_id": ids["task_id"], "agenda_id": ids["agenda_id"],
            "intake_event_id": ids["event_id"], "intake_event_hash": found["event"]["event_hash"],
            "request_hash": found["request_hash"], "decision": decision,
            "from_status": PENDING, "to_status": decision,
            "decided_by": by, "authorized_by": authorized_by, "channel": channel,
            "sender": sender, "reason": reason, "decided_at": ts,
        })
        tip = db.execute("SELECT event_hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        previous = tip[0] if tip else "GENESIS"
        event_type = DECISIONS[decision]
        event_hash = hashlib.sha256((previous + "|" + ts + "|" + event_type + "|" + payload).encode()).hexdigest()
        db.execute("INSERT INTO events(event_id,ts,event_type,payload,previous_hash,event_hash) VALUES (?,?,?,?,?,?)",
                   (_decision_event_id(ids), ts, event_type, payload, previous, event_hash))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
    # Independent read-back on a fresh connection.
    back = W.read_intake(principal, key)
    return {"ok": back["task"]["status"] == decision and back["agenda"]["status"] == decision,
            "changed": True, "status": back["task"]["status"], "idempotency_key": key,
            "event_type": event_type, "event_hash": event_hash, "decided_by": by,
            "authorized_by": authorized_by, "channel": channel, "decided_at": ts}


def pending(principal: str) -> list[dict[str, Any]]:
    db = W._open()
    try:
        db.execute("PRAGMA query_only=ON")
        out = []
        for ev in db.execute("SELECT seq,ts,payload FROM events WHERE event_type='canonical.intake' ORDER BY seq"):
            p = json.loads(ev["payload"])
            if p.get("principal") != principal:
                continue
            t = db.execute("SELECT status,title FROM tasks WHERE id=?", (p["ids"]["task_id"],)).fetchone()
            if t is not None and t["status"] == PENDING:
                out.append({"idempotency_key": p["request"]["idempotency_key"], "title": t["title"][:80],
                            "intake_seq": ev["seq"], "ts": ev["ts"]})
        return out
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lequtis-approve",
                                 description="Approve or reject a LeQutis canonical intake record.")
    ap.add_argument("key", nargs="?", help="idempotency_key of the intake record")
    ap.add_argument("--by", help="who decided, e.g. precious or alan")
    ap.add_argument("--authorized-by", help="reference to Alan's own instruction, e.g. t218u")
    ap.add_argument("--reject", action="store_true", help="reject instead of approve")
    ap.add_argument("--reason")
    ap.add_argument("--principal", default=os.environ.get("LEQUTIS_WRITE_PRINCIPAL", "hermes-vps"))
    ap.add_argument("--channel", default="cli", choices=sorted(CHANNELS))
    ap.add_argument("--sender")
    ap.add_argument("--list", action="store_true", help="list records awaiting approval")
    a = ap.parse_args(argv)
    try:
        if a.list:
            print(json.dumps({"ok": True, "pending": pending(a.principal)}, indent=1))
            return 0
        if not (a.key and a.by and a.authorized_by):
            ap.error("key, --by and --authorized-by are required")
        res = decide(a.principal, a.key, "rejected" if a.reject else "approved", by=a.by,
                     authorized_by=a.authorized_by, channel=a.channel, sender=a.sender, reason=a.reason)
    except ValueError as exc:
        res = {"ok": False, "changed": False, "reason": str(exc)}
    print(json.dumps(res, sort_keys=True))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
