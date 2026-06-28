# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
uv sync                                  # install (incl. dev deps)
uv run pytest                            # run the full test suite
uv run pytest tests/test_bucketed_window.py   # run one test file
uv run pytest -k allows_up_to_max_calls       # run tests matching an expression
uv run python -m unittest discover -s tests   # alt. runner (suite uses unittest.TestCase)
```

There is no separate lint/build step; `hatchling` builds the wheel from the `rate_limiter` package.

## Architecture

A thread-safe, in-memory, per-IP sliding-window rate limiter. The core design is
a separation between *routing* and *windowing*:

- **`RateLimiter`** (`limiter.py`) owns the `IP -> window` registry and the
  shared config (`max_calls`, `window_seconds`, clock). It decides *which*
  window a call belongs to but delegates the admit/reject decision to that
  window. It only holds a short registry lock when creating/removing a window;
  the actual rate-limiting happens under each window's own lock, so different
  IPs never contend.

- **`RateLimitingWindow`** (`rate_limiting_window.py`) is a `typing.Protocol`
  defining the two-method interface every window strategy implements:
  `is_request_allowed(now)` and `remaining(now)`. This is the swap-out seam — a
  Redis-backed window could be added here without touching `RateLimiter` or
  callers.

- **Two interchangeable window implementations** plug in via the
  `window_factory` constructor arg (`Callable[[max_calls, window_seconds], window]`):
  - `RequestTimeWindow` (`request_time_window.py`, the default) — a `deque` of
    one timestamp per call; exact, but memory grows with call volume.
  - `BucketedWindow` (`bucketed_window.py`) — a fixed ring of counter buckets
    (`BucketList` / `_CallHitsBucket`); O(num_buckets) memory per IP, but window
    edge advances one bucket-width at a time (approximate). Use for large
    `max_calls`. Pass `functools.partial(BucketedWindow, num_buckets=N)`.

### Key invariants to preserve when editing

- **Clock is injected** via `time_func` (defaults to `time.monotonic`). Never
  call `time.*` directly inside window logic — tests rely on a `FakeClock` that
  advances deterministically (no `sleep`).
- **Check-and-record happens under a single lock hold** in each window's
  `is_request_allowed`, so concurrent callers can never overshoot `max_calls`.
- **Only permitted calls are recorded** — a blocked caller must not extend its
  own window.
- `BucketedWindow` bucket ids are absolute and monotonically increasing; the
  ring reuses a slot (zeroing it) when it wraps back to a stale id.
