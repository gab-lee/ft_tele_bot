"""Encryption of stored tokens and signing of the 42 sign-in link.

Everything is derived from one SECRET_KEY kept in the host's environment.
Changing SECRET_KEY makes stored tokens unreadable: people then sign in
again, nothing else breaks.
"""

import base64
import hashlib
import hmac
import time

from cryptography.fernet import Fernet, InvalidToken

STATE_MAX_AGE = 15 * 60  # seconds a sign-in link stays valid


class DecryptError(Exception):
    """A stored token cannot be read with the current SECRET_KEY."""


def _derive(secret: str, purpose: str) -> bytes:
    return hashlib.sha256(f"{purpose}:{secret}".encode()).digest()


class Box:
    def __init__(self, secret: str) -> None:
        key = base64.urlsafe_b64encode(_derive(secret, "fernet"))
        self._fernet = Fernet(key)
        self._state_key = _derive(secret, "oauth-state")

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as err:
            raise DecryptError("stored token unreadable") from err

    def _sign(self, payload: str) -> str:
        mac = hmac.new(self._state_key, payload.encode(), hashlib.sha256)
        return mac.hexdigest()[:32]

    def make_state(self, telegram_id: int, now: float | None = None) -> str:
        payload = f"{telegram_id}.{int(now if now is not None else time.time())}"
        return f"{payload}.{self._sign(payload)}"

    def read_state(self, state: str, now: float | None = None) -> int | None:
        """Return the Telegram id in a valid, fresh state, else None."""
        parts = state.split(".")
        if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
            return None
        payload = f"{parts[0]}.{parts[1]}"
        if not hmac.compare_digest(self._sign(payload), parts[2]):
            return None
        current = now if now is not None else time.time()
        if not 0 <= current - int(parts[1]) <= STATE_MAX_AGE:
            return None
        return int(parts[0])
