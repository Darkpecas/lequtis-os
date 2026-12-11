#!/usr/bin/env python3
"""
Nightly self-care review: LeQutis audits her own kernel while Alan sleeps.

Route 1 ("Real jobs in her kernel"): the kernel does the work and keeps the
record; Hermes only keeps time (03:00) and carries the result (11:00).

What it does, in order — eight read-only checks and one decision:
  1. hash_chain      the event chain verifies end to end
  2. db_integrity    SQLite quick_check reports ok
  3. failed_tasks    no task is sitting in 'failed'
  4. stuck_tasks     no task has been 'running' for more than 6 hours
  5. stale_goals     no open goal is older than 7 days without progress
  6. loop_crashes    no loop run crashed in the last 7 days
  7. missed_nights   the previous nightly report is from last night
  8. disk_space      the state disk has room left
  Decision: rank the suggestions, apply Alan's earlier answers, and ask
  him one yes/no/later question about the top one.

Limits (Route 1): it reads, summarises, flags and proposes. It never
deletes, spends, merges or touches access. Its only writes are its own
report files; the loop around it writes the usual audited events.

Alan's answers (Test 6, "evolves"): an answer is stored as a memory of
kind 'alan_answer' with a content hash. On the next review:
  no     -> that suggestion is not raised again for 30 days
  later  -> that suggestion drops in priority
  yes    -> that suggestion is kept at the top until it is resolved
Every proposal cites the answer records that changed it, so the effect
can be checked by replaying with the answer withheld, changed, or swapped
for an unrelated one.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

CHECK_CODES = (
    "hash_chain",
    "db_integrity",
    "failed_tasks",
    "stuck_tasks",
    "stale_goals",
    "loop_crashes",
    "missed_nights",
    "disk_space",
)
ANSWER_KIND = "alan_answer"
ANSWER_VERDICTS = ("yes", "no", "later")
SUPPRESS_DAYS = 30
STUCK_HOURS = 6
STALE_GOAL_DAYS = 7
CRASH_WINDOW_DAYS = 7
MIN_FREE_BYTES = 2 * 1024**3
MIN_FREE_RATIO = 0.10
MAX_BRIEFING_LINES = 6

# Base priority (higher = raised first) and the plain-English suggestion.
SUGGESTIONS: dict[str, tuple[int, str]] = {
    "hash_chain": (100, "Her event chain is broken. Stop new work and restore from the last good snapshot."),
    "db_integrity": (95, "Her database failed its integrity check. Take a snapshot and run a repair on a copy."),
    "missed_nights": (80, "Last night's review is missing. Check the 03:00 timer; the three-night count restarts."),
    "loop_crashes": (70, "Her loop crashed this week. Read the crash record and fix the cause."),
    "failed_tasks": (60, "Some tasks failed. Review them and approve a retry or close them."),
    "stuck_tasks": (55, "A task has been running for hours. Check it is not stuck."),
    "disk_space": (50, "Disk space is low. Clear old logs or caches before it fills."),
    "stale_goals": (30, "Some goals have sat open for over a week. Close them or give them a next step."),
}


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _finding(code: str, ok: bool, detail: str, count: int = 0) -> dict[str, Any]:
    return {"code": code, "ok": ok, "detail": detail, "count": count}


def run_checks(
    connect: Callable[[], sqlite3.Connection],
    verify_chain: Callable[[], dict[str, Any]],
    report_dir: Path,
    now: datetime,
    disk_usage: Callable[[str], Any] = shutil.disk_usage,
) -> list[dict[str, Any]]:
    """Run the eight read-only checks. Never raises: a check that errors fails."""
    findings: list[dict[str, Any]] = []

    def guarded(code: str, fn: Callable[[], dict[str, Any]]) -> None:
        try:
            findings.append(fn())
        except Exception as exc:  # noqa: BLE001 - a broken check is a finding
            findings.append(_finding(code, False, f"check errored: {exc}"))

    def hash_chain() -> dict[str, Any]:
        chain = verify_chain()
        if chain.get("ok"):
            return _finding("hash_chain", True, f"{chain.get('count', 0)} events verified")
        return _finding("hash_chain", False, f"broken at event {chain.get('broken_at')}: {chain.get('reason')}")

    def db_integrity() -> dict[str, Any]:
        with closing(connect()) as db:
            result = db.execute("PRAGMA quick_check").fetchone()[0]
        return _finding("db_integrity", result == "ok", f"quick_check: {result}")

    def failed_tasks() -> dict[str, Any]:
        with closing(connect()) as db:
            n = db.execute("SELECT COUNT(*) FROM tasks WHERE status='failed'").fetchone()[0]
        return _finding("failed_tasks", n == 0, f"{n} failed task(s)", n)

    def stuck_tasks() -> dict[str, Any]:
        cutoff = now - timedelta(hours=STUCK_HOURS)
        with closing(connect()) as db:
            rows = db.execute(
                # Her own review task is 'running' while it checks; never flag itself.
                "SELECT updated FROM tasks WHERE status='running' AND action!='nightly_review'"
            ).fetchall()
        n = sum(1 for (u,) in rows if (_parse_ts(u) or now) < cutoff)
        return _finding("stuck_tasks", n == 0, f"{n} task(s) running over {STUCK_HOURS}h", n)

    def stale_goals() -> dict[str, Any]:
        cutoff = now - timedelta(days=STALE_GOAL_DAYS)
        with closing(connect()) as db:
            rows = db.execute(
                "SELECT title, updated FROM agenda WHERE status='open'"
            ).fetchall()
        n = sum(
            1
            for (title, u) in rows
            if not str(title).startswith("Nightly self-care review")
            and (_parse_ts(u) or now) < cutoff
        )
        return _finding("stale_goals", n == 0, f"{n} open goal(s) untouched for {STALE_GOAL_DAYS}+ days", n)

    def loop_crashes() -> dict[str, Any]:
        cutoff = now - timedelta(days=CRASH_WINDOW_DAYS)
        with closing(connect()) as db:
            rows = db.execute("SELECT updated FROM loop_runs WHERE status='crashed'").fetchall()
        n = sum(1 for (u,) in rows if (_parse_ts(u) or now) >= cutoff)
        return _finding("loop_crashes", n == 0, f"{n} crashed run(s) in {CRASH_WINDOW_DAYS} days", n)

    def missed_nights() -> dict[str, Any]:
        previous = sorted(p for p in report_dir.glob("????-??-??.json") if p.stem < now.date().isoformat())
        if not previous:
            return _finding("missed_nights", True, "first night on record")
        last = datetime.fromisoformat(previous[-1].stem).date()
        gap = (now.date() - last).days
        return _finding("missed_nights", gap <= 1, f"last review {last.isoformat()} ({gap} day(s) ago)", max(gap - 1, 0))

    def disk_space() -> dict[str, Any]:
        usage = disk_usage(str(report_dir))
        ratio = usage.free / usage.total if usage.total else 0.0
        ok = usage.free >= MIN_FREE_BYTES and ratio >= MIN_FREE_RATIO
        return _finding("disk_space", ok, f"{usage.free / 1024**3:.1f} GB free ({ratio:.0%})")

    for code, fn in zip(
        CHECK_CODES,
        (hash_chain, db_integrity, failed_tasks, stuck_tasks, stale_goals, loop_crashes, missed_nights, disk_space),
    ):
        guarded(code, fn)
    return findings


def load_answers(connect: Callable[[], sqlite3.Connection]) -> list[dict[str, Any]]:
    """Alan's stored answers, oldest first. Malformed records are skipped."""
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT id, content, created FROM memory WHERE kind=? ORDER BY created ASC",
            (ANSWER_KIND,),
        ).fetchall()
    answers = []
    for mid, content, created in rows:
        try:
            body = json.loads(content)
        except (TypeError, ValueError):
            continue
        if body.get("code") in SUGGESTIONS and body.get("verdict") in ANSWER_VERDICTS:
            answers.append({"memory_id": mid, "created": created, **body})
    return answers


