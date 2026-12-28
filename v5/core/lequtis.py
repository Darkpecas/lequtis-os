#!/usr/bin/env python3
"""LeQutis v5.6 skeleton: one spine, one chain, crash-consistent audit, senses and actions,
and an approval gate for anything not declared green.

GOAL -> TASK -> EXECUTION -> STATE -> AUDIT in a single code path (run_once).
Stdlib only. SQLite, hash-chained event ledger with an out-of-database anchor,
and a separate-process verifier that checks a sealed criterion.

Systems so far:
  v5.1  staging memory, sealed criterion, parked goals, chain anchor, read-only status
  v5.2  verifier stdout cross-checked against the verifier's own observation row
  v5.3  recovery: state and events commit in one transaction; the anchor file is
        written after commit and lag is reported as `anchor_behind`, not tampering;
        `reanchor` heals only from a valid prefix; `recover` closes runs whose worker
        process is dead. See THREAT_MODEL.md for what this does and does not defend.
  v5.4  red-team fixes: reanchor advancing past the anchored prefix needs a recorded
        operator decision; liveness checks pid start time against pid reuse; a goal
        whose worker dies is recovered and, after MAX_ATTEMPTS failed attempts, parked.
  v5.4.2 attempt cap counts every failed attempt (crashed, rejected, other), not only
        crashes, so a goal whose verification keeps failing is parked too.
  v5.5  system 3, senses and actions: every action is a registry entry with parse, act
        and accept; `remember: <text>` (memory_equals), `note <label>: <text>`
        (note_equals, a labelled note), `recall: <text>` (memory_present, a read-only
        sense over persisted memory). External verbs (send, buy, call, post, delete,
        ...) are refused by parse with unsupported_action before any act, until the
        approval gate exists (system 4). Any failed attempt counts towards
        MAX_ATTEMPTS, after which the goal is parked.
  v5.5.1 a 5.4 state dir is migrated by a recorded no-op (schema shape identical) and a
        chained schema.migrated event, instead of being refused on the revision string.
  v5.6  system 4, approval gate (DESIGN.md section 4): every registered action declares a
        risk at registration (green, amber or red); an amber or red goal with no valid
        approval is set to awaiting_approval, writes no task and no execution, and the
        queue moves on. An approval lives in its own operator-owned store, is bound to one
        goal by goal_sha256, expires (amber 24 h, red 1 h), is consumed by exactly one
        execution, and is only valid when the approver principal differs from the worker's
        recorded principal. Approvals are written only by core/operator_tool.py.
  v5.7a system 8a, backup and restore (DESIGN.md section 5.3): `backup --to <dir>` copies the
        database with SQLite's online backup API, copies anchor.json and writes manifest.json,
        then verifies the copy against its own anchor; `restore --from <dir> --to <newdir>`
        validates the backup, restores into a new directory and verifies it there. Neither
        command appends an event to the live chain. See docs/system8a_notes.md.
  v5.7b system 8b, outbox (DESIGN.md sections 5.5 and 5.5a): the only path by which anything
        leaves the machine, at-most-once with a recorded gap. An approved external action
        (ACTIONS[name] with "external": True) writes one outbox row `pending` at claim, in
        the same transaction as approval.consumed; run_once never calls an adapter. An
        operator-run deliver (core/operator_tool.py) records an attempt, calls the one
        registered adapter (OUTBOX_ADAPTERS[name]), and records the provider's receipt and
        outbox.delivered; a row still pending at the next approved external claim or at
        review.closed is reported as outbox.gap and never auto-resent. verify reads the
        provider's signed ledger (LEQUTIS_PROVIDER_LEDGER, LEQUTIS_PROVIDER_KEY_FILE), never
        the outbox. See docs/system8b_notes.md.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import pwd
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

SCHEMA_REVISION = "lequtis-os-kernel-5.7"
RISKS = ("green", "amber", "red")
EXPIRY_SECONDS = {"amber": 24 * 3600, "red": 3600}
GENESIS = "0" * 64
EVIDENCE_LABEL = "LOCAL PROOF, NOT LIVE VPS VERIFIED"
MAX_ATTEMPTS = 3  # failed attempts of any kind (crashed, rejected, unsupported, error) before a goal is parked
HERE = Path(__file__).resolve().parent
VERIFIER = HERE / "verifier_main.py"

# Verbs that would touch the world outside the state directory. No action may be
# registered for one of these until the approval gate (system 4) exists; a goal
# starting with one is refused by parse, before any act, and parked (DESIGN.md A5).
EXTERNAL_VERBS = frozenset({
    "send", "email", "mail", "message", "text", "reply", "forward", "invite", "notify",
    "buy", "purchase", "order", "pay", "spend", "transfer", "wire", "refund", "subscribe",
    "unsubscribe", "cancel", "book", "sell",
    "call", "phone", "ring",
    "post", "publish", "tweet", "share", "upload", "deploy", "submit", "apply", "sign",
    "delete", "remove", "drop", "erase", "wipe",
    "fetch", "download", "visit", "open", "click",
    "run", "execute", "shell", "curl", "wget", "ssh", "scp", "install",
})


def state_dir() -> Path:
    root = os.environ.get("LEQUTIS_STATE") or str(Path.home() / ".lequtis")
    return Path(root)


def db_path() -> Path:
    return state_dir() / "lequtis.db"


def anchor_path() -> Path:
    return state_dir() / "anchor.json"


def artifact_root() -> Path:
    return state_dir() / "artifacts"


def approvals_path() -> Path:
    """The operator-owned approvals store. Its own SQLite file, never created by init."""
    root = os.environ.get("LEQUTIS_APPROVALS")
    return Path(root) if root else state_dir() / "approvals.db"


def os_principal() -> str:
    """The OS user this process runs as, read from the OS, never from a CLI argument."""
    uid = os.getuid()
    try:
        name = pwd.getpwuid(uid).pw_name
    except KeyError:
        name = str(uid)
    return f"uid:{uid}:{name}"


def _goal_sha256(agenda_id: str, title: str, action: str, risk: str, accept: dict) -> str:
    """Binding hash of one goal: its id, title, action, risk and criterion, fixed at creation."""
    return hashlib.sha256(canonical({"agenda_id": agenda_id, "title": title, "action": action,
                                     "risk": risk, "accept": accept}).encode()).hexdigest()


def _approvals_ro() -> sqlite3.Connection | None:
    """Open the approvals store read-only. None when it does not exist (fail closed: no approval)."""
    p = approvals_path()
    if not p.is_file():
        return None
    conn = sqlite3.connect(f"file:{quote(str(p))}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def seal(accept: dict) -> str:
    return hashlib.sha256(canonical(accept).encode()).hexdigest()


def connect() -> sqlite3.Connection:
    state_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path()), isolation_level=None, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS identity (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agenda (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL,
    idempotency_key TEXT UNIQUE, created TEXT NOT NULL, updated TEXT NOT NULL,
    risk TEXT NOT NULL, action TEXT NOT NULL, goal_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, agenda_id TEXT NOT NULL REFERENCES agenda(id),
    idempotency_key TEXT UNIQUE NOT NULL, title TEXT NOT NULL, action TEXT NOT NULL,
    status TEXT NOT NULL, payload TEXT NOT NULL, result TEXT, error TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
    agenda_id TEXT NOT NULL REFERENCES agenda(id), correlation_id TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL, artifact_relpath TEXT, verifier_challenge TEXT,
    criterion_sha256 TEXT, worker_pid INTEGER, worker_start TEXT, worker_principal TEXT,
    approval_id TEXT, verdict TEXT, reason TEXT, started TEXT NOT NULL, finished TEXT);
CREATE TABLE IF NOT EXISTS memory_staging (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
    kind TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS verifier_observations (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, correlation_id TEXT,
    artifact_sha256 TEXT, verdict TEXT NOT NULL, reason TEXT NOT NULL,
    verifier_pid INTEGER NOT NULL, worker_self_report_consulted INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, kind TEXT NOT NULL,
    content TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active', superseded_by TEXT, content_sha256 TEXT);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
    ts TEXT NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL,
    previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL);
"""

# System 8b: the outbox. Additive on 5.7 (no revision bump): a 5.7 state dir created before
# system 8b lacks only this table and is recognised by _shape_matches against
# SCHEMA.replace(OUTBOX_TABLE, "") in init(); CREATE TABLE IF NOT EXISTS then adds it.
OUTBOX_TABLE = """CREATE TABLE IF NOT EXISTS outbox (
    id TEXT PRIMARY KEY, agenda_id TEXT NOT NULL, goal_sha256 TEXT NOT NULL,
    action TEXT NOT NULL, payload TEXT NOT NULL, idempotency_key TEXT NOT NULL,
    state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL,
    delivered_at TEXT, receipt TEXT);
"""
SCHEMA = SCHEMA + OUTBOX_TABLE

# The schema as it stood at lequtis-os-kernel-5.6 (system 4/5): the 5.7 shape without the
# memory lifecycle columns. Kept so a state dir labelled 5.6 can be recognised and carried
# forward by the additive 5.6 -> 5.7 migration.
SCHEMA_56 = """
CREATE TABLE IF NOT EXISTS identity (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agenda (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL,
    idempotency_key TEXT UNIQUE, created TEXT NOT NULL, updated TEXT NOT NULL,
    risk TEXT NOT NULL, action TEXT NOT NULL, goal_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, agenda_id TEXT NOT NULL REFERENCES agenda(id),
    idempotency_key TEXT UNIQUE NOT NULL, title TEXT NOT NULL, action TEXT NOT NULL,
    status TEXT NOT NULL, payload TEXT NOT NULL, result TEXT, error TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
    agenda_id TEXT NOT NULL REFERENCES agenda(id), correlation_id TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL, artifact_relpath TEXT, verifier_challenge TEXT,
    criterion_sha256 TEXT, worker_pid INTEGER, worker_start TEXT, worker_principal TEXT,
    approval_id TEXT, verdict TEXT, reason TEXT, started TEXT NOT NULL, finished TEXT);
CREATE TABLE IF NOT EXISTS memory_staging (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
    kind TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS verifier_observations (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, correlation_id TEXT,
    artifact_sha256 TEXT, verdict TEXT NOT NULL, reason TEXT NOT NULL,
    verifier_pid INTEGER NOT NULL, worker_self_report_consulted INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, kind TEXT NOT NULL,
    content TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
    ts TEXT NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL,
    previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL);
"""

# The schema as it stood at lequtis-os-kernel-5.5 (identical to 5.4). Kept so a state dir
# labelled 5.4 or 5.5 can be recognised and carried forward by a recorded migration.
SCHEMA_55 = """
CREATE TABLE IF NOT EXISTS identity (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agenda (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL,
    idempotency_key TEXT UNIQUE, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, agenda_id TEXT NOT NULL REFERENCES agenda(id),
    idempotency_key TEXT UNIQUE NOT NULL, title TEXT NOT NULL, action TEXT NOT NULL,
    status TEXT NOT NULL, payload TEXT NOT NULL, result TEXT, error TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id),
    agenda_id TEXT NOT NULL REFERENCES agenda(id), correlation_id TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL, artifact_relpath TEXT, verifier_challenge TEXT,
    criterion_sha256 TEXT, worker_pid INTEGER, worker_start TEXT, verdict TEXT, reason TEXT,
    started TEXT NOT NULL, finished TEXT);
CREATE TABLE IF NOT EXISTS memory_staging (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
    kind TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS verifier_observations (
    id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, correlation_id TEXT,
    artifact_sha256 TEXT, verdict TEXT NOT NULL, reason TEXT NOT NULL,
    verifier_pid INTEGER NOT NULL, worker_self_report_consulted INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, kind TEXT NOT NULL,
    content TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
    ts TEXT NOT NULL, event_type TEXT NOT NULL, payload TEXT NOT NULL,
    previous_hash TEXT NOT NULL, event_hash TEXT NOT NULL);
"""


def anchor_key_path() -> Path | None:
    """Operator-held anchor key file (system 5). Never read by the worker unless the
    operator sets LEQUTIS_ANCHOR_KEY_FILE; it must sit outside the state directory."""
    value = os.environ.get("LEQUTIS_ANCHOR_KEY_FILE")
    return Path(value) if value else None


def _anchor_key() -> bytes | None:
    """The anchor key bytes, or None when signing is not configured. Refuses (SystemExit)
    a key path inside the state directory, a missing key file or an empty key."""
    p = anchor_key_path()
    if p is None:
        return None
    try:
        p.resolve().relative_to(state_dir().resolve())
        raise SystemExit("anchor guard: the key file path is inside the state directory; refused")
    except ValueError:
        pass
    if not p.is_file():
        raise SystemExit(f"anchor guard: key file not found ({p.name}); refused")
    data = p.read_bytes().strip()
    if not data:
        raise SystemExit("anchor guard: key file is empty; refused")
    return data


