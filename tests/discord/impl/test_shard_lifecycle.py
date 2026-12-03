from __future__ import annotations

import asyncio
import contextlib
import datetime
import functools
import gc
import threading
import typing
from unittest import mock

import aiohttp
import pytest

from cord_mcp.discord import applications, errors, intents, presences
from cord_mcp.discord.events import shard_events
from cord_mcp.discord.impl import config, gateway_bot, rate_limits, shard
from cord_mcp.discord.impl import rest as rest_impl
from tests.discord import hikari_test_helpers


class FakeTransport:
    def __init__(self, gateway: FakeGateway, heartbeat_interval: int) -> None:
        self.gateway = gateway
        self.queue: asyncio.Queue[object] = asyncio.Queue()
        self.sent: list[dict[str, object]] = []
        self.close_code: int | None = None
        self.queue.put_nowait({"op": 10, "d": {"heartbeat_interval": heartbeat_interval}})

    async def receive_json(self) -> object:
        item = await self.queue.get()
        if isinstance(item, BaseException):
            raise item
        return item

    async def send_json(self, data: dict[str, object]) -> None:
        self.sent.append(data)
        await self.gateway.on_send(self, data)

    async def send_close(self, *, code: int, message: bytes) -> None:
        self.gateway.close_started.set()
        await self.gateway.close_release.wait()
        self.close_code = code

    def dispatch(self, name: str, data: object) -> None:
        self.gateway.seq += 1
        self.queue.put_nowait({"op": 0, "t": name, "s": self.gateway.seq, "d": data})


class FakeGateway:
    def __init__(self, heartbeat_interval: int = 41_250) -> None:
        self.heartbeat_interval = heartbeat_interval
        self.transports: list[FakeTransport] = []
        self.connect_kwargs: list[dict[str, object]] = []
        self.seq = 0
        self.handlers: list[object] = []
        self.changed = asyncio.Condition()
        self.close_started = asyncio.Event()
        self.close_release = asyncio.Event()
        self.close_release.set()

    async def connect(self, **kwargs: object) -> FakeTransport:
        self.connect_kwargs.append(kwargs)
        transport = FakeTransport(self, self.heartbeat_interval)
        self.transports.append(transport)
        await self._notify()
        return transport

    async def on_send(self, transport: FakeTransport, data: dict[str, object]) -> None:
        for handler in self.handlers:
            await handler(transport, data)
        await self._notify()

    async def _notify(self) -> None:
        async with self.changed:
            self.changed.notify_all()

    async def wait_for(self, predicate: typing.Callable[[], object]) -> None:
        async with self.changed:
            await self.changed.wait_for(predicate)

    def subscriptions(self, index: int) -> list[str]:
        return [
            guild_id
            for payload in self.transports[index].sent
            if payload["op"] == 37
            for guild_id in payload["d"]["subscriptions"]
        ]


def _ready(guild_ids: range | list[int]) -> dict[str, object]:
    return {
        "v": 10,
        "session_id": "session",
        "resume_gateway_url": "wss://resume.discord.gg",
        "user": {"id": "42", "username": "me", "discriminator": "0"},
        "guilds": [{"id": str(guild_id)} for guild_id in guild_ids],
    }


class FakeEventManager:
    def consume_raw_event(self, name: str, _shard: object, _payload: object) -> None:
        raise LookupError(name)

    def dispatch(self, _event: object, *, return_tasks: bool = False) -> asyncio.Future[None]:
        future = asyncio.get_running_loop().create_future()
        future.set_result(None)
        return future


def _other_tasks() -> list[str]:
    return sorted(task.get_name() for task in asyncio.all_tasks() if task is not asyncio.current_task())


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> FakeGateway:
    fake = FakeGateway()
    properties = mock.Mock(
        gateway_properties={"browser": "Chrome"},
        user_agent="Mozilla/5.0 Chrome/140.0.0.0",
        http_headers={
            "User-Agent": "Mozilla/5.0 Chrome/140.0.0.0",
            "X-Super-Properties": "super properties",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://discord.com",
        },
    )
    monkeypatch.setattr(shard._GatewayTransport, "connect", fake.connect)
    monkeypatch.setattr(shard.client_properties_impl, "get_client_properties", mock.AsyncMock(return_value=properties))
    monkeypatch.setattr(shard, "_BACKOFF_WINDOW", 0.0)
    return fake


def _make_shard(token_type: applications.TokenType = applications.TokenType.USER) -> shard.GatewayShardImpl:
    return shard.GatewayShardImpl(
        event_manager=FakeEventManager(),
        event_factory=mock.Mock(),
        url="wss://gateway.discord.gg",
        intents=intents.Intents.ALL,
        token="token",
        token_type=token_type,
        http_settings=config.HTTPSettings(),
        proxy_settings=config.ProxySettings(),
    )


