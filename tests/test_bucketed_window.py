"""Unit tests for BucketedWindow.

Time is passed in explicitly (no clock injection / sleeping). These cover
admission, bucket-granular expiry, the memory-vs-accuracy trade, and locking.
"""

import threading
import unittest

from rate_limiter import BucketedWindow


class BucketedWindowTest(unittest.TestCase):
    def test_admits_up_to_max_calls(self):
        # 60s window, 6 buckets (10s each).
        window = BucketedWindow(max_calls=3, window_seconds=60, num_buckets=6)
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertFalse(window.is_request_allowed(now=0))

    def test_counts_span_multiple_buckets(self):
        window = BucketedWindow(max_calls=4, window_seconds=60, num_buckets=6)
        self.assertTrue(window.is_request_allowed(now=5))   # bucket 0
        self.assertTrue(window.is_request_allowed(now=15))  # bucket 1
        self.assertTrue(window.is_request_allowed(now=25))  # bucket 2
        self.assertTrue(window.is_request_allowed(now=35))  # bucket 3
        # Four calls across the window -> now at the limit.
        self.assertFalse(window.is_request_allowed(now=45))

    def test_oldest_bucket_drops_off(self):
        window = BucketedWindow(max_calls=2, window_seconds=60, num_buckets=6)
        self.assertTrue(window.is_request_allowed(now=5))    # bucket 0
        self.assertTrue(window.is_request_allowed(now=15))   # bucket 1
        self.assertFalse(window.is_request_allowed(now=20))  # at limit

        # Jump far enough that bucket 0 leaves the window. Bucket 0 covers
        # [0,10); it is outside the window once now >= 70 (current_bucket=7,
        # oldest_valid=2, so bucket 0 is excluded).
        self.assertTrue(window.is_request_allowed(now=70))

    def test_remaining(self):
        window = BucketedWindow(max_calls=5, window_seconds=60, num_buckets=6)
        self.assertEqual(window.remaining(now=0), 5)
        window.is_request_allowed(now=0)
        window.is_request_allowed(now=12)
        self.assertEqual(window.remaining(now=12), 3)

    def test_blocked_calls_do_not_consume_budget(self):
        window = BucketedWindow(max_calls=2, window_seconds=60, num_buckets=6)
        window.is_request_allowed(now=0)
        window.is_request_allowed(now=0)
        for _ in range(5):
            self.assertFalse(window.is_request_allowed(now=0))
        # After the whole window passes, full budget is back.
        self.assertEqual(window.remaining(now=121), 2)

    def test_single_bucket_behaves_like_fixed_window(self):
        # num_buckets=1 -> a plain fixed window.
        window = BucketedWindow(max_calls=2, window_seconds=60, num_buckets=1)
        self.assertTrue(window.is_request_allowed(now=0))
        self.assertTrue(window.is_request_allowed(now=30))
        self.assertFalse(window.is_request_allowed(now=59))
        self.assertTrue(window.is_request_allowed(now=60))  # new fixed window

    def test_invalid_num_buckets(self):
        with self.assertRaises(ValueError):
            BucketedWindow(max_calls=5, window_seconds=60, num_buckets=0)

    def test_memory_is_independent_of_call_volume(self):
        # The ring is fixed-size no matter how many calls arrive.
        window = BucketedWindow(max_calls=10_000, window_seconds=60, num_buckets=6)
        for _ in range(10_000):
            window.is_request_allowed(now=0)
        self.assertEqual(len(window._buckets), 6)

    def test_concurrent_acquire_grants_exactly_max_calls(self):
        window = BucketedWindow(max_calls=50, window_seconds=60, num_buckets=6)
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
