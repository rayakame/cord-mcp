from __future__ import annotations

import asyncio
import dataclasses
import itertools
import time
import typing

import aiohttp
import pytest
from aiohttp import web

from cord_mcp.discord import errors
from cord_mcp.discord.impl import client_properties, config, rest
from cord_mcp.discord.internal import routes, ux

Handler = typing.Callable[[web.Request], typing.Awaitable[web.StreamResponse]]

ROUTE_A = routes.Route("GET", "/a/{channel}").compile(channel=1)
ROUTE_B = routes.Route("GET", "/b/{channel}").compile(channel=1)
ROUTE_C = routes.Route("GET", "/c/{channel}").compile(channel=1)
POST_A = routes.Route("POST", "/a/{channel}").compile(channel=1)


@dataclasses.dataclass
class Call:
    path: str
    at: float
    headers: dict[str, str]


class FakeDiscord:
    def __init__(self) -> None:
        self.handlers: list[Handler] = []
        self.calls: list[Call] = []
        self.url = ""

    async def handle(self, request: web.Request) -> web.StreamResponse:
        loop = asyncio.get_running_loop()
        self.calls.append(Call(request.path, loop.time(), dict(request.headers)))
        handler = self.handlers.pop(0) if self.handlers else ok()
        return await handler(request)


def ok(delay: float = 0.0) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        if delay:
            await asyncio.sleep(delay)
        return web.json_response({"ok": True})

    return handler


def held_until(event: asyncio.Event) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        await event.wait()
        return web.json_response({"ok": True})

    return handler


def json_status(status: int, body: object, headers: dict[str, str] | None = None) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        return web.json_response(body, status=status, headers=headers)

    return handler


def bucket_ok(*, limit: int, remaining: int, reset_after: float) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        headers = {
            "X-RateLimit-Bucket": "abc",
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(remaining),
            "X-RateLimit-Reset": str(time.time() + reset_after),
            "X-RateLimit-Reset-After": str(reset_after),
        }
        return web.json_response({"ok": True}, headers=headers)

    return handler


def used_up_bucket_429(
    retry_after: float, *, scope: str | None = "user", remaining: str = "0", bucket: str | None = "abc"
) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        headers = {"X-RateLimit-Remaining": remaining}
        if bucket is not None:
            headers |= {
                "X-RateLimit-Bucket": bucket,
                "X-RateLimit-Limit": "5",
                "X-RateLimit-Reset": str(time.time() + retry_after),
                "X-RateLimit-Reset-After": str(retry_after),
            }
        if scope is not None:
            headers["X-RateLimit-Scope"] = scope
        body = {"retry_after": retry_after, "global": False, "message": "slow down"}
        return web.json_response(body, status=429, headers=headers)

    return handler


def cloudflare_429(retry_after: str) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        return web.Response(status=429, text="error code: 1015", headers={"Retry-After": retry_after})

    return handler


def truncated_body(status: int) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(
            status=status, headers={"Content-Length": "100", "Content-Type": "application/json"}
        )
        await response.prepare(request)
        await response.write(b"short")
        assert request.transport is not None
        request.transport.close()
        return response

    return handler


def disconnect() -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        assert request.transport is not None
        request.transport.close()
        return web.Response()

    return handler


def stalled_body(status: int) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(
            status=status, headers={"Content-Length": "100", "Content-Type": "application/json"}
        )
        await response.prepare(request)
        await response.write(b"{")
        await asyncio.sleep(5)
        return response

    return handler


