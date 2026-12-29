#!/usr/bin/env python3
"""Separate-process verifier. Checks the acceptance criterion sealed at claim time
against the staged memory row (or, for a read-only sense, the absence of one), the
artifact the worker wrote, and the persisted memory table where the criterion says so.
It never reads a hash the worker supplied, and it checks the seal against the chained
event log.

Criterion types (ACCEPT_TYPES):
  memory_equals   remember: (kind semantic, the default) or log: (kind episodic, accept carries
                  kind): one staged row keyed memory:<corr>, kind as accepted, content == text;
                  artifact content == text.
  note_equals     note <label>: <text>: one staged row keyed memory:<corr>, kind note:<label>,
                  content == text; artifact kind == note:<label>, label == <label>, content == text.
  memory_present  recall: <text>: read-only. No staged row. The memory table must hold at least
                  one ACTIVE row with content == text (else memory_absent), exactly the rows the
                  artifact names, and found must agree. Superseded and forgotten rows are invisible.
  memory_forgotten forget: <text>: red. No staged row. At least one ACTIVE row must match the
                  text by content hash (else memory_absent; nothing is changed by a rejected
                  forget); artifact memory_ids, found and content_sha256 must agree with the
                  matching rows. The verifier only reads here: the kernel blanks the rows on
                  acceptance.
"""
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

ACCEPT_TYPES = frozenset({"memory_equals", "note_equals", "memory_present", "memory_forgotten"})


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def _check_remember(db, accept, parsed, execution_id, corr, reasons):
    rows = db.execute(
        "SELECT kind, content FROM memory_staging WHERE execution_id=? AND idempotency_key=?",
        (execution_id, "memory:" + corr)).fetchall()
    expected_kind = accept.get("kind", "semantic")
    if len(rows) != 1:
        reasons.append("staged_memory_row_count")
    else:
        if rows[0]["kind"] != expected_kind:
            reasons.append("memory_kind_mismatch")
        if rows[0]["content"] != accept["text"]:
            reasons.append("memory_content_mismatch")
    if isinstance(parsed, dict) and parsed.get("content") != accept["text"]:
        reasons.append("artifact_content_mismatch")


def _check_note(db, accept, parsed, execution_id, corr, reasons):
    rows = db.execute(
        "SELECT kind, content FROM memory_staging WHERE execution_id=? AND idempotency_key=?",
        (execution_id, "memory:" + corr)).fetchall()
    if len(rows) != 1:
        reasons.append("staged_memory_row_count")
    else:
        if rows[0]["kind"] != accept["kind"]:
            reasons.append("memory_kind_mismatch")
        if rows[0]["content"] != accept["text"]:
            reasons.append("memory_content_mismatch")
    if isinstance(parsed, dict):
        if parsed.get("kind") != accept["kind"]:
            reasons.append("artifact_kind_mismatch")
        if parsed.get("label") != accept["label"]:
            reasons.append("artifact_label_mismatch")
        if parsed.get("content") != accept["text"]:
            reasons.append("artifact_content_mismatch")


def _check_recall(db, accept, parsed, execution_id, corr, reasons):
    # A sense must not stage anything: it reads persisted memory and writes only its artifact.
    staged = db.execute("SELECT COUNT(*) FROM memory_staging WHERE execution_id=?", (execution_id,)).fetchone()[0]
    if staged != 0:
        reasons.append("staged_memory_row_count")
    ids = [r["id"] for r in db.execute("SELECT id FROM memory WHERE content=? AND status='active' ORDER BY id", (accept["text"],))]
    # The criterion is memory_present: a sense that finds nothing fails closed.
    if not ids:
        reasons.append("memory_absent")
    if isinstance(parsed, dict):
        if parsed.get("memory_ids") != ids:
            reasons.append("artifact_memory_ids_mismatch")
        if parsed.get("found") is not bool(ids):
            reasons.append("artifact_found_mismatch")
        if parsed.get("content") != accept["text"]:
            reasons.append("artifact_content_mismatch")


def _check_forget(db, accept, parsed, execution_id, corr, reasons):
    # Deletion is red and only the kernel promotes it, after this verdict: the verifier reads
    # the active rows that match the text by content hash and checks the artifact against them.
    staged = db.execute("SELECT COUNT(*) FROM memory_staging WHERE execution_id=?", (execution_id,)).fetchone()[0]
    if staged != 0:
        reasons.append("staged_memory_row_count")
    h = hashlib.sha256(accept["text"].encode()).hexdigest()
    if accept.get("content_sha256") != h:
        reasons.append("criterion_malformed")
    ids = [r["id"] for r in db.execute(
        "SELECT id FROM memory WHERE status='active' AND content_sha256=? ORDER BY id", (h,))]
    if not ids:
        reasons.append("memory_absent")
    if isinstance(parsed, dict):
        if parsed.get("memory_ids") != ids:
            reasons.append("artifact_memory_ids_mismatch")
        if parsed.get("found") is not bool(ids):
            reasons.append("artifact_found_mismatch")
        if parsed.get("content_sha256") != h:
            reasons.append("artifact_hash_mismatch")


CHECKS = {"memory_equals": _check_remember, "note_equals": _check_note, "memory_present": _check_recall,
          "memory_forgotten": _check_forget}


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
                    check = CHECKS.get(accept.get("type"))
                    if check is None:
                        reasons.append("unsupported_criterion")
                    else:
                        try:
                            check(db, accept, parsed, a.execution_id, corr, reasons)
                        except (KeyError, TypeError):
                            reasons.append("criterion_malformed")
                        if task["status"] != "running" or ex["status"] != "running":
                            reasons.append("state_not_running")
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
