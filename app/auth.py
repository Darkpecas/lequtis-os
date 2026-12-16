"""PIN auth for the phone app: scrypt-hashed PIN, signed expiring tokens, lockout."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
from pathlib import Path

TOKEN_TTL = 12 * 3600
LOCK_WINDOW = 300
MAX_FAILURES = 5
_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def _hash(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)


def set_pin(path: Path, pin: str) -> None:
    if not (pin.isascii() and pin.isdigit() and len(pin) >= 6):
        raise ValueError("PIN must be at least 6 digits")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(16)
    line = salt.hex() + ":" + _hash(pin, salt).hex() + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(line)
    os.chmod(path, 0o600)


class Auth:
    def __init__(self, pin_file: Path, secret: bytes | None = None):
        raw = Path(pin_file).read_text().strip()  # FileNotFoundError if no PIN set
        salt_hex, hash_hex = raw.split(":")
        self._salt = bytes.fromhex(salt_hex)
        self._hash = bytes.fromhex(hash_hex)
        self._secret = secret or secrets.token_bytes(32)
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, client: str, now: float) -> list[float]:
        kept = [t for t in self._failures.get(client, []) if now - t < LOCK_WINDOW]
        self._failures[client] = kept
        return kept

    def is_locked(self, client: str, now: float) -> bool:
        with self._lock:
            return len(self._recent(client, now)) >= MAX_FAILURES

    def _sign(self, expiry: str) -> str:
        return hmac.new(self._secret, expiry.encode(), hashlib.sha256).hexdigest()

    def login(self, pin: str, client: str, now: float) -> str | None:
        with self._lock:
            failures = self._recent(client, now)
            if len(failures) >= MAX_FAILURES:
                return None
            ok = hmac.compare_digest(_hash(str(pin), self._salt), self._hash)
            if not ok:
                failures.append(now)
                return None
        expiry = str(int(now + TOKEN_TTL))
        raw = expiry + "." + self._sign(expiry)
        return base64.urlsafe_b64encode(raw.encode()).decode()

    def check(self, token: str, now: float) -> bool:
        try:
            raw = base64.urlsafe_b64decode(token.encode()).decode()
            expiry, sig = raw.split(".")
            if not hmac.compare_digest(sig, self._sign(expiry)):
                return False
            return now <= int(expiry)
        except Exception:
            return False
