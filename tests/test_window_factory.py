"""Tests that RateLimiter can swap its per-IP window implementation.

Verifies the default (RequestTimeWindow) and a BucketedWindow plugged in via
the window_factory parameter both enforce the limit through the limiter's API.
"""

import unittest
from functools import partial

from rate_limiter import BucketedWindow, RateLimiter, RequestTimeWindow


class FakeClock:
    def __init__(self, start: float = 0.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class WindowFactoryTest(unittest.TestCase):
    def test_default_factory_is_request_time_window(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=2, time_window_minutes=1, time_func=clock)
        limiter.is_allowed("1.1.1.1")
        self.assertIsInstance(limiter._windows["1.1.1.1"], RequestTimeWindow)

    def test_bucketed_window_factory_enforces_limit(self):
        clock = FakeClock()
        limiter = RateLimiter(
            max_calls=3,
            time_window_minutes=1,
            time_func=clock,
            window_factory=partial(BucketedWindow, num_buckets=6),
        )
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertFalse(limiter.is_allowed("1.1.1.1"))
        # The registry really holds BucketedWindows.
        self.assertIsInstance(limiter._windows["1.1.1.1"], BucketedWindow)

    def test_bucketed_window_recovers_after_window(self):
        clock = FakeClock()
        limiter = RateLimiter(
            max_calls=2,
            time_window_minutes=1,
            time_func=clock,
            window_factory=partial(BucketedWindow, num_buckets=6),
        )
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertFalse(limiter.is_allowed("1.1.1.1"))
        # Past the window, budget is restored.
        clock.advance(120)
        self.assertTrue(limiter.is_allowed("1.1.1.1"))

    def test_factory_called_once_per_ip(self):
        # The window must be created on first use and reused thereafter.
        clock = FakeClock()
        created = []

        def counting_factory(max_calls, window_seconds):
            created.append(1)
            return RequestTimeWindow(max_calls, window_seconds)

        limiter = RateLimiter(
            max_calls=5,
            time_window_minutes=1,
            time_func=clock,
            window_factory=counting_factory,
        )
        for _ in range(4):
            limiter.is_allowed("1.1.1.1")
        self.assertEqual(sum(created), 1)


if __name__ == "__main__":
    unittest.main()
