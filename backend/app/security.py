"""Password hashing (Argon2id), opaque session tokens, and login rate limiting."""
from __future__ import annotations

import hashlib
import secrets
import string
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

_ph = PasswordHasher()  # Argon2id with library defaults (RFC 9106 low-memory profile)


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw_hash: str, pw: str) -> bool:
    try:
        return _ph.verify(pw_hash, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False
    except Exception:
        return False


def password_policy_errors(pw: str) -> list[str]:
    errs = []
    if len(pw) < 12:
        errs.append("Password must be at least 12 characters.")
    classes = sum([any(c.islower() for c in pw), any(c.isupper() for c in pw), any(c.isdigit() for c in pw),
                   any(not c.isalnum() for c in pw)])
    if classes < 3:
        errs.append("Password must contain at least three of: lower case, upper case, digit, symbol.")
    return errs


def generate_password(length: int = 18) -> str:
    alphabet = string.ascii_letters + string.digits + "-_.!@#%"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if not password_policy_errors(pw):
            return pw


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha384(token.encode()).hexdigest()


class RateLimiter:
    """Sliding-window limiter per key (e.g. client IP) to slow credential guessing."""

    def __init__(self, max_events: int, window_s: float):
        self.max_events = max_events
        self.window_s = window_s
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._events[key]
            while q and now - q[0] > self.window_s:
                q.popleft()
            if len(q) >= self.max_events:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


login_ip_limiter = RateLimiter(max_events=20, window_s=60.0)