@pytest.mark.asyncio
class TestUserSessionLifecycle:
    @hikari_test_helpers.timeout()
    async def test_close_while_subscriptions_are_paced_leaves_no_tasks(self, gateway: FakeGateway) -> None:
        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready(range(10**18, 10**18 + 80)))

        gateway.handlers.append(handler)
        client = _make_shard()

        await client.start()
        await gateway.wait_for(lambda: gateway.subscriptions(0))
        transport = gateway.transports[0]
        transport.dispatch("GUILD_CREATE", {"id": "7"})
        await client.close()

        assert _other_tasks() == []
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_subscriptions_are_sent_once_per_connection(
        self, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_INTERVAL", 0)

        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready([1, 2]))
            elif data["op"] == 6:
                transport.dispatch("RESUMED", {})

        gateway.handlers.append(handler)
        client = _make_shard()

        await client.start()
        try:
            await gateway.wait_for(lambda: gateway.subscriptions(0) == ["1", "2"])

            gateway.transports[0].dispatch("GUILD_CREATE", {"id": "3"})
            gateway.transports[0].dispatch("GUILD_DELETE", {"id": "1"})
            await gateway.wait_for(lambda: gateway.subscriptions(0) == ["1", "2", "3"])

            gateway.transports[0].queue.put_nowait({"op": 7})
            await gateway.wait_for(lambda: len(gateway.transports) == 2 and gateway.subscriptions(1) == ["2", "3"])

            for _ in range(20):
                await asyncio.sleep(0)
            assert gateway.subscriptions(0) == ["1", "2", "3"]
            assert gateway.subscriptions(1) == ["2", "3"]
        finally:
            await client.close()

        assert _other_tasks() == []

    @hikari_test_helpers.timeout()
    async def test_guild_created_while_its_subscription_is_sent_is_sent_again(
        self, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_INTERVAL", 0)

        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                ready = _ready([1])
                typing.cast("list[object]", ready["guilds"]).append({"id": "5", "unavailable": True})
                transport.dispatch("READY", ready)
            elif data["op"] == 37 and gateway.subscriptions(0) == ["1", "5"]:
                transport.dispatch("GUILD_CREATE", {"id": "5"})
                for _ in range(5):
                    await asyncio.sleep(0)

        gateway.handlers.append(handler)
        client = _make_shard()

        await client.start()
        try:
            await gateway.wait_for(lambda: gateway.subscriptions(0) == ["1", "5", "5"])
        finally:
            await client.close()

    @hikari_test_helpers.timeout()
    async def test_bot_never_sends_subscriptions(self, gateway: FakeGateway) -> None:
        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready([1, 2]))
                transport.dispatch("GUILD_CREATE", {"id": "3"})

        gateway.handlers.append(handler)
        client = _make_shard(applications.TokenType.BOT)

        await client.start()
        for _ in range(20):
            await asyncio.sleep(0)
        await client.close()

        assert gateway.subscriptions(0) == []
        assert [payload["op"] for payload in gateway.transports[0].sent] == [2, 1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("token_type", "headers"),
    [
        (applications.TokenType.BOT, None),
        (
            applications.TokenType.USER,
            {
                "User-Agent": "Mozilla/5.0 Chrome/140.0.0.0",
                "Origin": "https://discord.com",
                "Accept-Language": "en-US,en;q=0.9",
            },
        ),
    ],
)
@hikari_test_helpers.timeout()
async def test_upgrade_request_headers(
    gateway: FakeGateway, token_type: applications.TokenType, headers: dict[str, str] | None
) -> None:
    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        if data["op"] == 2:
            transport.dispatch("READY", _ready([]))
        elif data["op"] == 6:
            transport.dispatch("RESUMED", {})

    gateway.handlers.append(handler)
    client = _make_shard(token_type)

    await client.start()
    try:
        gateway.transports[0].queue.put_nowait({"op": 7})
        await gateway.wait_for(lambda: len(gateway.transports) == 2 and client.is_connected)
    finally:
        await client.close()

    assert [payload["op"] for payload in gateway.transports[1].sent][:1] == [6]
    assert [kwargs["headers"] for kwargs in gateway.connect_kwargs] == [headers, headers]


