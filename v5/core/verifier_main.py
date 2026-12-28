#!/usr/bin/env python3
"""Separate-process verifier. Checks the acceptance criterion sealed at claim time
against the staged memory row and the artifact the worker wrote. It never reads a
hash the worker supplied, and it checks the seal against the chained event log."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--execution-id", required=True)
    p.add_argument("--artifact-root", required=True)
    p.add_argument("--challenge", required=True)
    a = p.parse_args(argv)
    if not Path(a.db).is_file():
        sys.stderr.write("database does not exist\n")
        return 2
    db = sqlite3.connect(a.db, timeout=30)
    db.row_factory = sqlite3.Row
    reasons: list[str] = []
    digest = None
    verdict = "rejected"
    corr = None
    try:
        db.execute("BEGIN IMMEDIATE")
        ex = db.execute("SELECT * FROM executions WHERE id=?", (a.execution_id,)).fetchone()
        if ex is None:
            reasons.append("missing_execution")
        else:
            corr = ex["correlation_id"]
            task = db.execute("SELECT * FROM tasks WHERE id=?", (ex["task_id"],)).fetchone()
            if ex["verifier_challenge"] != a.challenge:
                reasons.append("challenge_mismatch")
            if ex["status"] != "running":
                reasons.append("execution_not_running")
            if task is None:
                reasons.append("missing_task")
            if not reasons:
                payload = json.loads(task["payload"])
                accept = payload.get("accept") or {}
                # Seal: the hash of the criterion recorded at claim time in the execution row
                # and in the hash-chained event log must match the task payload in use now.
                live = hashlib.sha256(canonical(accept).encode()).hexdigest()
                sealed_events = []
                for row in db.execute("SELECT payload FROM events WHERE event_type='criterion.sealed' ORDER BY seq"):
                    ep = json.loads(row["payload"])
                    if ep.get("correlation_id") == corr:
                        sealed_events.append(ep.get("criterion_sha256"))
                if live != ex["criterion_sha256"]:
                    reasons.append("criterion_seal_mismatch")
                if len(sealed_events) != 1 or sealed_events[0] != live:
                    reasons.append("criterion_event_mismatch")
                art = Path(a.artifact_root) / (ex["artifact_relpath"] or "")
                if not ex["artifact_relpath"] or not art.is_file() or art.is_symlink():
                    reasons.append("artifact_missing")
                else:
                    data = art.read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    try:
                        parsed = json.loads(data.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        parsed = None
                    if not isinstance(parsed, dict) or parsed.get("correlation_id") != corr:
                        reasons.append("artifact_correlation_mismatch")
                    if accept.get("type") == "memory_equals":
                        rows = db.execute(
                            "SELECT content FROM memory_staging WHERE execution_id=? AND idempotency_key=?",
                            (a.execution_id, "memory:" + corr)).fetchall()
                        if len(rows) != 1:
                            reasons.append("staged_memory_row_count")
                        elif rows[0]["content"] != accept["text"]:
                            reasons.append("memory_content_mismatch")
                        if isinstance(parsed, dict) and parsed.get("content") != accept["text"]:
                            reasons.append("artifact_content_mismatch")
                        if task["status"] != "running" or ex["status"] != "running":
                            reasons.append("state_not_running")
                    else:
                        reasons.append("unsupported_criterion")
                if not reasons:
                    verdict = "accepted"
        db.execute(
            "INSERT INTO verifier_observations(id,execution_id,correlation_id,artifact_sha256,verdict,reason,verifier_pid,worker_self_report_consulted,created) VALUES (?,?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), a.execution_id, corr, digest, verdict, "ok" if verdict == "accepted" else ",".join(reasons),
             os.getpid(), 0, now()))
        db.execute("COMMIT")
    except Exception as exc:  # noqa: BLE001
        try:
            db.execute("ROLLBACK")
        except sqlite3.DatabaseError:
            pass
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        return 3
    finally:
        db.close()
    sys.stdout.write(json.dumps({"execution_id": a.execution_id, "correlation_id": corr, "verdict": verdict,
                                 "reason": "ok" if verdict == "accepted" else ",".join(reasons),
                                 "artifact_sha256": digest, "verifier_pid": os.getpid(),
                                 "worker_self_report_consulted": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
