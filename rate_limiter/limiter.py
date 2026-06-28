"""Per-IP sliding-window rate limiter.

The limiter blocks a caller once it has made more than ``max_calls`` requests
within ``time_window_minutes`` from the same IP address.

Responsibilities are split for SOLID separation:

* :class:`~rate_limiter.request_time_window.RequestTimeWindow` owns the rolling
  timestamp queue and lock for a *single* IP, and knows how to admit or reject a
  call.
* :class:`RateLimiter` owns the registry mapping each IP to its window, and the
  shared configuration. It decides *which* window handles a call but delegates
  the windowing logic to that window.

The clock is injectable (``time_func``) which makes the limiter deterministic
and trivial to test without ``sleep``.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, TypeVar

from .rate_limiting_window import RateLimitingWindow
from .request_time_window import RequestTimeWindow

_K = TypeVar("_K")
_V = TypeVar("_V")
_MISSING = object()


def lazy_setdefault(mapping: Dict[_K, _V], key: _K, factory: Callable[[], _V]) -> _V:
    """Like ``dict.setdefault`` but builds the default lazily.

    ``dict.setdefault(key, default)`` always evaluates ``default`` even on a hit,
    which wastes work when constructing it is expensive. This calls ``factory()``
    only when ``key`` is absent, then stores and returns the result.
    """
    value = mapping.get(key, _MISSING)
    if value is _MISSING:
        value = factory()
        mapping[key] = value
    return value  # type: ignore[return-value]




# A factory builds a fresh window from the shared (max_calls, window_seconds).
WindowFactory = Callable[[int, float], RateLimitingWindow]


class RateLimiter:
    """A thread-safe, per-IP sliding-window rate limiter.

    Args:
        max_calls: Maximum number of calls allowed within the window.
        time_window_minutes: Length of the rolling window, in minutes.
        time_func: Callable returning the current time in seconds. Defaults to
            ``time.monotonic``. Inject a custom one for deterministic testing.
        window_factory: Builds the per-IP window from ``(max_calls,
            window_seconds)``. Defaults to :class:`RequestTimeWindow` (exact).
            Pass e.g. ``functools.partial(BucketedWindow, num_buckets=24)`` for
            a memory-bounded approximate window.
    """

    def __init__(
        self,
        max_calls: int,
        time_window_minutes: float,
        time_func: Callable[[], float] = time.monotonic,
        window_factory: WindowFactory = RequestTimeWindow,
    ):
        if max_calls <= 0:
            raise ValueError("max_calls must be a positive integer")
        if time_window_minutes <= 0:
            raise ValueError("time_window_minutes must be positive")

        self.max_calls = max_calls
        self.window_seconds = time_window_minutes * 60.0
        self._time_func = time_func
        self._window_factory = window_factory
        # IP -> its own window. Each window carries its own lock, so traffic to
        # different IPs never contends. The registry lock only guards
        # creation/removal of entries and is held momentarily.
        self._windows: Dict[str, RateLimitingWindow] = {}
        self._registry_lock = threading.Lock()

    def _window_for(self, ip: str) -> RateLimitingWindow:
        """Return the window for ``ip``, creating it once on first use."""
        with self._registry_lock:
            return lazy_setdefault(
                self._windows,
                ip,
                lambda: self._window_factory(self.max_calls, self.window_seconds),
            )

    def is_allowed(self, ip: str) -> bool:
        """Record a call from ``ip`` and return whether it is permitted."""
        return self._window_for(ip).is_request_allowed(self._time_func())

    def remaining(self, ip: str) -> int:
        """Return how many more calls ``ip`` may make right now."""
        return self._window_for(ip).remaining(self._time_func())

    def reset(self, ip: str) -> None:
        """Clear the rate-limit history for a single IP."""
        with self._registry_lock:
            self._windows.pop(ip, None)

    def reset_all(self) -> None:
        """Clear the rate-limit history for every IP."""
        with self._registry_lock:
            self._windows.clear()
