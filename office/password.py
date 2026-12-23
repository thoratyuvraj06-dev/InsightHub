"""Who may use the office.

Sitting at the computer it runs on, nobody needs a password. From anywhere else the password is needed. Signing in
gives the browser a cookie that holds an end date and a signature made with the password, so nobody can invent one,
and a new password signs every device out.
"""

from __future__ import annotations

import hashlib
import hmac
import time

COOKIE = "insighthub"
STAYS_FOR = 90 * 24 * 3600  # seconds until a device has to sign in again
MOST_TRIES, TRIES_WINDOW = 10, 10 * 60  # wrong passwords allowed in ten minutes, from everyone together


class TooManyTries(Exception):
    pass


class Password:
    def __init__(self, password: str | None):
        self._password = (password or "").encode()
        self._wrong: list[float] = []

    def change(self, password: str | None) -> None:
        self._password = (password or "").encode()

    @property
    def is_set(self) -> bool:
        return bool(self._password)

    def _sign(self, until: int) -> str:
        return hmac.new(self._password, f"insighthub until {until}".encode(), hashlib.sha256).hexdigest()

    def cookie_for(self, attempt: str) -> str | None:
        """A cookie if the password is right, otherwise None."""
        now = time.time()
        self._wrong = [moment for moment in self._wrong if now - moment < TRIES_WINDOW]
        if len(self._wrong) >= MOST_TRIES:
            raise TooManyTries
        if not self.is_set or not hmac.compare_digest(attempt.encode(), self._password):
            self._wrong.append(now)
            return None
        until = int(now) + STAYS_FOR
        return f"{until}.{self._sign(until)}"

    def accepts(self, cookie: str | None) -> bool:
        until, _, signature = (cookie or "").partition(".")
        if not self.is_set or not until.isdecimal() or len(until) > 12 or int(until) < time.time():
            return False
        return hmac.compare_digest(signature.encode(), self._sign(int(until)).encode())
