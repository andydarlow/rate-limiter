from typing import Protocol


class RateLimitingWindow(Protocol):
    """The interface a per-Rate window must provide for the limiter to use it.

    Both :class:`~rate_limiter.request_time_window.RequestTimeWindow` and
    :class:`~rate_limiter.bucketed_window.BucketedWindow` satisfy this, so they
    are interchangeable as the limiter's storage strategy.
    """

    def is_request_allowed(self, now: float) -> bool: ...
    def remaining(self, now: float) -> int: ...
