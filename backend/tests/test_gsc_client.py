import random

import httpx

from app.services.gsc_client import GscApiError, GoogleSearchConsoleClient
from app.services.rate_limit import MemoryRateLimiter, RedisRateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _client(handler, supplier=None, sleeper=None, retries=5):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GoogleSearchConsoleClient(
        supplier or (lambda _force: "token"),
        rate_limiter=MemoryRateLimiter(1000, sleeper=lambda _s: None),
        max_retries=retries,
        backoff_base=1,
        backoff_cap=30,
        http=http,
        sleeper=sleeper or (lambda _s: None),
        rng=random.Random(1),
    )


def test_retries_temporary_errors_with_growing_backoff():
    calls = {"n": 0}
    delays: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": {"message": "indisponível"}})
        return httpx.Response(200, json={"siteEntry": []})

    client = _client(handler, sleeper=delays.append)
    assert client.list_sites() == []
    assert calls["n"] == 3
    assert len(delays) == 2
    assert delays[1] > delays[0]


def test_refreshes_token_once_after_401():
    seen: list[str] = []

    def supplier(force: bool) -> str:
        return "renewed" if force else "expired"

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Authorization"])
        if request.headers["Authorization"] == "Bearer expired":
            return httpx.Response(401, json={"error": {"message": "invalid"}})
        return httpx.Response(
            200,
            json={"siteEntry": [{"siteUrl": "sc-domain:example.com", "permissionLevel": "siteOwner"}]},
        )

    sites = _client(handler, supplier=supplier).list_sites()
    assert seen == ["Bearer expired", "Bearer renewed"]
    assert sites[0].site_url == "sc-domain:example.com"
    assert sites[0].property_type == "domain"


def test_pagination_uses_row_limit_and_start_row():
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert "sc-domain%3Aexample.com" in str(request.url)
        body = request.read()
        import json

        payload = json.loads(body)
        bodies.append(payload)
        start = payload["startRow"]
        if start == 0:
            return httpx.Response(200, json={"rows": [{"keys": ["a"]}, {"keys": ["b"]}]})
        return httpx.Response(200, json={"rows": [{"keys": ["c"]}]})

    client = _client(handler)
    from app.services.gsc_sync import collect_rows

    rows, requests_made, truncated = collect_rows(
        client,
        "sc-domain:example.com",
        {"startDate": "2026-10-01", "endDate": "2026-10-14", "dimensions": ["date"]},
        row_limit=2,
        max_rows=10,
    )
    assert [item["startRow"] for item in bodies] == [0, 2]
    assert all(item["rowLimit"] == 2 for item in bodies)
    assert requests_made == 2
    assert len(rows) == 3
    assert truncated is False


def test_quota_error_stops_after_retries():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"message": "quota"}})

    client = _client(handler, retries=3)
    try:
        client.list_sites()
        raise AssertionError("deveria falhar")
    except GscApiError as exc:
        assert exc.status_code == 429


def test_memory_and_redis_limiters_wait_when_full():
    clock = Clock()
    slept: list[float] = []

    def sleeper(seconds: float) -> None:
        slept.append(seconds)
        clock.now += seconds

    limiter = MemoryRateLimiter(1, sleeper=sleeper, clock=clock)
    limiter.acquire()
    limiter.acquire()
    assert slept and slept[0] >= 60

    class FakeRedis:
        def __init__(self) -> None:
            self.values: dict[str, int] = {}
            self.ttls: dict[str, int] = {}

        def incr(self, key: str) -> int:
            self.values[key] = self.values.get(key, 0) + 1
            return self.values[key]

        def expire(self, key: str, ttl: int) -> bool:
            self.ttls[key] = ttl
            return True

        def ttl(self, key: str) -> int:
            return self.ttls.get(key, 1)

    redis_slept: list[float] = []

    def redis_sleeper(seconds: float) -> None:
        redis_slept.append(seconds)
        raise RuntimeError("aguardou a cota")

    redis_limiter = RedisRateLimiter(FakeRedis(), "gsc:requests", 1, sleeper=redis_sleeper)
    redis_limiter.acquire()
    try:
        redis_limiter.acquire()
        raise AssertionError("deveria aguardar")
    except RuntimeError:
        assert redis_slept == [60]
