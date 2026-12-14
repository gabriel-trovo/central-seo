import time
from collections.abc import Callable

import redis


class MemoryRateLimiter:
    """Limite local por minuto. Vale para um único processo."""

    def __init__(
        self,
        limit: int,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.sleeper = sleeper
        self.clock = clock
        self.timestamps: list[float] = []

    def acquire(self) -> None:
        while True:
            now = self.clock()
            self.timestamps = [stamp for stamp in self.timestamps if now - stamp < 60]
            if len(self.timestamps) < self.limit:
                self.timestamps.append(self.clock())
                return
            wait = 60 - (now - self.timestamps[0])
            self.sleeper(max(wait, 0.01))


class RedisRateLimiter:
    """Janela fixa compartilhada entre workers. A chave expira em 60 segundos."""

    def __init__(
        self,
        client: redis.Redis,
        key: str,
        limit: int,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.key = key
        self.limit = limit
        self.sleeper = sleeper

    def acquire(self) -> None:
        while True:
            current = int(self.client.incr(self.key))
            if current == 1:
                self.client.expire(self.key, 60)
            if current <= self.limit:
                return
            ttl = int(self.client.ttl(self.key))
            self.sleeper(max(ttl, 1))


def build_rate_limiter(redis_url: str, limit: int, testing: bool) -> MemoryRateLimiter | RedisRateLimiter:
    if testing:
        return MemoryRateLimiter(limit, sleeper=lambda _seconds: None)
    try:
        client = redis.Redis.from_url(redis_url)
        client.ping()
    except redis.RedisError:
        return MemoryRateLimiter(limit)
    return RedisRateLimiter(client, "gsc:requests", limit)
