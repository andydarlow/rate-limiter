"""Edge-case and boundary tests for the rate limiter.

These complement test_rate_limiter.py with boundary timing, fractional windows,
and many-IP scenarios.
"""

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


class BoundaryTimingTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.limiter = RateLimiter(
            max_calls=2, time_window_minutes=1, time_func=self.clock
        )

    def test_exactly_at_window_edge_is_expired(self):
        # A timestamp exactly window_seconds old is treated as expired,
        # because pruning uses `<= cutoff`.
        self.limiter.is_allowed("1.1.1.1")  # t=0
        self.limiter.is_allowed("1.1.1.1")  # t=0, now at limit
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))

        self.clock.advance(60.0)  # exactly one window later
        # The t=0 calls are now exactly at the edge -> expired -> allowed again.
        self.assertTrue(self.limiter.is_allowed("1.1.1.1"))

    def test_just_inside_window_still_blocks(self):
        self.limiter.is_allowed("1.1.1.1")  # t=0
        self.limiter.is_allowed("1.1.1.1")  # t=0
        self.clock.advance(59.999)  # still inside the window
        self.assertFalse(self.limiter.is_allowed("1.1.1.1"))


class FractionalWindowTest(unittest.TestCase):
    def test_sub_minute_window(self):
        clock = FakeClock()
        # 0.5 minutes == 30 second window.
        limiter = RateLimiter(max_calls=1, time_window_minutes=0.5, time_func=clock)
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertFalse(limiter.is_allowed("1.1.1.1"))

        clock.advance(29)
        self.assertFalse(limiter.is_allowed("1.1.1.1"))
        clock.advance(1.01)  # past the 30s mark
        self.assertTrue(limiter.is_allowed("1.1.1.1"))


class SingleCallLimitTest(unittest.TestCase):
    def test_max_calls_one(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=1, time_window_minutes=1, time_func=clock)
        self.assertTrue(limiter.is_allowed("1.1.1.1"))
        self.assertFalse(limiter.is_allowed("1.1.1.1"))
        self.assertEqual(limiter.remaining("1.1.1.1"), 0)


class ManyIpsTest(unittest.TestCase):
    def test_independent_budgets_across_many_ips(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=1, time_window_minutes=1, time_func=clock)
        ips = [f"10.0.0.{i}" for i in range(50)]

        # Every IP gets its first call.
        for ip in ips:
            self.assertTrue(limiter.is_allowed(ip), ip)
        # And every IP is then individually blocked.
        for ip in ips:
            self.assertFalse(limiter.is_allowed(ip), ip)

    def test_remaining_never_negative(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=3, time_window_minutes=1, time_func=clock)
        for _ in range(10):
            limiter.is_allowed("1.1.1.1")
        self.assertEqual(limiter.remaining("1.1.1.1"), 0)


class UnknownIpTest(unittest.TestCase):
    def test_remaining_for_never_seen_ip(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=5, time_window_minutes=1, time_func=clock)
        self.assertEqual(limiter.remaining("8.8.8.8"), 5)

    def test_reset_unknown_ip_is_noop(self):
        clock = FakeClock()
        limiter = RateLimiter(max_calls=5, time_window_minutes=1, time_func=clock)
        limiter.reset("8.8.8.8")  # should not raise
        self.assertEqual(limiter.remaining("8.8.8.8"), 5)


if __name__ == "__main__":
    unittest.main()
