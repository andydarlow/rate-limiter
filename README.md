# rate-limiter

A modular, thread-safe, IP-based sliding-window rate limiter. Blocks a caller
once it has made more than `max_calls` requests within `time_window_minutes`
from the same IP address.

## AI Approach/Notes

I asked Claude to write this code and I reviewed.

What I noticed was:
1. Claude didn't write modular code. Code looked like it would work though. 
2. I had to prompt claude with design issues. For example, locking at the wrong level, using 2 lists of values to represent
   a concept (i.e. object), long methods, etc, etc. Once Clause was given the hint, it was created the classes correctly.
3. Overall, Claude had great depth of knowledge but lacked correct design choices. This may be fixed with a loop but that would
   kill my token budget. So I would work iteratively with Claude to solve issues, one by one.
4. I found working collaboratively with claude to develop the code then review it and asking claude to fix issues
   was the compromise i made for token use/claude benefit

Below are Cluade created notes.

## Install

```bash
uv sync
```

## Usage

```python
from rate_limiter import RateLimiter

limiter = RateLimiter(max_calls=100, time_window_minutes=1)
return handle(request) if limiter.is_allowed(request.remote_addr) else "429 Too Many Requests"
```

`RateLimiter` also exposes:

```python
limiter.remaining(ip)   # calls this IP may still make right now
limiter.reset(ip)       # clear one IP's history
limiter.reset_all()     # clear every IP's history
```

Each IP gets its own window with its own lock, so traffic to different IPs
never contends; a shared registry lock is only held briefly when a window is
first created or removed.

## Window strategies

The per-IP windowing logic is pluggable via `window_factory`. Any type matching
the `RateLimitingWindow` protocol (`is_request_allowed`, `remaining`) can be
swapped in. Two implementations ship:

- **`RequestTimeWindow`** (default) — stores one timestamp per call for an
  exact sliding window. Memory grows with call volume.
- **`BucketedWindow`** — splits the window into a fixed number of counter
  buckets, using O(num_buckets) memory per IP regardless of volume. The
  trade-off is granularity: the window edge advances one bucket-width at a time
  rather than sliding continuously. Useful when `max_calls` is large.

```python
import functools
from rate_limiter import RateLimiter, BucketedWindow

limiter = RateLimiter(
    max_calls=10_000,
    time_window_minutes=60,
    window_factory=functools.partial(BucketedWindow, num_buckets=120),
)
```

## Testing the clock

The clock is injectable via `time_func` (defaults to `time.monotonic`), which
makes the limiter deterministic to test without `sleep`:

```python
now = [0.0]
limiter = RateLimiter(max_calls=2, time_window_minutes=1, time_func=lambda: now[0])
```

## Test

```bash
uv run pytest          # or: uv run python -m unittest discover -s tests
```

## Notes

The limiter is in-memory and single-process. For a multi-instance deployment,
back the per-IP windows with a shared store such as Redis (e.g. a sorted set
per IP). Because the storage strategy lives behind the `RateLimitingWindow`
protocol, it can be swapped without changing callers.
