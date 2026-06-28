"""A bucketed-counter sliding window for a single key.

Instead of storing one timestamp per call (like
:class:`~rate_limiter.request_time_window.RequestTimeWindow`), this divides the
window into a fixed number of equal-width buckets and keeps only a *count* per
bucket. Memory is therefore O(num_buckets) per key regardless of call volume,
which matters when ``max_calls`` is large (e.g. thousands over a day).

The trade-off is granularity: timing within a bucket is lost, so the window
edge moves one bucket-width at a time rather than sliding continuously. Smaller
buckets (more of them) reduce that error at the cost of more memory.

It exposes the same interface as ``RequestTimeWindow`` (``is_request_allowed``
and ``remaining``), so a ``RateLimiter`` can use either interchangeably.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Callable, Iterator, List


@dataclass
class _CallHitsBucket:
    """One ring slot: the absolute bucket id it holds and that bucket's count.

    Keeping ``index`` and ``count`` together (rather than in two parallel lists)
    means a slot is a single self-contained concept and the two can't desync.
    """

    __slots__ = ("id", "hits_count")
    id: int  # absolute bucket id this slot currently represents (-1 = unused)
    hits_count: int # how many hits made in this time period.

    def expired(self, bucket_id: int) -> bool:
        """True if this slot holds a different bucket than ``current_bucket``.
        effectively, the bucket was old and needs to be replaced with new stats"""
        return self.id != bucket_id

    def is_within_window(self, oldest_valid_bucket_id: int) -> bool:
        """True if this slot's bucket still falls inside the rolling window.
        THIS ASSUMES THAT THE ID OF THE BUCKET IS IN CHRONOLOGICAL ORDER - the larger the number, the newer the contents of the bucket"""
        return self.id >= oldest_valid_bucket_id

    def reset(self, current_bucket_id: int) -> None:
        """Repurpose this slot for ``current_bucket``, clearing its count."""
        self.id = current_bucket_id
        self.hits_count = 0

    def increase_hits(self) -> None:
        """Record one call in this bucket."""
        self.hits_count += 1

    def hits(self) -> int:

        """Number of calls recorded in this bucket."""
        return self.hits_count


class BucketList:
    """A fixed-size ring of buckets addressed by absolute bucket id.

    Encapsulates *finding* the slot for a bucket id (with ring wraparound) and
    *summing* the hits still inside the window, so the window class above only
    expresses intent ("record a hit", "how many active hits") and never indexes
    the list itself. Not thread-safe on its own; the owning window serializes
    access with its lock.
    """

    def __init__(self, num_buckets: int):
        self._num_buckets = num_buckets
        # A slot whose id is older than the last `num_buckets` buckets is stale
        # and ignored (and zeroed when its slot is reused).
        self._buckets: List[_CallHitsBucket] = [
            _CallHitsBucket(id=-1, hits_count=0) for _ in range(num_buckets)
        ]

    def __len__(self) -> int:
        return self._num_buckets

    def find_matching(self, predicate: Callable[[_CallHitsBucket], bool]) -> Iterator[_CallHitsBucket]:
        """Yield each bucket satisfying ``predicate`` (lazily, no intermediate list)."""
        return (bucket for bucket in self._buckets if predicate(bucket))

    def get_bucket(self, bucket_id: int) -> _CallHitsBucket:
        """Return the slot for ``bucket_id``, reusing it if it held an older one."""
        bucket = self._buckets[bucket_id % self._num_buckets]
        if bucket.expired(bucket_id):
            bucket.reset(bucket_id)  # reuse bucket if we reloop back to this bucket
        return bucket


class BucketedWindow:
    """A thread-safe bucketed sliding window for one key.

    Args:
        max_calls: Maximum number of calls permitted within the window.
        window_seconds: Length of the rolling window, in seconds.
        num_buckets: How many buckets to split the window into. More buckets =
            finer accuracy at the window edge, more memory. Defaults to 60.
    """

    def __init__(self, max_calls: int, window_seconds: float, num_buckets: int = 60):
        if num_buckets <= 0:
            raise ValueError("num_buckets must be a positive integer")

        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._bucket_seconds = window_seconds / num_buckets
        self._buckets = BucketList(num_buckets)
        self._lock = threading.Lock()

    def _bucket_index(self, now: float) -> int:
        """Absolute (ever-increasing) id of the bucket that ``now`` falls in."""
        return math.floor(now / self._bucket_seconds)


    def _remaining(self, now: float) -> int:
        """Calls still permitted as of ``now``. Lock must be held."""
        oldest_valid = self._bucket_index(now) - len(self._buckets) + 1
        active_buckets = self._buckets.find_matching( lambda b: b.is_within_window(oldest_valid))
        hit_count =  sum(bucket.hits() for bucket in active_buckets)
        return max(self.max_calls - hit_count, 0)

    def is_request_allowed(self, now: float) -> bool:
        """Record a call at ``now`` and return whether it is permitted.

        Only permitted calls are counted. The check and the increment happen
        under one lock hold so concurrent callers never overshoot ``max_calls``.
        """
        with self._lock:
            if self._remaining(now) <= 0:
                return False
            bucket = self._buckets.get_bucket(self._bucket_index(now))
            bucket.increase_hits()
            return True

    def remaining(self, now: float) -> int:
        """Return how many more calls are permitted as of ``now``."""
        with self._lock:
            return self._remaining(now)
