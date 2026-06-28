"""Unit tests for RequestTimeWindow in isolation.

These test the single-key window directly (without a RateLimiter), exercising
admission, eviction, and its own locking. Time is passed in explicitly, so no
clock injection or sleeping is needed.
"""

import threading
import unittest

from rate_limiter import RequestTimeWindow


class RequestTimeWindowTest(unittest.TestCase):
    def test_admits_up_to_max_calls(self):
        window = RequestTimeWindow(max_calls=3, window_seconds=60)
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertFalse(window.is_request_allowed(now=0))

    def test_evicts_expired_then_admits(self):
        window = RequestTimeWindow(max_calls=1, window_seconds=60)
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertFalse(window.is_request_allowed(now=59))
        # At exactly the window edge the old call has expired.
        self.assertTrue(window.is_request_allowed(now=60))

    def test_remaining_reflects_active_calls(self):
        window = RequestTimeWindow(max_calls=3, window_seconds=60)
        self.assertEqual(window.remaining(now=0), 3)
        window.is_request_allowed(now=0)
        self.assertEqual(window.remaining(now=0), 2)
        # After the window passes the call is gone.
        self.assertEqual(window.remaining(now=61), 3)

    def test_blocked_calls_do_not_consume_budget(self):
        window = RequestTimeWindow(max_calls=2, window_seconds=60)
        window.is_request_allowed(now=0)
        window.is_request_allowed(now=0)
        for _ in range(5):
            self.assertFalse(window.is_request_allowed(now=0))
        self.assertEqual(window.remaining(now=61), 2)

    def test_concurrent_acquire_grants_exactly_max_calls(self):
        # The window's own lock must hold under contention at a fixed time.
        window = RequestTimeWindow(max_calls=50, window_seconds=60)
        granted = []
        lock = threading.Lock()

        def worker():
            if window.is_request_allowed(now=0):
                with lock:
                    granted.append(1)

        threads = [threading.Thread(target=worker) for _ in range(300)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(sum(granted), 50)


if __name__ == "__main__":
    unittest.main()
