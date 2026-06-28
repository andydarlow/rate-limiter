"""A sliding time-window of request timestamps for a single key.

Each instance tracks the recent calls for one key (e.g. one IP address) and
owns the lock that guards them. This keeps all the concurrency and eviction
logic for a key in one place (single responsibility); the rate limiter above it
only has to decide *which* window to talk to, not how a window works.
"""

from __future__ import annotations

import threading
from collections import deque
from typing import Deque, Any


class RequestTimeWindow:
    """A thread-safe rolling window of call timestamps for one key.

    Args:
        max_calls: Maximum number of calls permitted within the window.
        window_seconds: Length of the rolling window, in seconds.
    """

    def __init__(self, max_calls: int, window_seconds: float):
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._timestamps: Deque[float] = deque()
        self._lock = threading.Lock()

    @staticmethod
    def _drop_while(queue: Deque, drop_function: callable[Any,Deque]) -> None:
        """Drop timestamps from the front while they fall outside the window."""
        while queue and drop_function(queue[0]):
            queue.popleft()

    def _remaining(self, now: float) -> int:
        """Calls still permitted as of ``now``, evicting expired entries first.

        This is the shared core of :meth:`remaining` and :meth:`is_request_allowed`.
        The lock must already be held by the caller.
        """
        # remove requests made outside the request limit window.
        cutoff = now - self.window_seconds
        self._drop_while(self._timestamps, lambda timestamp: timestamp <= cutoff)
        return max(self.max_calls - len(self._timestamps), 0)

    def is_request_allowed(self, now: float) -> bool:
        """Record a call at ``now`` and return whether it is permitted.

        Only permitted calls are recorded, so a blocked caller does not extend
        its own window. The capacity check and the append happen under one lock
        hold so concurrent callers can never overshoot ``max_calls``.
        """
        with self._lock:
            allowed = self._remaining(now) > 0
            if allowed:
                self._timestamps.append(now)
            return allowed

    def remaining(self, now: float) -> int:
        """Return how many more calls are permitted as of ``now``."""
        with self._lock:
            return self._remaining(now)
