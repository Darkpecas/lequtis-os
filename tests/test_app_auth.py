import os
import stat
import tempfile
import unittest
from pathlib import Path

from tests.app_helpers import ROOT  # noqa: F401

from app.auth import Auth, set_pin


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pin_file = Path(self.tmp.name) / "sub" / "pin"
        set_pin(self.pin_file, "123456")
        self.auth = Auth(self.pin_file, secret=b"s" * 32)

    def test_login_ok_and_token_checks(self):
        tok = self.auth.login("123456", "c1", now=1000.0)
        self.assertIsNotNone(tok)
        self.assertTrue(self.auth.check(tok, now=1001.0))

    def test_wrong_pin_returns_none(self):
        self.assertIsNone(self.auth.login("000000", "c1", now=1000.0))

    def test_lockout_after_five_failures_even_with_correct_pin(self):
        for i in range(5):
            self.assertIsNone(self.auth.login("000000", "c1", now=1000.0 + i))
        self.assertIsNone(self.auth.login("123456", "c1", now=1010.0))

    def test_lockout_is_per_client(self):
        for i in range(5):
            self.auth.login("000000", "c1", now=1000.0 + i)
        self.assertIsNotNone(self.auth.login("123456", "c2", now=1010.0))

    def test_lockout_expires_after_300s(self):
        for i in range(5):
            self.auth.login("000000", "c1", now=1000.0 + i)
        self.assertIsNotNone(self.auth.login("123456", "c1", now=1000.0 + 4 + 301))

    def test_is_locked_reports_state(self):
        for i in range(5):
            self.auth.login("000000", "c1", now=1000.0 + i)
        self.assertTrue(self.auth.is_locked("c1", now=1010.0))
        self.assertFalse(self.auth.is_locked("c2", now=1010.0))

    def test_token_expires_after_12h(self):
        tok = self.auth.login("123456", "c1", now=1000.0)
        self.assertTrue(self.auth.check(tok, now=1000.0 + 12 * 3600 - 1))
        self.assertFalse(self.auth.check(tok, now=1000.0 + 12 * 3600 + 1))

    def test_tampered_token_rejected(self):
        tok = self.auth.login("123456", "c1", now=1000.0)
        self.assertFalse(self.auth.check(tok[:-2] + ("AA" if tok[-2:] != "AA" else "BB"), now=1001.0))
        self.assertFalse(self.auth.check("", now=1001.0))
        self.assertFalse(self.auth.check("not-a-token", now=1001.0))

    def test_token_from_other_secret_rejected(self):
        other = Auth(self.pin_file, secret=b"x" * 32)
        tok = other.login("123456", "c1", now=1000.0)
        self.assertFalse(self.auth.check(tok, now=1001.0))

    def test_missing_pin_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            Auth(Path(self.tmp.name) / "nope")

    def test_short_or_non_digit_pin_rejected(self):
        for bad in ("12345", "abcdef", "", "12 456"):
            with self.assertRaises(ValueError):
                set_pin(Path(self.tmp.name) / "p2", bad)

    def test_pin_file_mode_0600(self):
        mode = stat.S_IMODE(os.stat(self.pin_file).st_mode)
        self.assertEqual(mode, 0o600)

    def test_pin_not_stored_in_plaintext(self):
        self.assertNotIn("123456", self.pin_file.read_text())


if __name__ == "__main__":
    unittest.main()
