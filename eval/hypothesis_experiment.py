#!/usr/bin/env python3
"""Bounded hypothesis-store experiment on DISPOSABLE state only.

Pairs assimilated knowledge items by deterministic term overlap and writes
speculative rows to a table owned by this experiment (not the kernel schema).

Pass criteria, checked and reported:
  1. every row resolves to existing knowledge_items content hashes;
  2. no hypothesis text appears in the memory table;
  3. a fresh process reads the same rows;
  4. a second pairing run over the same inputs yields an identical set.

Limitation: the signal is only as good as the corpus. The repo currently has
few assimilated documents, so this proves plumbing and provenance, not
hypothesis quality.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STOPWORDS = frozenset(
    "the a an and or of to in for on with is are was be by as at from this that it its".split()
)
MAX_ROWS = 10
TABLE = "speculative_hypotheses"


def _terms(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z]{4,}", text.lower()) if t not in STOPWORDS}


def pair_candidates(items: list[dict]) -> list[dict]:
    """Deterministic pairing: rank distinct-document pairs by shared terms."""
    scored = []
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["path"] == b["path"]:
                continue
            shared = sorted(_terms(a["excerpt"]) & _terms(b["excerpt"]))
            if len(shared) < 3:
                continue
            key = hashlib.sha256(
                (a["content_hash"] + b["content_hash"]).encode()
            ).hexdigest()[:16]
            scored.append((len(shared), key, a, b, shared))
    scored.sort(key=lambda r: (-r[0], r[1]))
    rows = []
    for score, key, a, b, shared in scored[:MAX_ROWS]:
        rows.append(
            {
                "id": "hyp-" + key,
                "a_path": a["path"],
                "b_path": b["path"],
                "a_hash": a["content_hash"],
                "b_hash": b["content_hash"],
                "shared_terms": shared[:12],
                "confidence": round(min(1.0, score / 20), 3),
                "status": "speculative",
            }
        )
    return rows


def _connect(db_path: Path):
    import sqlite3

    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    return db


def _ensure_table(db) -> None:
    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            id TEXT PRIMARY KEY, a_path TEXT NOT NULL, b_path TEXT NOT NULL,
            a_hash TEXT NOT NULL, b_hash TEXT NOT NULL, shared_terms TEXT NOT NULL,
            confidence REAL NOT NULL, status TEXT NOT NULL CHECK(status='speculative'))"""
    )


def write_rows(db_path: Path, rows: list[dict]) -> None:
    db = _connect(db_path)
    _ensure_table(db)
    for r in rows:
        db.execute(
            f"INSERT OR REPLACE INTO {TABLE} VALUES (?,?,?,?,?,?,?,?)",
            (r["id"], r["a_path"], r["b_path"], r["a_hash"], r["b_hash"],
             json.dumps(r["shared_terms"]), r["confidence"], r["status"]),
        )
    db.commit()
    db.close()


def read_rows(db_path: Path) -> list[dict]:
    db = _connect(db_path)
    _ensure_table(db)
    out = [dict(r) for r in db.execute(f"SELECT * FROM {TABLE} ORDER BY id").fetchall()]
    db.close()
    return out


def run() -> dict:
    state = Path(tempfile.mkdtemp(prefix="lq-hyp-", dir=str(ROOT)))
    report: dict = {"checks": {}, "rows": 0}
    try:
        os.environ["LEQUTIS_ROOT"] = str(ROOT)
        os.environ["LEQUTIS_STATE"] = str(state)
        sys.path.insert(0, str(ROOT / "core"))
        import lequtis as L  # noqa: WPS433

        L.ROOT = ROOT
        L.STATE = state
        L.DB = state / "lequtis.db"
        L.init()
        L.assimilate_local_evidence()

        db = _connect(L.DB)
        items = [dict(r) for r in db.execute(
            "SELECT path, content_hash, excerpt FROM knowledge_items ORDER BY path").fetchall()]
        db.close()

        rows = pair_candidates(items)
        report["items"] = len(items)
        report["rows"] = len(rows)

        # Check 4: determinism of pairing.
        again = pair_candidates(items)
        report["checks"]["deterministic"] = rows == again

        write_rows(L.DB, rows)

        # Check 1: provenance resolves to real content hashes.
        known = {i["content_hash"] for i in items}
        stored = read_rows(L.DB)
        report["checks"]["provenance_resolves"] = all(
            r["a_hash"] in known and r["b_hash"] in known for r in stored
        )

        # Check 2: nothing leaked into memory.
        db = _connect(L.DB)
        leaked = db.execute(
            "SELECT COUNT(*) FROM memory WHERE content LIKE '%hyp-%'").fetchone()[0]
        db.close()
        report["checks"]["not_in_memory"] = leaked == 0

        # Check 3: a fresh process reads the same rows.
        code = (
            "import json,sys; sys.path.insert(0, %r); import hypothesis_experiment as H; "
            "print(json.dumps(H.read_rows(%r)))" % (str(ROOT / "eval"), str(L.DB))
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        fresh = json.loads(proc.stdout)
        report["checks"]["fresh_process_readback"] = fresh == stored
        report["ok"] = all(report["checks"].values())
    finally:
        shutil.rmtree(state, ignore_errors=True)
    return report


if __name__ == "__main__":
    result = run()
    print(json.dumps(result, indent=2))
    sys.exit(0 if result.get("ok") else 1)
