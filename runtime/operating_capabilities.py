"""LeQutis operating-capability policy (proposal).

UNVERIFIED. Date: 2026-12-06 (Europe/Dublin).
Source: Grok voice session 2026-12-06, relayed by Alan. Ara is cited as
the source only. These are LeQutis operating rules, not a second architecture.

This module is a projection. It is not a live kernel path and must not be
treated as a source of truth. Canonical truth remains GitHub
Darkpecas/lequtis-os plus the evidence ledger.

This proposal cannot become VERIFIED until the Steward staging stress test
passes and Alan confirms. A local unit-test PASS is not that confirmation
and is not live or production proof.

Ledger schema, exact freshness window, and further conversation-pattern
detail are not yet captured and are not invented here.
"""

from __future__ import annotations

from typing import Any

CLAIM_LABELS = (
    "VERIFIED",
    "VERIFIED_DISPOSABLE",
    "UNVERIFIED",
    "INFERRED",
    "BLOCKED",
    "FAILED",
    "NOT FOUND",
    "CONTRADICTED",
)

CANONICAL_SOURCES = (
    "GitHub Darkpecas/lequtis-os",
    "evidence ledger",
)

FACT_STATUSES = frozenset({"VERIFIED"})
DISPOSABLE_ONLY = frozenset({"VERIFIED_DISPOSABLE"})


class PolicyError(ValueError):
    """A request violated an operating rule."""


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_nonempty_evidence(claim: dict[str, Any]) -> bool:
    for key in ("evidence", "evidence_ref"):
        if _nonempty_text(claim.get(key)):
            return True
    return False


def _blocked(reason: str) -> dict[str, Any]:
    return {
        "usable": False,
        "status": "BLOCKED",
        "reason": reason,
        "may_state_as_fact": False,
    }


def select_channel(
    *,
    voice_available: bool,
    voice_declined: bool = False,
    reader_has_voice: bool = True,
) -> str:
    """Return 'voice' or 'text'. Text is a full fallback, never an error."""
    if voice_available and reader_has_voice and not voice_declined:
        return "voice"
    return "text"


def text_only_reader_obligations() -> dict[str, Any]:
    """What a bot with no voice capability must still do."""
    return {
        "channel": "text",
        "must_apply_memory_rules": True,
        "must_apply_integrity_rules": True,
        "must_produce_audio": False,
        "voice_optional": True,
        "drop_spoken_meaning": False,
    }


def ledger_unavailable_fallback() -> dict[str, Any]:
    """Safe behaviour when the shared-memory ledger cannot be used."""
    return {
        "canonical_ok": False,
        "use_tool_local_as_truth": False,
        "invent_ledger": False,
        "may_continue_conversation": True,
        "status": "BLOCKED",
        "reason": "ledger unavailable",
        "may_state_as_fact": False,
    }


def export_is_usable(
    *,
    checksum: str | None,
    expected_checksum: str | None,
    stale: bool,
    corrupted: bool,
    ledger_available: bool,
) -> dict[str, Any]:
    """Fail closed on a stale, corrupted, or unchecked tool memory export.

    A passing export is still a projection (UNVERIFIED) and is not fact.

    This function does not hash export content or measure age. It requires
    a non-empty string checksum that exactly matches the expected checksum,
    and it requires stale, corrupted, and ledger_available to be real
    booleans. Anything else fails closed.
    """
    if not _is_bool(ledger_available):
        return _blocked("invalid ledger_available flag")
    if ledger_available is not True:
        return _blocked("ledger unavailable")
    if not _is_bool(stale):
        return _blocked("invalid stale flag")
    if stale is True:
        return _blocked("stale export")
    if not _is_bool(corrupted):
        return _blocked("invalid corrupted flag")
    if corrupted is True:
        return _blocked("corrupted export")
    if not _nonempty_text(checksum) or not _nonempty_text(expected_checksum):
        return _blocked("checksum failed")
    if checksum != expected_checksum:
        return _blocked("checksum failed")
    return {
        "usable": True,
        "status": "UNVERIFIED",
        "reason": "export matches checksum and freshness flags; still a projection",
        "may_state_as_fact": False,
    }


def resolve_conflict(
    entry_a: Any,
    entry_b: Any,
    *,
    canonical_sources_available: bool = True,
) -> dict[str, Any]:
    """Do not auto-merge. Defer to GitHub plus the evidence ledger."""
    if not canonical_sources_available:
        return {
            "merged": False,
            "winner": None,
            "defer_to": list(CANONICAL_SOURCES),
            "status": "BLOCKED",
            "reason": "canonical sources unavailable; no invented winner",
            "sides": [entry_a, entry_b],
            "may_state_as_fact": False,
        }
    return {
        "merged": False,
        "winner": None,
        "defer_to": list(CANONICAL_SOURCES),
        "status": "UNVERIFIED",
        "reason": "conflict deferred to GitHub plus the evidence ledger",
        "sides": [entry_a, entry_b],
        "may_state_as_fact": False,
    }


def claim_may_be_stated_as_fact(status: str) -> bool:
    if status not in CLAIM_LABELS:
        raise PolicyError("invented status label: " + repr(status))
    return status in FACT_STATUSES


def disposable_proof_only(status: str) -> bool:
    if status not in CLAIM_LABELS:
        raise PolicyError("invented status label: " + repr(status))
    return status in DISPOSABLE_ONLY


def require_provenance(claim: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(claim, dict):
        raise PolicyError("claim must be an object")
    status = claim.get("status")
    if status not in CLAIM_LABELS:
        raise PolicyError("invented or missing status label")
    source = claim.get("source")
    date = claim.get("date")
    if not isinstance(source, str) or not source.strip():
        raise PolicyError("missing provenance: source")
    if not isinstance(date, str) or not date.strip():
        raise PolicyError("missing provenance: date")
    # A bare self-labelled VERIFIED is not fact. Fact requires evidence.
    may_state_as_fact = status in FACT_STATUSES and _has_nonempty_evidence(claim)
    return {
        "ok": True,
        "status": status,
        "may_state_as_fact": may_state_as_fact,
        "disposable_proof_only": disposable_proof_only(status),
        "is_projection": bool(claim.get("is_projection", status != "VERIFIED")),
    }


def projection_is_canonical() -> bool:
    """Prime law: a projection is never the sole source of truth."""
    return False


def verification_lock_satisfied(
    *,
    stress_test_passed: bool,
    alan_confirmed: bool,
    evidence: str | None = None,
) -> bool:
    """This proposal becomes VERIFIED only after both conditions are true
    and a non-empty evidence reference is supplied.

    A local unit-test PASS is not that confirmation. This function cannot
    itself witness Alan's confirmation; it only accepts the boolean True
    (not other truthy values) plus evidence. Production changes still need
    the SOP v2.5 triple gate (LeQutisOS + TBQ + Alan).
    """
    if stress_test_passed is not True:
        return False
    if alan_confirmed is not True:
        return False
    if not _nonempty_text(evidence):
        return False
    return True