def slow_body(delay: float) -> Handler:
    async def handler(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(headers={"Content-Length": "11", "Content-Type": "application/json"})
        await response.prepare(request)
        await response.write(b'{"ok"')
        await asyncio.sleep(delay)
        await response.write(b":true}")
        await response.write_eof()
        return response

    return handler


class SignallingSemaphore(asyncio.Semaphore):
    def __init__(self, value: int) -> None:
        super().__init__(value)
        self.blocked = asyncio.Event()

    async def acquire(self) -> typing.Literal[True]:
        if self.locked():
            self.blocked.set()
        return await super().acquire()


@pytest.fixture
async def discord_server() -> typing.AsyncIterator[FakeDiscord]:
    fake = FakeDiscord()
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", fake.handle)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    server = site._server
    assert isinstance(server, asyncio.Server)
    fake.url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/api"
    yield fake
    await runner.cleanup()


@pytest.fixture(params=[False, True], ids=["no-trace", "trace"])
def trace_logging(request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture) -> bool:
    if request.param:
        caplog.set_level(ux.TRACE, logger=rest._LOGGER.name)
    return request.param


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rest.rate_limits, "ExponentialBackOff", lambda **kwargs: itertools.repeat(0.0))


@pytest.fixture
def user_properties(monkeypatch: pytest.MonkeyPatch, tmp_path) -> client_properties.ClientProperties:
    monkeypatch.setattr(client_properties, "_data_dir", tmp_path)
    properties = client_properties._build(1234, 142)

    async def get_client_properties() -> client_properties.ClientProperties:
        return properties

    monkeypatch.setattr(rest.client_properties_impl, "get_client_properties", get_client_properties)
    return properties


def make_client(
    url: str, *, read_timeout: float | None = None, total_timeout: float | None = 30.0, **kwargs: typing.Any
) -> rest.RESTClientImpl:
    kwargs.setdefault("token", "token")
    kwargs.setdefault("token_type", "Bot")
    timeouts = config.HTTPTimeoutSettings(request_socket_read=read_timeout, total=total_timeout)
    return rest.RESTClientImpl(
        cache=None,
        executor=None,
        http_settings=config.HTTPSettings(timeouts=timeouts),
        proxy_settings=config.ProxySettings(),
        rest_url=url,
        **kwargs,
    )


PACED = {"max_concurrent_requests": 1, "min_request_interval": 0.01}


class TestResponseBodyHandling:
    @pytest.mark.parametrize("pacing", [{}, PACED], ids=["bot", "paced"])
    async def test_5xx_with_broken_body_is_retried(self, discord_server, pacing, trace_logging):
        discord_server.handlers = [truncated_body(502), ok()]

        async with make_client(discord_server.url, **pacing) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 2

    @pytest.mark.parametrize("timeouts", [{"read_timeout": 0.2}, {"total_timeout": 0.5}], ids=["read", "total"])
    @pytest.mark.parametrize("pacing", [{}, PACED], ids=["bot", "paced"])
    async def test_2xx_body_read_timeout_is_not_resubmitted(self, discord_server, pacing, timeouts, trace_logging):
        discord_server.handlers = [stalled_body(200)]

        async with make_client(discord_server.url, **timeouts, **pacing) as client:
            with pytest.raises(TimeoutError) as exc_info:
                await client._request(POST_A)

        assert not isinstance(exc_info.value, errors.HTTPError)
        assert len(discord_server.calls) == 1

    @pytest.mark.parametrize("pacing", [{}, PACED], ids=["bot", "paced"])
    async def test_2xx_broken_body_is_not_resubmitted(self, discord_server, pacing, trace_logging):
        discord_server.handlers = [truncated_body(200)]

        async with make_client(discord_server.url, **pacing) as client:
            with pytest.raises(aiohttp.ClientPayloadError):
                await client._request(ROUTE_A)

        assert len(discord_server.calls) == 1

    async def test_binary_body_is_returned(self, discord_server, trace_logging, caplog):
        async def binary(request: web.Request) -> web.StreamResponse:
            return web.Response(body=b"\xff\xfe\x00", content_type="application/octet-stream")

        discord_server.handlers = [binary]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A, expect_json=False) == b"\xff\xfe\x00"

        assert len(discord_server.calls) == 1
        assert any(record.levelno == ux.TRACE for record in caplog.records) is trace_logging

    async def test_paced_client_keeps_slot_until_body_is_read(self, discord_server):
        discord_server.handlers = [slow_body(0.15), ok()]

        async with make_client(discord_server.url, max_concurrent_requests=1) as client:
            first = asyncio.create_task(client._request(ROUTE_A))
            await asyncio.sleep(0.02)
            second = asyncio.create_task(client._request(ROUTE_B))
            assert await first == {"ok": True}
            assert await second == {"ok": True}

        assert discord_server.calls[1].at - discord_server.calls[0].at >= 0.12


