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
    def test_voice_required_for_replies_to_alan(self):
        result = OC.select_channel(
            voice_available=True, reader_has_voice=True, reply_to_alan=True
        )
        self.assertEqual(result["channels"], ["voice", "text"])
        self.assertTrue(result["voice_required"])
        self.assertTrue(result["voice_produced"])
        self.assertTrue(result["may_claim_audio_sent"])
        self.assertFalse(result["must_state_voice_failure"])
        self.assertFalse(result["invalid_input"])
        self.assertIsNone(result["status"])
        # Default is a reply to Alan.
        defaulted = OC.select_channel(voice_available=True, reader_has_voice=True)
        self.assertEqual(defaulted["channels"], ["voice", "text"])
        self.assertTrue(defaulted["voice_required"])

    def test_prefers_voice_when_available(self):
        result = OC.select_channel(voice_available=True, reader_has_voice=True)
        self.assertEqual(result["channels"], ["voice", "text"])
        self.assertTrue(result["voice_produced"])
        self.assertFalse(result["invalid_input"])

    def test_unavailable_voice_is_honest_and_keeps_text(self):
        result = OC.select_channel(voice_available=False, reply_to_alan=True)
        self.assertEqual(result["channels"], ["text"])
        self.assertIn("text", result["channels"])
        self.assertTrue(result["voice_required"])
        self.assertFalse(result["voice_produced"])
        self.assertFalse(result["may_claim_audio_sent"])
        self.assertTrue(result["must_state_voice_failure"])
        self.assertIn(result["status"], ("BLOCKED", "FAILED"))
        self.assertEqual(result["reason"], "voice unavailable")
        self.assertFalse(result["invalid_input"])

    def test_text_fallback_when_voice_unavailable(self):
        result = OC.select_channel(voice_available=False)
        self.assertEqual(result["channels"], ["text"])
        self.assertFalse(result["voice_produced"])
        self.assertFalse(result["may_claim_audio_sent"])
        self.assertFalse(result["invalid_input"])

    def test_voice_still_required_when_declined_for_alan(self):
        result = OC.select_channel(
            voice_available=True, voice_declined=True, reader_has_voice=True
        )
        self.assertEqual(result["channels"], ["voice", "text"])
        self.assertTrue(result["voice_required"])
        self.assertTrue(result["voice_produced"])
        self.assertFalse(result["invalid_input"])

    def test_text_only_reader_is_honest_for_alan(self):
        result = OC.select_channel(voice_available=True, reader_has_voice=False)
        self.assertEqual(result["channels"], ["text"])
        self.assertTrue(result["voice_required"])
        self.assertFalse(result["voice_produced"])
        self.assertFalse(result["may_claim_audio_sent"])
        self.assertTrue(result["must_state_voice_failure"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["invalid_input"])
        duties = OC.text_only_reader_obligations()
        self.assertFalse(duties["voice_optional"])
        self.assertTrue(duties["must_produce_audio"])
        self.assertTrue(duties["voice_required"])
        self.assertFalse(duties["may_claim_audio_sent"])
        self.assertTrue(duties["must_state_voice_failure"])
        self.assertEqual(duties["status"], "BLOCKED")
        self.assertTrue(duties["must_apply_memory_rules"])
        self.assertTrue(duties["must_apply_integrity_rules"])
        self.assertFalse(duties["drop_spoken_meaning"])

    def test_non_bool_voice_declined_falls_back_to_text(self):
        result = OC.select_channel(
            voice_available=True, voice_declined=None, reader_has_voice=True
        )
        self.assertEqual(result["channels"], ["text"])
        self.assertTrue(result["invalid_input"])
        self.assertFalse(result["voice_produced"])
        self.assertFalse(result["may_claim_audio_sent"])
        self.assertIn("voice_declined", result["reason"])

    def test_truthy_non_bool_channel_flags_fall_back_to_text(self):
        result = OC.select_channel(
            voice_available=1, voice_declined=0, reader_has_voice=1
        )
        self.assertEqual(result["channels"], ["text"])
        self.assertTrue(result["invalid_input"])
        self.assertFalse(result["voice_produced"])
        self.assertFalse(result["may_claim_audio_sent"])
        self.assertNotIn("voice", result["channels"])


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


    def test_non_bool_canonical_sources_flag_is_held(self):
        for value in ("false", 1, None, 0, "true"):
            result = OC.resolve_conflict(
                {"v": 1}, {"v": 2}, canonical_sources_available=value
            )
            self.assertFalse(result["merged"], value)
            self.assertIsNone(result["winner"])
            self.assertEqual(result["status"], "BLOCKED")
            self.assertFalse(result["may_state_as_fact"])
            self.assertEqual(
                result["reason"], "invalid canonical_sources_available flag"
            )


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
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED"))
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED", evidence=""))
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED", evidence="   "))
        self.assertTrue(
            OC.claim_may_be_stated_as_fact(
                "VERIFIED", evidence="unit test on bed6e23"
            )
        )
        self.assertTrue(
            OC.claim_may_be_stated_as_fact(
                "VERIFIED", evidence_ref="unit test on bed6e23"
            )
        )
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED_DISPOSABLE"))
        self.assertFalse(
            OC.claim_may_be_stated_as_fact(
                "VERIFIED_DISPOSABLE", evidence="unit test on bed6e23"
            )
        )
        self.assertTrue(OC.disposable_proof_only("VERIFIED_DISPOSABLE"))

    def test_claim_may_be_stated_as_fact_requires_evidence(self):
        self.assertFalse(OC.claim_may_be_stated_as_fact("VERIFIED"))
        self.assertTrue(
            OC.claim_may_be_stated_as_fact(
                "VERIFIED", evidence="tests/test_operating_capabilities.py"
            )
        )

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

    def test_non_bool_is_projection_fails_closed(self):
        result = OC.require_provenance(
            {
                "status": "UNVERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
                "is_projection": "false",
            }
        )
        self.assertTrue(result["is_projection"])
        self.assertFalse(result["may_state_as_fact"])

    def test_default_is_projection_when_key_omitted(self):
        unverified = OC.require_provenance(
            {
                "status": "UNVERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
            }
        )
        self.assertNotIn("is_projection", {
            "status": "UNVERIFIED",
            "source": SOURCE,
            "date": "2026-12-06",
        })
        self.assertTrue(unverified["is_projection"])
        verified = OC.require_provenance(
            {
                "status": "VERIFIED",
                "source": SOURCE,
                "date": "2026-12-06",
                "evidence": "unit test on b6b6c17",
            }
        )
        self.assertFalse(verified["is_projection"])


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
