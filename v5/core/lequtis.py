#!/usr/bin/env python3
"""LeQutis v5.5 skeleton: one spine, one chain, crash-consistent audit, senses and actions.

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
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_REVISION = "lequtis-os-kernel-5.5"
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


def _write_anchor(count: int, tip: str) -> None:
    # Per-pid, exclusively created temp file so concurrent writers cannot clobber each other.
    tmp = anchor_path().with_name(f"anchor.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"events": count, "tip": tip}, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, anchor_path())
    finally:
        if tmp.exists():
            tmp.unlink()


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
    """Recorded no-op migration for a 5.4-labelled state dir whose schema shape already matches.
    A migration must never bless a chain: it verifies against the existing anchor first and
    refuses, leaving revision, chain and anchor untouched, unless the chain reproduces it."""
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" not in names:
            return
        rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
        if not (rev and rev["value"] == "lequtis-os-kernel-5.4" and _shape_matches(db)):
            return
        from_rev = rev["value"]
    check = verify_chain()
    if not check.get("ok"):
        raise SystemExit(
            f"schema guard: migration refused, {check.get('reason')} "
            f"(events {check.get('events')}, anchor_events {check.get('anchor_events')}); "
            "repair with 'verify' and an operator 'reanchor --operator' first")
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _append_event(db, "schema.migrated", {"from": from_rev, "to": SCHEMA_REVISION,
                                              "kind": "no-op", "schema_shape": "identical"})
        db.execute("UPDATE identity SET value=? WHERE key='schema_revision'", (SCHEMA_REVISION,))
        db.execute("COMMIT")
    _sync_anchor()


def init() -> dict:
    _migrate_54_noop()
    with connect() as db:
        names = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "identity" in names:
            rev = db.execute("SELECT value FROM identity WHERE key='schema_revision'").fetchone()
            if rev and rev["value"] != SCHEMA_REVISION:
                raise SystemExit(f"schema guard: database is {rev['value']}, not {SCHEMA_REVISION}")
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


def _shape_matches(db: sqlite3.Connection) -> bool:
    """True when the on-disk schema has exactly the tables and columns SCHEMA defines."""
    ref = sqlite3.connect(":memory:")
    ref.row_factory = sqlite3.Row
    try:
        ref.executescript(SCHEMA)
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


def verify_chain() -> dict:
    if not db_path().exists():
        return {"ok": False, "reason": "no_database", "events": 0}
    with connect() as db:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
    tip, broken = _chain_check(rows)
    if broken is not None:
        return {"ok": False, "events": len(rows), "broken_at": broken, "reason": "hash_mismatch"}
    anchor = _read_anchor()
    if anchor is None:
        return {"ok": False, "events": len(rows), "tip": tip, "reason": "anchor_missing"}
    rel = _anchor_relation(rows, anchor)
    if rel == "ok":
        return {"ok": True, "events": len(rows), "tip": tip}
    return {"ok": False, "events": len(rows), "tip": tip, "reason": rel, "anchor_events": anchor.get("events")}


def reanchor(operator: bool = False, reason: str | None = None) -> dict:
    """Repair for a lagging anchor. The chain must be internally valid and the anchor
    must be a strict prefix. Advancing the anchor past the anchored prefix is only
    allowed with a recorded operator decision, because events appended after the anchor
    are not yet authenticated and a DB-only writer could have appended them."""
    if not db_path().exists():
        return {"ok": False, "reason": "no_database"}
    with connect() as db:
        rows = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
    tip, broken = _chain_check(rows)
    if broken is not None:
        return {"ok": False, "reason": "hash_mismatch", "broken_at": broken}
    anchor = _read_anchor()
    if anchor is None:
        return {"ok": False, "reason": "anchor_missing_requires_operator"}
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
        db.execute("INSERT INTO agenda(id,title,status,idempotency_key,created,updated) VALUES (?,?,?,?,?,?)",
                   (gid, title, "open", key, ts, ts))
        _append_event(db, "goal.created", {"agenda_id": gid, "title": title, "key": key})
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


def _act_recall(exec_id: str, corr: str, args: dict) -> dict:
    """A sense: reads persisted memory only. Writes nothing to staging."""
    with connect() as db:
        ids = [r["id"] for r in db.execute("SELECT id FROM memory WHERE content=? ORDER BY id", (args["text"],))]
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
}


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
            attempts = db.execute("SELECT COUNT(*) FROM tasks WHERE agenda_id=? AND status='failed'",
                                  (ex["agenda_id"],)).fetchone()[0]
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


def run_once() -> dict:
    """The one spine. Claims the next open goal, writes task and execution rows,
    seals the criterion, acts (staging, or a read-only observation) into an artifact,
    verifies in a separate process, and promotes state only on acceptance. State and
    audit events share one transaction."""
    init()
    recover()
    corr = str(uuid.uuid4())
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        g = db.execute("SELECT * FROM agenda WHERE status='open' ORDER BY created, id LIMIT 1").fetchone()
        if g is None:
            db.execute("COMMIT")
            return {"status": "idle", "evidence_label": EVIDENCE_LABEL}
        action, args = _parse_action(g["title"])
        spec = ACTIONS.get(action)
        task_id, exec_id, ts = str(uuid.uuid4()), str(uuid.uuid4()), now()
        tkey = f"{g['id']}:attempt:{uuid.uuid4().hex[:8]}"
        accept = spec["accept"](args) if spec else {"type": "unsupported"}
        payload = {"text": args.get("text", g["title"]), "accept": accept}
        if spec is None:
            payload["raw"] = g["title"]
        csha = seal(accept)
        db.execute("INSERT INTO tasks(id,agenda_id,idempotency_key,title,action,status,payload,created,updated) VALUES (?,?,?,?,?,?,?,?,?)",
                   (task_id, g["id"], tkey, g["title"], action, "running", json.dumps(payload, sort_keys=True), ts, ts))
        db.execute("INSERT INTO executions(id,task_id,agenda_id,correlation_id,status,criterion_sha256,worker_pid,worker_start,started) VALUES (?,?,?,?,?,?,?,?,?)",
                   (exec_id, task_id, g["id"], corr, "running", csha, os.getpid(), _proc_start(os.getpid()), ts))
        db.execute("UPDATE agenda SET status='running', updated=? WHERE id=?", (ts, g["id"]))
        _append_event(db, "goal.claimed", {"agenda_id": g["id"], "correlation_id": corr, "execution_id": exec_id})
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
            attempts = db.execute("SELECT COUNT(*) FROM tasks WHERE agenda_id=? AND status='failed'",
                                  (g["id"],)).fetchone()[0]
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
        return fail("verifier_rejected:" + str(verdict.get("reason")))
    ts = now()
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
        else:
            if len(st) != 1:
                db.execute("ROLLBACK")
                db.close()
                return fail("staging_row_count")
            db.execute("INSERT INTO memory(id,idempotency_key,kind,content,created,updated) VALUES (?,?,?,?,?,?)",
                       (st[0]["id"], st[0]["idempotency_key"], st[0]["kind"], st[0]["content"], st[0]["created"], ts))
            db.execute("DELETE FROM memory_staging WHERE execution_id=?", (exec_id,))
            db.execute("UPDATE executions SET status='succeeded', verdict='accepted', reason='ok', finished=? WHERE id=?", (ts, exec_id))
            result = {"memory_id": memory_id, "content": args["text"]}
            if action == "note":
                result["kind"] = "note:" + args["label"]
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
    _sync_anchor()
    return {"status": "succeeded", "agenda_id": g["id"], "task_id": task_id, "execution_id": exec_id,
            "correlation_id": corr, "action": action, "memory_id": memory_id, "evidence_label": EVIDENCE_LABEL}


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
        goals = [dict(r) for r in db.execute("SELECT title,status FROM agenda ORDER BY created")]
    return {"initialised": True, "schema": SCHEMA_REVISION, "counts": counts, "goals": goals, "chain": verify_chain()}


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
    else:
        print("usage: lequtis.py init | goal <title> | run-once | status | verify | reanchor [--operator --reason <text>] | recover", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
