"""Unit tests for the lazy_setdefault helper."""

import unittest

from rate_limiter.limiter import lazy_setdefault


class LazySetdefaultTest(unittest.TestCase):
    def test_creates_and_stores_on_miss(self):
        d = {}
        value = lazy_setdefault(d, "a", lambda: 42)
        self.assertEqual(value, 42)
        self.assertEqual(d, {"a": 42})

    def test_returns_existing_without_calling_factory(self):
        d = {"a": 1}
        calls = []

        def factory():
            calls.append(1)
            return 99

        value = lazy_setdefault(d, "a", factory)
        self.assertEqual(value, 1)          # existing value kept
        self.assertEqual(calls, [])         # factory never called on a hit

    def test_factory_called_only_on_first_miss(self):
        d = {}
        calls = []

        def factory():
            calls.append(1)
            return object()

        first = lazy_setdefault(d, "a", factory)
        second = lazy_setdefault(d, "a", factory)
        self.assertIs(first, second)        # same object reused
        self.assertEqual(sum(calls), 1)     # built exactly once

    def test_stored_none_value_is_not_rebuilt(self):
        # A genuine None value must be treated as present, not a miss.
        d = {"a": None}
        calls = []

        def factory():
            calls.append(1)
            return "rebuilt"

        value = lazy_setdefault(d, "a", factory)
        self.assertIsNone(value)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
