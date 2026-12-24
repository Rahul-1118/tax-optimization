"""In-memory sliding-window rate limiter for authentication endpoints.

Protects login routes from brute-force and credential-stuffing attacks without
requiring external infrastructure in local or single-process deployments.

Note: For multi-worker production deployments, replace or back this store with
a shared service such as Redis or apply reverse-proxy rate limiting.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window attempt tracker keyed by string identifiers."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def is_limited(self, key: str, max_attempts: int | None = None) -> tuple[bool, int]:
        """Check whether ``key`` has reached the limit.

        Returns:
            ``(limited, retry_after_seconds)``
        """
        limit = self.max_attempts if max_attempts is None else max_attempts
        now = time.monotonic()
        with self._lock:
            bucket = self._attempts.get(key)
            if not bucket:
                return False, 0
            self._prune(bucket, now)
            if not bucket:
                self._attempts.pop(key, None)
                return False, 0
            if len(bucket) >= limit:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
                return True, retry_after
            return False, 0

    def record_failure(self, key: str) -> None:
        """Record a failed attempt for ``key``."""
        now = time.monotonic()
        with self._lock:
            bucket = self._attempts.setdefault(key, deque())
            self._prune(bucket, now)
            bucket.append(now)

    def clear(self, key: str) -> None:
        """Clear recorded attempts for ``key`` (e.g., after successful login)."""
        with self._lock:
            self._attempts.pop(key, None)

    def reset_all(self) -> None:
        """Clear all tracked keys (intended for isolated test cleanup)."""
        with self._lock:
            self._attempts.clear()


login_rate_limiter = SlidingWindowRateLimiter()