def _anchor_mac(key: bytes, events, tip) -> str:
    body = canonical({"events": events, "tip": tip}).encode()
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def _signing_state() -> str | None:
    """Recorded signing state from the identity table ('on', 'off') or None if never recorded."""
    if not db_path().exists():
        return None
    try:
        with connect() as db:
            row = db.execute("SELECT value FROM identity WHERE key='anchor_signing'").fetchone()
        return row["value"] if row else None
    except sqlite3.Error:
        return None


def _operator_signing_off(rows) -> bool:
    """True when the chain holds an anchor.signing event written by the operator path
    (signing 'off', operator flag true, method operator-cli, non-blank reason)."""
    for r in rows:
        if r["event_type"] == "anchor.signing":
            p = json.loads(r["payload"])
            if (p.get("signing") == "off" and p.get("operator") is True
                    and p.get("method") == "operator-cli" and str(p.get("operator_reason") or "").strip()):
                return True
    return False


def _anchor_auth_with(anchor: dict, rows, key_configured: bool, key: bytes | None,
                      state: str | None) -> tuple[str | None, bool]:
    """(reason, authenticated) for an anchor document, given the key material and the
    recorded signing state of the database it belongs to. Shared by verify_chain (live
    state) and _snapshot_verify (a backup or restored copy read from its own files)."""
    if key_configured:
        if key is None:
            return "anchor_unauthenticated", False
        mac = anchor.get("mac")
        if not (isinstance(mac, str) and len(mac) == 64 and all(c in "0123456789abcdef" for c in mac)):
            return "anchor_unauthenticated", False
        if not hmac.compare_digest(mac, _anchor_mac(key, anchor.get("events"), anchor.get("tip"))):
            return "anchor_mac_mismatch", False
        return None, True
    if "mac" in anchor:
        return "anchor_unauthenticated", False
    chain_off = rows is not None and _operator_signing_off(rows)
    if chain_off:
        if state != "off":
            return "anchor_unauthenticated", False  # chain says off, row disagrees
        return None, False
    if state in ("on", "off"):
        return "anchor_unauthenticated", False  # row claims signed or off; chain has no operator off event
    return None, False


def _anchor_auth(anchor: dict, rows=None) -> tuple[str | None, bool]:
    """(reason, authenticated) for a read anchor. None reason means acceptable.
    The key is the authority (Q ruling 28 Dec 18:07 UTC, Oracle finding): whenever a key
    file is configured the anchor must carry a valid mac, whatever the identity row says,
    so flipping anchor_signing to 'off' in SQLite and stripping the mac is not a bypass.
    Without a key, a signed anchor or a state dir recorded as signing is
    anchor_unauthenticated; signing 'off' is honoured only when the chain holds a genuine
    anchor.signing event from the operator path AND the identity row agrees with the chain.
    Any disagreement between the row and the chain is anchor_unauthenticated."""
    if anchor_key_path() is not None:
        try:
            k = _anchor_key()
        except SystemExit:
            return "anchor_unauthenticated", False
        return _anchor_auth_with(anchor, rows, True, k, None)
    return _anchor_auth_with(anchor, rows, False, None, _signing_state())