def decide(
    findings: list[dict[str, Any]],
    answers: list[dict[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    """The one decision: rank suggestions, apply Alan's answers, pick one question.

    Pure and deterministic: same findings + same answers -> same proposal.
    """
    latest: dict[str, dict[str, Any]] = {}
    for ans in answers:  # oldest first, so the newest answer per code wins
        latest[ans["code"]] = ans

    ranked: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    for f in findings:
        if f["ok"] or f["code"] not in SUGGESTIONS:
            continue
        priority, text = SUGGESTIONS[f["code"]]
        item = {"code": f["code"], "priority": priority, "suggestion": text, "detail": f["detail"], "cites": []}
        ans = latest.get(f["code"])
        if ans:
            when = _parse_ts(ans.get("created")) or now
            if ans["verdict"] == "no" and now - when < timedelta(days=SUPPRESS_DAYS):
                suppressed.append({**item, "cites": [ans["memory_id"]], "because": "Alan said no"})
                continue
            if ans["verdict"] == "later":
                item["priority"] -= 50
                item["because"] = "Alan said later"
            elif ans["verdict"] == "yes":
                item["priority"] += 50
                item["because"] = "Alan said yes; still unresolved"
            item["cites"] = [ans["memory_id"]]
        ranked.append(item)

    ranked.sort(key=lambda s: (-s["priority"], CHECK_CODES.index(s["code"])))
    top = ranked[0] if ranked else None
    question = None
    if top:
        question = {
            "code": top["code"],
            "text": f"{top['suggestion']} Shall I prepare this for your approval?",
            "reply_with": list(ANSWER_VERDICTS),
        }
    return {"suggestions": ranked, "suppressed": suppressed, "question": question}


def briefing_lines(date: str, findings: list[dict[str, Any]], decision: dict[str, Any]) -> list[str]:
    """At most six short lines, ready for the 11:00 briefing."""
    passed = sum(1 for f in findings if f["ok"])
    lines = [f"Nightly check {date}: {passed} of {len(findings)} checks passed."]
    for s in decision["suggestions"][:3]:
        lines.append(f"- {s['suggestion']}")
    if decision["question"]:
        lines.append(f"Question ({decision['question']['code']}): reply yes, no or later.")
    elif not decision["suggestions"]:
        lines.append("Nothing needs you today.")
    if decision["suppressed"]:
        n = len(decision["suppressed"])
        lines.append(f"{n} item{'s' if n > 1 else ''} on hold because you said no.")
    return lines[:MAX_BRIEFING_LINES]


def _atomic_write(path: Path, text: str) -> None:
    # Each writer gets its own temporary file, so two overlapping writes (the
    # 11:00 delivery and /lq_question) never rename one out from under the other.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def canonical_sha256(document: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def review(
    connect: Callable[[], sqlite3.Connection],
    verify_chain: Callable[[], dict[str, Any]],
    report_dir: Path,
    now: datetime | None = None,
    disk_usage: Callable[[str], Any] = shutil.disk_usage,
) -> dict[str, Any]:
    """Run the full review and write its report. Returns the report with its hash."""
    now = now or datetime.now(timezone.utc)
    report_dir.mkdir(parents=True, exist_ok=True)
    date = now.date().isoformat()

    findings = run_checks(connect, verify_chain, report_dir, now, disk_usage)
    answers = load_answers(connect)
    decision = decide(findings, answers, now)
    lines = briefing_lines(date, findings, decision)

    report = {
        "schema": "lequtis-nightly-review-v1",
        "date": date,
        "generated_at": now.isoformat(),
        "checks_passed": sum(1 for f in findings if f["ok"]),
        "checks_total": len(findings),
        "findings": findings,
        "suggestions": decision["suggestions"],
        "suppressed": decision["suppressed"],
        "question": decision["question"],
        "answers_considered": [a["memory_id"] for a in answers],
        "briefing": lines,
    }
    digest = canonical_sha256(report)
    _atomic_write(report_dir / f"{date}.json", json.dumps({**report, "sha256": digest}, indent=2, sort_keys=True) + "\n")
    _atomic_write(report_dir / "latest.txt", "\n".join(lines) + "\n")
    return {**report, "sha256": digest, "report_path": str(report_dir / f"{date}.json")}


# ---------------------------------------------------------------------------
# The phone: Hermes carries the question at 11:00 (after Alan's quiet hours)
# and Alan answers with one tap. The kernel decides what is open; Hermes only
# delivers the text and passes the tap back.
# ---------------------------------------------------------------------------

ANSWER_COMMANDS = {"yes": "/lq_yes", "no": "/lq_no", "later": "/lq_later"}
OPEN_QUESTION_DAYS = 1  # a question can be answered on its day and the next


def latest_report(report_dir: Path) -> dict[str, Any] | None:
    """The newest nightly report on disk, or None."""
    names = sorted(p for p in report_dir.glob("????-??-??.json")) if report_dir.is_dir() else []
    for path in reversed(names):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return None


def open_question(report_dir: Path, today: str) -> dict[str, Any] | None:
    """The question Alan can still answer today, or None.

    Only the newest report counts, and only if it is from today or yesterday,
    so an old question can never be answered by mistake.
    """
    report = latest_report(report_dir)
    if not report or not report.get("question"):
        return None
    if not _still_open(report["date"], today):
        return None
    return _question_view(report)


def _still_open(date: str, today: str) -> bool:
    try:
        age = (datetime.fromisoformat(today).date() - datetime.fromisoformat(date).date()).days
    except ValueError:
        return False
    return 0 <= age <= OPEN_QUESTION_DAYS


def report_for(report_dir: Path, date: str) -> dict[str, Any] | None:
    """The nightly report for one date, or None."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date)):
        return None
    try:
        return json.loads((report_dir / f"{date}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# The question Alan was actually shown. A tap answers this one, never a newer
# report he has not seen yet (Codex review on #80).
DELIVERED_FILE = "delivered.json"


def mark_delivered(report_dir: Path, q: dict[str, Any], at: str) -> dict[str, Any]:
    """Record that question q was shown to Alan (atomic replace)."""
    record = {"date": q["date"], "code": q["code"], "report_sha256": q.get("report_sha256"), "delivered_at": at}
    _atomic_write(report_dir / DELIVERED_FILE, json.dumps(record, sort_keys=True) + "\n")
    return record


def delivered_question(report_dir: Path, today: str) -> dict[str, Any] | None:
    """The last question shown to Alan, if he can still answer it today."""
    try:
        record = json.loads((report_dir / DELIVERED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not _still_open(str(record.get("date")), today):
        return None
    report = report_for(report_dir, record["date"])
    if not report or not report.get("question"):
        return None
    if report["question"].get("code") != record.get("code") or report.get("sha256") != record.get("report_sha256"):
        return None  # the report changed after delivery: answer nothing rather than the wrong thing
    return _question_view(report)


def _question_view(report: dict[str, Any]) -> dict[str, Any]:
    q = report["question"]
    because = next(
        (s.get("because") for s in report.get("suggestions", []) if s.get("code") == q["code"]),
        None,
    )
    return {
        "date": report["date"],
        "code": q["code"],
        "text": q["text"],
        "because": because,
        "checks_passed": report.get("checks_passed"),
        "checks_total": report.get("checks_total"),
        "report_sha256": report.get("sha256"),
    }


def phone_message(report_dir: Path, today: str) -> str:
    """Today's question as one short phone message, or '' when there is nothing to ask.

    Only a report dated today is sent, so the 11:00 delivery never repeats
    yesterday's question.
    """
    q = open_question(report_dir, today)
    if not q or q["date"] != today:
        return ""
    lines = [
        f"🌙 LeQutis nightly check {q['date']}: {q['checks_passed']} of {q['checks_total']} passed.",
        "",
        q["text"],
    ]
    if q["because"]:
        lines.append(f"({q['because']}.)")
    lines += ["", "Tap one:  " + "   ".join(ANSWER_COMMANDS[v] for v in ANSWER_VERDICTS)]
    return "\n".join(lines)


def answer_record(code: str, verdict: str, source: str, message_id: str | None = None) -> str:
    """Validate an answer and return its canonical JSON (stored as a memory)."""
    if code not in SUGGESTIONS:
        raise ValueError(f"unknown suggestion code: {code} (expected one of {', '.join(CHECK_CODES)})")
    if verdict not in ANSWER_VERDICTS:
        raise ValueError(f"verdict must be one of: {', '.join(ANSWER_VERDICTS)}")
    body = {"code": code, "verdict": verdict, "source": source, "message_id": message_id}
    body["sha256"] = canonical_sha256(body)
    return json.dumps(body, sort_keys=True)