class TestBotDefaults:
    async def test_bot_client_is_not_paced(self, discord_server):
        all_arrived = asyncio.Event()

        async def held_until_all_arrive(request: web.Request) -> web.StreamResponse:
            if len(discord_server.calls) == 3:
                all_arrived.set()
            await all_arrived.wait()
            return web.json_response({"ok": True})

        discord_server.handlers = [held_until_all_arrive for _ in range(3)]

        async with make_client(discord_server.url) as client:
            assert client._request_semaphore is None
            assert client._min_request_interval is None
            assert client._bucket_manager.max_rate_limit == 300.0
            async with asyncio.timeout(5):
                await asyncio.gather(*(client._request(route) for route in (ROUTE_A, ROUTE_B, ROUTE_C)))

        assert len(discord_server.calls) == 3


class TestRequestSlot:
    @pytest.mark.parametrize(
        "failure",
        [
            json_status(429, {"retry_after": 0.3, "global": False, "message": "slow down"}),
            json_status(500, {}),
            disconnect(),
        ],
        ids=["429", "5xx", "connection-error"],
    )
    async def test_slot_is_free_while_waiting_to_retry(self, discord_server, monkeypatch, failure):
        monkeypatch.setattr(rest.rate_limits, "ExponentialBackOff", lambda **kwargs: itertools.repeat(0.3))
        real_sleep = asyncio.sleep
        retry_sleep_started = asyncio.Event()
        retry_sleep_ended = asyncio.Event()

        async def held_retry_sleep(delay: float) -> None:
            if delay != 0.3:
                await real_sleep(delay)
                return
            retry_sleep_started.set()
            await retry_sleep_ended.wait()

        monkeypatch.setattr(rest.asyncio, "sleep", held_retry_sleep)
        discord_server.handlers = [failure, ok(), ok()]

        async with make_client(discord_server.url, max_concurrent_requests=1) as client:
            # aiohttp itself resends idempotent requests once after a disconnect.
            first = asyncio.create_task(client._request(POST_A))
            async with asyncio.timeout(5):
                await retry_sleep_started.wait()
                assert await client._request(ROUTE_B) == {"ok": True}
            retry_sleep_ended.set()
            async with asyncio.timeout(5):
                assert await first == {"ok": True}

        assert [call.path for call in discord_server.calls] == ["/api/a/1", "/api/b/1", "/api/a/1"]


class TestTokenRotation:
    async def test_token_set_while_waiting_for_a_slot_is_sent(self, discord_server):
        first_answered = asyncio.Event()
        discord_server.handlers = [held_until(first_answered), ok()]

        async with make_client(discord_server.url, max_concurrent_requests=1) as client:
            slot = client._request_semaphore = SignallingSemaphore(1)
            first = asyncio.create_task(client._request(ROUTE_A))
            second = asyncio.create_task(client._request(ROUTE_B))
            async with asyncio.timeout(5):
                await slot.blocked.wait()
            client.set_token("rotated")
            first_answered.set()
            async with asyncio.timeout(5):
                await asyncio.gather(first, second)

        assert [call.headers["Authorization"] for call in discord_server.calls] == ["Bot token", "Bot rotated"]

    async def test_token_set_while_paused_is_sent(self, discord_server, monkeypatch):
        paused = asyncio.Event()
        acquire = rest.rate_limits.ManualRateLimiter.acquire

        async def signalling_acquire(self: rest.rate_limits.ManualRateLimiter) -> None:
            if self.throttle_task is not None:
                paused.set()
            await acquire(self)

        monkeypatch.setattr(rest.rate_limits.ManualRateLimiter, "acquire", signalling_acquire)
        discord_server.handlers = [json_status(429, {"global": True, "retry_after": 60, "message": "global"}), ok()]

        async with make_client(discord_server.url) as client:
            pause = client._bucket_manager._global_ratelimit
            request = asyncio.create_task(client._request(ROUTE_A))
            async with asyncio.timeout(5):
                await paused.wait()
            client.set_token("rotated")
            pause.throttle(0)
            async with asyncio.timeout(5):
                assert await request == {"ok": True}

        assert [call.headers["Authorization"] for call in discord_server.calls] == ["Bot token", "Bot rotated"]

    async def test_user_token_set_while_waiting_is_sent_with_browser_headers(self, discord_server, user_properties):
        first_answered = asyncio.Event()
        discord_server.handlers = [held_until(first_answered), ok()]

        async with make_client(
            discord_server.url, token="user-token", token_type="User", max_concurrent_requests=1
        ) as client:
            slot = client._request_semaphore = SignallingSemaphore(1)
            first = asyncio.create_task(client._request(ROUTE_A))
            second = asyncio.create_task(client._request(ROUTE_B))
            async with asyncio.timeout(5):
                await slot.blocked.wait()
            client.set_token("rotated")
            first_answered.set()
            async with asyncio.timeout(5):
                await asyncio.gather(first, second)

        sent = discord_server.calls[1].headers
        assert sent["Authorization"] == "rotated"
        for name, value in user_properties.http_headers.items():
            assert sent[name] == value