def _write_anchor(count: int, tip: str, db=None) -> None:
    doc = {"events": count, "tip": tip}
    signed = False
    if anchor_key_path() is not None:
        # The key is the authority: while it is configured the anchor is always signed,
        # whatever the identity row says (a DB-only writer must not be able to drop the mac).
        k = _anchor_key()  # SystemExit when the key path is inside the state dir or missing
        doc["mac"] = _anchor_mac(k, count, tip)
        signed = True
    # Per-pid, exclusively created temp file so concurrent writers cannot clobber each other.
    tmp = anchor_path().with_name(f"anchor.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, anchor_path())
    finally:
        if tmp.exists():
            tmp.unlink()
    if signed:
        if db is not None:
            # r2 (S7-3): called inside the caller's open write transaction; the identity row
            # commits or rolls back with it.
            db.execute("INSERT OR REPLACE INTO identity(key,value) VALUES('anchor_signing','on')")
        else:
            with connect() as conn:
                conn.execute("INSERT OR REPLACE INTO identity(key,value) VALUES('anchor_signing','on')")


def _read_anchor() -> dict | None:
    try:
        return json.loads(anchor_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _sync_anchor() -> None:
    """Write the anchor to match the committed chain. Called only after our own commit."""
    with connect() as db:
        row = db.execute("SELECT event_hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    _write_anchor(count, row["event_hash"] if row else GENESIS)


def _migrate_54_noop() -> None:
    """Recorded no-op migration for a 5.4-labelled state dir whose schema shape has not moved.
    Two cases: the true 5.4 shape (same as 5.5) is carried to 5.5 and then on to 5.6 by the
    additive step; a 5.4 label on a database that already has the current 5.6 shape is carried
    straight to 5.6 as one no-op. A migration must never bless a chain: it verifies against the
    existing anchor first and refuses, leaving revision, chain and anchor untouched, unless the
    chain reproduces it."""
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" not in names:
            return
        rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
        if not (rev and rev["value"] == "lequtis-os-kernel-5.4"):
            return
        from_rev = rev["value"]
        if _shape_matches(db, SCHEMA_55):
            to_rev = "lequtis-os-kernel-5.5"
        elif _shape_matches(db, SCHEMA_56):
            to_rev = "lequtis-os-kernel-5.6"
        elif _shape_matches(db, SCHEMA):
            to_rev = SCHEMA_REVISION
        else:
            return  # not a shape we know: the guard in init() refuses it
    check = verify_chain()
    if not check.get("ok"):
        raise SystemExit(
            f"schema guard: migration refused, {check.get('reason')} "
            f"(events {check.get('events')}, anchor_events {check.get('anchor_events')}); "
            "the chain does not reproduce the existing anchor. Investigate first: "
            "'reanchor --operator' only heals a lagging anchor, never a truncated, edited or tampered chain")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _append_event(db, "schema.migrated", {"from": from_rev, "to": to_rev,
                                              "kind": "no-op", "schema_shape": "identical"})
        db.execute("UPDATE identity SET value=? WHERE key='schema_revision'", (to_rev,))
        db.execute("COMMIT")
    _sync_anchor()


def _migrate_55_additive() -> None:
    """Additive migration 5.5 -> 5.6 (system 4): agenda gains risk, action, goal_sha256 and
    executions gains worker_principal. Verifies the chain against the existing anchor first
    and refuses untouched otherwise. Existing goals are backfilled from their title with the
    action and risk their registry entry declares today; an action no longer registered is
    recorded as amber (fail closed). One chained schema.migrated event, kind additive."""
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" not in names:
            return
        rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
        if not (rev and rev["value"] == "lequtis-os-kernel-5.5"):
            return
        if not _shape_matches(db, SCHEMA_55):
            raise SystemExit("schema guard: database is lequtis-os-kernel-5.5 but its shape is not the 5.5 schema; refusing to migrate")
    check = verify_chain()
    if not check.get("ok"):
        raise SystemExit(
            f"schema guard: migration refused, {check.get('reason')} "
            f"(events {check.get('events')}, anchor_events {check.get('anchor_events')}); "
            "the chain does not reproduce the existing anchor. Investigate first: "
            "'reanchor --operator' only heals a lagging anchor, never a truncated, edited or tampered chain")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        cols = {r["name"] for r in db.execute("PRAGMA table_info(agenda)")}
        for col in ("risk", "action", "goal_sha256"):
            if col not in cols:
                db.execute(f"ALTER TABLE agenda ADD COLUMN {col} TEXT")
        ecols = {r["name"] for r in db.execute("PRAGMA table_info(executions)")}
        if "worker_principal" not in ecols:
            db.execute("ALTER TABLE executions ADD COLUMN worker_principal TEXT")
        if "approval_id" not in ecols:
            db.execute("ALTER TABLE executions ADD COLUMN approval_id TEXT")
        for row in db.execute("SELECT * FROM agenda WHERE goal_sha256 IS NULL OR risk IS NULL OR action IS NULL").fetchall():
            action, args = _parse_action(row["title"])
            spec = ACTIONS.get(action)
            risk = action_risk(action) or "amber"
            accept = spec["accept"](args) if spec else {"type": "unsupported"}
            gsha = _goal_sha256(row["id"], row["title"], action, risk, accept)
            db.execute("UPDATE agenda SET risk=?, action=?, goal_sha256=? WHERE id=?", (risk, action, gsha, row["id"]))
        _append_event(db, "schema.migrated", {"from": "lequtis-os-kernel-5.5", "to": "lequtis-os-kernel-5.6",
                                              "kind": "additive",
                                              "added": ["agenda.risk", "agenda.action", "agenda.goal_sha256",
                                                        "executions.worker_principal", "executions.approval_id"]})
        db.execute("UPDATE identity SET value='lequtis-os-kernel-5.6' WHERE key='schema_revision'")
        db.execute("COMMIT")
    _sync_anchor()


def _migrate_56_additive() -> None:
    """Additive migration 5.6 -> 5.7 (system 6, memory): memory gains status (active by
    default), superseded_by and content_sha256. Verifies the chain against the existing anchor
    first and refuses untouched otherwise. Existing rows are backfilled active with the hash
    of their stored content (they predate the memory.* events, so verify accepts them as
    backfilled active rows). One chained schema.migrated event, kind additive."""
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" not in names:
            return
        rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
        if not (rev and rev["value"] == "lequtis-os-kernel-5.6"):
            return
        if not _shape_matches(db, SCHEMA_56):
            raise SystemExit("schema guard: database is lequtis-os-kernel-5.6 but its shape is not the 5.6 schema; refusing to migrate")
    check = verify_chain()
    if not check.get("ok"):
        raise SystemExit(
            f"schema guard: migration refused, {check.get('reason')} "
            f"(events {check.get('events')}, anchor_events {check.get('anchor_events')}); "
            "the chain does not reproduce the existing anchor. Investigate first: "
            "'reanchor --operator' only heals a lagging anchor, never a truncated, edited or tampered chain")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        cols = {r["name"] for r in db.execute("PRAGMA table_info(memory)")}
        if "status" not in cols:
            db.execute("ALTER TABLE memory ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        if "superseded_by" not in cols:
            db.execute("ALTER TABLE memory ADD COLUMN superseded_by TEXT")
        if "content_sha256" not in cols:
            db.execute("ALTER TABLE memory ADD COLUMN content_sha256 TEXT")
        db.execute("UPDATE memory SET status='active' WHERE status IS NULL OR status=''")
        for row in db.execute("SELECT id, content, content_sha256 FROM memory").fetchall():
            if not row["content_sha256"]:
                db.execute("UPDATE memory SET content_sha256=? WHERE id=?",
                           (hashlib.sha256(row["content"].encode()).hexdigest(), row["id"]))
        _append_event(db, "schema.migrated", {"from": "lequtis-os-kernel-5.6", "to": SCHEMA_REVISION,
                                              "kind": "additive",
                                              "added": ["memory.status", "memory.superseded_by",
                                                        "memory.content_sha256"]})
        db.execute("UPDATE identity SET value=? WHERE key='schema_revision'", (SCHEMA_REVISION,))
        db.execute("COMMIT")
    _sync_anchor()


def init() -> dict:
    _migrate_54_noop()
    _migrate_55_additive()
    _migrate_56_additive()
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" in names:
            rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
            if rev and rev["value"] != SCHEMA_REVISION:
                raise SystemExit(f"schema guard: database is {rev['value']}, not {SCHEMA_REVISION}")
            if rev and rev["value"] == SCHEMA_REVISION and not _shape_matches(db, SCHEMA):
                # System 8b: the outbox table is additive on 5.7. A 5.7 dir created before it
                # lacks only that table; CREATE TABLE IF NOT EXISTS below adds it. Any other
                # shape difference is still refused.
                if not _shape_matches(db, SCHEMA.replace(OUTBOX_TABLE, "")):
                    raise SystemExit(f"schema guard: database is {SCHEMA_REVISION} but its shape is not the 5.7 schema; refusing to open it")
        db.executescript(SCHEMA)
        cols = {r["name"] for r in db.execute("PRAGMA table_info(executions)")}
        if "worker_start" not in cols:
            db.execute("ALTER TABLE executions ADD COLUMN worker_start TEXT")
        db.execute("BEGIN IMMEDIATE")
        # Never relabel an existing database: set the revision only when it is absent.
        db.execute("INSERT OR IGNORE INTO identity(key,value) VALUES('schema_revision',?)", (SCHEMA_REVISION,))
        rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
        if rev["value"] != SCHEMA_REVISION:
            db.execute("ROLLBACK")
            raise SystemExit(f"schema guard: database is {rev['value']}, not {SCHEMA_REVISION}")
        db.execute("COMMIT")
        count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    # Never re-create a missing anchor over an existing chain: that would reset trust to genesis.
    if count == 0 and not anchor_path().exists():
        _write_anchor(0, GENESIS)
    return {"ok": True, "schema": SCHEMA_REVISION, "db": str(db_path())}


def _schema_shape(db: sqlite3.Connection) -> dict:
    """Table name -> sorted column names, for structural comparison across revisions."""
    tables = [r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {t: sorted(r["name"] for r in db.execute(f"PRAGMA table_info({t})")) for t in tables}


def _shape_matches(db: sqlite3.Connection, ref_schema: str | None = None) -> bool:
    """True when the on-disk schema has exactly the tables and columns ref_schema defines."""
    ref = sqlite3.connect(":memory:")
    ref.row_factory = sqlite3.Row
    try:
        ref.executescript(ref_schema or SCHEMA)
        return _schema_shape(ref) == _schema_shape(db)
    finally:
        ref.close()


def _append_event(db: sqlite3.Connection, etype: str, payload: dict) -> int:
    """Append one event inside the caller's open transaction."""
    row = db.execute("SELECT event_hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    prev = row["event_hash"] if row else GENESIS
    eid, ts = str(uuid.uuid4()), now()
    body = canonical({"event_id": eid, "ts": ts, "event_type": etype, "payload": payload})
    h = hashlib.sha256((prev + body).encode()).hexdigest()
    cur = db.execute(
        "INSERT INTO events(event_id,ts,event_type,payload,previous_hash,event_hash) VALUES (?,?,?,?,?,?)",
        (eid, ts, etype, json.dumps(payload, sort_keys=True), prev, h))
    return cur.lastrowid


def event(etype: str, payload: dict) -> int:
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        seq = _append_event(db, etype, payload)
        db.execute("COMMIT")
    _sync_anchor()
    return seq


def _chain_check(rows) -> tuple[str | None, int | None]:
    prev = GENESIS
    for r in rows:
        body = canonical({"event_id": r["event_id"], "ts": r["ts"], "event_type": r["event_type"],
                          "payload": json.loads(r["payload"])})
        h = hashlib.sha256((prev + body).encode()).hexdigest()
        if r["previous_hash"] != prev or r["event_hash"] != h:
            return None, r["seq"]
        prev = h
    return prev, None


def _anchor_relation(rows, anchor: dict) -> str:
    n = anchor.get("events")
    if not isinstance(n, int) or n < 0 or n > len(rows):
        return "anchor_mismatch"
    prefix_tip = GENESIS if n == 0 else rows[n - 1]["event_hash"]
    if anchor.get("tip") != prefix_tip:
        return "anchor_mismatch"
    return "ok" if n == len(rows) else "anchor_behind"


def _approval_chain_check(rows) -> tuple[str | None, str | None]:
    """Chain-level rules for approvals, keyed on approval_id (Oracle, rule 7): every
    approval.consumed must name an approval_id that has a chained approval.recorded with the
    same agenda_id and goal_sha256, and no approval_id may be consumed more than once. A goal
    may legitimately consume two different approvals (a rejected attempt then an approved
    retry), so the count is per approval_id, never per agenda_id. Returns (reason,
    approval_id) or (None, None)."""
    recorded, seen = {}, {}
    for r in rows:
        if r["event_type"] == "approval.recorded":
            p = json.loads(r["payload"])
            if p.get("approval_id"):
                recorded[p["approval_id"]] = p
        elif r["event_type"] == "approval.consumed":
            p = json.loads(r["payload"])
            aid = p.get("approval_id")
            seen[aid] = seen.get(aid, 0) + 1
            rec = recorded.get(aid)
            if rec is None or rec.get("agenda_id") != p.get("agenda_id") or rec.get("goal_sha256") != p.get("goal_sha256"):
                return "approval_unrecorded", aid
    for aid, n in seen.items():
        if n > 1:
            return "approval_replay", aid
    return None, None


def _approval_execution_check(db: sqlite3.Connection) -> tuple[str | None, str | None]:
    """One approval_id may be carried by at most one executions row: a second row carrying
    an already-consumed approval_id is a replay, even if the chain shows one consumption."""
    try:
        row = db.execute("SELECT approval_id FROM executions WHERE approval_id IS NOT NULL "
                         "GROUP BY approval_id HAVING COUNT(*) > 1 LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return None, None  # pre-5.6 shape (checked during migration): no approval_id column yet
    return ("approval_replay", row["approval_id"]) if row else (None, None)


def _reopen_check(rows) -> tuple[str | None, int | None]:
    """A goal.reopened event is valid only when the operator path wrote it: operator flag,
    operator-cli method, a non-blank reason and previous_status parked. A bare event
    appended to the database by anything else is refused (reopen_not_operator)."""
    for r in rows:
        if r["event_type"] == "goal.reopened":
            p = json.loads(r["payload"])
            if (p.get("operator") is not True or p.get("method") != "operator-cli"
                    or not str(p.get("operator_reason") or "").strip() or p.get("previous_status") != "parked"):
                return "reopen_not_operator", r["seq"]
    return None, None


def _attempts_check(rows) -> tuple[str | None, int | None]:
    """Attempt counts are reconstructed from the chain: every execution.failed adds one to
    its goal's count, and only a chained goal.reopened resets it to zero. A recorded count
    lower than the reconstructed one is refused (attempts_without_reopen): no attempt is
    ever erased, and a reset never hides history."""
    exec_to_agenda = {}
    for r in rows:
        if r["event_type"] == "goal.claimed":
            p = json.loads(r["payload"])
            if p.get("execution_id"):
                exec_to_agenda[p["execution_id"]] = p.get("agenda_id")
    counts: dict = {}
    for r in rows:
        t = r["event_type"]
        if t not in ("goal.reopened", "execution.failed", "execution.recovered"):
            continue
        p = json.loads(r["payload"])
        ag = p.get("agenda_id") or exec_to_agenda.get(p.get("execution_id"))
        if ag is None:
            continue
        if t == "goal.reopened":
            counts[ag] = 0
            continue
        expected = counts.get(ag, 0) + 1
        got = p.get("attempts")
        if not isinstance(got, int) or got < expected:
            return "attempts_without_reopen", r["seq"]
        counts[ag] = got
    return None, None


def _attempts_since_reopen(db: sqlite3.Connection, agenda_id: str) -> int:
    """Failed attempts (failed or crashed/recovered) of this goal since its last chained
    goal.reopened (0 if none). Attempts are read from the chain, never from a counter."""
    n = 0
    for r in db.execute("SELECT event_type, payload FROM events ORDER BY seq").fetchall():
        if r["event_type"] == "goal.reopened":
            if json.loads(r["payload"]).get("agenda_id") == agenda_id:
                n = 0
        elif r["event_type"] in ("execution.failed", "execution.recovered"):
            p = json.loads(r["payload"])
            ag = p.get("agenda_id")
            if ag is None and p.get("execution_id"):
                row = db.execute("SELECT agenda_id FROM executions WHERE id=?", (p["execution_id"],)).fetchone()
                ag = row["agenda_id"] if row else None
            if ag == agenda_id:
                n += 1
    return n


def _memory_check(db: sqlite3.Connection, rows) -> tuple[str | None, str | None]:
    """Memory lifecycle is reconstructed from the memory.* events, never trusted from the
    table (system 6). memory.created opens a row active; memory.superseded moves an active
    row to superseded with superseded_by; memory.forgotten moves an active row to forgotten;
    memory.unchanged changes nothing. A row that predates 5.7 and has no memory.created event
    is accepted as a backfilled active row (migration trust boundary, docs/system6_notes.md).
    Any disagreement between the table and the reconstruction is memory_status_mismatch; a
    content hash that does not agree is memory_hash_mismatch."""
    try:
        mcols = {r["name"] for r in db.execute("PRAGMA table_info(memory)")}
        if not {"status", "superseded_by", "content_sha256"} <= mcols:
            return None, None  # pre-5.7 shape (checked during migration)
        mem = db.execute("SELECT * FROM memory ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        return None, None
    exp: dict = {}
    for r in rows:
        t = r["event_type"]
        if t not in ("memory.created", "memory.superseded", "memory.forgotten", "memory.unchanged"):
            continue
        p = json.loads(r["payload"])
        mid = p.get("memory_id")
        if t == "memory.created":
            exp[mid] = {"status": "active", "superseded_by": None, "kind": p.get("kind"),
                        "content_sha256": p.get("content_sha256")}
        elif t == "memory.superseded":
            e = exp.get(mid)
            if e is None or e["status"] != "active":
                return "memory_status_mismatch", mid
            e["status"], e["superseded_by"] = "superseded", p.get("superseded_by")
        elif t == "memory.forgotten":
            e = exp.get(mid)
            if e is None or e["status"] != "active":
                return "memory_status_mismatch", mid
            e["status"] = "forgotten"
        elif t == "memory.unchanged":
            e = exp.get(mid)
            if e is None or e["status"] != "active":
                return "memory_status_mismatch", mid
    seen = set()
    for m in mem:
        mid = m["id"]
        seen.add(mid)
        status = m["status"]
        if status not in ("active", "superseded", "forgotten"):
            return "memory_status_mismatch", mid
        e = exp.get(mid)
        if e is None:
            # backfilled pre-5.7 row: active, no supersession, hash of its stored content
            if status != "active" or m["superseded_by"] is not None:
                return "memory_status_mismatch", mid
            if m["content_sha256"] != hashlib.sha256(m["content"].encode()).hexdigest():
                return "memory_hash_mismatch", mid
            continue
        if status != e["status"] or m["superseded_by"] != e["superseded_by"] or m["kind"] != e["kind"]:
            return "memory_status_mismatch", mid
        if m["content_sha256"] != e["content_sha256"]:
            return "memory_hash_mismatch", mid
        if status == "forgotten":
            if m["content"] != "":
                return "memory_hash_mismatch", mid
        elif hashlib.sha256(m["content"].encode()).hexdigest() != m["content_sha256"]:
            return "memory_hash_mismatch", mid
    for mid in exp:
        if mid not in seen:
            return "memory_status_mismatch", mid
    return None, None


def verify_chain() -> dict:
    if not db_path().exists():
        return {"ok": False, "reason": "no_database", "events": 0}
    anchor = _read_anchor()
    if anchor_key_path() is not None:
        try:
            key_configured, key, state = True, _anchor_key(), None
        except SystemExit:
            key_configured, key, state = True, None, None
    else:
        key_configured, key, state = False, None, _signing_state()
    with connect() as db:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
        return _verify_parts(db, rows, anchor, key_configured, key, state)


def _verify_parts(db, rows, anchor, key_configured: bool, key: bytes | None, state: str | None) -> dict:
    """The verify_chain checks over an open database, its event rows, an anchor document
    and the signing inputs. Shared by verify_chain (live state) and _snapshot_verify (a
    backup or restored copy), so a backup is verified by exactly the live rule."""
    exec_reason, exec_aid = _approval_execution_check(db)
    mem_reason, mem_id = _memory_check(db, rows)
    tip, broken = _chain_check(rows)
    if broken is not None:
        return {"ok": False, "events": len(rows), "broken_at": broken, "reason": "hash_mismatch"}
    areason, aid = _approval_chain_check(rows)
    if areason is not None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": areason, "approval_id": aid}
    if exec_reason is not None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": exec_reason, "approval_id": exec_aid}
    for reason, seq in (_reopen_check(rows), _attempts_check(rows)):
        if reason is not None:
            return {"ok": False, "events": len(rows), "tip": tip, "reason": reason, "seq": seq}
    if mem_reason is not None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": mem_reason, "memory_id": mem_id}
    rec_reason, rec_oid = _outbox_receipt_check(db, rows)
    if rec_reason is not None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": rec_reason, "outbox_id": rec_oid}
    if anchor is None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": "anchor_missing"}
    auth_reason, authenticated = _anchor_auth_with(anchor, rows, key_configured, key, state)
    if auth_reason is not None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": auth_reason}
    rel = _anchor_relation(rows, anchor)
    if rel == "ok":
        return {"ok": True, "events": len(rows), "tip": tip, "anchor_authenticated": authenticated}
    return {"ok": False, "events": len(rows), "tip": tip, "reason": rel, "anchor_events": anchor.get("events"),
            "anchor_authenticated": authenticated}


def reanchor(operator: bool = False, reason: str | None = None) -> dict:
    """Repair for a lagging anchor. The chain must be internally valid and the anchor
    must be a strict prefix. Advancing the anchor past the anchored prefix is only
    allowed with a recorded operator decision, because events appended after the anchor
    are not yet authenticated and a DB-only writer could have appended them."""
    if not db_path().exists():
        return {"ok": False, "reason": "no_database"}
    with connect() as db:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
        exec_reason, exec_aid = _approval_execution_check(db)
        mem_reason, mem_id = _memory_check(db, rows)
    tip, broken = _chain_check(rows)
    if broken is not None:
        return {"ok": False, "reason": "hash_mismatch", "broken_at": broken}
    # The same approval rules as verify: reanchor must never bless a replay or a consumption
    # with no recorded approval.
    areason, aid = _approval_chain_check(rows)
    if areason is not None:
        return {"ok": False, "reason": areason, "approval_id": aid}
    if exec_reason is not None:
        return {"ok": False, "reason": exec_reason, "approval_id": exec_aid}
    for reason, seq in (_reopen_check(rows), _attempts_check(rows)):
        if reason is not None:
            return {"ok": False, "reason": reason, "seq": seq}
    if mem_reason is not None:
        return {"ok": False, "reason": mem_reason, "memory_id": mem_id}
    rec_reason, rec_oid = _outbox_receipt_check(db, rows)
    if rec_reason is not None:
        return {"ok": False, "reason": rec_reason, "outbox_id": rec_oid}
    anchor = _read_anchor()
    if anchor is None:
        return {"ok": False, "reason": "anchor_missing_requires_operator"}
    auth_reason, _authenticated = _anchor_auth(anchor, rows)
    if auth_reason is not None:
        return {"ok": False, "reason": auth_reason}
    rel = _anchor_relation(rows, anchor)
    if rel == "anchor_mismatch":
        return {"ok": False, "reason": "anchor_not_a_prefix", "anchor_events": anchor.get("events")}
    if rel == "ok":
        return {"ok": True, "reason": "already_anchored", "events": len(rows), "tip": tip}
    if not operator:
        return {"ok": False, "reason": "operator_decision_required", "events": len(rows), "tip": tip,
                "anchor_events": anchor.get("events"), "unauthenticated_events": len(rows) - anchor.get("events", 0)}
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _append_event(db, "anchor.reanchored", {"from_events": anchor.get("events"), "to_events": len(rows),
                                                "previous_tip": tip, "operator_reason": reason or "",
                                                "ts": now()})
        db.execute("COMMIT")
    _sync_anchor()
    return {"ok": True, "reason": "reanchored", "events": len(rows), "tip": tip, "from_events": anchor.get("events"),
            "operator_reason": reason or ""}


def reopen(agenda_id: str, operator: bool = False, reason: str | None = None) -> dict:
    """Operator reopen (DESIGN.md G8): moves a parked goal back to open and appends one
    goal.reopened event. No prior attempt is erased: the attempt budget for the new run
    restarts from zero because the chained goal.reopened resets the reconstructed count.
    Refused without the operator flag and a non-blank reason, and for any status but parked."""
    if not operator or not (reason or "").strip():
        return {"ok": False, "reason": "operator_decision_required"}
    if not db_path().exists():
        return {"ok": False, "reason": "no_database"}
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        g = db.execute("SELECT * FROM agenda WHERE id=?", (agenda_id,)).fetchone()
        if g is None:
            db.execute("ROLLBACK")
            return {"ok": False, "reason": "no_goal", "agenda_id": agenda_id}
        if g["status"] != "parked":
            db.execute("ROLLBACK")
            return {"ok": False, "reason": "not_parked", "agenda_id": agenda_id, "status": g["status"]}
        ts = now()
        db.execute("UPDATE agenda SET status='open', updated=? WHERE id=? AND status='parked'", (ts, agenda_id))
        _append_event(db, "goal.reopened", {"agenda_id": agenda_id, "previous_status": "parked",
                                            "operator_reason": reason.strip(), "ts": ts,
                                            "operator": True, "method": "operator-cli"})
        db.execute("COMMIT")
    _sync_anchor()
    return {"ok": True, "agenda_id": agenda_id, "status": "open", "operator_reason": reason.strip()}


def anchor_signing_off(operator: bool = False, reason: str | None = None) -> dict:
    """Operator decision to turn anchor signing off (DESIGN.md G4). Appends one
    anchor.signing event and records anchor_signing='off' in the identity table. Without the
    operator flag and a non-blank reason it is refused (operator_decision_required).
    While LEQUTIS_ANCHOR_KEY_FILE is configured the key is the authority and the anchor is
    always signed, so turning signing off is refused (key_present) rather than recorded as a
    decision that would not take effect. Unset the key, then run this again."""
    if not operator or not (reason or "").strip():
        return {"ok": False, "reason": "operator_decision_required"}
    if anchor_key_path() is not None:
        return {"ok": False, "reason": "key_present",
                "detail": "unset LEQUTIS_ANCHOR_KEY_FILE and take the key out of service first"}
    if not db_path().exists():
        return {"ok": False, "reason": "no_database"}
    ts = now()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        prev = db.execute("SELECT value FROM identity WHERE key='anchor_signing'").fetchone()
        db.execute("INSERT OR REPLACE INTO identity(key,value) VALUES('anchor_signing','off')")
        _append_event(db, "anchor.signing", {"signing": "off", "previous": prev["value"] if prev else None,
                                             "operator_reason": reason.strip(), "ts": ts,
                                             "operator": True, "method": "operator-cli"})
        db.execute("COMMIT")
    _sync_anchor()
    return {"ok": True, "signing": "off", "operator_reason": reason.strip()}


def add_goal(title: str, key: str | None = None) -> dict:
    init()
    title = title.strip()
    if not title:
        raise SystemExit("goal title is empty")
    key = key or "goal:" + hashlib.sha256(title.encode()).hexdigest()[:16]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM agenda WHERE idempotency_key=?", (key,)).fetchone()
        if row:
            db.execute("COMMIT")
            return {"status": "exists", "id": row["id"], "title": row["title"]}
        gid, ts = str(uuid.uuid4()), now()
        action, args = _parse_action(title)
        spec = ACTIONS.get(action)
        risk = action_risk(action) or "amber"  # unknown or undeclared: fail closed
        accept = spec["accept"](args) if spec else {"type": "unsupported"}
        gsha = _goal_sha256(gid, title, action, risk, accept)
        db.execute("INSERT INTO agenda(id,title,status,idempotency_key,created,updated,risk,action,goal_sha256) VALUES (?,?,?,?,?,?,?,?,?)",
                   (gid, title, "open", key, ts, ts, risk, action, gsha))
        _append_event(db, "goal.created", {"agenda_id": gid, "title": title, "key": key,
                                           "action": action, "risk": risk, "goal_sha256": gsha})
        db.execute("COMMIT")
    _sync_anchor()
    return {"status": "created", "id": gid, "title": title}


# --------------------------------------------------------------------------------------
# System 3: senses and actions. Each action is a registry entry with three parts:
#   parse(title)  -> args dict, or None if the title is not this action
#   act(exec_id, corr, args) -> writes staging or reads state, appends its event, returns
#                               {"artifact": {...}} for the spine to write
#   accept(args)  -> the criterion dict; its SHA-256 is sealed at claim time
# Every criterion type here is deterministic and computed by the verifier itself.
# --------------------------------------------------------------------------------------

NOTE_RE = re.compile(r"^note\s+([a-z][a-z0-9_-]{0,31}):\s+(\S.*)$")


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _parse_log(title: str) -> dict | None:
    prefix = "log: "
    if title.startswith(prefix) and title[len(prefix):].strip():
        return {"text": title[len(prefix):].strip()}
    return None


def _parse_forget(title: str) -> dict | None:
    prefix = "forget: "
    if title.startswith(prefix) and title[len(prefix):].strip():
        return {"text": title[len(prefix):].strip()}
    return None


def _parse_remember(title: str) -> dict | None:
    prefix = "remember: "
    if title.startswith(prefix) and title[len(prefix):].strip():
        return {"text": title[len(prefix):].strip()}
    return None


def _parse_note(title: str) -> dict | None:
    m = NOTE_RE.match(title)
    if not m:
        return None
    return {"label": m.group(1), "text": m.group(2).strip()}


def _parse_recall(title: str) -> dict | None:
    prefix = "recall: "
    if title.startswith(prefix) and title[len(prefix):].strip():
        return {"text": title[len(prefix):].strip()}
    return None


def _accept_remember(args: dict) -> dict:
    return {"type": "memory_equals", "text": args["text"]}


def _accept_note(args: dict) -> dict:
    return {"type": "note_equals", "kind": "note:" + args["label"], "label": args["label"], "text": args["text"]}


def _accept_recall(args: dict) -> dict:
    return {"type": "memory_present", "text": args["text"]}


def _accept_log(args: dict) -> dict:
    return {"type": "memory_equals", "kind": "episodic", "text": args["text"]}


def _accept_forget(args: dict) -> dict:
    return {"type": "memory_forgotten", "text": args["text"], "content_sha256": _content_hash(args["text"])}


def _act_remember(exec_id: str, corr: str, args: dict) -> dict:
    memory_id, ts = str(uuid.uuid4()), now()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES (?,?,?,?,?,?)",
                   (memory_id, exec_id, "memory:" + corr, "semantic", args["text"], ts))
        _append_event(db, "execution.acted", {"execution_id": exec_id, "staged_memory_id": memory_id,
                                              "correlation_id": corr, "action": "remember"})
        db.execute("COMMIT")
    _sync_anchor()
    return {"memory_id": memory_id, "artifact": {
        "correlation_id": corr, "execution_id": exec_id, "memory_id": memory_id,
        "content": args["text"], "evidence_label": EVIDENCE_LABEL}}


def _act_note(exec_id: str, corr: str, args: dict) -> dict:
    memory_id, ts = str(uuid.uuid4()), now()
    kind = "note:" + args["label"]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES (?,?,?,?,?,?)",
                   (memory_id, exec_id, "memory:" + corr, kind, args["text"], ts))
        _append_event(db, "execution.acted", {"execution_id": exec_id, "staged_memory_id": memory_id,
                                              "correlation_id": corr, "action": "note", "kind": kind})
        db.execute("COMMIT")
    _sync_anchor()
    return {"memory_id": memory_id, "artifact": {
        "correlation_id": corr, "execution_id": exec_id, "memory_id": memory_id, "kind": kind,
        "label": args["label"], "content": args["text"], "evidence_label": EVIDENCE_LABEL}}


def _act_log(exec_id: str, corr: str, args: dict) -> dict:
    memory_id, ts = str(uuid.uuid4()), now()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO memory_staging(id,execution_id,idempotency_key,kind,content,created) VALUES (?,?,?,?,?,?)",
                   (memory_id, exec_id, "memory:" + corr, "episodic", args["text"], ts))
        _append_event(db, "execution.acted", {"execution_id": exec_id, "staged_memory_id": memory_id,
                                              "correlation_id": corr, "action": "log", "kind": "episodic"})
        db.execute("COMMIT")
    _sync_anchor()
    return {"memory_id": memory_id, "artifact": {
        "correlation_id": corr, "execution_id": exec_id, "memory_id": memory_id, "kind": "episodic",
        "content": args["text"], "evidence_label": EVIDENCE_LABEL}}


def _act_forget(exec_id: str, corr: str, args: dict) -> dict:
    """Red action: matches every active row whose content_sha256 equals sha256(text). Reads
    memory (the one action besides recall allowed to). Changes nothing here: the rows are
    blanked only when the verifier accepts the work (memory_forgotten criterion)."""
    h = _content_hash(args["text"])
    with connect() as db:
        ids = [r["id"] for r in db.execute(
            "SELECT id FROM memory WHERE status='active' AND content_sha256=? ORDER BY id", (h,))]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _append_event(db, "execution.acted", {"execution_id": exec_id, "correlation_id": corr,
                                              "action": "forget", "content_sha256": h, "memory_ids": ids})
        db.execute("COMMIT")
    _sync_anchor()
    return {"memory_id": None, "artifact": {
        "correlation_id": corr, "execution_id": exec_id, "content_sha256": h, "memory_ids": ids,
        "found": bool(ids), "evidence_label": EVIDENCE_LABEL}}


def _act_recall(exec_id: str, corr: str, args: dict) -> dict:
    """A sense: reads persisted memory only (active rows). Writes nothing to staging."""
    with connect() as db:
        ids = [r["id"] for r in db.execute(
            "SELECT id FROM memory WHERE content=? AND status='active' ORDER BY id", (args["text"],))]
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _append_event(db, "execution.observed", {"execution_id": exec_id, "correlation_id": corr,
                                                 "action": "recall", "found": bool(ids), "memory_ids": ids})
        db.execute("COMMIT")
    _sync_anchor()
    return {"memory_id": None, "artifact": {
        "correlation_id": corr, "execution_id": exec_id, "found": bool(ids), "memory_ids": ids,
        "content": args["text"], "evidence_label": EVIDENCE_LABEL}}


ACTIONS = {
    "remember": {"parse": _parse_remember, "act": _act_remember, "accept": _accept_remember},
    "note": {"parse": _parse_note, "act": _act_note, "accept": _accept_note},
    "recall": {"parse": _parse_recall, "act": _act_recall, "accept": _accept_recall},
    "log": {"parse": _parse_log, "act": _act_log, "accept": _accept_log},
    "forget": {"parse": _parse_forget, "act": _act_forget, "accept": _accept_forget},
}

# Risk is declared per registered action, never guessed from the goal's wording. An action
# present in ACTIONS but absent here is treated as amber (fail closed). `remember:` is green
# under the recorded ruling (DESIGN.md section 4, option b): local, reversible, inside the state
# directory; memory stays host-local and only recall may read it; it becomes amber at the
# recorded decision point (a second OS principal exists, or a redaction rule is added).
ACTION_RISK = {
    "remember": "green",
    "note": "green",
    "recall": "green",
    "log": "green",   # option-b ruling, same three conditions as remember: (DESIGN 5.2)
    "forget": "red",  # deletion: needs a gate approval from a different principal
}
# System 8b: action name -> adapter callable(idempotency_key, payload) -> receipt dict. No
# external adapter is registered in v5 and run_once never calls one; only the operator's
# deliver (core/operator_tool.py) reads this registry.
OUTBOX_ADAPTERS: dict = {}


def action_risk(action: str) -> str | None:
    """Declared risk of a registered action; None when the action is not registered.
    A registered action with no declared (or an unknown) risk is amber, fail closed. An
    action registered with "external": True is at least amber whatever its declaration."""
    if action not in ACTIONS:
        return None
    declared = ACTION_RISK.get(action)
    risk = declared if declared in RISKS else "amber"
    if ACTIONS[action].get("external") and risk == "green":
        return "amber"
    return risk


def _parse_action(title: str) -> tuple[str, dict]:
    """Return (action, args). External verbs are refused here, before any act, whatever
    else the title says. Unknown or malformed goals come back as ('unsupported', {})."""
    m = re.match(r"\s*([A-Za-z]+)", title)
    verb = m.group(1).lower() if m else ""
    if verb in EXTERNAL_VERBS:
        return "unsupported", {"refused": "external_side_effect", "verb": verb}
    stripped = title.strip()
    for name, spec in ACTIONS.items():
        args = spec["parse"](stripped)
        if args is not None:
            return name, args
    return "unsupported", {}


def _proc_start(pid) -> str | None:
    """Process start time (field 22 of /proc/<pid>/stat) or None if unavailable."""
    try:
        data = Path(f"/proc/{int(pid)}/stat").read_text()
        return data[data.rindex(")") + 2:].split()[19]
    except (OSError, ValueError, IndexError, TypeError):
        return None


def _pid_alive(pid, start: str | None = None) -> bool:
    """True only if pid exists AND its start time matches the recorded one (guards against pid reuse)."""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    live_start = _proc_start(pid)
    if start and live_start is not None and live_start != start:
        return False
    return True


def recover() -> dict:
    """Close executions whose worker process is gone: staging is discarded, the
    execution and task become failed('crashed'), the goal returns to open (or parked
    once it has MAX_ATTEMPTS failed attempts), and an `execution.recovered` event is
    chained in the same transaction."""
    init()
    recovered = []
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT * FROM executions WHERE status='running'").fetchall()
        ts = now()
        for ex in rows:
            if _pid_alive(ex["worker_pid"], ex["worker_start"]):
                continue
            db.execute("DELETE FROM memory_staging WHERE execution_id=?", (ex["id"],))
            db.execute("UPDATE executions SET status='failed', reason='crashed', finished=? WHERE id=?", (ts, ex["id"]))
            db.execute("UPDATE tasks SET status='failed', error='crashed', updated=? WHERE id=?", (ts, ex["task_id"]))
            # attempts are reconstructed from the chain: every execution.failed since the last
            # chained goal.reopened, plus this one (system 5: no schema change, no column)
            attempts = _attempts_since_reopen(db, ex["agenda_id"]) + 1
            goal_status = "parked" if attempts >= MAX_ATTEMPTS else "open"
            db.execute("UPDATE agenda SET status=?, updated=? WHERE id=? AND status='running'", (goal_status, ts, ex["agenda_id"]))
            _append_event(db, "execution.recovered", {"execution_id": ex["id"], "task_id": ex["task_id"],
                                                      "agenda_id": ex["agenda_id"], "correlation_id": ex["correlation_id"],
                                                      "attempts": attempts, "goal_status": goal_status})
            recovered.append(ex["correlation_id"])
        db.execute("COMMIT")
    if recovered:
        _sync_anchor()
    return {"recovered": recovered}


def _recorded_approvals(db: sqlite3.Connection) -> dict:
    """approval_id -> payload of its chained approval.recorded event. The store is only the
    operator's declaration; an approval counts only if the chain says it was recorded."""
    out = {}
    for r in db.execute("SELECT payload FROM events WHERE event_type='approval.recorded' ORDER BY seq").fetchall():
        p = json.loads(r["payload"])
        if p.get("approval_id"):
            out[p["approval_id"]] = p
    return out


def _consumed_approval_ids(db: sqlite3.Connection) -> set:
    """Approvals already consumed: any execution row carries the approval_id (whatever its
    later status). Consumption lives in the main DB, never in the operator's store."""
    return {r["approval_id"] for r in db.execute(
        "SELECT DISTINCT approval_id FROM executions WHERE approval_id IS NOT NULL").fetchall()}


def _approval_refusal(ap: dict, goal_sha: str, action: str, risk: str, worker: str, now_ts: str,
                      recorded: dict | None = None, consumed: set | None = None) -> str | None:
    """None when this approval is valid for this goal and worker, else the refusal reason."""
    if ap["id"] in (consumed or set()) or ap.get("consumed_execution_id"):
        return "approval_already_consumed"
    if recorded is not None:
        rec = recorded.get(ap["id"])
        # the row must be the one the operator recorded: same id, goal hash, agenda and approver
        if (rec is None or rec.get("goal_sha256") != ap.get("goal_sha256")
                or rec.get("agenda_id") != ap.get("agenda_id")
                or rec.get("approver_principal") != ap.get("approver_principal")):
            return "approval_unrecorded"
    if ap.get("expires", "") <= now_ts:
        return "approval_expired"
    if ap.get("goal_sha256") != goal_sha or ap.get("action") != action or ap.get("risk") != risk:
        return "approval_goal_mismatch"
    if ap.get("approver_principal") == worker:
        return "approval_same_principal"
    return None


def _last_refusal_is(approval_id: str, reason: str) -> bool:
    """True when the latest approval.refused event already records this refusal (no spam)."""
    with connect() as db:
        row = db.execute("SELECT payload FROM events WHERE event_type='approval.refused' ORDER BY seq DESC LIMIT 1").fetchone()
    if not row:
        return False
    p = json.loads(row["payload"])
    return p.get("approval_id") == approval_id and p.get("reason") == reason


def run_once() -> dict:
    """The one spine. Runs the next open goal whose gate allows it (see _run_once). A goal that
    fails closed with memory_absent (a recall that finds nothing, a forget that matches nothing)
    stays open and keeps its attempt count, but the queue moves on to the next open goal in the
    same call so one missing recall does not block the goals behind it."""
    first_failure = None
    skip: set = set()
    while True:
        r = _run_once(skip)
        if r.pop("_retry_next", False):
            if first_failure is None:
                first_failure = r
            skip.add(r["agenda_id"])
            continue
        if r["status"] == "idle" and first_failure is not None:
            return first_failure
        if first_failure is not None:
            # Q ruling 28 Dec 18:56 UTC: a later goal's result is returned, but the earlier
            # memory_absent failure in the same call is attached so the caller still sees it.
            r["prior_failure"] = {"agenda_id": first_failure.get("agenda_id"),
                                  "status": first_failure.get("status"),
                                  "reason": first_failure.get("reason")}
        return r


def _run_once(skip: set | None = None) -> dict:
    """The one spine. Claims the next open goal whose gate allows it, writes task and execution
    rows, seals the criterion, acts (staging, or a read-only observation) into an artifact,
    verifies in a separate process, and promotes state only on acceptance. State and audit
    events share one transaction. An amber or red goal without a valid approval is set to
    awaiting_approval: no task, no execution, and the queue moves on."""
    init()
    recover()
    corr = str(uuid.uuid4())
    gated = None
    claimed = None
    outbox_id = None
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        worker = os_principal()
        ts = now()
        recorded_aps = _recorded_approvals(db)
        consumed_aps = _consumed_approval_ids(db)
        for g in db.execute("SELECT * FROM agenda WHERE status='open' ORDER BY created, id").fetchall():
            if skip and g["id"] in skip:
                continue
            action, args = _parse_action(g["title"])
            spec = ACTIONS.get(action)
            # Unregistered or refused (e.g. an external verb) has no risk: it is claimed below
            # only to be parked as unsupported_action, as before. A registered action with no
            # declared risk is amber, fail closed.
            risk = action_risk(action)
            accept = spec["accept"](args) if spec else {"type": "unsupported"}
            gsha = _goal_sha256(g["id"], g["title"], action, risk or "amber", accept)
            approval = None
            if risk in ("amber", "red"):
                aps = []
                conn = _approvals_ro()
                if conn is not None:
                    try:
                        aps = [dict(r) for r in conn.execute(
                            "SELECT * FROM approvals WHERE agenda_id=? ORDER BY created, id", (g["id"],)).fetchall()]
                    except sqlite3.OperationalError:
                        aps = []  # unreadable store: fail closed, no approval
                    finally:
                        conn.close()
                refusal = None
                for ap in aps:
                    why = _approval_refusal(ap, gsha, action, risk, worker, ts, recorded_aps, consumed_aps)
                    if why is None:
                        approval = ap
                        break
                    if refusal is None:
                        refusal = (ap, why)
                if approval is None:
                    if refusal is not None:
                        ap, why = refusal
                        db.execute("UPDATE agenda SET status='awaiting_approval', updated=? WHERE id=? AND status='open'",
                                   (ts, g["id"]))
                        if not _last_refusal_is(ap["id"], why):
                            _append_event(db, "approval.refused", {"approval_id": ap["id"], "agenda_id": g["id"],
                                                                    "goal_sha256": gsha, "reason": why,
                                                                    "approver_principal": ap["approver_principal"],
                                                                    "worker_principal": worker})
                        if gated is None:
                            gated = {"status": "awaiting_approval", "agenda_id": g["id"], "risk": risk,
                                     "reason": why, "evidence_label": EVIDENCE_LABEL}
                    else:
                        db.execute("UPDATE agenda SET status='awaiting_approval', updated=? WHERE id=? AND status='open'",
                                   (ts, g["id"]))
                        _append_event(db, "goal.awaiting_approval", {"agenda_id": g["id"], "goal_sha256": gsha,
                                                                      "risk": risk, "action": action})
                        if gated is None:
                            gated = {"status": "awaiting_approval", "agenda_id": g["id"], "risk": risk,
                                     "goal_sha256": gsha, "evidence_label": EVIDENCE_LABEL}
                    continue
            claimed = (g, action, args, spec, risk, accept, gsha, approval)
            break
        if claimed is None:
            db.execute("COMMIT")
            if gated is not None:
                _sync_anchor()  # the awaiting/refused events are chained; keep the anchor with them
                return gated
            return {"status": "idle", "evidence_label": EVIDENCE_LABEL}
        g, action, args, spec, risk, accept, gsha, approval = claimed
        task_id, exec_id = str(uuid.uuid4()), str(uuid.uuid4())
        tkey = f"{g['id']}:attempt:{uuid.uuid4().hex[:8]}"
        payload = {"text": args.get("text", g["title"]), "accept": accept}
        if spec is None:
            payload["raw"] = g["title"]
        csha = seal(accept)
        db.execute("INSERT INTO tasks(id,agenda_id,idempotency_key,title,action,status,payload,created,updated) VALUES (?,?,?,?,?,?,?,?,?)",
                   (task_id, g["id"], tkey, g["title"], action, "running", json.dumps(payload, sort_keys=True), ts, ts))
        db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,criterion_sha256,worker_pid,worker_start,worker_principal,approval_id,started) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (exec_id, task_id, g["id"], corr, "running", csha, os.getpid(), _proc_start(os.getpid()), worker,
                    approval["id"] if approval is not None else None, ts))
        db.execute("UPDATE agenda SET status='running', updated=? WHERE id=?", (ts, g["id"]))
        claimed_payload = {"agenda_id": g["id"], "correlation_id": corr, "execution_id": exec_id, "risk": risk}
        if approval is not None:
            claimed_payload["approval_id"] = approval["id"]
        _append_event(db, "goal.claimed", claimed_payload)
        if approval is not None:
            # Consumption lives in the main DB: the execution row above carries approval_id and
            # the chain records approval.consumed in the same transaction. The kernel never
            # writes to the operator's store (it holds only a read-only handle).
            _append_event(db, "approval.consumed", {"approval_id": approval["id"], "agenda_id": g["id"],
                                                    "execution_id": exec_id, "goal_sha256": gsha,
                                                    "approver_principal": approval["approver_principal"],
                                                    "worker_principal": worker})
        if approval is not None and spec is not None and spec.get("external"):
            # System 8b (DESIGN 5.5): an approved external goal, at claim, writes its outbox row
            # pending in the same transaction as approval.consumed. Any earlier row still
            # pending is reported once as a gap here and is never auto-resent. run_once never
            # calls an adapter.
            _outbox_append_gaps(db)
            outbox_id = str(uuid.uuid4())
            db.execute("INSERT INTO outbox(id,agenda_id,goal_sha256,action,payload,idempotency_key,state,attempts,created,delivered_at,receipt) "
                       "VALUES (?,?,?,?,?,?,?,?,?,NULL,NULL)",
                       (outbox_id, g["id"], gsha, action, canonical(args), corr, "pending", 0, ts))
        _append_event(db, "criterion.sealed", {"execution_id": exec_id, "correlation_id": corr, "criterion_sha256": csha})
        _append_event(db, "task.created", {"task_id": task_id, "action": action, "correlation_id": corr})
        _append_event(db, "execution.started", {"execution_id": exec_id, "task_id": task_id, "correlation_id": corr})
        db.execute("COMMIT")
    _sync_anchor()

    def fail(reason: str, park: bool = False, extra: dict | None = None) -> dict:
        ts = now()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM memory_staging WHERE execution_id=?", (exec_id,))
            db.execute("UPDATE executions SET status='failed', reason=?, finished=? WHERE id=?", (reason, ts, exec_id))
            db.execute("UPDATE tasks SET status='failed', error=?, updated=? WHERE id=?", (reason, ts, task_id))
            # Every failed attempt counts (rejected, crashed, unsupported, error), not only crashes.
            # The count comes from chained execution.failed events since the last goal.reopened.
            attempts = _attempts_since_reopen(db, g["id"]) + 1
            parked = park or attempts >= MAX_ATTEMPTS
            db.execute("UPDATE agenda SET status=?, updated=? WHERE id=?", ("parked" if parked else "open", ts, g["id"]))
            body = {"execution_id": exec_id, "reason": reason, "correlation_id": corr, "attempts": attempts,
                    "goal_status": "parked" if parked else "open"}
            if extra:
                body.update(extra)
            _append_event(db, "execution.failed", body)
            db.execute("COMMIT")
        _sync_anchor()
        return {"status": "failed", "reason": reason, "agenda_id": g["id"], "correlation_id": corr,
                "attempts": attempts, "goal_status": "parked" if parked else "open",
                "evidence_label": EVIDENCE_LABEL}

    if spec is None:
        extra = {"refused": args["refused"], "verb": args["verb"]} if args.get("refused") else None
        return fail("unsupported_action", park=True, extra=extra)

    memory_id = None
    try:
        acted = spec["act"](exec_id, corr, args)
        memory_id = acted.get("memory_id")
        root = artifact_root()
        root.mkdir(parents=True, exist_ok=True)
        rel = corr + ".json"
        doc = canonical(acted["artifact"]) + "\n"
        fd = os.open(str(root / rel), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(doc)
        challenge = uuid.uuid4().hex
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE executions SET artifact_relpath=?, verifier_challenge=? WHERE id=?", (rel, challenge, exec_id))
            db.execute("COMMIT")
        verdict = _verify(exec_id, challenge)
    except Exception as exc:  # noqa: BLE001
        return fail(type(exc).__name__ + ": " + str(exc))

    if verdict.get("verdict") != "accepted":
        why = str(verdict.get("reason"))
        res = fail("verifier_rejected:" + why)
        # A recall that finds nothing, or a forget that matches nothing, fails closed; the
        # goal stays open (attempts count as usual) but the queue moves on to the next goal.
        if "memory_absent" in why.split(","):
            res["_retry_next"] = True
        return res
    ts = now()
    checkpoint = False
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        st = db.execute("SELECT * FROM memory_staging WHERE execution_id=?", (exec_id,)).fetchall()
        if action == "recall":
            # A sense writes nothing: there must be no staged row, and nothing is promoted.
            if len(st) != 0:
                db.execute("ROLLBACK")
                db.close()
                return fail("staging_row_count")
            db.execute("UPDATE executions SET status='succeeded', verdict='accepted', reason='ok', finished=? WHERE id=?", (ts, exec_id))
            db.execute("UPDATE tasks SET status='completed', result=?, updated=? WHERE id=?",
                       (json.dumps({"found": True, "memory_ids": acted["artifact"]["memory_ids"], "content": args["text"]}, sort_keys=True), ts, task_id))
            db.execute("UPDATE agenda SET status='complete', updated=? WHERE id=?", (ts, g["id"]))
            _append_event(db, "execution.verified", {"execution_id": exec_id, "verdict": "accepted", "verifier_pid": verdict.get("verifier_pid"), "correlation_id": corr})
            _append_event(db, "state.updated", {"agenda_id": g["id"], "task_id": task_id, "memory_ids": acted["artifact"]["memory_ids"], "correlation_id": corr})
            _append_event(db, "audit.closed", {"correlation_id": corr, "agenda_id": g["id"], "task_id": task_id})
            db.execute("COMMIT")
        elif action == "forget":
            # Deletion is promoted only on an accepted verdict: every active row whose content
            # hash matches is marked forgotten and its content blanked to '' (hash kept).
            # Logical erasure of the memory row, not redaction of the chain (docs/system6_notes.md).
            if len(st) != 0:
                db.execute("ROLLBACK")
                db.close()
                return fail("staging_row_count")
            h = _content_hash(args["text"])
            ids = [r["id"] for r in db.execute(
                "SELECT id FROM memory WHERE status='active' AND content_sha256=? ORDER BY id", (h,)).fetchall()]
            if not ids:
                db.execute("ROLLBACK")
                db.close()
                return fail("memory_absent")
            db.execute("PRAGMA secure_delete = ON")
            for mid in ids:
                db.execute("UPDATE memory SET status='forgotten', content='', updated=? WHERE id=? AND status='active'", (ts, mid))
                _append_event(db, "memory.forgotten", {"memory_id": mid, "content_sha256": h,
                                                       "execution_id": exec_id, "correlation_id": corr})
            db.execute("UPDATE executions SET status='succeeded', verdict='accepted', reason='ok', finished=? WHERE id=?", (ts, exec_id))
            db.execute("UPDATE tasks SET status='completed', result=?, updated=? WHERE id=?",
                       (json.dumps({"memory_ids": ids, "content_sha256": h, "forgotten": True}, sort_keys=True), ts, task_id))
            db.execute("UPDATE agenda SET status='complete', updated=? WHERE id=?", (ts, g["id"]))
            _append_event(db, "execution.verified", {"execution_id": exec_id, "verdict": "accepted", "verifier_pid": verdict.get("verifier_pid"), "correlation_id": corr})
            _append_event(db, "state.updated", {"agenda_id": g["id"], "task_id": task_id, "memory_ids": ids, "correlation_id": corr})
            _append_event(db, "audit.closed", {"correlation_id": corr, "agenda_id": g["id"], "task_id": task_id})
            db.execute("COMMIT")
            checkpoint = True
        else:
            if len(st) != 1:
                db.execute("ROLLBACK")
                db.close()
                return fail("staging_row_count")
            row = st[0]
            h = _content_hash(row["content"])
            existing = None
            if action == "remember":
                existing = db.execute(
                    "SELECT id FROM memory WHERE status='active' AND kind='semantic' AND content=? ORDER BY id LIMIT 1",
                    (row["content"],)).fetchone()
            if existing is not None:
                # remember: of text already active is a no-op success: no new row, one
                # memory.unchanged event naming the active row that already holds the text.
                db.execute("DELETE FROM memory_staging WHERE execution_id=?", (exec_id,))
                _append_event(db, "memory.unchanged", {"memory_id": existing["id"], "kind": row["kind"],
                                                       "content_sha256": h, "execution_id": exec_id, "correlation_id": corr})
                memory_id = existing["id"]
                db.execute("UPDATE executions SET status='succeeded', verdict='accepted', reason='ok', finished=? WHERE id=?", (ts, exec_id))
                result = {"memory_id": memory_id, "content": args["text"], "unchanged": True}
                db.execute("UPDATE tasks SET status='completed', result=?, updated=? WHERE id=?",
                           (json.dumps(result, sort_keys=True), ts, task_id))
                db.execute("UPDATE agenda SET status='complete', updated=? WHERE id=?", (ts, g["id"]))
                _append_event(db, "execution.verified", {"execution_id": exec_id, "verdict": "accepted", "verifier_pid": verdict.get("verifier_pid"), "correlation_id": corr})
                _append_event(db, "state.updated", {"agenda_id": g["id"], "task_id": task_id, "memory_id": memory_id, "correlation_id": corr})
                _append_event(db, "audit.closed", {"correlation_id": corr, "agenda_id": g["id"], "task_id": task_id})
                db.execute("COMMIT")
            else:
                if action == "note":
                    # Supersede only on acceptance, in the same transaction as the insert: the
                    # previous active row of the same note kind is marked superseded.
                    old = db.execute("SELECT id FROM memory WHERE status='active' AND kind=? ORDER BY id",
                                     (row["kind"],)).fetchall()
                    for o in old:
                        db.execute("UPDATE memory SET status='superseded', superseded_by=?, updated=? WHERE id=? AND status='active'",
                                   (row["id"], ts, o["id"]))
                        _append_event(db, "memory.superseded", {"memory_id": o["id"], "superseded_by": row["id"],
                                                                "kind": row["kind"], "execution_id": exec_id, "correlation_id": corr})
                db.execute("INSERT INTO memory(id,idempotency_key,kind,content,created,updated,status,superseded_by,content_sha256) VALUES (?,?,?,?,?,?,?,?,?)",
                           (row["id"], row["idempotency_key"], row["kind"], row["content"], row["created"], ts, "active", None, h))
                db.execute("DELETE FROM memory_staging WHERE execution_id=?", (exec_id,))
                _append_event(db, "memory.created", {"memory_id": row["id"], "kind": row["kind"],
                                                     "content_sha256": h, "execution_id": exec_id, "correlation_id": corr})
                memory_id = row["id"]
                db.execute("UPDATE executions SET status='succeeded', verdict='accepted', reason='ok', finished=? WHERE id=?", (ts, exec_id))
                result = {"memory_id": memory_id, "content": args["text"]}
                if action == "note":
                    result["kind"] = row["kind"]
                db.execute("UPDATE tasks SET status='completed', result=?, updated=? WHERE id=?",
                           (json.dumps(result, sort_keys=True), ts, task_id))
                db.execute("UPDATE agenda SET status='complete', updated=? WHERE id=?", (ts, g["id"]))
                _append_event(db, "execution.verified", {"execution_id": exec_id, "verdict": "accepted", "verifier_pid": verdict.get("verifier_pid"), "correlation_id": corr})
                _append_event(db, "state.updated", {"agenda_id": g["id"], "task_id": task_id, "memory_id": memory_id, "correlation_id": corr})
                _append_event(db, "audit.closed", {"correlation_id": corr, "agenda_id": g["id"], "task_id": task_id})
                db.execute("COMMIT")
    except Exception:
        try:
            db.execute("ROLLBACK")
        finally:
            db.close()
        raise
    db.close()
    if checkpoint:
        # forget: with secure_delete on, truncate the WAL so the blanked content does not sit in it
        with connect() as ck:
            ck.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    _sync_anchor()
    result = {"status": "succeeded", "agenda_id": g["id"], "task_id": task_id, "execution_id": exec_id,
              "correlation_id": corr, "action": action, "memory_id": memory_id, "evidence_label": EVIDENCE_LABEL}
    if outbox_id is not None:
        # The execution succeeded; nothing has left the machine. Delivery is the operator's
        # separate step (operator_tool.py deliver), at-most-once.
        result["outbox_id"] = outbox_id
        result["delivered"] = False
    return result


def _verify(exec_id: str, challenge: str) -> dict:
    proc = subprocess.run([sys.executable, str(VERIFIER), "--db", str(db_path()), "--execution-id", exec_id,
                           "--artifact-root", str(artifact_root()), "--challenge", challenge],
                          capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        return {"verdict": "rejected", "reason": "verifier_process_failed", "stderr": proc.stderr[-300:]}
    out = json.loads(proc.stdout)
    # The verifier must be a different process and must not rely on the worker's own report.
    if not isinstance(out.get("verifier_pid"), int) or out["verifier_pid"] == os.getpid() or out.get("worker_self_report_consulted") is not False:
        return {"verdict": "rejected", "reason": "verifier_identity_rejected"}
    # Do not trust stdout alone: the verdict must also be on record in the verifier's own row.
    with connect() as db:
        obs = db.execute("SELECT * FROM verifier_observations WHERE execution_id=? ORDER BY created DESC, rowid DESC LIMIT 1",
                         (exec_id,)).fetchone()
    if obs is None:
        return {"verdict": "rejected", "reason": "verifier_observation_missing"}
    if obs["verdict"] != out.get("verdict") or obs["reason"] != out.get("reason") or obs["verifier_pid"] != out["verifier_pid"] \
            or obs["worker_self_report_consulted"] != 0 or obs["correlation_id"] != out.get("correlation_id"):
        return {"verdict": "rejected", "reason": "verifier_observation_mismatch"}
    return out


def status() -> dict:
    if not db_path().exists():
        return {"initialised": False, "schema": SCHEMA_REVISION, "state_dir": str(state_dir())}
    with connect() as db:
        counts = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("agenda", "tasks", "executions", "memory", "memory_staging", "events", "verifier_observations")}
        rows = db.execute("SELECT * FROM agenda ORDER BY created").fetchall()
        recorded_aps = _recorded_approvals(db)
        consumed_aps = _consumed_approval_ids(db)
    ts = now()
    aps = []
    conn = _approvals_ro()
    if conn is not None:
        try:
            aps = [dict(r) for r in conn.execute("SELECT * FROM approvals").fetchall()]
        except sqlite3.OperationalError:
            aps = []
        finally:
            conn.close()
    goals = []
    worker = os_principal()
    for r in rows:
        created = datetime.strptime(r["created"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        age = int((datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc) - created).total_seconds())
        # the kernel's own inputs and validity rule: action, risk and goal hash are recomputed
        # from the live title exactly as run_once does, so status never shows an approval as
        # usable when run_once would refuse it (title edited, same principal, recorded
        # mismatch, expired, consumed)
        action, args = _parse_action(r["title"])
        spec = ACTIONS.get(action)
        risk = action_risk(action)
        accept = spec["accept"](args) if spec else {"type": "unsupported"}
        gsha = _goal_sha256(r["id"], r["title"], action, risk or "amber", accept)
        on_file = risk in ("amber", "red") and any(
            _approval_refusal(a, gsha, action, risk, worker, ts, recorded_aps, consumed_aps) is None
            for a in aps if a["agenda_id"] == r["id"])
        goals.append({"id": r["id"], "title": r["title"], "status": r["status"], "risk": r["risk"],
                      "action": r["action"], "age_seconds": max(age, 0), "approval_on_file": on_file})
    return {"initialised": True, "schema": SCHEMA_REVISION, "counts": counts, "goals": goals, "chain": verify_chain()}


# ---- system 8a: backup and restore ------------------------------------------
BACKUP_FILES = ("lequtis.db", "anchor.json", "manifest.json")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _inside(path: Path, root: Path) -> bool:
    """True when path resolves to root or below it (root need not exist)."""
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_new_file(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Write data to a new file (O_EXCL, no symlink follow), fsync, then rename into place."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ro_connect(path: Path) -> sqlite3.Connection:
    """Read-only connection: never creates a journal, WAL or SHM file beside the database."""
    conn = sqlite3.connect("file:" + quote(str(path), safe="/") + "?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _verify_snapshot(db_file: Path, anchor: dict | None) -> dict:
    """Verify a database file against an anchor document by exactly the live verify rule.
    The signing inputs come from the environment (key) and from the snapshot's own
    identity row (recorded signing state), never from the live state directory."""
    key_configured = anchor_key_path() is not None
    key = None
    if key_configured:
        try:
            key = _anchor_key()
        except SystemExit:
            key = None
    try:
        conn = _ro_connect(db_file)
    except sqlite3.Error:
        return {"ok": False, "events": 0, "reason": "db_unreadable"}
    try:
        rows = conn.execute("SELECT * FROM events ORDER BY seq").fetchall()
        row = conn.execute("SELECT value FROM identity WHERE key='anchor_signing'").fetchone()
        state = row["value"] if row else None
        return _verify_parts(conn, rows, anchor, key_configured, key, state)
    except sqlite3.Error:
        return {"ok": False, "events": 0, "reason": "db_unreadable"}
    finally:
        conn.close()


def _manifest_problem(man) -> str | None:
    if not isinstance(man, dict):
        return "manifest_mismatch"
    ev = man.get("events")
    if not isinstance(ev, int) or isinstance(ev, bool) or ev < 0:
        return "manifest_mismatch"
    for field in ("tip", "anchor_sha256", "db_sha256"):
        v = man.get(field)
        if not isinstance(v, str) or not HEX64.match(v):
            return "manifest_mismatch"
    created = man.get("created")
    if not isinstance(created, str) or not created.strip():
        return "manifest_mismatch"
    return None


def _check_dir(dirpath: Path) -> tuple[dict, dict | None]:
    """Check a backup or restored directory: manifest present and well formed, both file
    hashes match the manifest, and the database verifies against its own anchor and
    reproduces the manifest's events and tip. Returns (result, detail)."""
    mpath, dbfile, apath = dirpath / "manifest.json", dirpath / "lequtis.db", dirpath / "anchor.json"
    if not mpath.is_file():
        return {"ok": False, "reason": "manifest_mismatch"}, None
    try:
        man = json.loads(mpath.read_text())
    except (ValueError, OSError, UnicodeDecodeError):
        return {"ok": False, "reason": "manifest_mismatch"}, None
    problem = _manifest_problem(man)
    if problem:
        return {"ok": False, "reason": problem}, None
    if not dbfile.is_file() or not apath.is_file():
        return {"ok": False, "reason": "manifest_mismatch"}, None
    if _sha256_file(dbfile) != man["db_sha256"] or _sha256_file(apath) != man["anchor_sha256"]:
        return {"ok": False, "reason": "manifest_mismatch"}, None
    try:
        anchor = json.loads(apath.read_text())
    except (ValueError, OSError, UnicodeDecodeError):
        anchor = None
    if not isinstance(anchor, dict):
        return {"ok": False, "reason": "anchor_mismatch"}, None
    v = _verify_snapshot(dbfile, anchor)
    if not v.get("ok"):
        return {"ok": False, "reason": v.get("reason", "hash_mismatch"), "events": v.get("events")}, None
    if v["events"] != man["events"] or v["tip"] != man["tip"]:
        return {"ok": False, "reason": "manifest_mismatch"}, None
    return {"ok": True}, {"manifest": man, "verify": v}


def _remove_own_files(dest: Path, names) -> None:
    for name in names:
        try:
            (dest / name).unlink()
        except OSError:
            pass


def backup(to: str) -> dict:
    """System 8a: copy the live state to a new backup directory, verify the copy against
    its own anchor, and write a manifest. Never appends an event to the live chain."""
    try:
        return _backup(Path(to))
    except Exception as e:  # never a traceback on the CLI
        return {"ok": False, "reason": "error", "error": type(e).__name__}


def _backup(dest: Path) -> dict:
    state = state_dir()
    if _inside(dest, state):
        return {"ok": False, "reason": "dest_inside_state"}
    if not db_path().exists():
        return {"ok": False, "reason": "no_database"}
    if dest.exists():
        if not dest.is_dir() or any(dest.iterdir()):
            return {"ok": False, "reason": "dest_not_empty"}
    anchor_file = anchor_path()
    if not anchor_file.is_file():
        return {"ok": False, "reason": "anchor_missing"}
    anchor_bytes = anchor_file.read_bytes()
    try:
        anchor_doc = json.loads(anchor_bytes.decode())
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "reason": "anchor_mismatch"}
    created_dir = False
    if not dest.exists():
        dest.mkdir(parents=True, mode=0o700)
        created_dir = True
    tag = "%d-%s" % (os.getpid(), uuid.uuid4().hex[:8])
    tmp_db = dest / ("lequtis.db.tmp-" + tag)
    tmp_anchor = dest / ("anchor.json.tmp-" + tag)
    tmp_manifest = dest / ("manifest.json.tmp-" + tag)
    written = ["lequtis.db", "anchor.json", "manifest.json", tmp_db.name, tmp_anchor.name, tmp_manifest.name]

    def fail(reason: str) -> dict:
        _remove_own_files(dest, written)
        if created_dir:
            try:
                dest.rmdir()
            except OSError:
                pass
        return {"ok": False, "reason": reason}

    try:
        # 1. SQLite online backup API into a temp file; journal mode DELETE so the copy is
        #    one self-contained file with no -wal or -shm beside it.
        src = sqlite3.connect(str(db_path()), timeout=30)
        try:
            dst = sqlite3.connect(str(tmp_db), isolation_level=None)
            try:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode = DELETE").fetchone()
            finally:
                dst.close()
        finally:
            src.close()
        for suffix in ("-wal", "-shm", "-journal"):
            side = Path(str(tmp_db) + suffix)
            if side.exists():
                side.unlink()
        os.chmod(tmp_db, 0o600)
        fd = os.open(str(tmp_db), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp_db, dest / "lequtis.db")
        # 2. anchor.json, byte for byte (a signed anchor keeps its mac).
        _write_new_file(tmp_anchor, anchor_bytes)
        os.replace(tmp_anchor, dest / "anchor.json")
        _fsync_dir(dest)
        # 3. the copy is opened and verified against its own anchor before anything is reported.
        v = _verify_snapshot(dest / "lequtis.db", anchor_doc)
        if not v.get("ok"):
            return fail(v.get("reason", "hash_mismatch"))
        manifest = {"schema": SCHEMA_REVISION, "events": v["events"], "tip": v["tip"],
                    "anchor_sha256": hashlib.sha256(anchor_bytes).hexdigest(),
                    "db_sha256": _sha256_file(dest / "lequtis.db"), "created": now()}
        _write_new_file(tmp_manifest, (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
        os.replace(tmp_manifest, dest / "manifest.json")
        _fsync_dir(dest)
        # 4. the directory as a whole must pass the same check restore will apply.
        check, detail = _check_dir(dest)
        if not check.get("ok"):
            return fail(check.get("reason", "manifest_mismatch"))
        return {"ok": True, "to": str(dest), "events": v["events"], "tip": v["tip"],
                "db_sha256": manifest["db_sha256"], "anchor_sha256": manifest["anchor_sha256"],
                "anchor_authenticated": bool(v.get("anchor_authenticated"))}
    except Exception:
        _remove_own_files(dest, written)
        if created_dir:
            try:
                dest.rmdir()
            except OSError:
                pass
        raise


def restore(frm: str, to: str) -> dict:
    """System 8a: restore a verified backup into a new state directory and verify it there.
    Never reads or writes the live state directory."""
    try:
        return _restore(Path(frm), Path(to))
    except Exception as e:  # never a traceback on the CLI
        return {"ok": False, "reason": "error", "error": type(e).__name__}


def _restore(src: Path, dest: Path) -> dict:
    if _inside(dest, state_dir()):
        return {"ok": False, "reason": "dest_inside_state"}
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        return {"ok": False, "reason": "dest_not_empty"}
    if not src.is_dir():
        return {"ok": False, "reason": "manifest_mismatch"}
    # Validate the backup completely before a single byte is written.
    check, detail = _check_dir(src)
    if not check.get("ok"):
        return {"ok": False, "reason": check.get("reason", "manifest_mismatch")}
    created_dir = False
    if not dest.exists():
        dest.mkdir(parents=True, mode=0o700)
        created_dir = True
    written = list(BACKUP_FILES)
    try:
        for name in BACKUP_FILES:
            _write_new_file(dest / name, (src / name).read_bytes())
        _fsync_dir(dest)
        check2, detail2 = _check_dir(dest)
        if not check2.get("ok"):
            _remove_own_files(dest, written)
            if created_dir:
                try:
                    dest.rmdir()
                except OSError:
                    pass
            return {"ok": False, "reason": check2.get("reason", "manifest_mismatch")}
        v = detail2["verify"]
        return {"ok": True, "from": str(src), "to": str(dest), "events": v["events"], "tip": v["tip"],
                "anchor_authenticated": bool(v.get("anchor_authenticated"))}
    except Exception:
        _remove_own_files(dest, written)
        if created_dir:
            try:
                dest.rmdir()
            except OSError:
                pass
        raise


# ---- system 8b: the outbox ---------------------------------------------------
def _gapped_outbox_ids(db: sqlite3.Connection) -> set:
    """Outbox rows that already have a chained outbox.gap event."""
    out = set()
    for r in db.execute("SELECT payload FROM events WHERE event_type='outbox.gap' ORDER BY seq").fetchall():
        p = json.loads(r["payload"])
        if p.get("outbox_id"):
            out.add(p["outbox_id"])
    return out


def _pending_outbox_rows(db: sqlite3.Connection) -> list:
    """Every outbox row still pending (empty on a pre-8b shape)."""
    try:
        return db.execute("SELECT * FROM outbox WHERE state='pending' ORDER BY created, id").fetchall()
    except sqlite3.OperationalError:
        return []  # pre-8b shape
def _open_outbox_rows(db: sqlite3.Connection) -> list:
    """FINDING S8b-2 ruling (r2): every outbox row not yet delivered, i.e. pending OR
    attempt_recorded (a row left by a failed send or a crash). Empty on a pre-8b shape."""
    try:
        return db.execute("SELECT * FROM outbox WHERE state IN ('pending','attempt_recorded') "
                          "ORDER BY created, id").fetchall()
    except sqlite3.OperationalError:
        return []


def _outbox_gap_items(db: sqlite3.Connection, rows=None) -> list:
    """Rows that have no outbox.gap yet: a gap is due at the next approved external claim
    (pending rows only, frozen O3) or at review.closed (pending AND attempt_recorded rows,
    FINDING S8b-2 ruling). A pending row merely waiting for the operator's deliver is not a
    gap until one of those happens; attempt_recorded rows are surfaced by review only."""
    gapped = _gapped_outbox_ids(db)
    rows = _pending_outbox_rows(db) if rows is None else rows
    return [r for r in rows if r["id"] not in gapped]


def _outbox_append_gaps(db: sqlite3.Connection, include_attempt: bool = False) -> list:
    """Append one outbox.gap {outbox_id, agenda_id, idempotency_key} per due row, inside the
    caller's open transaction. Returns the outbox ids gapped. At an approved external claim
    (include_attempt False) only pending rows are gapped; review passes True so a row left
    attempt_recorded by a failed send or a crash is surfaced too (FINDING S8b-2 ruling)."""
    out = []
    rows = _open_outbox_rows(db) if include_attempt else _pending_outbox_rows(db)
    for r in _outbox_gap_items(db, rows):
        _append_event(db, "outbox.gap", {"outbox_id": r["id"], "agenda_id": r["agenda_id"],
                                         "idempotency_key": r["idempotency_key"]})
        out.append(r["id"])
    return out


def _provider_ledger_entries() -> list | None:
    """The provider's signed ledger (LEQUTIS_PROVIDER_LEDGER, key LEQUTIS_PROVIDER_KEY_FILE):
    one JSON object per line, each with an HMAC-SHA256 sig over its canonical JSON without
    sig. None when the provider's truth cannot be read or trusted: env missing, file
    unreadable, bad line, or any signature invalid. Never read from the outbox."""
    lp = os.environ.get("LEQUTIS_PROVIDER_LEDGER")
    kp = os.environ.get("LEQUTIS_PROVIDER_KEY_FILE")
    if not lp or not kp:
        return None
    try:
        key = Path(kp).read_text().strip().encode()
        if not key:
            return None
        text = Path(lp).read_text()
    except (OSError, UnicodeDecodeError):
        return None
    entries = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            return None
        if not isinstance(e, dict) or not isinstance(e.get("sig"), str):
            return None
        body = {k: v for k, v in e.items() if k != "sig"}
        want = hmac.new(key, canonical(body).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(e["sig"], want):
            return None
        if not isinstance(e.get("receipt_id"), str) or not isinstance(e.get("idempotency_key"), str):
            return None
        entries.append(e)
    return entries


def _receipt_confirmed(entries, receipt, idempotency_key: str) -> bool:
    """True when the provider's signed ledger holds an entry with this receipt_id and
    idempotency_key, and the receipt names that same idempotency_key."""
    if entries is None or not isinstance(receipt, dict):
        return False
    rid, ikey = receipt.get("receipt_id"), receipt.get("idempotency_key")
    if not isinstance(rid, str) or not isinstance(ikey, str) or ikey != idempotency_key:
        return False
    return any(e.get("receipt_id") == rid and e.get("idempotency_key") == ikey for e in entries)


def _outbox_receipt_check(db: sqlite3.Connection, rows) -> tuple[str | None, str | None]:
    """System 8b (DESIGN 5.5): every outbox.delivered event's receipt, and every row stored
    delivered, must be confirmed by the provider's signed ledger, never by the outbox alone.
    Returns (reason, outbox_id) or (None, None)."""
    try:
        delivered = db.execute("SELECT * FROM outbox WHERE state='delivered' ORDER BY created, id").fetchall()
    except sqlite3.OperationalError:
        delivered = []  # pre-8b shape
    events = [json.loads(r["payload"]) for r in rows if r["event_type"] == "outbox.delivered"]
    if not delivered and not events:
        return None, None
    entries = _provider_ledger_entries()
    for r in delivered:
        try:
            receipt = json.loads(r["receipt"]) if r["receipt"] else None
        except ValueError:
            receipt = None
        if not _receipt_confirmed(entries, receipt, str(r["idempotency_key"] or "")):
            return "receipt_unconfirmed", r["id"]
    for p in events:
        if not _receipt_confirmed(entries, p.get("receipt"), str(p.get("idempotency_key") or "")):
            return "receipt_unconfirmed", p.get("outbox_id")
    return None, None


# ---- system 7: nightly review ------------------------------------------------
def _utc_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _review_counts(rows, from_seq: int, to_seq: int) -> dict:
    """Event type -> count over the half-open range (from_seq, to_seq]."""
    counts: dict = {}
    for r in rows:
        if from_seq < r["seq"] <= to_seq:
            counts[r["event_type"]] = counts.get(r["event_type"], 0) + 1
    return dict(sorted(counts.items()))


def _review_items(db: sqlite3.Connection, rows, ts: str) -> list:
    """Open items, ids and kinds only (DESIGN 5.4a): never memory content, never a task
    payload or goal argument."""
    items = []
    for r in db.execute("SELECT id, status FROM agenda ORDER BY id").fetchall():
        if r["status"] == "awaiting_approval":
            items.append({"kind": "awaiting_approval", "agenda_id": r["id"]})
        elif r["status"] == "parked":
            items.append({"kind": "parked", "agenda_id": r["id"]})
    recorded = _recorded_approvals(db)
    consumed = set(_consumed_approval_ids(db))
    for r in db.execute("SELECT payload FROM events WHERE event_type='approval.consumed' ORDER BY seq").fetchall():
        p = json.loads(r["payload"])
        if p.get("approval_id"):
            consumed.add(p["approval_id"])
    for aid, p in sorted(recorded.items()):
        if aid in consumed or p.get("consumed_execution_id"):
            continue
        if str(p.get("expires", "")) and p["expires"] <= ts:
            items.append({"kind": "approval_expired_unconsumed", "approval_id": aid,
                          "agenda_id": p.get("agenda_id")})
    for r in _open_outbox_rows(db):
        # System 8b: every row still pending or attempt_recorded at review is a gap (one
        # raised at an earlier claim or review, or due now when review.closed is appended;
        # FINDING S8b-2 ruling for attempt_recorded); the report lists it, ids only
        # (DESIGN 5.4a). It clears only when the row is delivered or reconciled.
        items.append({"kind": "outbox_gap", "outbox_id": r["id"], "agenda_id": r["agenda_id"],
                      "idempotency_key": r["idempotency_key"]})
    anchor = _read_anchor()
    if anchor is not None and _anchor_relation(rows, anchor) == "anchor_behind":
        items.append({"kind": "anchor_lag", "anchor_events": anchor.get("events"), "events": len(rows)})
    return items


def _review_report_path(reviews: Path, day: str) -> Path:
    """reviews/<date>.json, then -2.json, -3.json ... The first name that does not exist."""
    first = reviews / ("%s.json" % day)
    if not first.exists() and not first.is_symlink():
        return first
    n = 2
    while n < 1000:
        cand = reviews / ("%s-%d.json" % (day, n))
        if not cand.exists() and not cand.is_symlink():
            return cand
        n += 1
    raise RuntimeError("review report names exhausted")


def review() -> dict:
    """System 7: read-only review. Counts the events after the last review.closed up to the
    tip, lists open items (ids and kinds only), writes a 0600 O_EXCL JSON report under
    reviews/ in the state dir, then appends review.closed {from_seq, to_seq, events,
    report_sha256}. Never changes agenda, tasks, executions or memory."""
    try:
        return _review()
    except Exception as e:  # never a traceback on the CLI
        return {"ok": False, "reason": "error", "error": type(e).__name__}


def _review() -> dict:
    init()
    # FINDING S7-3 (r2): the whole read-decide-append sequence runs under the SQLite write
    # lock (BEGIN IMMEDIATE). The last review.closed seq and the tip are re-read inside the
    # lock, so a second review that was waiting takes the range after the first one's marker
    # (events 0 if nothing else happened) and can never claim the same events twice. The
    # report file, its sha256 and the review.closed row are produced from that one locked
    # read, so the recorded range always matches the report.
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
            ts = now()
            tip = rows[-1]["seq"] if rows else 0
            closed = [r["seq"] for r in rows if r["event_type"] == "review.closed"]
            from_seq = closed[-1] if closed else 0
            counts = _review_counts(rows, from_seq, tip)
            items = _review_items(db, rows, ts)
            report = {"schema": SCHEMA_REVISION, "generated": ts, "from_seq": from_seq, "to_seq": tip,
                      "events": tip - from_seq, "counts": counts, "items": items}
            data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
            reviews = state_dir() / "reviews"
            reviews.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(reviews, 0o700)
            except OSError:
                pass
            path = _review_report_path(reviews, _utc_date())
            _write_new_file(path, data)
            _fsync_dir(reviews)
            report_sha = hashlib.sha256(data).hexdigest()
            payload = {"from_seq": from_seq, "to_seq": tip, "events": tip - from_seq,
                       "report_sha256": report_sha}
            gaps = _outbox_append_gaps(db, include_attempt=True)  # outbox.gap where due, before review.closed
            seq = _append_event(db, "review.closed", payload)
            # r2 (S7-3, Q ruling): the anchor sync is done before COMMIT, on the locked
            # connection, so the anchor written is the one for this range and no other
            # writer can have moved the tip between the read and the sync.
            last = db.execute("SELECT event_hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
            total = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            _write_anchor(total, last["event_hash"] if last else GENESIS, db=db)
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    finally:
        db.close()
    out = dict(report)
    out["report"] = str(path)
    out["report_sha256"] = report_sha
    out["review_closed_seq"] = seq
    if gaps:
        out["gaps"] = gaps
    return out
def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "init":
        print(json.dumps(init(), indent=2))
    elif cmd == "goal":
        print(json.dumps(add_goal(" ".join(argv[2:])), indent=2))
    elif cmd == "run-once":
        r = run_once()
        print(json.dumps(r, indent=2))
        return 0 if r["status"] in ("succeeded", "idle") else 1
    elif cmd == "status":
        print(json.dumps(status(), indent=2))
    elif cmd == "verify":
        r = verify_chain()
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    elif cmd == "reanchor":
        args = argv[2:]
        operator = "--operator" in args
        reason = None
        if "--reason" in args:
            i = args.index("--reason")
            reason = " ".join(args[i + 1:]) or None
        r = reanchor(operator=operator, reason=reason)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    elif cmd == "recover":
        print(json.dumps(recover(), indent=2))
    elif cmd == "reopen":
        args = argv[2:]
        if not args or args[0].startswith("-"):
            print("usage: lequtis.py reopen <agenda_id> --operator --reason <text>", file=sys.stderr)
            return 2
        operator = "--operator" in args
        reason = None
        if "--reason" in args:
            i = args.index("--reason")
            reason = " ".join(args[i + 1:]) or None
        r = reopen(args[0], operator=operator, reason=reason)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    elif cmd == "anchor-signing":
        args = argv[2:]
        if not args or args[0] != "off":
            print("usage: lequtis.py anchor-signing off --operator --reason <text>", file=sys.stderr)
            return 2
        operator = "--operator" in args
        reason = None
        if "--reason" in args:
            i = args.index("--reason")
            reason = " ".join(args[i + 1:]) or None
        r = anchor_signing_off(operator=operator, reason=reason)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1
    elif cmd == "backup":
        args = argv[2:]
        if "--to" not in args or args.index("--to") + 1 >= len(args):
            print("usage: lequtis.py backup --to <dir>", file=sys.stderr)
            return 2
        r = backup(args[args.index("--to") + 1])
        print(json.dumps(r, indent=2))
        return 0 if r.get("ok") else 1
    elif cmd == "review":
        r = review()
        print(json.dumps(r, indent=2))
        return 0 if "error" not in r or "from_seq" in r else 1
    elif cmd == "restore":
        args = argv[2:]
        if "--from" not in args or "--to" not in args:
            print("usage: lequtis.py restore --from <dir> --to <newdir>", file=sys.stderr)
            return 2
        fi, ti = args.index("--from"), args.index("--to")
        if fi + 1 >= len(args) or ti + 1 >= len(args):
            print("usage: lequtis.py restore --from <dir> --to <newdir>", file=sys.stderr)
            return 2
        r = restore(args[fi + 1], args[ti + 1])
        print(json.dumps(r, indent=2))
        return 0 if r.get("ok") else 1
    else:
        print("usage: lequtis.py init | goal <title> | run-once | status | verify | reanchor [--operator --reason <text>] | recover"
              " | reopen <agenda_id> --operator --reason <text> | anchor-signing off --operator --reason <text>"
              " | backup --to <dir> | restore --from <dir> --to <newdir> | review"
              "   (approvals are recorded only by core/operator_tool.py approve <agenda_id> --reason <text>)", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
