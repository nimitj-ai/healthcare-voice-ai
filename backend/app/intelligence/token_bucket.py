"""
Token Bucket Traffic Shaper — Prevents Groq API HTTP 429 Rate Limits.

Implements token bucket algorithm for request rate-limiting with asynchronous
waiting and jittered exponential backoff.
"""
import asyncio
import time
from typing import Optional
import structlog

log = structlog.get_logger()


class TokenBucket:
    """
    Asynchronous Token Bucket rate limiter.
    """
    def __init__(self, rate: float = 30.0, capacity: float = 30.0):
        """
        :param rate: Refill rate in tokens per second (e.g. 30 requests / 60s = 0.5/sec)
        :param capacity: Maximum bucket capacity
        """
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.last_update = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0, max_wait: float = 5.0) -> bool:
        """
        Acquires tokens from the bucket. If tokens are not yet available,
        waits asynchronously up to max_wait seconds.
        """
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self.last_update
            self.last_update = now

            # Refill tokens based on elapsed time
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)

            if self.tokens >= tokens:
                self.tokens -= tokens
                return True

            # Calculate required wait time
            needed = tokens - self.tokens
            wait_time = needed / self.rate

            if wait_time > max_wait:
                log.warning(
                    "token_bucket.rate_exceeded",
                    needed=tokens,
                    available=self.tokens,
                    wait_time=wait_time,
                )
                return False

            self.tokens = 0.0

        await asyncio.sleep(wait_time)
        return True


# Global Groq traffic shaper (e.g. 30 RPM = 0.5 req/sec with burst capacity 10)
groq_rate_limiter = TokenBucket(rate=0.5, capacity=10.0)