class TestBrowserHeaders:
    @pytest.mark.parametrize("method", ["GET", "HEAD"])
    async def test_user_token_same_origin_safe_request_has_no_origin(self, discord_server, user_properties, method):
        route = routes.Route(method, "/a/{channel}").compile(channel=1)

        async with make_client(discord_server.url, token="user-token", token_type="User") as client:
            await client._request(route, expect_json=False)

        sent = discord_server.calls[0].headers
        assert "Origin" not in sent
        for name, value in user_properties.http_headers.items():
            assert sent[name] == value

    @pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
    async def test_user_token_unsafe_request_has_discord_origin(self, discord_server, user_properties, method):
        route = routes.Route(method, "/a/{channel}").compile(channel=1)

        async with make_client(discord_server.url, token="user-token", token_type="User") as client:
            await client._request(route)

        sent = discord_server.calls[0].headers
        assert sent["Origin"] == "https://discord.com"
        for name, value in user_properties.http_headers.items():
            assert sent[name] == value

    @pytest.mark.parametrize("method", ["GET", "POST"])
    async def test_bot_request_has_no_browser_headers(self, discord_server, method):
        route = routes.Route(method, "/a/{channel}").compile(channel=1)

        async with make_client(discord_server.url) as client:
            await client._request(route)

        sent = discord_server.calls[0].headers
        assert "Origin" not in sent
        assert "X-Super-Properties" not in sent
        assert sent["User-Agent"] == rest._HTTP_USER_AGENT


