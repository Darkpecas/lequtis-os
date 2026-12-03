#!/usr/bin/env python3
"""Disposable tests for the governance gap fixes:

1. Held canonical intake is visible via unfinished_work(include_held=True) only.
2. Unverified intake memory (kind submitted_*) is excluded from default search.
3. A skill's proposer cannot also be its admission reviewer.
4. verify_independent() without a correlation id reports scope=chain_only.

Runs against a temporary LEQUTIS_STATE; never touches state/ or the production DB.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "core"


def load_L(state: Path):
    os.environ["LEQUTIS_ROOT"] = str(ROOT)
    os.environ["LEQUTIS_STATE"] = str(state)
    os.environ.pop("LEQUTIS_WORKER", None)
    sys.path.insert(0, str(CORE))
    for mod in ("lequtis", "workers", "skills", "verifier", "access_parity", "canonical_write"):
        sys.modules.pop(mod, None)
    import lequtis as L  # noqa: WPS433

    L.ROOT = ROOT
    L.STATE = state
    L.DB = state / "lequtis.db"
    state.mkdir(parents=True, exist_ok=True)
    L.init()
    return L


def test_held_intake_visibility(L) -> None:
    print("TEST HELD: awaiting_approval intake visible only when requested")
    import canonical_write as C  # noqa: WPS433

    req = {
        "idempotency_key": "gap-held-001",
        "title": "Held obligation",
        "action": "inspect_status",
        "payload": {},
        "receipt": {"source": "test", "claimed_status": "done"},
        "memory": {"kind": "episodic", "content": "held intake marker zq7"},
    }
    result = C.write_intake("alan", req)
    assert result["task"]["status"] == "awaiting_approval", result

    default = L.unfinished_work()
    assert all(t["status"] != "awaiting_approval" for t in default), default

    with_held = L.unfinished_work(include_held=True)
    held = [t for t in with_held if t["status"] == "awaiting_approval"]
    assert held, with_held
    assert held[0]["held"] is True, held[0]
    print("  PASS")


def test_unverified_memory_quarantine(L) -> None:
    print("TEST QUARANTINE: submitted_* memory hidden from default search")
    default = L.search_knowledge("held intake marker zq7")
    assert not any("zq7" in m["content"] for m in default["memory"]), default
    assert all(not m["kind"].startswith("submitted_") for m in default["memory"]), default
    opted_in = L.search_knowledge("held intake marker zq7", include_unverified=True)
    assert any("zq7" in m["content"] for m in opted_in["memory"]), opted_in
    print("  PASS")


def test_separation_of_duties(L) -> None:
    print("TEST SOD: proposer cannot approve its own skill")
    sid = L.skill_propose(
        "sod-helper", version="0.1.0", evidence={"via": "test"}, proposer_id="worker-alpha"
    )
    test_receipt = {
        "status": "PASS",
        "skill_id": sid,
        "skill_version": "0.1.0",
        "test_run_id": "sod-test-001",
        "isolated": True,
        "artifact_sha256": "b" * 64,
    }
    L.skill_advance(sid, "SANDBOXED", {"test_receipt": test_receipt})
    receipt_hash = hashlib.sha256(
        json.dumps(test_receipt, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    self_approval = {
        "decision": "APPROVED",
        "skill_id": sid,
        "skill_version": "0.1.0",
        "review_id": "review-sod-1",
        "reviewer_id": "Worker-Alpha ",
        "test_receipt_sha256": receipt_hash,
    }
    try:
        L.skill_advance(sid, "ENABLED", {"admission_receipt": self_approval})
        raise AssertionError("self-approval must be rejected")
    except ValueError as exc:
        assert "must differ from the skill proposer" in str(exc), exc
    current = [s for s in L.skill_list() if s["id"] == sid][0]["status"]
    assert current == "SANDBOXED", current

    independent = {**self_approval, "reviewer_id": "lequtis-verifier-01"}
    L.skill_advance(sid, "ENABLED", {"admission_receipt": independent})
    current = [s for s in L.skill_list() if s["id"] == sid][0]["status"]
    assert current == "ENABLED", current
    print("  PASS")


def test_proposer_identity_is_immutable(L) -> None:
    print("TEST IMMUTABLE: transition evidence cannot replace the proposer")
    sid = L.skill_propose("immut-helper", version="0.1.0", proposer_id="worker-alpha")
    receipt = {
        "status": "PASS", "skill_id": sid, "skill_version": "0.1.0",
        "test_run_id": "immut-test-001", "isolated": True, "artifact_sha256": "c" * 64,
    }
    for bad in ({"proposer_id": "worker-beta", "test_receipt": receipt},
                {"proposer_id": None, "test_receipt": receipt}):
        try:
            L.skill_advance(sid, "SANDBOXED", bad)
            raise AssertionError(f"proposer override must be rejected: {bad}")
        except ValueError as exc:
            assert "immutable" in str(exc), exc
    current = [s for s in L.skill_list() if s["id"] == sid][0]["status"]
    assert current == "PROPOSED", current
    L.skill_advance(sid, "SANDBOXED", {"test_receipt": receipt})
    stored = [s for s in L.skill_list() if s["id"] == sid][0]
    assert stored["status"] == "SANDBOXED", stored
    print("  PASS")


def test_chain_only_scope(L) -> None:
    print("TEST SCOPE: no correlation id reports chain_only")
    report = L.verify_independent()
    assert report["ok"] is True, report
    assert report["scope"] == "chain_only", report
    assert report["full_verification"] is False, report
    print("  PASS")


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="lq-gov-", dir=str(ROOT)))
    try:
        L = load_L(tmp / "state")
        test_held_intake_visibility(L)
        test_unverified_memory_quarantine(L)
        test_separation_of_duties(L)
        test_proposer_identity_is_immutable(L)
        test_chain_only_scope(L)
        print("=== GOVERNANCE GAP TESTS: ALL PASS ===")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
