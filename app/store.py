"""Read-only access to the LeQutis kernel state for the phone app.

Never writes to the kernel DB and never imports core.lequtis (its helpers
call init()/event(), which write).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

MAX_TEXT = 2000


def _clip(text: Any) -> Any:
    if isinstance(text, str) and len(text) > MAX_TEXT:
        return text[:MAX_TEXT]
    return text


@contextmanager
def snapshot(db_path: Path) -> Iterator[sqlite3.Connection | None]:
    """Yield a read-only connection to a copy of the DB (WAL included).

    Yields None if the DB file does not exist.
    """
    db_path = Path(db_path)
    if not db_path.exists():
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="lequtis-app-") as tmp:
        snap = Path(tmp) / "snapshot.db"
        shutil.copy2(db_path, snap)
        for suffix in ("-wal", "-shm"):
            side = Path(str(db_path) + suffix)
            try:
                shutil.copy2(side, Path(str(snap) + suffix))
            except FileNotFoundError:
                continue
        conn = sqlite3.connect("file:" + str(snap.resolve()) + "?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only=ON")
            yield conn
        finally:
            conn.close()


def _has_table(conn: sqlite3.Connection | None, name: str) -> bool:
    if conn is None:
        return False
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _gates(gates_path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(gates_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return list(data.get("gates", []))


def today(conn: sqlite3.Connection | None, gates_path: Path) -> dict[str, Any]:
    agenda: list[dict[str, Any]] = []
    if _has_table(conn, "agenda"):
        rows = conn.execute(
            "SELECT id, title, status, priority, created, updated FROM agenda"
            " WHERE cancelled_at IS NULL AND status != 'cancelled'"
            " ORDER BY priority DESC, created ASC"
        ).fetchall()
        agenda = [{k: _clip(r[k]) for k in r.keys()} for r in rows]
    gates = [g for g in _gates(gates_path) if g.get("status") in {"OPEN", "PARTIAL"}]
    next_action = next((a for a in agenda if a["status"] == "open"), None)
    return {"agenda": agenda, "gates": gates, "next_action": next_action}


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def memory_search(
    conn: sqlite3.Connection | None, q: str, limit: int = 20
) -> list[dict[str, Any]]:
    q = (q or "").strip()
    if not q or not _has_table(conn, "memory"):
        return []
    limit = max(1, min(int(limit), 100))
    rows = conn.execute(
        "SELECT id, kind, content, created FROM memory"
        " WHERE content LIKE ? ESCAPE '\\' ORDER BY created DESC LIMIT ?",
        (f"%{_like_escape(q)}%", limit),
    ).fetchall()
    return [{k: _clip(r[k]) for k in r.keys()} for r in rows]


def _verify_chain(conn: sqlite3.Connection) -> dict[str, Any]:
    """Same formula as core.lequtis.verify_event_chain, over the snapshot."""
    rows = conn.execute(
        "SELECT seq, ts, event_type, payload, previous_hash, event_hash"
        " FROM events ORDER BY seq ASC"
    ).fetchall()
    if not rows:
        return {"ok": True, "count": 0, "tip": "GENESIS"}
    prev = "GENESIS"
    for r in rows:
        raw = prev + "|" + r["ts"] + "|" + r["event_type"] + "|" + r["payload"]
        digest = hashlib.sha256(raw.encode()).hexdigest()
        if r["previous_hash"] != prev:
            return {"ok": False, "count": len(rows), "broken_at": r["seq"],
                    "reason": "previous_hash_mismatch"}
        if r["event_hash"] != digest:
            return {"ok": False, "count": len(rows), "broken_at": r["seq"],
                    "reason": "event_hash_mismatch"}
        prev = r["event_hash"]
    return {"ok": True, "count": len(rows), "tip": prev}


def evidence(conn: sqlite3.Connection | None, limit: int = 50) -> dict[str, Any]:
    if not _has_table(conn, "events"):
        return {"events": [], "chain": {"ok": True, "count": 0, "tip": "GENESIS"}}
    limit = max(1, min(int(limit), 200))
    rows = conn.execute(
        "SELECT seq, ts, event_type, payload FROM events ORDER BY seq DESC LIMIT ?",
        (limit,),
    ).fetchall()
    events = [{k: _clip(r[k]) for k in r.keys()} for r in rows]
    return {"events": events, "chain": _verify_chain(conn)}


def status(conn: sqlite3.Connection | None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "initialised": False, "memory": 0, "open_agenda": 0, "events": 0,
        "last_heartbeat": None, "last_loop_run": None,
    }
    if not (_has_table(conn, "events") and _has_table(conn, "memory")):
        return out
    out["initialised"] = True
    out["memory"] = conn.execute("SELECT COUNT(*) FROM memory").fetchone()[0]
    out["events"] = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    if _has_table(conn, "agenda"):
        out["open_agenda"] = conn.execute(
            "SELECT COUNT(*) FROM agenda WHERE status='open'").fetchone()[0]
    hb = conn.execute(
        "SELECT ts FROM events WHERE event_type='heartbeat' ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    out["last_heartbeat"] = hb["ts"] if hb else None
    if _has_table(conn, "loop_runs"):
        lr = conn.execute(
            "SELECT correlation_id, phase, status, updated FROM loop_runs"
            " ORDER BY updated DESC LIMIT 1").fetchone()
        out["last_loop_run"] = dict(lr) if lr else None
    return out