@pytest.mark.asyncio
@pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
class TestConnectTaskOwnership:
    @hikari_test_helpers.timeout()
    async def test_reconnectable_close_before_ready_leaves_one_heartbeat(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                if len(gateway.transports) == 1:
                    transport.queue.put_nowait(errors.GatewayServerClosedConnectionError("closed", 4000, True))
                else:
                    transport.dispatch("READY", _ready([]))

        gateway.handlers.append(handler)
        client = _make_shard(token_type)

        await client.start()
        try:
            heartbeats = [name for name in _other_tasks() if name.startswith("heartbeat")]
            assert heartbeats == ["heartbeat (shard 0)"]
        finally:
            await client.close()

        assert _other_tasks() == []

    @hikari_test_helpers.timeout()
    async def test_failed_handshake_write_retrieves_the_error_of_a_finished_poll(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        loop = asyncio.get_running_loop()
        unhandled: list[str] = []
        loop.set_exception_handler(lambda _loop, context: unhandled.append(context["message"]))

        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] != 2:
                return
            if len(gateway.transports) == 1:
                transport.queue.put_nowait(errors.GatewayServerClosedConnectionError("closed", 4000, True))
                await asyncio.wait([task for task in asyncio.all_tasks() if task.get_name() == "poll events (shard 0)"])
                raise ConnectionResetError("write failed")
            transport.dispatch("READY", _ready([]))

        gateway.handlers.append(handler)
        client = _make_shard(token_type)
        try:
            await client.start()
            await client.close()
            gc.collect()
        finally:
            loop.set_exception_handler(None)

        assert len(gateway.transports) == 2
        assert unhandled == []
        assert _other_tasks() == []

    @hikari_test_helpers.timeout()
    async def test_cancelled_start_leaves_no_tasks(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        client = _make_shard(token_type)

        start = asyncio.create_task(client.start())
        await gateway.wait_for(lambda: gateway.transports and gateway.transports[0].sent)
        assert "poll events (shard 0)" in _other_tasks()
        start.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await start

        assert _other_tasks() == []
        assert not client.is_alive


def _call_after(iterations: int, callback: typing.Callable[[], object]) -> None:
    loop = asyncio.get_running_loop()

    def step(remaining: int) -> None:
        if remaining:
            loop.call_soon(step, remaining - 1)
        else:
            callback()

    loop.call_soon(step, iterations)


@pytest.mark.asyncio
@pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
class TestCancellationDuringCleanup:
    @pytest.mark.parametrize("delay", range(8))
    @hikari_test_helpers.timeout()
    async def test_cancelled_start_does_not_reconnect_after_failed_identify(
        self, gateway: FakeGateway, token_type: applications.TokenType, delay: int
    ) -> None:
        start: asyncio.Task[None] | None = None

        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] != 2:
                return
            if len(gateway.transports) == 1:
                transport.queue.put_nowait(errors.GatewayServerClosedConnectionError("closed", 4000, True))
                assert start is not None
                _call_after(delay, start.cancel)
            else:
                transport.dispatch("READY", _ready([]))

        gateway.handlers.append(handler)
        client = _make_shard(token_type)

        start = asyncio.create_task(client.start())
        # Awaiting the task itself would let the test timeout cancel it too and hide a hang
        await asyncio.wait((start,))

        assert start.cancelled()
        assert all(transport.close_code is not None for transport in gateway.transports)
        assert gateway.transports[-1].close_code == errors.ShardCloseCode.GOING_AWAY
        assert _other_tasks() == []
        assert not client.is_alive

    @pytest.mark.parametrize("delay", range(8))
    @hikari_test_helpers.timeout()
    async def test_close_does_not_reconnect_after_reconnectable_close(
        self, gateway: FakeGateway, token_type: applications.TokenType, delay: int
    ) -> None:
        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready([]))

        gateway.handlers.append(handler)
        client = _make_shard(token_type)
        await client.start()
        closing: list[asyncio.Task[None]] = []
        close_requested = asyncio.Event()
        connections_when_closed: list[int] = []

        def close() -> None:
            connections_when_closed.append(len(gateway.transports))
            # Started eagerly so the keep-alive is cancelled right here
            closing.append(asyncio.create_task(client.close(), eager_start=True))
            close_requested.set()

        gateway.transports[0].queue.put_nowait(errors.GatewayServerClosedConnectionError("closed", 4000, True))
        _call_after(delay, close)
        await close_requested.wait()
        await asyncio.wait(closing)
        closing[0].result()

        assert [len(gateway.transports)] == connections_when_closed
        assert all(transport.close_code is not None for transport in gateway.transports)
        assert _other_tasks() == []
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_cancelled_close_finishes_cleanup_before_raising(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready([]))

        gateway.handlers.append(handler)
        client = _make_shard(token_type)
        await client.start()
        gateway.close_release.clear()

        try:
            close = asyncio.create_task(client.close())
            await gateway.close_started.wait()
            close.cancel()
            for _ in range(10):
                await asyncio.sleep(0)
            assert not close.done()
        finally:
            gateway.close_release.set()

        await asyncio.wait((close,))
        assert close.cancelled()

        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
        assert _other_tasks() == []
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_start_cancelled_again_finishes_cleanup_before_raising(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        client = _make_shard(token_type)
        gateway.close_release.clear()

        try:
            start = asyncio.create_task(client.start())
            await gateway.wait_for(lambda: gateway.transports and gateway.transports[0].sent)
            start.cancel()
            await gateway.close_started.wait()
            start.cancel()
            for _ in range(10):
                await asyncio.sleep(0)
            assert not start.done()
        finally:
            gateway.close_release.set()

        await asyncio.wait((start,))
        assert start.cancelled()

        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
        assert _other_tasks() == []
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_cancelled_start_raises_cancellation_when_teardown_fails(
        self, gateway: FakeGateway, token_type: applications.TokenType, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def send_close(_self: FakeTransport, *, code: int, message: bytes) -> None:
            raise RuntimeError("send_close failed")

        monkeypatch.setattr(FakeTransport, "send_close", send_close)
        client = _make_shard(token_type)

        start = asyncio.create_task(client.start())
        await gateway.wait_for(lambda: gateway.transports and gateway.transports[0].sent)
        start.cancel()
        await asyncio.wait((start,))

        assert start.cancelled()
        assert _other_tasks() == []
        assert not client.is_alive


@pytest.mark.asyncio
@pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
class TestCloseDuringStart:
    @hikari_test_helpers.timeout()
    async def test_close_before_keep_alive_first_runs_fails_start(
        self, gateway: FakeGateway, token_type: applications.TokenType
    ) -> None:
        client = _make_shard(token_type)

        start = asyncio.create_task(client.start())
        await asyncio.sleep(0)
        await client.close()
        await asyncio.wait((start,))

        assert not start.cancelled()
        with pytest.raises(RuntimeError, match="closed before it could start successfully"):
            start.result()
        assert gateway.transports == []
        assert _other_tasks() == []
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_close_does_not_back_off_after_cancellation_became_connection_error(
        self, gateway: FakeGateway, token_type: applications.TokenType, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(shard, "_BACKOFF_WINDOW", 30.0)
        monkeypatch.setattr(
            rate_limits, "ExponentialBackOff", functools.partial(rate_limits.ExponentialBackOff, initial_increment=10)
        )
        connecting = asyncio.Event()

        async def connect(**_kwargs: object) -> typing.NoReturn:
            connecting.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise errors.GatewayConnectionError("cancelled while connecting") from None
            raise AssertionError

        monkeypatch.setattr(shard._GatewayTransport, "connect", connect)
        client = _make_shard(token_type)

        start = asyncio.create_task(client.start())
        await connecting.wait()
        closing = asyncio.create_task(client.close())
        # A back-off would sleep for a minute here.
        await asyncio.wait((closing,), timeout=1)

        assert closing.done()
        closing.result()
        await asyncio.wait((start,))
        with pytest.raises(RuntimeError, match="closed before it could start successfully"):
            start.result()
        assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
@hikari_test_helpers.timeout()
async def test_sends_queued_behind_the_rate_limit_fail_as_shut_down_on_close(
    gateway: FakeGateway, token_type: applications.TokenType
) -> None:
    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        if data["op"] == 2:
            transport.dispatch("READY", _ready([]))

    gateway.handlers.append(handler)
    client = _make_shard(token_type)
    await client.start()
    _, limit = shard._NON_PRIORITY_RATELIMIT
    sends = [asyncio.create_task(client.update_presence(status=presences.Status.IDLE)) for _ in range(limit + 3)]
    await gateway.wait_for(lambda: sum(payload["op"] == 3 for payload in gateway.transports[0].sent) == limit)
    queued = [send for send in sends if not send.done()]
    assert queued

    gateway.close_release.clear()
    closing = asyncio.create_task(client.close())
    await gateway.close_started.wait()
    for _ in range(10):
        await asyncio.sleep(0)
    gateway.close_release.set()
    await closing
    await asyncio.wait(sends)

    for send in queued:
        with pytest.raises(errors.ComponentStateConflictError, match="shard 0 has shut down"):
            send.result()


async def _bot_session(transport: FakeTransport, data: dict[str, object]) -> None:
    if data["op"] == 2:
        transport.dispatch("READY", {**_ready([]), "application": {"id": "42", "flags": 0}})
    elif data["op"] == 6:
        transport.dispatch("RESUMED", {})


def _gateway_bot_info(*, shard_count: int = 1, max_concurrency: int = 1) -> mock.Mock:
    session_start_limit = mock.Mock(
        remaining=1000, max_concurrency=max_concurrency, reset_at=datetime.datetime.now(tz=datetime.UTC)
    )
    return mock.Mock(url="wss://gateway.discord.gg", shard_count=shard_count, session_start_limit=session_start_limit)


def _make_bot(
    *,
    shard_count: int = 1,
    max_concurrency: int = 1,
    token_type: applications.TokenType = applications.TokenType.BOT,
) -> gateway_bot.GatewayBot:
    rest = mock.create_autospec(rest_impl.RESTClientImpl, instance=True)
    rest.fetch_gateway_bot_info.return_value = _gateway_bot_info(
        shard_count=shard_count, max_concurrency=max_concurrency
    )
    rest.fetch_gateway_url.return_value = "wss://gateway.discord.gg"

    with mock.patch.object(rest_impl, "RESTClientImpl", return_value=rest):
        return gateway_bot.GatewayBot(
            "MA.TTTT.ttttttttttttttttt",
            banner=None,
            logs=None,
            suppress_optimization_warning=True,
            token_type=token_type,
        )


def _run_in_own_loop(scenario: typing.Callable[[], typing.Coroutine[typing.Any, typing.Any, None]]) -> None:
    # A deadlock also hangs the event loop teardown, so the loop runs in a thread the test can give up on.
    failures: list[BaseException] = []

    def run() -> None:
        try:
            asyncio.run(scenario())
        except BaseException as ex:
            failures.append(ex)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(hikari_test_helpers.REASONABLE_TIMEOUT_AFTER)
    assert not thread.is_alive(), "the event loop never finished"
    if failures:
        raise failures[0]


@pytest.mark.parametrize(
    "event_type",
    [shard_events.ShardConnectedEvent, shard_events.ShardDisconnectedEvent],
    ids=["connected", "disconnected"],
)
@pytest.mark.parametrize("target", ["bot", "shard"])
def test_close_from_connection_listener(
    gateway: FakeGateway, event_type: type[shard_events.ShardEvent], target: str
) -> None:
    async def scenario() -> None:
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        closed = asyncio.Event()

        async def listener(_event: shard_events.ShardEvent) -> None:
            if gateway.transports[0].close_code is None or closed.is_set():
                return
            await (bot.close() if target == "bot" else bot.shards[0].close())
            closed.set()

        bot.subscribe(event_type, listener)
        await bot.start()
        gateway.transports[0].queue.put_nowait({"op": 7})
        async with asyncio.timeout(1):
            await closed.wait()

        assert bot.is_alive is (target == "shard")
        if bot.is_alive:
            assert not bot.shards[0].is_alive
            await bot.close()
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


@pytest.mark.parametrize("eager", [False, True], ids=["lazy-tasks", "eager-tasks"])
@pytest.mark.parametrize("target", ["bot", "shard", "shard-join"])
def test_close_from_disconnected_listener_while_closing(gateway: FakeGateway, target: str, eager: bool) -> None:
    async def scenario() -> None:
        if eager:
            asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        listener_closed = asyncio.Event()

        async def listener(_event: shard_events.ShardDisconnectedEvent) -> None:
            if target == "bot":
                await bot.close()
            elif target == "shard":
                await bot.shards[0].close()
            else:
                await bot.shards[0].join()
            listener_closed.set()

        bot.subscribe(shard_events.ShardDisconnectedEvent, listener)
        await bot.start()
        async with asyncio.timeout(1):
            await bot.close()

        assert listener_closed.is_set()
        assert not bot.is_alive
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


def test_closing_a_shard_whose_disconnected_listener_closes_the_bot(gateway: FakeGateway) -> None:
    async def scenario() -> None:
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        bot_closed = asyncio.Event()

        async def listener(_event: shard_events.ShardDisconnectedEvent) -> None:
            await bot.close()
            bot_closed.set()

        bot.subscribe(shard_events.ShardDisconnectedEvent, listener)
        await bot.start()
        async with asyncio.timeout(1):
            await bot.shards[0].close()
            await bot_closed.wait()

        assert not bot.is_alive
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_join_from_connection_listener_waits_for_close(gateway: FakeGateway) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    joining = asyncio.Event()
    joined: list[int | None] = []

    async def listener(_event: shard_events.ShardConnectedEvent) -> None:
        joining.set()
        await bot.shards[0].join()
        joined.append(gateway.transports[0].close_code)

    bot.subscribe(shard_events.ShardConnectedEvent, listener)
    await bot.start()
    await joining.wait()
    for _ in range(10):
        await asyncio.sleep(0)
    assert joined == []

    await bot.close()
    for _ in range(10):
        await asyncio.sleep(0)
    assert joined == [errors.ShardCloseCode.GOING_AWAY]
    assert _other_tasks() == []


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_close_leaves_a_running_connection_listener_alone(
    gateway: FakeGateway, caplog: pytest.LogCaptureFixture
) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    running = asyncio.Event()

    async def listener(_event: shard_events.ShardConnectedEvent) -> None:
        running.set()
        await asyncio.Event().wait()

    bot.subscribe(shard_events.ShardConnectedEvent, listener)
    await bot.start()
    await running.wait()
    await bot.close()

    [listener_task] = [task for task in asyncio.all_tasks() if task.get_name().startswith("handler 'listener'")]
    assert not listener_task.done()
    listener_task.cancel()
    await asyncio.wait((listener_task,))
    for _ in range(10):
        await asyncio.sleep(0)

    assert [record.getMessage() for record in caplog.records if record.levelname == "ERROR"] == []


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_cancelled_connection_listener_does_not_stop_the_shard(gateway: FakeGateway) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    running = asyncio.Event()

    async def listener(_event: shard_events.ShardConnectedEvent) -> None:
        running.set()
        await asyncio.Event().wait()

    bot.subscribe(shard_events.ShardConnectedEvent, listener)
    await bot.start()
    try:
        await running.wait()
        [listener_task] = [task for task in asyncio.all_tasks() if task.get_name().startswith("handler 'listener'")]
        listener_task.cancel()
        await asyncio.wait((listener_task,))
        gateway.transports[0].queue.put_nowait({"op": 7})
        await gateway.wait_for(lambda: len(gateway.transports) == 2 and bot.shards[0].is_connected)
    finally:
        await bot.close()


@pytest.mark.asyncio
class TestGatewayBotStartupWindows:
    @hikari_test_helpers.timeout()
    async def test_close_before_the_first_window_starts_no_shard(self, gateway: FakeGateway) -> None:
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        rest = typing.cast("mock.Mock", bot.rest)
        info = rest.fetch_gateway_bot_info.return_value
        fetching = asyncio.Event()
        release = asyncio.Event()

        async def fetch_gateway_bot_info() -> object:
            fetching.set()
            await release.wait()
            return info

        rest.fetch_gateway_bot_info.side_effect = fetch_gateway_bot_info

        start = asyncio.create_task(bot.start())
        await fetching.wait()
        await bot.close()
        release.set()
        await asyncio.wait((start,))

        start.result()
        assert gateway.transports == []
        assert _other_tasks() == []

    @hikari_test_helpers.timeout()
    async def test_close_while_the_first_of_two_windows_starts(self, gateway: FakeGateway) -> None:
        bot = _make_bot(shard_count=2)

        start = asyncio.create_task(bot.start())
        await gateway.wait_for(lambda: gateway.transports and gateway.transports[0].sent)
        gateway.close_release.clear()
        closing = asyncio.create_task(bot.close())
        await gateway.close_started.wait()
        for _ in range(10):
            await asyncio.sleep(0)
        assert not closing.done()
        gateway.close_release.set()
        await closing
        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
        await asyncio.wait((start,))

        start.result()
        assert not bot.is_alive
        assert len(gateway.transports) == 1
        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
        assert _other_tasks() == []


def _listener_tasks(name: str) -> list[asyncio.Task[typing.Any]]:
    return [task for task in asyncio.all_tasks() if task.get_name().startswith(f"handler '{name}'")]


@pytest.mark.parametrize("delay", range(4))
def test_close_from_ready_listener_during_start_closes_the_starting_shard(gateway: FakeGateway, delay: int) -> None:
    async def scenario() -> None:
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        listeners: list[asyncio.Task[typing.Any]] = []
        closed: list[tuple[int | None, list[str]]] = []

        async def listener(_event: shard_events.ShardReadyEvent) -> None:
            listeners.append(typing.cast("asyncio.Task[typing.Any]", asyncio.current_task()))
            for _ in range(delay):
                await asyncio.sleep(0)
            await bot.close()
            closed.append((gateway.transports[0].close_code, [name for name in _other_tasks() if "shard" in name]))

        bot.subscribe(shard_events.ShardReadyEvent, listener)
        await bot.start()
        async with asyncio.timeout(1):
            await asyncio.wait(listeners)

        assert closed == [(errors.ShardCloseCode.GOING_AWAY, [])]
        assert not bot.is_alive
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


@pytest.mark.asyncio
@pytest.mark.parametrize("ready_delay", [0, 3, 6])
@pytest.mark.parametrize("delay", range(30))
@hikari_test_helpers.timeout()
async def test_close_while_ready_is_handled_fails_start_cleanly_or_not_at_all(
    gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch, delay: int, ready_delay: int
) -> None:
    async def send_close(self: FakeTransport, *, code: int, message: bytes) -> None:
        await asyncio.sleep(0)
        self.close_code = code

    async def ready_later(transport: FakeTransport, data: dict[str, object]) -> None:
        for _ in range(ready_delay):
            await asyncio.sleep(0)
        await _bot_session(transport, data)

    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        if data["op"] == 2:
            asyncio.get_running_loop().create_task(ready_later(transport, data))

    monkeypatch.setattr(FakeTransport, "send_close", send_close)
    gateway.handlers.append(handler)
    client = _make_shard(applications.TokenType.BOT)

    start = asyncio.create_task(client.start())
    for _ in range(delay):
        await asyncio.sleep(0)
    closing = asyncio.create_task(client.close()) if client.is_alive else None
    await asyncio.wait((start,))
    if closing is not None:
        await closing
    elif client.is_alive:
        await client.close()

    if start.exception() is not None:
        with pytest.raises(RuntimeError, match="closed before it could start successfully"):
            start.result()
    assert not client.is_alive
    assert all(transport.close_code == errors.ShardCloseCode.GOING_AWAY for transport in gateway.transports)
    assert _other_tasks() == []


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_bot_close_from_a_task_a_connected_listener_started_waits_for_the_close(gateway: FakeGateway) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    go = asyncio.Event()
    workers: list[asyncio.Task[None]] = []
    seen: list[tuple[bool, int | None]] = []

    async def worker() -> None:
        await go.wait()
        await bot.close()
        seen.append((bot.is_alive, gateway.transports[0].close_code))

    async def listener(_event: shard_events.ShardConnectedEvent) -> None:
        workers.append(asyncio.get_running_loop().create_task(worker()))

    bot.subscribe(shard_events.ShardConnectedEvent, listener)
    await bot.start()
    gateway.close_release.clear()
    closing = asyncio.create_task(bot.close())
    await gateway.close_started.wait()
    go.set()
    for _ in range(10):
        await asyncio.sleep(0)
    assert seen == []

    gateway.close_release.set()
    await closing
    await asyncio.wait(workers)

    assert seen == [(False, errors.ShardCloseCode.GOING_AWAY)]
    assert _other_tasks() == []


@pytest.mark.parametrize("target", ["bot", "shard"])
def test_cancelled_close_stops_waiting_for_a_hanging_disconnected_listener(gateway: FakeGateway, target: str) -> None:
    async def scenario() -> None:
        gateway.handlers.append(_bot_session)
        bot = _make_bot()
        hanging = asyncio.Event()

        async def listener(_event: shard_events.ShardDisconnectedEvent) -> None:
            hanging.set()
            await asyncio.Event().wait()

        bot.subscribe(shard_events.ShardDisconnectedEvent, listener)
        await bot.start()
        client = bot.shards[0]

        closing = asyncio.create_task(bot.close() if target == "bot" else client.close())
        done, _ = await asyncio.wait((closing,), timeout=0.5)
        assert hanging.is_set()
        if not done:
            closing.cancel()
            done, _ = await asyncio.wait((closing,), timeout=0.5)
        assert done == {closing}
        assert closing.cancelled()

        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
        assert not client.is_alive
        [listener_task] = _listener_tasks("listener")
        assert not listener_task.done()
        listener_task.cancel()
        await asyncio.wait((listener_task,))

        await bot.close()
        assert not bot.is_alive
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


@pytest.mark.parametrize("delay", range(8))
def test_cancelled_start_does_not_wait_for_a_hanging_disconnected_listener(gateway: FakeGateway, delay: int) -> None:
    async def scenario() -> None:
        listener_tasks: list[asyncio.Task[None]] = []

        class EventManager(FakeEventManager):
            def dispatch(self, event: object, *, return_tasks: bool = False) -> asyncio.Future[None]:
                if event is not event_factory.deserialize_disconnected_event.return_value:
                    return super().dispatch(event, return_tasks=return_tasks)
                listener_tasks.append(asyncio.get_running_loop().create_task(asyncio.Event().wait()))
                return asyncio.gather(*listener_tasks)

        start: asyncio.Task[None] | None = None

        async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
            if data["op"] == 2:
                transport.dispatch("READY", _ready([]))
                assert start is not None
                _call_after(delay, start.cancel)

        gateway.handlers.append(handler)
        event_factory = mock.Mock()
        client = shard.GatewayShardImpl(
            event_manager=EventManager(),
            event_factory=event_factory,
            url="wss://gateway.discord.gg",
            intents=intents.Intents.ALL,
            token="token",
            token_type=applications.TokenType.BOT,
            http_settings=config.HTTPSettings(),
            proxy_settings=config.ProxySettings(),
        )

        start = asyncio.create_task(client.start())
        done, _ = await asyncio.wait((start,), timeout=1)

        assert done == {start}
        if not start.cancelled():
            start.result()
            closing = asyncio.create_task(client.close())
            await asyncio.wait((closing,), timeout=0.1)
            closing.cancel()
            done, _ = await asyncio.wait((closing,), timeout=1)
            assert done == {closing}
        for task in listener_tasks:
            task.cancel()
        await asyncio.sleep(0)
        assert not client.is_alive
        assert _other_tasks() == []

    _run_in_own_loop(scenario)


@pytest.mark.asyncio
@pytest.mark.parametrize("while_closing", ["shards", "rest"])
@hikari_test_helpers.timeout()
async def test_second_bot_close_waits_for_the_first(gateway: FakeGateway, while_closing: str) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    rest = typing.cast("mock.Mock", bot.rest)
    rest_closing = asyncio.Event()
    rest_release = asyncio.Event()

    async def close_rest() -> None:
        rest_closing.set()
        await rest_release.wait()

    rest.close.side_effect = close_rest
    await bot.start()
    gateway.close_release.clear()
    if while_closing == "rest":
        gateway.close_release.set()

    first = asyncio.create_task(bot.close())
    await (gateway.close_started if while_closing == "shards" else rest_closing).wait()
    second = asyncio.create_task(bot.close())
    for _ in range(10):
        await asyncio.sleep(0)
    assert not first.done()
    assert not second.done()

    gateway.close_release.set()
    rest_release.set()
    await second

    assert first.done()
    assert not bot.is_alive
    assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("delay", range(12))
@hikari_test_helpers.timeout()
async def test_bot_close_after_a_cancelled_close_finishes_the_close(gateway: FakeGateway, delay: int) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    await bot.start()

    first = asyncio.create_task(bot.close())
    _call_after(delay, first.cancel)
    await asyncio.wait((first,))
    if bot.is_alive:
        await bot.close()

    assert not bot.is_alive
    assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
    assert _other_tasks() == []


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_server_closing_the_connection_after_ready_logs_no_error(
    gateway: FakeGateway, caplog: pytest.LogCaptureFixture
) -> None:
    gateway.handlers.append(_bot_session)
    client = _make_shard(applications.TokenType.BOT)
    await client.start()
    try:
        gateway.transports[0].queue.put_nowait(errors.GatewayServerClosedConnectionError("closed", 4000, True))
        await gateway.wait_for(lambda: len(gateway.transports) == 2 and client.is_connected)
        for _ in range(10):
            await asyncio.sleep(0)
    finally:
        await client.close()

    assert [record.getMessage() for record in caplog.records if record.levelname == "ERROR"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
@pytest.mark.parametrize("interrupt", ["cancel start", "close during start", "close during resume"])
@pytest.mark.parametrize("delay", range(24))
@hikari_test_helpers.timeout()
async def test_connected_and_disconnected_events_stay_paired(
    gateway: FakeGateway, token_type: applications.TokenType, interrupt: str, delay: int
) -> None:
    bot = _make_bot(token_type=token_type)
    events: list[str] = []

    async def connected(_event: shard_events.ShardConnectedEvent) -> None:
        events.append("connected")

    async def disconnected(_event: shard_events.ShardDisconnectedEvent) -> None:
        events.append("disconnected")

    bot.subscribe(shard_events.ShardConnectedEvent, connected)
    bot.subscribe(shard_events.ShardDisconnectedEvent, disconnected)
    starting: list[asyncio.Task[None]] = []
    closing: list[asyncio.Task[None]] = []
    interrupted = asyncio.Event()

    def interrupt_now() -> None:
        if interrupt == "cancel start":
            starting[0].cancel()
        else:
            closing.append(asyncio.create_task(bot.close()))
        interrupted.set()

    handshake_op = 6 if interrupt == "close during resume" else 2

    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        if data["op"] == handshake_op:
            _call_after(delay, interrupt_now)
        # Answered later, so the sweep also interrupts before the handshake completes.
        _call_after(8, functools.partial(asyncio.ensure_future, _bot_session(transport, data)))

    gateway.handlers.append(handler)
    starting.append(asyncio.create_task(bot.start()))
    await asyncio.wait(starting)
    if interrupt == "close during resume":
        gateway.transports[0].queue.put_nowait({"op": 7})
    await interrupted.wait()
    if closing:
        await asyncio.wait(closing)
    if bot.is_alive:
        await bot.close()
    for _ in range(10):
        await asyncio.sleep(0)

    assert events == ["connected", "disconnected"] * (len(events) // 2)
    assert all(transport.close_code is not None for transport in gateway.transports)
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("delay", range(16))
@hikari_test_helpers.timeout()
async def test_cancelled_bot_close_finishes_closing_the_shards_it_began_to_close(
    gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch, delay: int
) -> None:
    closing_shards: list[shard.GatewayShardImpl] = []
    close_shard = shard.GatewayShardImpl.close

    def close(self: shard.GatewayShardImpl) -> typing.Coroutine[typing.Any, typing.Any, None]:
        closing_shards.append(self)
        return close_shard(self)

    monkeypatch.setattr(shard.GatewayShardImpl, "close", close)
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    await bot.start()
    client = bot.shards[0]

    first = asyncio.create_task(bot.close())
    _call_after(delay, first.cancel)
    await asyncio.wait((first,))

    if closing_shards:
        assert not client.is_alive
        assert gateway.transports[0].close_code == errors.ShardCloseCode.GOING_AWAY
    if bot.is_alive:
        await bot.close()
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failing_shard", [0, 1])
@hikari_test_helpers.timeout()
async def test_start_stops_the_other_shards_of_a_window_when_one_fails(
    gateway: FakeGateway, failing_shard: int
) -> None:
    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        # The other shard is never answered, so it is still starting when this one fails.
        if data["op"] == 2 and typing.cast("dict[str, list[int]]", data["d"])["shard"][0] == failing_shard:
            transport.queue.put_nowait(errors.GatewayServerClosedConnectionError("Authentication failed", 4004, False))

    gateway.handlers.append(handler)
    bot = _make_bot(shard_count=2, max_concurrency=2)

    start = asyncio.create_task(bot.start())
    await asyncio.wait((start,))

    with pytest.raises(errors.GatewayServerClosedConnectionError):
        start.result()
    assert _other_tasks() == []
    assert len(gateway.transports) == 2
    assert all(transport.close_code is not None for transport in gateway.transports)

    await bot.close()
    assert not bot.is_alive
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stopped_by", ["failure", "close"])
@hikari_test_helpers.timeout()
async def test_start_and_close_wait_for_every_shard_of_a_stopped_window(
    gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch, stopped_by: str
) -> None:
    stopping = asyncio.Event()
    release = asyncio.Event()

    async def send_close(self: FakeTransport, *, code: int, message: bytes) -> None:
        if self is gateway.transports[1]:
            stopping.set()
            await release.wait()
        self.close_code = code

    async def handler(transport: FakeTransport, data: dict[str, object]) -> None:
        shard_id = typing.cast("dict[str, list[int]]", data["d"])["shard"][0] if data["op"] == 2 else None
        if shard_id == 0 and stopped_by == "failure":
            transport.queue.put_nowait(errors.GatewayServerClosedConnectionError("Authentication failed", 4004, False))

    monkeypatch.setattr(FakeTransport, "send_close", send_close)
    gateway.handlers.append(handler)
    bot = _make_bot(shard_count=2, max_concurrency=2)
    start = asyncio.create_task(bot.start())
    closing: list[asyncio.Task[None]] = []
    # Released in any case, or a failure would leave the shard's teardown blocked forever.
    try:
        if stopped_by == "close":
            await gateway.wait_for(lambda: len(gateway.transports) == 2 and all(t.sent for t in gateway.transports))
            closing.append(asyncio.create_task(bot.close()))
        await stopping.wait()
        if not closing:
            closing.append(asyncio.create_task(bot.close()))

        for _ in range(10):
            await asyncio.sleep(0)
        assert not start.done()
        assert not closing[0].done()
    finally:
        release.set()

    await asyncio.wait((start, *closing))
    if stopped_by == "failure":
        with pytest.raises(errors.GatewayServerClosedConnectionError):
            start.result()
    else:
        start.result()
    closing[0].result()
    assert all(transport.close_code == errors.ShardCloseCode.GOING_AWAY for transport in gateway.transports[1:])
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", ["after the rest close", "during the rest close"])
@hikari_test_helpers.timeout()
async def test_bot_close_retried_after_a_cancellation_in_the_rest_close_finishes_it(
    gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch, retry: str
) -> None:
    rest_closing = asyncio.Event()
    rest_release = asyncio.Event()
    close_session = aiohttp.ClientSession.close

    async def close(self: aiohttp.ClientSession) -> None:
        rest_closing.set()
        await rest_release.wait()
        await close_session(self)

    monkeypatch.setattr(aiohttp.ClientSession, "close", close)
    monkeypatch.setattr(
        rest_impl.RESTClientImpl, "fetch_gateway_bot_info", mock.AsyncMock(return_value=_gateway_bot_info())
    )
    gateway.handlers.append(_bot_session)
    bot = gateway_bot.GatewayBot(
        "MA.TTTT.ttttttttttttttttt", banner=None, logs=None, suppress_optimization_warning=True
    )
    rest = typing.cast("rest_impl.RESTClientImpl", bot.rest)
    await bot.start()

    first = asyncio.create_task(bot.close())
    try:
        await rest_closing.wait()
        first.cancel()
        await asyncio.wait((first,))
        if retry == "after the rest close":
            rest_release.set()
        second = asyncio.create_task(bot.close())
        for _ in range(10):
            await asyncio.sleep(0)
        assert second.done() is (retry == "after the rest close")
    finally:
        rest_release.set()
    await asyncio.wait((second,))
    second.result()

    assert not bot.is_alive
    assert not rest.is_alive
    assert not rest._bucket_manager.is_alive
    assert rest._client_session is None

    await bot.start()
    await bot.close()
    assert _other_tasks() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("delay", range(16))
@hikari_test_helpers.timeout()
async def test_bot_join_while_a_connected_listener_closes_the_bot(gateway: FakeGateway, delay: int) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    listeners: list[asyncio.Task[typing.Any]] = []

    async def listener(_event: shard_events.ShardConnectedEvent) -> None:
        listeners.append(typing.cast("asyncio.Task[typing.Any]", asyncio.current_task()))
        await bot.close()

    bot.subscribe(shard_events.ShardConnectedEvent, listener)
    await bot.start()
    for _ in range(delay):
        await asyncio.sleep(0)
    if bot.is_alive:
        joining = asyncio.create_task(bot.join(), eager_start=True)
        await asyncio.wait((joining,))
        joining.result()

    await asyncio.wait(listeners)
    assert not bot.is_alive
    assert _other_tasks() == []


@pytest.mark.asyncio
@hikari_test_helpers.timeout()
async def test_bot_join_after_its_only_shard_was_closed_reports_the_conflict(gateway: FakeGateway) -> None:
    gateway.handlers.append(_bot_session)
    bot = _make_bot()
    await bot.start()
    try:
        await bot.shards[0].close()
        async with asyncio.timeout(1):
            with pytest.raises(errors.ComponentStateConflictError):
                await bot.join()
    finally:
        await bot.close()

    assert _other_tasks() == []