class TestManagerPause:
    async def test_global_429_on_unknown_bucket_waits_instead_of_resending(self, discord_server):
        discord_server.handlers = [json_status(429, {"global": True, "retry_after": 0.15, "message": "global"}), ok()]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 2
        assert discord_server.calls[1].at - discord_server.calls[0].at >= 0.12

    async def test_global_429_pauses_requests_on_other_routes(self, discord_server):
        discord_server.handlers = [
            json_status(429, {"global": True, "retry_after": 0.15, "message": "global"}),
            ok(),
            ok(),
        ]

        async with make_client(discord_server.url) as client:
            first = asyncio.create_task(client._request(ROUTE_A))
            await asyncio.sleep(0.05)
            assert await client._request(ROUTE_B) == {"ok": True}
            assert await first == {"ok": True}

        assert len(discord_server.calls) == 3
        assert min(call.at for call in discord_server.calls[1:]) - discord_server.calls[0].at >= 0.12

    @pytest.mark.parametrize("pacing", [{}, PACED], ids=["bot", "paced"])
    async def test_cloudflare_429_fails_once_and_pauses_other_requests(self, discord_server, pacing):
        discord_server.handlers = [cloudflare_429("0.2"), ok()]

        async with make_client(discord_server.url, **pacing) as client:
            with pytest.raises(errors.HTTPResponseError) as exc_info:
                await client._request(ROUTE_A)
            assert exc_info.value.status == 429
            assert len(discord_server.calls) == 1

            assert await client._request(ROUTE_B) == {"ok": True}

        assert len(discord_server.calls) == 2
        assert discord_server.calls[1].at - discord_server.calls[0].at >= 0.17

    @pytest.mark.parametrize(
        "pausing_response",
        [json_status(429, {"global": True, "retry_after": 0.15, "message": "global"}), cloudflare_429("0.15")],
        ids=["global", "cloudflare"],
    )
    async def test_request_cancelled_during_pause_does_not_stall_other_requests(self, discord_server, pausing_response):
        discord_server.handlers = [pausing_response]

        async with make_client(discord_server.url) as client:
            first = asyncio.create_task(client._request(ROUTE_A))
            await asyncio.sleep(0.05)
            cancelled = asyncio.create_task(client._request(ROUTE_B))
            waiting = asyncio.create_task(client._request(ROUTE_C))
            await asyncio.sleep(0.02)
            cancelled.cancel()

            async with asyncio.timeout(2):
                assert await waiting == {"ok": True}
                assert await client._request(ROUTE_B) == {"ok": True}
                await asyncio.gather(first, return_exceptions=True)

        assert "/api/b/1" in [call.path for call in discord_server.calls]

    async def test_cloudflare_429_json_without_retry_after_pauses_too(self, discord_server):
        discord_server.handlers = [json_status(429, {"message": "blocked"}, headers={"Retry-After": "0.2"}), ok()]

        async with make_client(discord_server.url) as client:
            with pytest.raises(errors.HTTPResponseError):
                await client._request(ROUTE_A)
            assert await client._request(ROUTE_B) == {"ok": True}

        assert discord_server.calls[1].at - discord_server.calls[0].at >= 0.17

    async def test_cloudflare_429_longer_than_max_rate_limit_fails_later_requests_without_sending(self, discord_server):
        discord_server.handlers = [cloudflare_429("60")]

        async with make_client(discord_server.url, max_rate_limit=1.0) as client:
            with pytest.raises(errors.HTTPResponseError):
                await client._request(ROUTE_A)
            with pytest.raises(errors.RateLimitTooLongError) as exc_info:
                await client._request(ROUTE_B)

        assert exc_info.value.is_global is True
        assert len(discord_server.calls) == 1

    async def test_429_and_5xx_retries_are_counted_separately(self, discord_server):
        route_limited = {"retry_after": 0.01, "global": False, "message": "slow down"}
        discord_server.handlers = [
            json_status(500, {}),
            json_status(500, {}),
            json_status(429, route_limited),
            json_status(429, route_limited),
            ok(),
        ]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 5

    async def test_429_retries_are_capped_by_max_retries(self, discord_server):
        route_limited = {"retry_after": 0.01, "global": False, "message": "slow down"}
        discord_server.handlers = [json_status(429, route_limited) for _ in range(5)]

        async with make_client(discord_server.url, max_retries=2) as client:
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 3


class TestBuckets:
    async def test_requests_queued_on_a_new_bucket_go_out_one_after_another(self, discord_server):
        remaining = itertools.count(4, -1)

        async def slow_bucket_ok(request: web.Request) -> web.StreamResponse:
            await asyncio.sleep(0.05)
            return await bucket_ok(limit=5, remaining=next(remaining), reset_after=1.0)(request)

        discord_server.handlers = [slow_bucket_ok for _ in range(5)]

        async with make_client(discord_server.url) as client:
            await asyncio.gather(*(client._request(ROUTE_A) for _ in range(5)))

        arrivals = [call.at for call in discord_server.calls]
        assert len(arrivals) == 5
        assert all(later - earlier >= 0.04 for earlier, later in itertools.pairwise(arrivals))

    async def test_reset_after_zero_does_not_break_later_requests(self, discord_server):
        discord_server.handlers = [bucket_ok(limit=5, remaining=4, reset_after=0.0) for _ in range(3)]

        async with make_client(discord_server.url) as client:
            for _ in range(3):
                assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 3

    async def test_requests_cancelled_on_a_full_bucket_do_not_stall_later_requests(self, discord_server):
        discord_server.handlers = [bucket_ok(limit=2, remaining=0, reset_after=0.3)]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A) == {"ok": True}
            waiters = [asyncio.create_task(client._request(ROUTE_A)) for _ in range(2)]
            await asyncio.sleep(0.02)
            for waiter in waiters:
                waiter.cancel()
            await asyncio.gather(*waiters, return_exceptions=True)

            async with asyncio.timeout(2):
                assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 2


