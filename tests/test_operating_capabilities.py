"""Acceptance and stress-case checks for proposed LeQutis operating rules.

UNVERIFIED proposal. A PASS here is local/disposable proof only.
It is not Alan's confirmation and not a live or production verification.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime"))

import operating_capabilities as OC  # noqa: E402


SOURCE = "Grok voice session 2026-12-06, relayed by Alan"


class VoiceFirstTests(unittest.TestCase):
    def test_prefers_voice_when_available(self):
        self.assertEqual(
            OC.select_channel(voice_available=True, reader_has_voice=True),
            "voice",
        )

    def test_text_fallback_when_voice_unavailable(self):
        self.assertEqual(OC.select_channel(voice_available=False), "text")

    def test_text_fallback_when_voice_declined(self):
        self.assertEqual(
            OC.select_channel(voice_available=True, voice_declined=True),
            "text",
        )

    def test_text_only_reader_does_not_fail(self):
        self.assertEqual(
            OC.select_channel(voice_available=True, reader_has_voice=False),
            "text",
        )
        duties = OC.text_only_reader_obligations()
        self.assertTrue(duties["voice_optional"])
        self.assertFalse(duties["must_produce_audio"])
        self.assertTrue(duties["must_apply_memory_rules"])
        self.assertTrue(duties["must_apply_integrity_rules"])
        self.assertFalse(duties["drop_spoken_meaning"])


class LedgerFallbackTests(unittest.TestCase):
    def test_unavailable_ledger_is_blocked_not_invented(self):
        result = OC.ledger_unavailable_fallback()
        self.assertFalse(result["canonical_ok"])
        self.assertFalse(result["use_tool_local_as_truth"])
        self.assertFalse(result["invent_ledger"])
        self.assertTrue(result["may_continue_conversation"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])

    def test_export_rejected_when_ledger_unavailable(self):
        result = OC.export_is_usable(
            checksum="abc",
            expected_checksum="abc",
            stale=False,
            corrupted=False,
            ledger_available=False,
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])


class ExportFreshnessAndChecksumTests(unittest.TestCase):
    def test_fresh_matching_export_is_usable_but_not_fact(self):
        result = OC.export_is_usable(
            checksum="deadbeef",
            expected_checksum="deadbeef",
            stale=False,
            corrupted=False,
            ledger_available=True,
        )
        self.assertTrue(result["usable"])
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertFalse(result["may_state_as_fact"])

    def test_stale_export_rejected(self):
        result = OC.export_is_usable(
            checksum="deadbeef",
            expected_checksum="deadbeef",
            stale=True,
            corrupted=False,
            ledger_available=True,
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "stale export")

    def test_corrupted_export_rejected(self):
        result = OC.export_is_usable(
            checksum="deadbeef",
            expected_checksum="deadbeef",
            stale=False,
            corrupted=True,
            ledger_available=True,
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "corrupted export")

    def test_checksum_mismatch_rejected(self):
        result = OC.export_is_usable(
            checksum="aaaa",
            expected_checksum="bbbb",
            stale=False,
            corrupted=False,
            ledger_available=True,
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "checksum failed")

    def test_missing_checksum_fails_closed(self):
        result = OC.export_is_usable(
            checksum=None,
            expected_checksum="bbbb",
            stale=False,
            corrupted=False,
            ledger_available=True,
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "checksum failed")


class ConflictTests(unittest.TestCase):
    def test_conflict_is_not_auto_merged(self):
        result = OC.resolve_conflict({"v": 1}, {"v": 2})
        self.assertFalse(result["merged"])
        self.assertIsNone(result["winner"])
        self.assertEqual(
            result["defer_to"],
            ["GitHub Darkpecas/lequtis-os", "evidence ledger"],
        )
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertFalse(result["may_state_as_fact"])
        self.assertEqual(result["sides"], [{"v": 1}, {"v": 2}])

    def test_conflict_without_canonical_sources_is_blocked(self):
        result = OC.resolve_conflict(
            {"v": 1}, {"v": 2}, canonical_sources_available=False
        )
        self.assertFalse(result["merged"])
        self.assertIsNone(result["winner"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])


class IntegrityTests(unittest.TestCase):
    def test_unverified_is_not_fact(self):
        for label in (
            "UNVERIFIED",
            "INFERRED",
            "BLOCKED",
            "FAILED",
            "NOT FOUND",
            "CONTRADICTED",
        ):
            self.assertFalse(OC.claim_may_be_stated_as_fact(label), label)

    def test_only_verified_is_fact(self):
        self.assertTrue(OC.claim_may_be_stated_as_fact("VERIFIED"))
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED_DISPOSABLE"))
        self.assertTrue(OC.disposable_proof_only("VERIFIED_DISPOSABLE"))

    def test_invented_label_rejected(self):
        with self.assertRaises(OC.PolicyError):
            OC.claim_may_be_stated_as_fact("TRUE")
        with self.assertRaises(OC.PolicyError):
            OC.require_provenance(
                {"status": "CONFIRMED", "source": SOURCE, "date": "2026-12-06"}
            )

    def test_missing_provenance_rejected(self):
        with self.assertRaises(OC.PolicyError):
            OC.require_provenance({"status": "UNVERIFIED", "date": "2026-12-06"})
        with self.assertRaises(OC.PolicyError):
            OC.require_provenance({"status": "UNVERIFIED", "source": SOURCE})

    def test_unverified_claim_with_provenance_still_not_fact(self):
        result = OC.require_provenance(
            {
                "status": "UNVERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
                "is_projection": True,
            }
        )
        self.assertTrue(result["ok"])
        self.assertFalse(result["may_state_as_fact"])
        self.assertTrue(result["is_projection"])

    def test_projection_is_never_canonical(self):
        self.assertFalse(OC.projection_is_canonical())

    def test_verification_lock_needs_stress_test_and_alan(self):
        evidence = "Steward staging stress test 2026-12-06 plus Alan confirmation"
        self.assertFalse(
            OC.verification_lock_satisfied(
                stress_test_passed=True, alan_confirmed=False, evidence=evidence
            )
        )
        self.assertFalse(
            OC.verification_lock_satisfied(
                stress_test_passed=False, alan_confirmed=True, evidence=evidence
            )
        )
        self.assertFalse(
            OC.verification_lock_satisfied(
                stress_test_passed=True, alan_confirmed=True
            )
        )
        self.assertFalse(
            OC.verification_lock_satisfied(
                stress_test_passed=True, alan_confirmed=True, evidence="   "
            )
        )
        self.assertFalse(
            OC.verification_lock_satisfied(
                stress_test_passed="yes", alan_confirmed="yes", evidence=evidence
            )
        )
        self.assertTrue(
            OC.verification_lock_satisfied(
                stress_test_passed=True, alan_confirmed=True, evidence=evidence
            )
        )

    def test_verified_without_evidence_is_not_fact(self):
        result = OC.require_provenance(
            {
                "status": "VERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
            }
        )
        self.assertTrue(result["ok"])
        self.assertFalse(result["may_state_as_fact"])

    def test_verified_with_evidence_may_be_fact(self):
        result = OC.require_provenance(
            {
                "status": "VERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
                "evidence": "tests/test_operating_capabilities.py on 5edb3e8",
            }
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["may_state_as_fact"])

    def test_contradicted_is_accepted_and_not_fact(self):
        self.assertIn("CONTRADICTED", OC.CLAIM_LABELS)
        self.assertFalse(OC.claim_may_be_stated_as_fact("CONTRADICTED"))
        result = OC.require_provenance(
            {
                "status": "CONTRADICTED",
                "source": SOURCE,
                "date": "2026-12-06",
            }
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "CONTRADICTED")
        self.assertFalse(result["may_state_as_fact"])


class ExportFlagAndChecksumStrictnessTests(unittest.TestCase):
    def _ok_kwargs(self, **overrides):
        values = {
            "checksum": "deadbeef",
            "expected_checksum": "deadbeef",
            "stale": False,
            "corrupted": False,
            "ledger_available": True,
        }
        values.update(overrides)
        return values

    def test_non_bool_stale_fails_closed(self):
        result = OC.export_is_usable(**self._ok_kwargs(stale=None))
        self.assertFalse(result["usable"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])
        self.assertEqual(result["reason"], "invalid stale flag")

    def test_non_bool_corrupted_fails_closed(self):
        result = OC.export_is_usable(**self._ok_kwargs(corrupted=None))
        self.assertFalse(result["usable"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])
        self.assertEqual(result["reason"], "invalid corrupted flag")

    def test_non_bool_ledger_available_fails_closed(self):
        result = OC.export_is_usable(**self._ok_kwargs(ledger_available="false"))
        self.assertFalse(result["usable"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["may_state_as_fact"])
        self.assertEqual(result["reason"], "invalid ledger_available flag")

    def test_whitespace_checksum_fails_closed(self):
        result = OC.export_is_usable(
            **self._ok_kwargs(checksum="   ", expected_checksum="   ")
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "checksum failed")

    def test_non_string_checksum_fails_closed(self):
        result = OC.export_is_usable(
            **self._ok_kwargs(checksum=1, expected_checksum=1)
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "checksum failed")

    def test_checksum_compare_is_case_sensitive(self):
        result = OC.export_is_usable(
            **self._ok_kwargs(checksum="Deadbeef", expected_checksum="deadbeef")
        )
        self.assertFalse(result["usable"])
        self.assertEqual(result["reason"], "checksum failed")

    def test_matching_nonempty_string_checksum_still_usable(self):
        result = OC.export_is_usable(**self._ok_kwargs())
        self.assertTrue(result["usable"])
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertFalse(result["may_state_as_fact"])




if __name__ == "__main__":
    unittest.main()
