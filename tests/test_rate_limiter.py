"""Tests for the sliding-window rate limiter.

A FakeClock is injected so we can advance time deterministically without
sleeping, keeping the suite fast and reliable.
"""

import threading
import unittest

from rate_limiter import RateLimiter


class FakeClock:
    """A controllable clock returning seconds; advance it manually in tests."""

    def __init__(self, start: float = 0.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class RateLimiterTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        # 3 calls per 1 minute, per IP.
        self.limiter = RateLimiter(
            max_calls=3, time_window_minutes=1, time_func=self.clock
        )

    def test_allows_up_to_max_calls(self):
        for _ in range(3):
            self.assertTrue(self.limiter.is_allowed("1.1.1.1"))

    def test_blocks_call_over_the_limit(self):
        for _ in range(3):
            self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        # The 4th call within the window is blocked.
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))

    def test_limits_are_isolated_per_ip(self):
        for _ in range(3):
            self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))
        # A different IP has its own independent budget.
        self.assertTrue(self.limiter.is_allowed("2.2.2.2"))

    def test_window_slides_as_time_passes(self):
        for _ in range(3):
            self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))

        # Move just past the window so the earliest calls age out.
        self.clock.advance(60.1)
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))

    def test_partial_window_expiry(self):
        # Two calls at t=0.
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        # One call at t=30s.
        self.clock.advance(30)
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        # At t=30s we are at the limit (3 calls in the last minute).
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))

        # At t=61s the two t=0 calls have expired, leaving one in the window,
        # so two more calls are allowed.
        self.clock.advance(31)
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))

    def test_blocked_calls_do_not_consume_budget(self):
        for _ in range(3):
            self.limiter.is_allowed("1.1.1.1")
        # Hammer it while blocked.
        for _ in range(10):
            self.assertFalse(self.limiter.is_allowed("1.1.1.1"))
        # Once the window passes, exactly max_calls are available again.
        self.clock.advance(61)
        self.assertEqual(self.limiter.remaining("1.1.1.1"), 3)

    def test_remaining(self):
        self.assertEqual(self.limiter.remaining("1.1.1.1"), 3)
        self.limiter.is_allowed("1.1.1.1")
        self.assertEqual(self.limiter.remaining("1.1.1.1"), 2)
        self.limiter.is_allowed("1.1.1.1")
        self.limiter.is_allowed("1.1.1.1")
        self.assertEqual(self.limiter.remaining("1.1.1.1"), 0)

    def test_reset_single_ip(self):
        for _ in range(3):
            self.limiter.is_allowed("1.1.1.1")
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))
        self.limiter.reset("1.1.1.1")
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))

    def test_reset_all(self):
        self.limiter.is_allowed("1.1.1.1")
        self.limiter.is_allowed("2.2.2.2")
        self.limiter.reset_all()
        self.assertEqual(self.limiter.remaining("1.1.1.1"), 3)
        self.assertEqual(self.limiter.remaining("2.2.2.2"), 3)

    def test_invalid_config(self):
        with self.assertRaises(ValueError):
            RateLimiter(max_calls=0, time_window_minutes=1)
        with self.assertRaises(ValueError):
            RateLimiter(max_calls=5, time_window_minutes=0)

    def test_thread_safety(self):
        # With a fixed clock, the limiter must grant exactly max_calls permits
        # no matter how the 500 threads race.
        limiter = RateLimiter(max_calls=100, time_window_minutes=1, time_func=self.clock)
        granted = []
        lock = threading.Lock()

        def worker():
            if limiter.is_allowed("9.9.9.9"):
                with lock:
                    granted.append(1)

        threads = [threading.Thread(target=worker) for _ in range(500)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(sum(granted), 100)

    def test_thread_safety_across_many_ips(self):
        # Each IP has its own lock; concurrent traffic to many IPs must still
        # grant each one exactly max_calls, with no cross-IP interference.
        limiter = RateLimiter(max_calls=5, time_window_minutes=1, time_func=self.clock)
        ips = [f"7.7.7.{i}" for i in range(20)]
        granted = {ip: 0 for ip in ips}
        lock = threading.Lock()

        def worker(ip):
            if limiter.is_allowed(ip):
                with lock:
                    granted[ip] += 1

        # 20 attempts per IP (4x the budget), all racing together.
        threads = [
            threading.Thread(target=worker, args=(ip,))
            for ip in ips
            for _ in range(20)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        for ip in ips:
            self.assertEqual(granted[ip], 5, ip)


if __name__ == "__main__":
    unittest.main()