class TestUsedUpBucket:
    async def test_user_scope_429_on_a_bucket_with_local_budget_waits_retry_after(self, discord_server):
        discord_server.handlers = [bucket_ok(limit=5, remaining=4, reset_after=0.3), used_up_bucket_429(0.2), ok()]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A) == {"ok": True}
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 3
        assert discord_server.calls[2].at - discord_server.calls[1].at >= 0.17

    async def test_429s_on_a_used_up_bucket_do_not_count_toward_max_retries(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0.02) for _ in range(3)] + [ok()]

        async with make_client(discord_server.url, max_retries=1) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 4

    async def test_user_scope_429_without_bucket_header_does_not_count_toward_max_retries(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0.02, bucket=None) for _ in range(3)] + [ok()]

        async with make_client(discord_server.url, max_retries=1) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 4

    async def test_user_scope_429_with_negative_remaining_does_not_count_toward_max_retries(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0.02, remaining="-1") for _ in range(3)] + [ok()]

        async with make_client(discord_server.url, max_retries=1) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 4

    async def test_used_up_429s_without_a_wait_count_toward_max_retries(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0) for _ in range(5)]

        async with make_client(discord_server.url, max_retries=2) as client, asyncio.timeout(5):
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 3

    async def test_used_up_waits_may_add_up_to_exactly_max_rate_limit(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0.05), used_up_bucket_429(0.05), ok()]

        async with make_client(discord_server.url, max_rate_limit=0.1) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 3

    async def test_used_up_429_without_body_retry_after_waits_its_retry_after_header(self, discord_server):
        headers = {"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "0", "Retry-After": "0.1"}
        discord_server.handlers = [json_status(429, {"message": "slow down", "global": False}, headers), ok()]

        async with make_client(discord_server.url) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 2
        assert discord_server.calls[1].at - discord_server.calls[0].at >= 0.08

    async def test_used_up_429_without_any_retry_after_is_retried_like_one_without_a_wait(self, discord_server):
        headers = {"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "0"}
        discord_server.handlers = [json_status(429, {"message": "slow down"}, headers) for _ in range(5)]

        async with make_client(discord_server.url, max_retries=1) as client:
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 2

    @pytest.mark.parametrize("scope", ["shared", None])
    async def test_429_with_nothing_remaining_outside_user_scope_is_capped(self, discord_server, scope):
        discord_server.handlers = [used_up_bucket_429(0.02, scope=scope) for _ in range(5)]

        async with make_client(discord_server.url, max_retries=2) as client:
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 3

    async def test_used_up_429s_leave_the_retries_of_other_429s_alone(self, discord_server):
        discord_server.handlers = [
            used_up_bucket_429(0.02),
            used_up_bucket_429(0.02),
            used_up_bucket_429(0.02, scope="shared"),
            ok(),
        ]

        async with make_client(discord_server.url, max_retries=1) as client:
            assert await client._request(ROUTE_A) == {"ok": True}

        assert len(discord_server.calls) == 4

    async def test_used_up_429s_between_other_429s_do_not_reset_their_count(self, discord_server):
        shared = used_up_bucket_429(0.02, scope="shared")
        discord_server.handlers = [shared, used_up_bucket_429(0.02), shared, ok()]

        async with make_client(discord_server.url, max_retries=1) as client:
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 3

    async def test_used_up_429s_give_up_once_their_waits_would_exceed_max_rate_limit(self, discord_server):
        discord_server.handlers = [used_up_bucket_429(0.1) for _ in range(10)]

        async with make_client(discord_server.url, max_rate_limit=0.25, max_retries=0) as client:
            async with asyncio.timeout(5):
                with pytest.raises(errors.RateLimitTooLongError) as exc_info:
                    await client._request(ROUTE_A)

        assert len(discord_server.calls) == 3
        assert exc_info.value.is_global is False
        assert exc_info.value.retry_after == pytest.approx(0.3)
        assert exc_info.value.max_retry_after == 0.25


class TestMalformedRateLimitHeaders:
    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("X-RateLimit-Remaining", "abc"),
            ("X-RateLimit-Remaining", "0.0"),
            ("X-RateLimit-Limit", "five"),
            ("X-RateLimit-Reset", "soon"),
            ("X-RateLimit-Reset-After", "nan"),
            ("X-RateLimit-Reset-After", "inf"),
            ("X-RateLimit-Reset-After", "-1"),
        ],
    )
    async def test_success_is_returned_and_its_rate_limit_headers_ignored(self, discord_server, name, value):
        headers = {
            "X-RateLimit-Bucket": "abc",
            "X-RateLimit-Limit": "5",
            "X-RateLimit-Remaining": "4",
            "X-RateLimit-Reset": str(time.time() + 1),
            "X-RateLimit-Reset-After": "1",
            name: value,
        }
        discord_server.handlers = [json_status(200, {"ok": True}, headers), ok()]

        async with make_client(discord_server.url) as client:
            assert await client._request(POST_A) == {"ok": True}
            assert await client._request(POST_A) == {"ok": True}
            assert client._bucket_manager._route_hash_to_bucket_hash == {}
            assert all(bucket.is_unknown for bucket in client._bucket_manager._real_hashes_to_buckets.values())

        assert len(discord_server.calls) == 2

    @pytest.mark.parametrize("bucket", ["abc", None], ids=["bucket", "no-bucket"])
    @pytest.mark.parametrize("remaining", ["abc", "0.0"])
    async def test_user_scope_429_with_malformed_remaining_counts_toward_max_retries(
        self, discord_server, remaining, bucket
    ):
        discord_server.handlers = [used_up_bucket_429(0.02, remaining=remaining, bucket=bucket) for _ in range(5)]

        async with make_client(discord_server.url, max_retries=1) as client:
            with pytest.raises(errors.ClientHTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 2

    @pytest.mark.parametrize("retry_after", [None, "soon", "nan", -1], ids=["null", "text", "nan", "negative"])
    async def test_429_with_unusable_retry_after_fails_like_one_without(self, discord_server, retry_after):
        discord_server.handlers = [json_status(429, {"retry_after": retry_after, "global": False}), ok()]

        async with make_client(discord_server.url) as client:
            with pytest.raises(errors.HTTPResponseError) as exc_info:
                await client._request(ROUTE_A)

        assert exc_info.value.status == 429
        assert len(discord_server.calls) == 1


class TestClose:
    async def test_close_while_waiting_for_a_slot_raises_state_conflict(self, discord_server):
        client = make_client(discord_server.url, max_concurrent_requests=1)
        client.start()
        semaphore = client._request_semaphore
        assert semaphore is not None
        await semaphore.acquire()
        waiting = asyncio.create_task(client._request(ROUTE_A))
        await asyncio.sleep(0.05)

        await client.close()
        semaphore.release()

        with pytest.raises(errors.ComponentStateConflictError):
            await waiting
        assert discord_server.calls == []

    async def test_request_waiting_for_a_slot_across_a_restart_raises_state_conflict(self, discord_server):
        async with aiohttp.ClientSession() as session:
            client = make_client(
                discord_server.url, max_concurrent_requests=1, client_session=session, client_session_owner=False
            )
            client.start()
            old_slot = client._request_semaphore = SignallingSemaphore(1)
            await old_slot.acquire()
            waiting = asyncio.create_task(client._request(ROUTE_A))
            async with asyncio.timeout(5):
                await old_slot.blocked.wait()

            await client.close()
            client.start()
            old_slot.release()

            async with asyncio.timeout(5):
                with pytest.raises(errors.ComponentStateConflictError):
                    await waiting
            await client.close()

        assert discord_server.calls == []
