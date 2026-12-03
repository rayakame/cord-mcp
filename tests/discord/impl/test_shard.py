# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from __future__ import annotations

import asyncio
import contextlib
import datetime
import itertools
import platform
import re
from compression import zstd
from unittest import mock

import aiohttp
import pytest

from cord_mcp.discord import _about, applications, capabilities, errors, intents, presences, urls
from cord_mcp.discord.api import shard as shard_api
from cord_mcp.discord.impl import config, rate_limits, shard
from cord_mcp.discord.internal import aio, net, time, ux
from tests.discord import hikari_test_helpers


@pytest.mark.parametrize(
    "auth_token", [b'"auth_token":"SECRET"', b'"auth_token": "SECRET"', b'"auth_token" :\n"SECRET"']
)
def test_log_filterer(auth_token):
    filterer = shard._log_filterer(b"TOKEN")

    returned = filterer(b"this log contains the TOKEN and {" + auth_token + b"}")
    assert returned.count(b"**REDACTED TOKEN**") == 2
    assert b"SECRET" not in returned


def test__serialize_activity_when_activity_is_None():
    assert shard._serialize_activity(None) is None


def test__serialize_activity_when_activity_is_not_None():
    activity = presences.Activity(name="some name", type=0, state="blah", url="https://some.url")
    assert shard._serialize_activity(activity) == {
        "name": "some name",
        "type": 0,
        "state": "blah",
        "url": "https://some.url",
    }


@pytest.mark.parametrize(
    ("activity_name", "activity_state", "expected_name", "expected_state"),
    [("Testing!", None, "Custom Status", "Testing!"), ("Blah name!", "Testing!", "Blah name!", "Testing!")],
)
def test__serialize_activity_custom_activity_syntactic_sugar(
    activity_name, activity_state, expected_name, expected_state
):
    activity = presences.Activity(name=activity_name, state=activity_state, type=presences.ActivityType.CUSTOM)

    assert shard._serialize_activity(activity) == {
        "type": 4,
        "name": expected_name,
        "state": expected_state,
        "url": None,
    }


def test__serialize_datetime_when_datetime_is_None():
    assert shard._serialize_datetime(None) is None


def test__serialize_datetime_when_datetime_is_not_None():
    dt = datetime.datetime(2004, 11, 22, tzinfo=datetime.UTC)
    assert shard._serialize_datetime(dt) == 1101081600000


@pytest.fixture
def http_settings():
    return mock.Mock(spec_set=config.HTTPSettings)


@pytest.fixture
def proxy_settings():
    return mock.Mock(spec_set=config.ProxySettings)


class StubResponse:
    def __init__(self, *, type=None, data=None, extra=None):
        self.type = type
        self.data = data
        self.extra = extra


class TestGatewayTransport:
    @pytest.fixture
    def transport_impl(self):
        return shard._GatewayTransport(
            ws=mock.Mock(),
            exit_stack=mock.AsyncMock(),
            logger=mock.Mock(),
            log_filterer=mock.Mock(),
            loads=mock.Mock(return_value={}),
            dumps=mock.Mock(),
        )

    @pytest.mark.asyncio
    async def test_send_close(self, transport_impl):
        transport_impl._sent_close = False
        transport_impl._ws.close = mock.AsyncMock()

        with mock.patch.object(asyncio, "timeout", wraps=asyncio.timeout) as timeout:
            await transport_impl.send_close(code=1234, message=b"some message")

        timeout.assert_called_once_with(5)
        transport_impl._ws.close.assert_awaited_once_with(code=1234, message=b"some message")
        transport_impl._exit_stack.aclose.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_send_close_when_TimeoutError(self, transport_impl):
        transport_impl._sent_close = False
        transport_impl._ws.close.side_effect = TimeoutError

        await transport_impl.send_close(code=1234, message=b"some message")

        transport_impl._ws.close.assert_called_once_with(code=1234, message=b"some message")
        transport_impl._exit_stack.aclose.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_send_close_when_already_sent(self, transport_impl):
        transport_impl._sent_close = True

        with mock.patch.object(aiohttp.ClientWebSocketResponse, "close", side_effect=TimeoutError) as close:
            await transport_impl.send_close(code=1234, message=b"some message")

        close.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("trace", [True, False])
    async def test_receive_json(self, transport_impl, trace):
        transport_impl._logger = mock.Mock(isEnabledFor=mock.Mock(return_value=trace))

        with mock.patch.object(
            shard._GatewayTransport, "_receive_and_check", new=mock.AsyncMock(return_value=b'{"op": 0}')
        ) as receive_and_check:
            assert await transport_impl.receive_json() == transport_impl._loads.return_value

        receive_and_check.assert_awaited_once_with()
        transport_impl._loads.assert_called_once_with(b'{"op": 0}')

    @pytest.mark.asyncio
    @pytest.mark.parametrize("trace", [True, False])
    async def test_send_json(self, transport_impl, trace):
        transport_impl._ws.send_bytes = mock.AsyncMock()
        transport_impl._logger = mock.Mock(isEnabledFor=mock.Mock(return_value=trace))
        transport_impl._dumps = mock.Mock(return_value=b"some data")

        await transport_impl.send_json({"json_send": None})

        transport_impl._ws.send_bytes.assert_awaited_once_with(b"some data")

    @pytest.mark.asyncio
    async def test__handle_other_message_when_TEXT(self, transport_impl):
        stub_response = StubResponse(type=aiohttp.WSMsgType.TEXT)

        with pytest.raises(errors.GatewayError, match="Unexpected message type received TEXT, expected BINARY"):
            transport_impl._handle_other_message(stub_response)

    @pytest.mark.parametrize(
        "code",
        [
            *range(3990, 4000),
            errors.ShardCloseCode.DECODE_ERROR,
            errors.ShardCloseCode.INVALID_SEQ,
            errors.ShardCloseCode.UNKNOWN_ERROR,
            errors.ShardCloseCode.SESSION_TIMEOUT,
            errors.ShardCloseCode.RATE_LIMITED,
        ],
    )
    def test__handle_other_message_when_message_type_is_CLOSE_and_should_reconnect(self, code, transport_impl):
        stub_response = StubResponse(type=aiohttp.WSMsgType.CLOSE, extra="some error extra", data=code)

        with pytest.raises(errors.GatewayServerClosedConnectionError) as exinfo:
            transport_impl._handle_other_message(stub_response)

        exception = exinfo.value
        assert exception.reason == "some error extra"
        assert exception.code == int(code)
        assert exception.can_reconnect is True

    @pytest.mark.parametrize("code", [*range(4010, 4020), 5000])
    def test__handle_other_message_when_message_type_is_CLOSE_and_should_not_reconnect(self, code, transport_impl):
        stub_response = StubResponse(type=aiohttp.WSMsgType.CLOSE, extra="don't reconnect", data=code)

        with pytest.raises(errors.GatewayServerClosedConnectionError) as exinfo:
            transport_impl._handle_other_message(stub_response)

        exception = exinfo.value
        assert exception.reason == "don't reconnect"
        assert exception.code == int(code)
        assert exception.can_reconnect is False

    def test__handle_other_message_when_message_type_is_CLOSING(self, transport_impl):
        stub_response = StubResponse(type=aiohttp.WSMsgType.CLOSING)

        with pytest.raises(errors.GatewayError, match="Socket has closed"):
            transport_impl._handle_other_message(stub_response)

    def test__handle_other_message_when_message_type_is_CLOSED(self, transport_impl):
        stub_response = StubResponse(type=aiohttp.WSMsgType.CLOSED)

        with pytest.raises(errors.GatewayError, match="Socket has closed"):
            transport_impl._handle_other_message(stub_response)

    def test__handle_other_message_when_message_type_is_unknown(self, transport_impl):
        stub_response = mock.AsyncMock(return_value=StubResponse(type=aiohttp.WSMsgType.ERROR))
        exception = Exception("some error")
        transport_impl._ws.exception = mock.Mock(return_value=exception)

        with pytest.raises(errors.GatewayTransportError) as exc_info:
            transport_impl._handle_other_message(stub_response)

        assert exc_info.value.__cause__ is exception

    @pytest.mark.asyncio
    async def test__receive_and_check_decompresses_zstd_frame(self, transport_impl):
        raw_payload = b'{"op":10,"d":{"heartbeat_interval":41250}}'
        compressed = zstd.compress(raw_payload)
        transport_impl._ws.receive = mock.AsyncMock(
            return_value=StubResponse(type=aiohttp.WSMsgType.BINARY, data=compressed)
        )

        assert await transport_impl._receive_and_check() == raw_payload
        transport_impl._ws.receive.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test__receive_and_check_stateful_zstd_stream_across_messages(self, transport_impl):
        compressor = zstd.ZstdCompressor()
        payloads = [
            b'{"op":10,"d":{"heartbeat_interval":41250}}',
            b'{"op":0,"t":"READY","s":1,"d":{"session_id":"stream-ctx-1","heartbeat_interval":41250}}',
            b'{"op":0,"t":"MESSAGE_CREATE","s":2,"d":{"session_id":"stream-ctx-1","content":"hello zstd-stream!"}}',
        ]
        frames = [
            StubResponse(
                type=aiohttp.WSMsgType.BINARY,
                data=compressor.compress(payload, mode=zstd.ZstdCompressor.FLUSH_BLOCK),
            )
            for payload in payloads
        ]
        # Verify frame[1] is a mid-stream block that cannot be decompressed statelessly without frame[0]
        with pytest.raises(zstd.ZstdError):
            zstd.decompress(frames[1].data)

        transport_impl._ws.receive = mock.AsyncMock(side_effect=frames)

        decompressed = [await transport_impl._receive_and_check() for _ in payloads]
        assert decompressed == payloads
        assert transport_impl._ws.receive.await_count == 3

    @pytest.mark.asyncio
    async def test__receive_and_check_when_corrupt_zstd_frame(self, transport_impl):
        transport_impl._ws.receive = mock.AsyncMock(
            return_value=StubResponse(type=aiohttp.WSMsgType.BINARY, data=b"not-valid-zstd-bytes")
        )

        with pytest.raises(zstd.ZstdError):
            await transport_impl._receive_and_check()

    @pytest.mark.asyncio
    async def test__receive_and_check_when_message_type_is_TEXT(self, transport_impl):
        transport_impl._ws.receive = mock.AsyncMock(return_value=StubResponse(type=aiohttp.WSMsgType.TEXT))

        with pytest.raises(
            errors.GatewayTransportError,
            match="Gateway transport error: Unexpected message type received TEXT, expected BINARY",
        ):
            await transport_impl._receive_and_check()

    @pytest.mark.asyncio
    async def test__receive_and_check_when_message_type_is_ERROR(self, transport_impl):
        transport_impl._ws.receive = mock.AsyncMock(
            return_value=StubResponse(type=aiohttp.WSMsgType.ERROR, data="Something broke!")
        )
        transport_impl._ws.exception = mock.Mock(return_value=None)

        with pytest.raises(
            errors.GatewayTransportError, match=r"Gateway transport error: 'Something broke!' \[extra=None, type=258\]"
        ):
            await transport_impl._receive_and_check()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("headers", [None, {"User-Agent": "Mozilla/5.0", "Origin": "https://discord.com"}])
    async def test_connect(self, http_settings, proxy_settings, headers):
        logger = mock.Mock()
        log_filterer = mock.Mock()
        client_session = mock.Mock()
        websocket = mock.Mock()
        loads = mock.Mock()
        dumps = mock.Mock()
        exit_stack = mock.AsyncMock(enter_async_context=mock.AsyncMock(side_effect=[client_session, websocket]))

        stack = contextlib.ExitStack()
        create_tcp_connector = stack.enter_context(mock.patch.object(net, "create_tcp_connector"))
        create_client_session = stack.enter_context(mock.patch.object(net, "create_client_session"))
        stack.enter_context(mock.patch.object(contextlib, "AsyncExitStack", return_value=exit_stack))

        with stack:
            ws = await shard._GatewayTransport.connect(
                http_settings=http_settings,
                proxy_settings=proxy_settings,
                logger=logger,
                url="testing.com",
                log_filterer=log_filterer,
                loads=loads,
                dumps=dumps,
                **({} if headers is None else {"headers": headers}),
            )

        assert isinstance(ws, shard._GatewayTransport)
        assert isinstance(ws._inflator, zstd.ZstdDecompressor)
        assert ws._ws is websocket
        assert ws._exit_stack is exit_stack
        assert ws._logger is logger
        assert ws._log_filterer is log_filterer
        assert ws._loads is loads
        assert ws._dumps is dumps

        assert exit_stack.enter_async_context.call_count == 2
        exit_stack.enter_async_context.assert_has_calls(
            [mock.call(create_client_session.return_value), mock.call(client_session.ws_connect.return_value)]
        )

        create_tcp_connector.assert_called_once_with(http_settings=http_settings, dns_cache=False)
        create_client_session.assert_called_once_with(
            connector=create_tcp_connector.return_value,
            connector_owner=True,
            raise_for_status=True,
            http_settings=http_settings,
            trust_env=proxy_settings.trust_env,
        )
        client_session.ws_connect.assert_called_once_with(
            max_msg_size=0,
            proxy=proxy_settings.url,
            proxy_headers=proxy_settings.headers,
            url="testing.com",
            headers=headers,
            decode_text=False,
            autoclose=False,
        )
        exit_stack.aclose.assert_not_called()

    @pytest.mark.asyncio
    async def test_connect_when_error_while_connecting(self, http_settings, proxy_settings):
        logger = mock.Mock()
        log_filterer = mock.Mock()
        client_session = mock.Mock()
        websocket = mock.Mock()
        exit_stack = mock.AsyncMock(enter_async_context=mock.AsyncMock(side_effect=[client_session, websocket]))

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(net, "create_tcp_connector", side_effect=RuntimeError))
        stack.enter_context(mock.patch.object(contextlib, "AsyncExitStack", return_value=exit_stack))
        stack.enter_context(pytest.raises(RuntimeError))

        with stack:
            await shard._GatewayTransport.connect(
                http_settings=http_settings,
                proxy_settings=proxy_settings,
                logger=logger,
                url="https://some.url",
                log_filterer=log_filterer,
                loads=object(),
                dumps=object(),
            )

        exit_stack.aclose.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_connect_when_cancelled_while_connecting(self, http_settings, proxy_settings):
        client_session = mock.Mock()
        exit_stack = mock.AsyncMock(
            enter_async_context=mock.AsyncMock(side_effect=[client_session, asyncio.CancelledError])
        )

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(net, "create_tcp_connector"))
        stack.enter_context(mock.patch.object(net, "create_client_session"))
        stack.enter_context(mock.patch.object(contextlib, "AsyncExitStack", return_value=exit_stack))
        stack.enter_context(pytest.raises(asyncio.CancelledError))

        with stack:
            await shard._GatewayTransport.connect(
                http_settings=http_settings,
                proxy_settings=proxy_settings,
                logger=mock.Mock(),
                url="https://some.url",
                log_filterer=mock.Mock(),
                loads=object(),
                dumps=object(),
            )

        exit_stack.aclose.assert_awaited_once_with()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (
                aiohttp.WSServerHandshakeError(status=123, message="some error", request_info=None, history=None),
                "WSServerHandshakeError(None, None, status=123, message='some error')",
            ),
            (aiohttp.ClientOSError("some os error"), "some os error"),
            (aiohttp.ClientConnectionError("some error"), "some error"),
            (TimeoutError("some error"), "Timeout exceeded"),
        ],
    )
    async def test_connect_when_expected_error_while_connecting(self, http_settings, proxy_settings, error, reason):
        logger = mock.Mock()
        log_filterer = mock.Mock()
        client_session = mock.Mock()
        websocket = mock.Mock()
        exit_stack = mock.AsyncMock(enter_async_context=mock.AsyncMock(side_effect=[client_session, websocket]))

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(net, "create_tcp_connector", side_effect=error))
        stack.enter_context(mock.patch.object(contextlib, "AsyncExitStack", return_value=exit_stack))
        stack.enter_context(
            pytest.raises(errors.GatewayConnectionError, match=re.escape(f"Failed to connect to server: {reason!r}"))
        )

        with stack:
            await shard._GatewayTransport.connect(
                http_settings=http_settings,
                proxy_settings=proxy_settings,
                logger=logger,
                url="https://some.url",
                log_filterer=log_filterer,
                loads=object(),
                dumps=object(),
            )

        exit_stack.aclose.assert_awaited_once_with()


@pytest.fixture
def client(http_settings, proxy_settings):
    return shard.GatewayShardImpl(
        event_manager=mock.Mock(),
        event_factory=mock.Mock(),
        url="wss://gateway.discord.gg",
        intents=intents.Intents.ALL,
        token="lol",
        http_settings=http_settings,
        proxy_settings=proxy_settings,
    )


class TestGatewayShardImpl:
    def test_heartbeat_latency_property(self, client):
        client._heartbeat_latency = 420
        assert client.heartbeat_latency == 420

    def test_id_property(self, client):
        client._shard_id = 101
        assert client.id == 101

    def test_capabilities_property(self, client):
        mock_capabilities = object()
        client._capabilities = mock_capabilities
        assert client.capabilities is mock_capabilities

    def test_intents_property(self, client):
        mock_intents = object()
        client._intents = mock_intents
        assert client.intents is mock_intents

    @pytest.mark.parametrize(("keep_alive_task", "expected"), [(None, False), ("some", True)])
    def test_is_alive_property(self, client, keep_alive_task, expected):
        client._keep_alive_task = keep_alive_task

        assert client.is_alive is expected

    @pytest.mark.parametrize(
        ("ws", "handshake_event", "expected"),
        [
            (None, None, False),
            (None, True, False),
            (None, False, False),
            ("something", None, False),
            ("something", True, True),
            ("something", False, False),
        ],
    )
    def test_is_connected_property(self, client, ws, handshake_event, expected):
        client._ws = ws
        client._handshake_event = (
            None if handshake_event is None else mock.Mock(is_set=mock.Mock(return_value=handshake_event))
        )

        assert client.is_connected is expected

    def test_shard_count_property(self, client):
        client._shard_count = 69
        assert client.shard_count == 69

    def test_shard__check_if_connected_when_not_alive(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "is_connected", new=False):
            with pytest.raises(errors.ComponentStateConflictError):
                client._check_if_connected()

    def test_shard__check_if_connected_when_alive(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "is_connected", new=True):
            client._check_if_connected()

    @pytest.mark.parametrize("idle_since", [datetime.datetime.now(), None])
    @pytest.mark.parametrize("afk", [True, False])
    @pytest.mark.parametrize(
        "status",
        [presences.Status.DO_NOT_DISTURB, presences.Status.IDLE, presences.Status.ONLINE, presences.Status.OFFLINE],
    )
    @pytest.mark.parametrize("activity", [presences.Activity(name="foo"), None])
    def test__serialize_and_store_presence_payload_when_all_args_undefined(
        self, client, idle_since, afk, status, activity
    ):
        client._activity = activity
        client._idle_since = idle_since
        client._is_afk = afk
        client._status = status

        actual_result = client._serialize_and_store_presence_payload()

        if activity is not None:
            expected_activity = {
                "name": activity.name,
                "state": activity.state,
                "type": activity.type,
                "url": activity.url,
            }
        else:
            expected_activity = None

        if status == presences.Status.OFFLINE:
            expected_status = "invisible"
        else:
            expected_status = status.value

        expected_result = {
            "game": expected_activity,
            "since": int(idle_since.timestamp() * 1_000) if idle_since is not None else None,
            "afk": afk,
            "status": expected_status,
        }

        assert expected_result == actual_result

    @pytest.mark.parametrize("idle_since", [datetime.datetime.now(), None])
    @pytest.mark.parametrize("afk", [True, False])
    @pytest.mark.parametrize(
        "status",
        [presences.Status.DO_NOT_DISTURB, presences.Status.IDLE, presences.Status.ONLINE, presences.Status.OFFLINE],
    )
    @pytest.mark.parametrize("activity", [presences.Activity(name="foo"), None])
    def test__serialize_and_store_presence_payload_sets_state(self, client, idle_since, afk, status, activity):
        client._serialize_and_store_presence_payload(idle_since=idle_since, afk=afk, status=status, activity=activity)

        assert client._activity == activity
        assert client._idle_since == idle_since
        assert client._is_afk == afk
        assert client._status == status

    def test_get_user_id(self, client):
        client._user_id = 123

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            assert client.get_user_id() == 123

        check_if_alive.assert_called_once_with()


@pytest.mark.asyncio
class TestGatewayShardImplAsync:
    async def test_close_when_no_keep_alive_task(self, client):
        client._keep_alive_task = None

        with pytest.raises(errors.ComponentStateConflictError):
            await client.close()

    async def test_close_when_closing(self, client):
        client._keep_alive_task = mock.Mock(cancel=mock.AsyncMock())
        client._non_priority_rate_limit = mock.Mock()
        client._total_rate_limit = mock.Mock()
        client._closing = asyncio.get_running_loop().create_future()

        with mock.patch.object(shard.GatewayShardImpl, "join") as join:
            await client.close()

        join.assert_awaited_once_with()
        client._keep_alive_task.cancel.assert_not_called()
        client._non_priority_rate_limit.close.assert_not_called()
        client._total_rate_limit.close.assert_not_called()

    @pytest.mark.parametrize("swallows_cancellation", [True, False])
    @hikari_test_helpers.timeout()
    async def test_close_when_not_closing(self, client, swallows_cancellation):
        closing_states = []

        async def keep_alive():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                closing_states.append(client._closing is not None)
                if not swallows_cancellation:
                    raise

        client._keep_alive_task = keep_alive_task = asyncio.create_task(keep_alive())
        client._non_priority_rate_limit = mock.Mock()
        client._total_rate_limit = mock.Mock()
        await asyncio.sleep(0)

        with mock.patch.object(shard.GatewayShardImpl, "join") as join:
            await client.close()

        join.assert_not_called()
        assert keep_alive_task.done()
        assert closing_states == [True]
        assert client._keep_alive_task is None
        assert client._handshake_event is None
        assert client._closing is None
        client._non_priority_rate_limit.close.assert_not_called()
        client._total_rate_limit.close.assert_not_called()

    @hikari_test_helpers.timeout()
    async def test_close_when_keep_alive_already_failed(self, client):
        async def keep_alive():
            raise errors.GatewayServerClosedConnectionError("auth failed", 4004, False)

        client._keep_alive_task = asyncio.create_task(keep_alive())
        await asyncio.sleep(0)

        with pytest.raises(errors.GatewayServerClosedConnectionError):
            await client.close()

        assert client._keep_alive_task is None
        assert client._closing is None

    async def test_join_when_not_alive(self, client):
        client._keep_alive_task = None

        with pytest.raises(errors.ComponentStateConflictError):
            await client.join()

    @hikari_test_helpers.timeout()
    async def test_join(self, client):
        release = asyncio.Event()
        client._keep_alive_task = keep_alive_task = asyncio.create_task(release.wait())

        join = asyncio.create_task(client.join())
        for _ in range(5):
            await asyncio.sleep(0)
        assert not join.done()

        release.set()
        await join
        assert keep_alive_task.done()

    @hikari_test_helpers.timeout()
    async def test_join_when_keep_alive_failed(self, client):
        async def keep_alive():
            raise errors.GatewayServerClosedConnectionError("auth failed", 4004, False)

        client._keep_alive_task = asyncio.create_task(keep_alive())

        with pytest.raises(errors.GatewayServerClosedConnectionError):
            await client.join()

    @hikari_test_helpers.timeout()
    async def test_join_when_keep_alive_cancelled_before_it_ran(self, client):
        client._keep_alive_task = keep_alive_task = asyncio.create_task(asyncio.Event().wait())
        keep_alive_task.cancel()

        await client.join()

        assert keep_alive_task.cancelled()

    @hikari_test_helpers.timeout()
    async def test_join_from_a_listener_the_closing_keep_alive_waits_for(self, client):
        client._keep_alive_task = keep_alive_task = asyncio.create_task(asyncio.Event().wait())
        joined = []

        async def listener():
            await client.join()
            joined.append(keep_alive_task.done())

        listeners = []

        def dispatch():
            listeners.append(asyncio.create_task(listener()))
            return asyncio.gather(*listeners)

        try:
            await aio.wait_for_listeners(dispatch, owner=client)
        finally:
            keep_alive_task.cancel()

        assert joined == [False]

    async def test__send_json(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = mock.AsyncMock()
        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=True))
        data = object()

        await client._send_json(data)

        client._non_priority_rate_limit.acquire.assert_awaited_once_with()
        client._total_rate_limit.acquire.assert_awaited_once_with()
        client._ws.send_json.assert_awaited_once_with(data)
        client._handshake_event.wait.assert_not_called()

    async def test__send_json_when_internal(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = mock.AsyncMock()
        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False))
        data = object()

        await client._send_json(data, internal=True)

        client._non_priority_rate_limit.acquire.assert_not_called()
        client._total_rate_limit.acquire.assert_awaited_once_with()
        client._ws.send_json.assert_awaited_once_with(data)

    async def test__send_json_when_disconnected_while_waiting(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = asyncio.get_running_loop().create_future()
        ws = mock.AsyncMock()
        data = object()

        async def wait():
            # Simulate a reconnect finishing while we wait
            client._ws = ws
            client._handshake_event.is_set.return_value = True

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        await client._send_json(data)

        client._handshake_event.wait.assert_called_once_with()
        assert client._non_priority_rate_limit.acquire.await_count == 2
        assert client._total_rate_limit.acquire.await_count == 2
        ws.send_json.assert_awaited_once_with(data)

    async def test__send_json_when_new_session_started_while_waiting(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = asyncio.get_running_loop().create_future()
        client._session_id = "old session"
        client._shard_id = 20

        async def wait():
            client._ws = mock.AsyncMock()
            client._session_id = "new session"
            client._handshake_event.is_set.return_value = True

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        with pytest.raises(errors.SessionInvalidatedError, match="shard 20 started a new session"):
            await client._send_json(object())

        client._ws.send_json.assert_not_called()

    async def test__send_json_when_shard_shuts_down_while_waiting(self, client):
        event_loop = asyncio.get_running_loop()
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = event_loop.create_future()
        event_loop.call_soon(client._keep_alive_task.set_result, None)

        async def wait():
            await asyncio.sleep(100)

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        with pytest.raises(errors.ComponentStateConflictError, match="has shut down"):
            await client._send_json(object())

        client._handshake_event.wait.assert_called_once_with()

    async def test__send_json_when_disconnected_again_while_waiting(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = asyncio.get_running_loop().create_future()
        ws = mock.AsyncMock()
        data = object()
        waits = 0

        async def wait():
            nonlocal waits
            waits += 1
            # The first reconnect drops again before we get to send, the second one sticks
            if waits == 2:
                client._ws = ws
                client._handshake_event.is_set.return_value = True

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        await client._send_json(data)

        assert client._handshake_event.wait.call_count == 2
        assert client._non_priority_rate_limit.acquire.await_count == 3
        ws.send_json.assert_awaited_once_with(data)

    async def test__send_json_when_dropped_while_queued(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock(
            acquire=mock.AsyncMock(side_effect=[shard._DisconnectedError, None])
        )
        client._ws = None
        client._keep_alive_task = asyncio.get_running_loop().create_future()
        ws = mock.AsyncMock()
        data = object()

        async def wait():
            client._ws = ws
            client._handshake_event.is_set.return_value = True

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        await client._send_json(data)

        client._handshake_event.wait.assert_called_once_with()
        assert client._non_priority_rate_limit.acquire.await_count == 2
        # First attempt never reached the total rate limit
        client._total_rate_limit.acquire.assert_awaited_once_with()
        ws.send_json.assert_awaited_once_with(data)

    async def test__send_json_when_shard_shuts_down_after_wait(self, client):
        event_loop = asyncio.get_running_loop()
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = event_loop.create_future()
        client._session_id = "some session"
        client._shard_id = 20

        async def wait():
            # Shut down while waiting, same session
            client._keep_alive_task.set_result(None)
            await asyncio.sleep(100)

        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False), wait=mock.Mock(wraps=wait))

        with pytest.raises(errors.ComponentStateConflictError, match="shard 20 has shut down"):
            await client._send_json(object())

        # Must not acquire again
        client._non_priority_rate_limit.acquire.assert_awaited_once_with()

    async def test__send_json_with_real_rate_limits_when_shard_shuts_down_while_waiting(self, client):
        event_loop = asyncio.get_running_loop()
        client._shard_id = 20
        client._session_id = "some session"
        client._handshake_event = asyncio.Event()
        client._ws = None
        client._non_priority_rate_limit.move_window(time.time())
        client._non_priority_rate_limit.remaining = 0

        async def keep_alive():
            await asyncio.sleep(0)
            # Mimic `_keep_alive` cleanup on shutdown
            client._handshake_event.clear()
            client._total_rate_limit.close(shard._DisconnectedError())
            client._non_priority_rate_limit.close(shard._DisconnectedError())

        client._keep_alive_task = event_loop.create_task(keep_alive())

        with pytest.raises(errors.ComponentStateConflictError, match="shard 20 has shut down"):
            await asyncio.wait_for(client._send_json(object()), timeout=1)

        assert client._non_priority_rate_limit.queue == []
        assert client._total_rate_limit.queue == []

    async def test__send_json_with_real_rate_limits_when_resumed_while_waiting(self, client):
        event_loop = asyncio.get_running_loop()
        client._session_id = "some session"
        client._handshake_event = asyncio.Event()
        client._ws = None
        ws = mock.AsyncMock()
        data = object()
        client._non_priority_rate_limit.move_window(time.time())
        client._non_priority_rate_limit.remaining = 0

        async def keep_alive():
            await asyncio.sleep(0)
            # Mimic a disconnect, then a resume
            client._total_rate_limit.close(shard._DisconnectedError())
            client._non_priority_rate_limit.close(shard._DisconnectedError())
            await asyncio.sleep(0)
            client._total_rate_limit.move_window(time.time())
            client._non_priority_rate_limit.move_window(time.time())
            client._ws = ws
            client._handshake_event.set()
            await asyncio.sleep(100)

        client._keep_alive_task = event_loop.create_task(keep_alive())

        try:
            await asyncio.wait_for(client._send_json(data), timeout=1)
        finally:
            client._keep_alive_task.cancel()

        ws.send_json.assert_awaited_once_with(data)
        assert client._non_priority_rate_limit.queue == []
        assert client._total_rate_limit.queue == []

    async def test__send_json_when_shard_not_running(self, client):
        client._total_rate_limit = mock.AsyncMock()
        client._non_priority_rate_limit = mock.AsyncMock()
        client._ws = None
        client._keep_alive_task = None
        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=False))

        with pytest.raises(errors.ComponentStateConflictError, match="has shut down"):
            await client._send_json(object())

        client._handshake_event.wait.assert_not_called()

    async def test_request_guild_members_when_no_query_and_no_limit_and_GUILD_MEMBERS_not_enabled(self, client):
        client._intents = intents.Intents.GUILD_INTEGRATIONS

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(errors.MissingIntentError):
                await client.request_guild_members(123, query="", limit=0)

        check_if_alive.assert_called_once_with()

    async def test_request_guild_members_when_presences_and_GUILD_PRESENCES_not_enabled(self, client):
        client._intents = intents.Intents.GUILD_INTEGRATIONS

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(errors.MissingIntentError):
                await client.request_guild_members(123, query="test", limit=1, include_presences=True)

        check_if_alive.assert_called_once_with()

    async def test_request_guild_members_when_presences_false_and_GUILD_PRESENCES_not_enabled(self, client):
        client._intents = intents.Intents.GUILD_INTEGRATIONS

        with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
                await client.request_guild_members(123, query="test", limit=1, include_presences=False)

        send_json.assert_awaited_once_with(
            {"op": 8, "d": {"guild_id": "123", "query": "test", "presences": False, "limit": 1}}
        )

        check_if_alive.assert_called_once_with()

    @pytest.mark.parametrize("kwargs", [{"query": "some query"}, {"limit": 1}])
    async def test_request_guild_members_when_specifiying_users_with_limit_or_query(self, client, kwargs):
        client._intents = intents.Intents.GUILD_INTEGRATIONS

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(ValueError, match="Cannot specify limit/query with users"):
                await client.request_guild_members(123, users=[], **kwargs)

        check_if_alive.assert_called_once_with()

    @pytest.mark.parametrize("limit", [-1, 101])
    async def test_request_guild_members_when_limit_under_0_or_over_100(self, client, limit):
        client._intents = intents.Intents.ALL

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(ValueError, match="'limit' must be between 0 and 100, both inclusive"):
                await client.request_guild_members(123, limit=limit)

        check_if_alive.assert_called_once_with()

    async def test_request_guild_members_when_users_over_100(self, client):
        client._intents = intents.Intents.ALL

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(ValueError, match="'users' is limited to 100 users"):
                await client.request_guild_members(123, users=range(101))

        check_if_alive.assert_called_once_with()

    async def test_request_guild_members_when_nonce_over_32_chars(self, client):
        client._intents = intents.Intents.ALL

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with pytest.raises(ValueError, match="'nonce' can be no longer than 32 byte characters long."):
                await client.request_guild_members(123, nonce="x" * 33)

        check_if_alive.assert_called_once_with()

    @pytest.mark.parametrize("include_presences", [True, False])
    async def test_request_guild_members(self, client, include_presences):
        client._intents = intents.Intents.ALL

        with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
                await client.request_guild_members(123, include_presences=include_presences)

        send_json.assert_awaited_once_with(
            {"op": 8, "d": {"guild_id": "123", "query": "", "presences": include_presences, "limit": 0}}
        )
        check_if_alive.assert_called_once_with()

    async def test_request_soundboard_sounds(self, client):
        client._intents = intents.Intents.ALL

        with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
                await client.request_soundboard_sounds([123, 456, 789])

        send_json.assert_awaited_once_with({"op": 31, "d": {"guild_ids": ["123", "456", "789"]}})
        check_if_alive.assert_called_once_with()

    async def test_request_channel_info(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_connected:
                await client.request_channel_info(
                    123, fields=[shard_api.ChannelInfoField.STATUS, shard_api.ChannelInfoField.VOICE_START_TIME]
                )

        send_json.assert_awaited_once_with(
            {"op": 43, "d": {"guild_id": "123", "fields": ["status", "voice_start_time"]}}
        )
        check_if_connected.assert_called_once_with()

    @pytest.mark.parametrize("attr", ["_keep_alive_task", "_handshake_event"])
    async def test_start_when_already_running(self, client, attr):
        setattr(client, attr, object())

        with pytest.raises(errors.ComponentStateConflictError):
            await client.start()

    @pytest.mark.parametrize("keep_alive_returns", [True, False])
    @hikari_test_helpers.timeout()
    async def test_start_when_shard_closed_before_starting(self, client, keep_alive_returns):
        client._shard_id = 20

        async def keep_alive(_self):
            if not keep_alive_returns:
                raise asyncio.CancelledError

        with (
            mock.patch.object(shard.GatewayShardImpl, "_keep_alive", new=keep_alive),
            pytest.raises(RuntimeError, match="shard 20 was closed before it could start successfully"),
        ):
            await client.start()

        assert client._keep_alive_task is None
        assert client._handshake_event is None
        assert client._closing is None

    @hikari_test_helpers.timeout()
    async def test_start_when_keep_alive_fails_before_the_handshake(self, client):
        async def keep_alive(_self):
            raise errors.GatewayServerClosedConnectionError("auth failed", 4004, False)

        with (
            mock.patch.object(shard.GatewayShardImpl, "_keep_alive", new=keep_alive),
            pytest.raises(errors.GatewayServerClosedConnectionError),
        ):
            await client.start()

        assert client._keep_alive_task is None
        assert client._handshake_event is None

    @hikari_test_helpers.timeout()
    async def test_start_cancellation_cleans_up_keep_alive(self, client):
        keep_alive_tasks = []

        async def keep_alive(_self):
            keep_alive_tasks.append(asyncio.current_task())
            await asyncio.Event().wait()

        with mock.patch.object(shard.GatewayShardImpl, "_keep_alive", new=keep_alive):
            start = asyncio.create_task(client.start())
            for _ in range(5):
                await asyncio.sleep(0)
            start.cancel()
            await asyncio.wait((start,))

        assert start.cancelled()
        assert keep_alive_tasks[0].cancelled()
        assert client._keep_alive_task is None
        assert client._handshake_event is None
        assert client._closing is None

    @hikari_test_helpers.timeout()
    async def test_start_cancelled_while_close_runs_leaves_the_teardown_to_close(self, client):
        release = asyncio.Event()

        async def keep_alive(_self):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()

        with mock.patch.object(shard.GatewayShardImpl, "_keep_alive", new=keep_alive):
            start = asyncio.create_task(client.start())
            await asyncio.sleep(0)
            closing = asyncio.create_task(client.close())
            await asyncio.sleep(0)
            start.cancel()
            await asyncio.wait((start,))

            assert start.cancelled()
            assert not closing.done()
            release.set()
            await closing

        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_start_cancelled_while_keep_alive_cleans_up_closes_for_good(self, client):
        client._logger = mock.Mock()
        client._event_manager.dispatch = mock.AsyncMock()
        ws = mock.AsyncMock()
        cancelling = asyncio.Event()
        release = asyncio.Event()

        async def lifetime():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelling.set()
                await release.wait()
                raise

        async def connect(_self):
            client._ws = ws
            task = asyncio.create_task(lifetime())
            await asyncio.sleep(0)
            return (task,)

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", new=connect),
            mock.patch.object(time, "time", side_effect=itertools.count(step=100)),
        ):
            start = asyncio.create_task(client.start())
            try:
                await cancelling.wait()
                start.cancel()
                for _ in range(5):
                    await asyncio.sleep(0)
            finally:
                release.set()
            await asyncio.wait((start,))

        assert start.cancelled()
        ws.send_close.assert_awaited_once_with(
            code=errors.ShardCloseCode.GOING_AWAY, message=b"shard disconnecting permanently"
        )
        assert not client.is_alive

    @hikari_test_helpers.timeout()
    async def test_start(self, client):
        client._shard_id = 20
        keep_alive_tasks = []

        async def keep_alive(_self):
            keep_alive_tasks.append(asyncio.current_task())
            assert client._handshake_event is not None
            client._handshake_event.set()
            await asyncio.Event().wait()

        with mock.patch.object(shard.GatewayShardImpl, "_keep_alive", new=keep_alive):
            await client.start()

        [keep_alive_task] = keep_alive_tasks
        try:
            assert client._keep_alive_task is keep_alive_task
            assert keep_alive_task.get_name() == "keep alive (shard 20)"
            assert not keep_alive_task.done()
        finally:
            keep_alive_task.cancel()

    async def test__store_auth_token(self, client):
        callback = mock.Mock()
        client._token_refresh_callback = callback

        client._store_auth_token({"auth_token": "new-token"})
        client._store_auth_token({"auth_token": None})
        client._store_auth_token({})

        assert client._token == "new-token"
        callback.assert_called_once_with("new-token")

    async def test__store_auth_token_when_callback_raises(self, client, caplog):
        client._token_refresh_callback = mock.Mock(side_effect=RuntimeError("cannot use new-token"))

        with caplog.at_level("DEBUG", logger=client._logger.name):
            client._store_auth_token({"auth_token": "new-token"})

        assert client._token == "new-token"
        assert "RuntimeError" in caplog.text
        assert "new-token" not in caplog.text

    async def test__build_identify_payload_for_bot(self, client):
        client._capabilities = capabilities.GatewayCapabilities.CHANNEL_OBFUSCATION
        payload = client._build_identify_payload(None)

        assert payload["token"] == "lol"
        assert payload["intents"] is client._intents
        assert payload["capabilities"] is capabilities.GatewayCapabilities.CHANNEL_OBFUSCATION
        assert payload["shard"] == [0, 1]
        assert payload["properties"] == {
            "os": f"{platform.system()} {platform.architecture()[0]}",
            "browser": "cord-mcp",
            "device": "cord-mcp",
        }
        assert "client_state" not in payload

    async def test__build_identify_payload_for_user(self, client):
        properties = mock.Mock(gateway_properties={"browser": "Chrome"})
        client._token_type = applications.TokenType.USER
        client._capabilities = capabilities.GatewayCapabilities.AUTH_TOKEN_REFRESH

        payload = client._build_identify_payload(properties)

        assert payload["token"] == "lol"
        assert payload["capabilities"] is capabilities.GatewayCapabilities.AUTH_TOKEN_REFRESH
        assert payload["properties"] == {"browser": "Chrome"}
        assert payload["client_state"] == {"guild_versions": {}, "api_code_version": 0}
        assert payload["presence"]["activities"] == []
        assert "game" not in payload["presence"]
        assert "intents" not in payload
        assert "shard" not in payload
        assert "large_threshold" not in payload

    async def test_update_presence(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "_serialize_and_store_presence_payload") as presence:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
                with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                    await client.update_presence(
                        idle_since=datetime.datetime.now(), afk=True, status=presences.Status.IDLE, activity=None
                    )

        send_json.assert_awaited_once_with({"op": 3, "d": presence.return_value})
        check_if_alive.assert_called_once_with()

    async def test_update_presence_when_session_invalidated(self, client):
        # The presence is stored before sending, so IDENTIFY already carried it
        with mock.patch.object(shard.GatewayShardImpl, "_serialize_and_store_presence_payload") as presence:
            with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
                with mock.patch.object(
                    shard.GatewayShardImpl, "_send_json", side_effect=errors.SessionInvalidatedError("nope")
                ) as send_json:
                    await client.update_presence(status=presences.Status.IDLE)

        send_json.assert_awaited_once_with({"op": 3, "d": presence.return_value})

    async def test_update_presence_for_user_uses_activities(self, client):
        client._token_type = applications.TokenType.USER
        client._status = presences.Status.IDLE
        activity = presences.Activity(name="testing", type=presences.ActivityType.CUSTOM)

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_presence(activity=activity, afk=True)

        send_json.assert_awaited_once_with(
            {
                "op": 3,
                "d": {
                    "since": None,
                    "afk": True,
                    "status": "idle",
                    "activities": [{"name": "Custom Status", "state": "testing", "type": 4, "url": None}],
                },
            }
        )

    @pytest.mark.parametrize(
        ("user_settings", "expected_status"),
        [
            (None, "invisible"),
            ({"status": "dnd"}, "dnd"),
            ({"status": "invisible"}, "invisible"),
            ({"status": "online"}, "online"),
            ({"status": "unknown"}, "invisible"),
        ],
    )
    async def test_update_presence_for_user_never_sends_unknown_status(self, client, user_settings, expected_status):
        client._token_type = applications.TokenType.USER
        client._status = presences.Status.UNKNOWN
        client._handshake_event = mock.Mock()
        extra = {} if user_settings is None else {"user_settings": user_settings}
        await self._poll_dispatch(client, "READY", self._ready_payload([], **extra))

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_presence(activity=None)

        send_json.assert_awaited_once_with(
            {"op": 3, "d": {"since": None, "afk": False, "status": expected_status, "activities": []}}
        )
        assert client._status is presences.Status.UNKNOWN

    async def test_update_presence_for_user_follows_user_settings_updates(self, client):
        client._token_type = applications.TokenType.USER
        client._status = presences.Status.UNKNOWN
        client._handshake_event = mock.Mock()
        await self._poll_dispatch(client, "READY", self._ready_payload([], user_settings={"status": "online"}))
        await self._poll_dispatch(client, "USER_SETTINGS_UPDATE", {"status": "idle"})
        await self._poll_dispatch(client, "USER_SETTINGS_UPDATE", {"theme": "dark"})

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_presence()

        assert send_json.await_args.args[0]["d"]["status"] == "idle"

    async def test_update_presence_for_user_with_explicit_status(self, client):
        client._token_type = applications.TokenType.USER
        client._status = presences.Status.UNKNOWN

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_presence(status=presences.Status.DO_NOT_DISTURB)

        assert send_json.await_args.args[0]["d"]["status"] == "dnd"
        assert client._status is presences.Status.DO_NOT_DISTURB

    async def test_update_presence_for_bot_keeps_game_shape(self, client):
        client._status = presences.Status.ONLINE

        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected"):
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_presence(activity=presences.Activity(name="game"))

        send_json.assert_awaited_once_with(
            {
                "op": 3,
                "d": {
                    "since": None,
                    "afk": False,
                    "game": {"name": "game", "state": None, "type": 0, "url": None},
                    "status": "online",
                },
            }
        )

    async def test__build_identify_payload_for_user_keeps_unknown_status(self, client):
        properties = mock.Mock(gateway_properties={"browser": "Chrome"})
        client._token_type = applications.TokenType.USER
        client._status = presences.Status.UNKNOWN

        payload = client._build_identify_payload(properties)

        assert payload["presence"] == {"since": None, "afk": False, "status": "unknown", "activities": []}

    async def test_update_voice_state(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_voice_state(123456, 6969420, self_mute=False, self_deaf=True)

        send_json.assert_awaited_once_with(
            {"op": 4, "d": {"guild_id": "123456", "channel_id": "6969420", "self_mute": False, "self_deaf": True}}
        )
        check_if_alive.assert_called_once_with()

    async def test_update_voice_state_without_optionals(self, client):
        with mock.patch.object(shard.GatewayShardImpl, "_check_if_connected") as check_if_alive:
            with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
                await client.update_voice_state(123456, 6969420)

        send_json.assert_awaited_once_with({"op": 4, "d": {"guild_id": "123456", "channel_id": "6969420"}})
        check_if_alive.assert_called_once_with()

    @hikari_test_helpers.timeout()
    async def test__heartbeat(self, client):
        client._last_heartbeat_sent = 5
        client._logger = mock.Mock()

        class ExitException(Exception): ...

        stack = contextlib.ExitStack()
        sleep = stack.enter_context(mock.patch.object(asyncio, "sleep", side_effect=[None, ExitException]))
        stack.enter_context(mock.patch.object(time, "time", return_value=10))
        send_heartbeat = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_send_heartbeat"))
        stack.enter_context(pytest.raises(ExitException))

        with stack:
            await client._heartbeat(20)

        assert send_heartbeat.await_count == 2
        send_heartbeat.assert_has_awaits([mock.call(), mock.call()])
        assert sleep.await_count == 2
        sleep.assert_has_awaits([mock.call(20), mock.call(20)])

    @hikari_test_helpers.timeout()
    async def test__heartbeat_when_zombie(self, client):
        client._last_heartbeat_sent = 10
        client._logger = mock.Mock()

        with mock.patch.object(time, "time", return_value=5):
            with mock.patch.object(asyncio, "sleep") as sleep:
                await client._heartbeat(20)

        sleep.assert_not_called()

    async def test__connect_when_ws(self, client):
        client._ws = object()

        with pytest.raises(errors.ComponentStateConflictError):
            await client._connect()

    async def test__connect_when_not_reconnecting(self, client, http_settings, proxy_settings):
        ws = mock.AsyncMock()
        ws.receive_json.return_value = {"op": 10, "d": {"heartbeat_interval": 10}}
        client._shard_id = 20
        client._shard_count = 100
        client._gateway_url = "wss://somewhere.com?somewhere=true"
        client._resume_gateway_url = None
        client._token = "sometoken"
        client._total_rate_limit = mock.Mock()
        client._non_priority_rate_limit = mock.Mock()
        client._logger = mock.Mock()
        client._handshake_event = asyncio.Event()
        client._seq = None
        client._large_threshold = "your mom"
        client._intents = 9
        client._capabilities = 32768

        loop = asyncio.get_running_loop()
        heartbeat_task = loop.create_future()
        poll_events_task = loop.create_future()

        stack = contextlib.ExitStack()
        create_task = stack.enter_context(
            mock.patch.object(asyncio, "create_task", side_effect=[heartbeat_task, poll_events_task])
        )
        wait = stack.enter_context(mock.patch.object(asyncio, "wait"))
        log_filterer = stack.enter_context(mock.patch.object(shard, "_log_filterer"))
        serialize_and_store_presence_payload = stack.enter_context(
            mock.patch.object(shard.GatewayShardImpl, "_serialize_and_store_presence_payload")
        )
        send_json = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_send_json"))
        heartbeat = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_heartbeat", new=mock.Mock()))
        poll_events = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_poll_events", new=mock.Mock()))
        gateway_transport_connect = stack.enter_context(
            mock.patch.object(shard._GatewayTransport, "connect", return_value=ws)
        )
        get_client_properties = stack.enter_context(
            mock.patch.object(shard.client_properties_impl, "get_client_properties")
        )
        stack.enter_context(mock.patch.object(urls, "VERSION", new=400))
        stack.enter_context(mock.patch.object(time, "time", return_value=123456))
        stack.enter_context(mock.patch.object(platform, "system", return_value="Potato OS"))
        stack.enter_context(mock.patch.object(platform, "architecture", return_value=["ARM64"]))
        stack.enter_context(mock.patch.object(aiohttp, "__version__", new="4.0"))
        stack.enter_context(mock.patch.object(_about, "__version__", new="1.0.0"))

        with stack:
            assert await client._connect() == (heartbeat_task, poll_events_task)

        log_filterer.assert_called_once_with(b"sometoken")
        gateway_transport_connect.assert_called_once_with(
            http_settings=http_settings,
            log_filterer=log_filterer.return_value,
            logger=client._logger,
            proxy_settings=proxy_settings,
            loads=client._loads,
            dumps=client._dumps,
            url="wss://somewhere.com?somewhere=true&v=400&encoding=json&compress=zstd-stream",
            headers=None,
        )
        get_client_properties.assert_not_called()

        assert create_task.call_count == 2
        create_task.assert_has_calls(
            [
                mock.call(heartbeat.return_value, name="heartbeat (shard 20)"),
                mock.call(poll_events.return_value, name="poll events (shard 20)"),
            ]
        )
        heartbeat.assert_called_once_with(0.01)

        client._total_rate_limit.move_window.assert_called_once_with(123456)
        client._non_priority_rate_limit.move_window.assert_called_once_with(123456)
        self._assert_dropped_queues(client, 1)
        ws.receive_json.assert_awaited_once_with()
        send_json.assert_called_once_with(
            {
                "op": 2,
                "d": {
                    "token": "sometoken",
                    "large_threshold": "your mom",
                    "properties": {"os": "Potato OS ARM64", "browser": "cord-mcp", "device": "cord-mcp"},
                    "shard": [20, 100],
                    "intents": 9,
                    "capabilities": 32768,
                    "presence": serialize_and_store_presence_payload.return_value,
                },
            },
            internal=True,
        )

        wait.assert_awaited_once_with((mock.ANY, heartbeat_task, poll_events_task), return_when=asyncio.FIRST_COMPLETED)

    async def test__connect_when_reconnecting(self, client, http_settings, proxy_settings):
        ws = mock.AsyncMock()
        ws.receive_json.return_value = {"op": 10, "d": {"heartbeat_interval": 10}}
        client._shard_id = 20
        client._gateway_url = "wss://somewhere.com?somewhere=false"
        client._resume_gateway_url = "wss://notsomewhere.com?somewhere=true"
        client._token = "sometoken"
        client._total_rate_limit = mock.Mock()
        client._non_priority_rate_limit = mock.Mock()
        client._logger = mock.Mock()
        client._handshake_event = asyncio.Event()
        client._seq = 1234
        client._session_id = "some session id"

        loop = asyncio.get_running_loop()
        heartbeat_task = loop.create_future()
        poll_events_task = loop.create_future()

        stack = contextlib.ExitStack()
        create_task = stack.enter_context(
            mock.patch.object(asyncio, "create_task", side_effect=[heartbeat_task, poll_events_task])
        )
        wait = stack.enter_context(mock.patch.object(asyncio, "wait"))
        log_filterer = stack.enter_context(mock.patch.object(shard, "_log_filterer"))
        send_json = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_send_json"))
        heartbeat = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_heartbeat", new=mock.Mock()))
        poll_events = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_poll_events", new=mock.Mock()))
        gateway_transport_connect = stack.enter_context(
            mock.patch.object(shard._GatewayTransport, "connect", return_value=ws)
        )
        stack.enter_context(mock.patch.object(urls, "VERSION", new=400))
        stack.enter_context(mock.patch.object(time, "time", return_value=123456))

        with stack:
            assert await client._connect() == (heartbeat_task, poll_events_task)

        log_filterer.assert_called_once_with(b"sometoken")
        gateway_transport_connect.assert_called_once_with(
            http_settings=http_settings,
            log_filterer=log_filterer.return_value,
            logger=client._logger,
            proxy_settings=proxy_settings,
            loads=client._loads,
            dumps=client._dumps,
            url="wss://notsomewhere.com?somewhere=true&v=400&encoding=json&compress=zstd-stream",
            headers=None,
        )

        assert create_task.call_count == 2
        create_task.assert_has_calls(
            [
                mock.call(heartbeat.return_value, name="heartbeat (shard 20)"),
                mock.call(poll_events.return_value, name="poll events (shard 20)"),
            ]
        )
        heartbeat.assert_called_once_with(0.01)

        client._total_rate_limit.move_window.assert_called_once_with(123456)
        client._non_priority_rate_limit.move_window.assert_called_once_with(123456)
        self._assert_dropped_queues(client, 1)
        ws.receive_json.assert_awaited_once_with()
        send_json.assert_called_once_with(
            {"op": 6, "d": {"token": "sometoken", "seq": 1234, "session_id": "some session id"}}, internal=True
        )

        wait.assert_awaited_once_with((mock.ANY, heartbeat_task, poll_events_task), return_when=asyncio.FIRST_COMPLETED)

    async def test__connect_when_payload_queued_after_disconnect_cleanup(self, client):
        ws = mock.AsyncMock()
        ws.receive_json.return_value = {"op": 10, "d": {"heartbeat_interval": 10}}
        client._handshake_event = asyncio.Event()
        client._handshake_event.set()
        client._seq = 1234
        client._session_id = "some session id"
        client._total_rate_limit.move_window(time.time())
        client._total_rate_limit.remaining = 0
        # Leaves a sleeping throttle task behind, as if queued after `_keep_alive` drained the rate limits
        leftover = asyncio.create_task(client._total_rate_limit.acquire())
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        stack = contextlib.ExitStack()
        loop = asyncio.get_running_loop()
        stack.enter_context(
            mock.patch.object(asyncio, "create_task", side_effect=[loop.create_future(), loop.create_future()])
        )
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_heartbeat", new=mock.Mock()))
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_poll_events", new=mock.Mock()))
        stack.enter_context(mock.patch.object(shard._GatewayTransport, "connect", return_value=ws))

        with stack:
            await asyncio.wait_for(client._connect(), timeout=1)

        ws.send_json.assert_awaited_once_with(
            {"op": 6, "d": {"token": "lol", "seq": 1234, "session_id": "some session id"}}
        )
        with pytest.raises(shard._DisconnectedError):
            await leftover

        assert client._total_rate_limit.throttle_task is None

    async def test__connect_when_op_received_is_not_HELLO(self, client):
        ws = mock.AsyncMock()
        ws.receive_json.return_value = {"op": 0, "d": {"not": "hello"}}
        client._gateway_url = "somewhere.com"
        client._logger = mock.Mock()
        client._handshake_event = object()

        stack = contextlib.ExitStack()
        stack.enter_context(pytest.raises(errors.GatewayError))
        gateway_transport_connect = stack.enter_context(
            mock.patch.object(shard._GatewayTransport, "connect", return_value=ws)
        )

        with stack:
            assert await client._connect()

        gateway_transport_connect.return_value.send_close.assert_awaited_once_with(
            code=1002, message=b"Expected HELLO op"
        )

    async def _connect_with_lifetime_tasks(self, client, *, poll_events):
        ws = mock.AsyncMock()
        ws.receive_json.return_value = {"op": 10, "d": {"heartbeat_interval": 10_000}}
        client._handshake_event = asyncio.Event()
        client._seq = 1234
        client._session_id = "some session id"
        tasks = []
        started = asyncio.Event()

        def track():
            tasks.append(asyncio.current_task())
            if len(tasks) == 2:
                started.set()

        async def heartbeat(_self, _interval):
            track()
            await asyncio.Event().wait()

        async def poll(_self):
            track()
            await poll_events()

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(shard._GatewayTransport, "connect", return_value=ws))
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_heartbeat", new=heartbeat))
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_poll_events", new=poll))
        return stack, tasks, started

    @hikari_test_helpers.timeout()
    async def test__connect_cancels_lifetime_tasks_when_connection_closes_before_handshake(self, client):
        async def poll_events():
            await asyncio.sleep(0)
            raise errors.GatewayServerClosedConnectionError("closed", 4000, True)

        stack, tasks, _ = await self._connect_with_lifetime_tasks(client, poll_events=poll_events)

        with stack:
            with pytest.raises(errors.GatewayServerClosedConnectionError):
                await client._connect()

        assert len(tasks) == 2
        assert all(task.done() for task in tasks)
        assert tasks[0].cancelled()

    @hikari_test_helpers.timeout()
    async def test__connect_cancels_lifetime_tasks_when_cancelled(self, client):
        async def poll_events():
            await asyncio.Event().wait()

        stack, tasks, started = await self._connect_with_lifetime_tasks(client, poll_events=poll_events)

        with stack:
            connect = asyncio.create_task(client._connect())
            await started.wait()
            connect.cancel()

            with pytest.raises(asyncio.CancelledError):
                await connect

        assert all(task.cancelled() for task in tasks)

    @hikari_test_helpers.timeout()
    async def test__keep_alive_runs_guild_subscriptions_with_the_connection(self, client):
        self._prepare_keep_alive(client)
        client._token_type = applications.TokenType.USER
        lifetime_task = asyncio.get_running_loop().create_future()
        workers = asyncio.Queue()

        async def subscribe_guilds(_self):
            workers.put_nowait(asyncio.current_task())
            await asyncio.Event().wait()

        def connect():
            client._ws = mock.AsyncMock()
            return (lifetime_task,)

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect),
            mock.patch.object(shard.GatewayShardImpl, "_subscribe_guilds", new=subscribe_guilds),
        ):
            keep_alive = asyncio.create_task(client._keep_alive())
            worker = await workers.get()

            assert not worker.done()
            keep_alive.cancel()
            await keep_alive

        assert workers.empty()
        assert worker.cancelled()
        assert lifetime_task.cancelled()

    @hikari_test_helpers.timeout()
    async def test__keep_alive_restarts_guild_subscriptions_per_connection(self, client):
        self._prepare_keep_alive(client)
        client._token_type = applications.TokenType.USER
        workers = asyncio.Queue()
        lifetime_tasks = []

        async def subscribe_guilds(_self):
            workers.put_nowait(asyncio.current_task())
            await asyncio.Event().wait()

        def connect():
            client._ws = mock.AsyncMock()
            lifetime_tasks.append(asyncio.get_running_loop().create_future())
            return (lifetime_tasks[-1],)

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect),
            mock.patch.object(shard.GatewayShardImpl, "_subscribe_guilds", new=subscribe_guilds),
            mock.patch.object(time, "time", side_effect=itertools.count(step=100)),
        ):
            keep_alive = asyncio.create_task(client._keep_alive())
            first = await workers.get()

            lifetime_tasks[0].set_result(None)
            second = await workers.get()

            assert first.cancelled()
            assert not second.done()
            keep_alive.cancel()
            await keep_alive

        assert second.cancelled()

    @pytest.mark.parametrize(
        ("token_type", "is_closing"),
        [(applications.TokenType.BOT, False), (applications.TokenType.USER, True)],
    )
    @hikari_test_helpers.timeout()
    async def test__keep_alive_does_not_run_guild_subscriptions(self, client, token_type, is_closing):
        self._prepare_keep_alive(client)
        client._token_type = token_type
        subscribe_guilds = mock.Mock()

        def connect():
            client._ws = mock.AsyncMock()
            client._closing = asyncio.get_running_loop().create_future() if is_closing else None
            return ()

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect),
            mock.patch.object(shard.GatewayShardImpl, "_subscribe_guilds", new=subscribe_guilds),
            mock.patch.object(aio, "first_completed", side_effect=asyncio.CancelledError),
        ):
            await client._keep_alive()

        subscribe_guilds.assert_not_called()

    def _prepare_keep_alive(self, client):
        client._logger = mock.Mock()
        client._handshake_event = mock.Mock(is_set=mock.Mock(return_value=True))
        client._event_manager.dispatch = mock.AsyncMock()
        client._total_rate_limit = mock.Mock()
        client._non_priority_rate_limit = mock.Mock()

    def _assert_dropped_queues(self, client, times):
        for rate_limit in (client._total_rate_limit, client._non_priority_rate_limit):
            assert rate_limit.close.call_count == times
            assert all(isinstance(call.args[0], shard._DisconnectedError) for call in rate_limit.close.call_args_list)

    @hikari_test_helpers.timeout()
    async def test__keep_alive_does_not_reconnect_when_its_cancellation_turns_into_an_error(self, client):
        self._prepare_keep_alive(client)
        connecting = asyncio.Event()
        connects = 0

        async def connect(_self):
            nonlocal connects
            connects += 1
            connecting.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise errors.GatewayConnectionError("connection aborted") from None

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", new=connect),
            mock.patch.object(time, "time", side_effect=itertools.count(step=100)),
        ):
            keep_alive = asyncio.create_task(client._keep_alive())
            await connecting.wait()
            keep_alive.cancel()
            await asyncio.wait((keep_alive,), timeout=1)

        assert connects == 1
        assert keep_alive.done()
        assert keep_alive.result() is None

    @hikari_test_helpers.timeout()
    async def test__keep_alive_finishes_cleanup_when_cancelled_again_while_cleaning_up(self, client):
        self._prepare_keep_alive(client)
        lifetime_task = asyncio.get_running_loop().create_future()
        closing = asyncio.Event()
        ws = mock.AsyncMock()

        async def send_close(**_):
            closing.set()
            await asyncio.Event().wait()

        ws.send_close.side_effect = send_close

        def connect():
            client._ws = ws
            return (lifetime_task,)

        with mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect):
            keep_alive = asyncio.create_task(client._keep_alive())
            for _ in range(5):
                await asyncio.sleep(0)
            keep_alive.cancel()
            await closing.wait()
            keep_alive.cancel()
            await asyncio.wait((keep_alive,))

        assert keep_alive.cancelled()
        assert lifetime_task.cancelled()
        self._assert_dropped_queues(client, 1)
        client._event_manager.dispatch.assert_has_awaits(
            [
                mock.call(client._event_factory.deserialize_connected_event.return_value, return_tasks=True),
                mock.call(client._event_factory.deserialize_disconnected_event.return_value, return_tasks=True),
            ]
        )

    @hikari_test_helpers.timeout()
    async def test__keep_alive_stops_when_cancelled_while_backing_off(self, client):
        self._prepare_keep_alive(client)
        backing_off = asyncio.Event()

        async def sleep(_delay):
            backing_off.set()
            await asyncio.Event().wait()

        with (
            mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=ConnectionResetError),
            mock.patch.object(asyncio, "sleep", new=sleep),
            mock.patch.object(time, "time", return_value=100),
        ):
            keep_alive = asyncio.create_task(client._keep_alive())
            await backing_off.wait()
            keep_alive.cancel()
            await asyncio.wait((keep_alive,))

        assert keep_alive.cancelled()

    async def test__keep_alive(self, client):
        event_loop = asyncio.get_running_loop()
        ws = mock.AsyncMock()
        running_task = event_loop.create_task(asyncio.sleep(100))
        done_task = event_loop.create_task(asyncio.sleep(0))
        await done_task
        self._prepare_keep_alive(client)

        def connect():
            client._ws = ws
            return (running_task, done_task)

        stack = contextlib.ExitStack()
        connect = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect))
        first_completed = stack.enter_context(
            mock.patch.object(aio, "first_completed", side_effect=asyncio.CancelledError)
        )
        backoff = stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", return_value=100))

        with stack:
            await client._keep_alive()

        connect.assert_awaited_once_with()
        first_completed.assert_awaited_once_with(running_task, done_task)
        backoff.return_value.reset.assert_not_called()
        assert client._ws is None
        client._handshake_event.clear.assert_called_once_with()
        assert running_task.cancelled()
        self._assert_dropped_queues(client, 1)
        ws.send_close.assert_awaited_once_with(
            code=errors.ShardCloseCode.GOING_AWAY, message=b"shard disconnecting permanently"
        )
        client._event_factory.deserialize_connected_event.assert_called_once_with(client)
        client._event_factory.deserialize_disconnected_event.assert_called_once_with(client)
        client._event_manager.dispatch.assert_has_awaits(
            [
                mock.call(client._event_factory.deserialize_connected_event.return_value, return_tasks=True),
                mock.call(client._event_factory.deserialize_disconnected_event.return_value, return_tasks=True),
            ]
        )

    async def test__keep_alive_when_lifetime_tasks_finish(self, client):
        ws = mock.AsyncMock()
        self._prepare_keep_alive(client)

        def connect():
            client._ws = ws
            return ()

        stack = contextlib.ExitStack()
        connect = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect))
        stack.enter_context(mock.patch.object(aio, "first_completed", side_effect=[None, asyncio.CancelledError]))
        backoff = stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", side_effect=itertools.count(step=100)))

        with stack:
            await client._keep_alive()

        assert connect.await_count == 2
        backoff.return_value.reset.assert_called_once_with()
        assert ws.send_close.await_count == 2
        ws.send_close.assert_has_awaits(
            [
                mock.call(code=3000, message=b"shard disconnecting temporarily"),
                mock.call(code=errors.ShardCloseCode.GOING_AWAY, message=b"shard disconnecting permanently"),
            ]
        )
        assert client._event_manager.dispatch.await_count == 4
        self._assert_dropped_queues(client, 2)

    async def test__keep_alive_when_handshake_not_completed(self, client):
        ws = mock.AsyncMock()
        self._prepare_keep_alive(client)
        client._handshake_event.is_set.return_value = False
        connects = 0

        def connect():
            nonlocal connects
            connects += 1
            if connects == 2:
                raise asyncio.CancelledError

            client._ws = ws
            return ()

        stack = contextlib.ExitStack()
        connect = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect))
        first_completed = stack.enter_context(mock.patch.object(aio, "first_completed"))
        stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", side_effect=itertools.count(step=100)))

        with stack:
            await client._keep_alive()

        assert connect.await_count == 2
        first_completed.assert_not_called()
        client._event_manager.dispatch.assert_not_called()
        ws.send_close.assert_awaited_once_with(code=3000, message=b"shard disconnecting temporarily")
        self._assert_dropped_queues(client, 2)

    @pytest.mark.parametrize(
        ("exception", "backoff_resets"),
        [
            (ConnectionResetError(), 0),
            (errors.GatewayConnectionError("some reason"), 0),
            (errors.GatewayTransportError("some reason"), 0),
            (errors.GatewayServerClosedConnectionError("some reason", code=4000, can_reconnect=True), 1),
        ],
    )
    async def test__keep_alive_when_recoverable_error(self, client, exception, backoff_resets):
        ws = mock.AsyncMock()
        self._prepare_keep_alive(client)

        def connect():
            client._ws = ws
            return ()

        stack = contextlib.ExitStack()
        connect = stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect))
        stack.enter_context(mock.patch.object(aio, "first_completed", side_effect=[exception, asyncio.CancelledError]))
        backoff = stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", side_effect=itertools.count(step=100)))

        with stack:
            await client._keep_alive()

        assert connect.await_count == 2
        assert backoff.return_value.reset.call_count == backoff_resets
        ws.send_close.assert_has_awaits(
            [
                mock.call(code=3000, message=b"shard disconnecting temporarily"),
                mock.call(code=errors.ShardCloseCode.GOING_AWAY, message=b"shard disconnecting permanently"),
            ]
        )
        assert client._event_factory.deserialize_disconnected_event.call_count == 2
        self._assert_dropped_queues(client, 2)

    async def test__keep_alive_when_server_closed_connection_permanently(self, client):
        ws = mock.AsyncMock()
        exception = errors.GatewayServerClosedConnectionError("some reason", code=4004, can_reconnect=False)
        self._prepare_keep_alive(client)

        def connect():
            client._ws = ws
            return ()

        stack = contextlib.ExitStack()
        stack.enter_context(pytest.raises(errors.GatewayServerClosedConnectionError))
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=connect))
        stack.enter_context(mock.patch.object(aio, "first_completed", side_effect=exception))
        stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", return_value=100))

        with stack:
            await client._keep_alive()

        client._logger.info.assert_called_once_with(
            "server has closed the connection permanently [code:%s, reason:%s]", 4004, "some reason"
        )
        assert client._ws is None
        ws.send_close.assert_awaited_once_with(code=3000, message=b"shard disconnecting temporarily")
        client._event_factory.deserialize_disconnected_event.assert_called_once_with(client)
        self._assert_dropped_queues(client, 1)

    @pytest.mark.parametrize(
        ("exception", "log_message"),
        [
            (errors.GatewayError("some reason"), "encountered gateway error"),
            (RuntimeError("some reason"), "encountered some unhandled error"),
        ],
    )
    async def test__keep_alive_when_fatal_error_while_connecting(self, client, exception, log_message):
        self._prepare_keep_alive(client)

        stack = contextlib.ExitStack()
        stack.enter_context(pytest.raises(type(exception)))
        stack.enter_context(mock.patch.object(shard.GatewayShardImpl, "_connect", side_effect=exception))
        first_completed = stack.enter_context(mock.patch.object(aio, "first_completed"))
        stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff"))
        stack.enter_context(mock.patch.object(time, "time", return_value=100))

        with stack:
            await client._keep_alive()

        client._logger.exception.assert_called_once_with(log_message)
        first_completed.assert_not_called()
        # Never connected, so there is nothing to close or dispatch
        client._event_manager.dispatch.assert_not_called()
        self._assert_dropped_queues(client, 1)

    async def test__keep_alive_backs_off_when_reconnecting_too_quickly(self, client):
        self._prepare_keep_alive(client)
        backoff = mock.MagicMock()
        backoff.__next__ = mock.Mock(return_value=12.5)

        stack = contextlib.ExitStack()
        connect = stack.enter_context(
            mock.patch.object(
                shard.GatewayShardImpl, "_connect", side_effect=[ConnectionResetError, asyncio.CancelledError]
            )
        )
        sleep = stack.enter_context(mock.patch.object(asyncio, "sleep"))
        stack.enter_context(mock.patch.object(rate_limits, "ExponentialBackOff", return_value=backoff))
        stack.enter_context(mock.patch.object(time, "time", return_value=100))

        with stack:
            await client._keep_alive()

        assert connect.await_count == 2
        backoff.__next__.assert_called_once_with()
        sleep.assert_awaited_once_with(12.5)
        client._logger.info.assert_called_once_with("backing off reconnecting for %.2fs", 12.5)
        client._logger.warning.assert_called_once_with("connection got reset by server. Will retry shortly")

    async def test__send_heartbeat(self, client):
        client._last_heartbeat_sent = 0
        client._seq = 10

        with mock.patch.object(shard.GatewayShardImpl, "_send_json") as send_json:
            with mock.patch.object(time, "time", return_value=200):
                await client._send_heartbeat()

        send_json.assert_awaited_once_with({"op": 1, "d": 10}, internal=True)
        assert client._last_heartbeat_sent == 200

    async def test__poll_events_on_dispatch(self, client):
        payload = {"op": 0, "t": "SOMETHING", "d": {"some": "test"}, "s": 101}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._seq = 1000
        client._event_manager.consume_raw_event = mock.Mock(side_effect=[LookupError])
        client._handshake_event = mock.Mock()

        with pytest.raises(RuntimeError):
            await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        assert client._seq == 101
        client._event_manager.consume_raw_event.assert_called_once_with("SOMETHING", client, {"some": "test"})
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_dispatch_when_READY(self, client):
        data = {
            "v": 10,
            "session_id": 100001,
            "resume_gateway_url": "testing_endpoint",
            "user": {"id": 123, "username": "davfsa", "discriminator": "7026"},
            "guilds": ["1"] * 100,
        }

        payload = {"op": 0, "t": "READY", "d": data, "s": 101}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._seq = None
        client._session_id = None
        client._resume_gateway_url = None
        client._user_id = None
        client._event_manager.consume_raw_event = mock.Mock(side_effect=[LookupError])
        client._handshake_event = mock.Mock()

        with pytest.raises(RuntimeError):
            await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        assert client._seq == 101
        assert client._resume_gateway_url == "testing_endpoint"
        assert client._session_id == 100001
        assert client._user_id == 123
        client._event_manager.consume_raw_event.assert_called_once_with("READY", client, data)
        client._handshake_event.set.assert_called_once_with()

    async def test__poll_events_on_dispatch_when_RESUMED(self, client):
        payload = {"op": 0, "t": "RESUMED", "d": {"some": "test"}, "s": 101}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._seq = 1000
        client._event_manager.consume_raw_event = mock.Mock(side_effect=[LookupError])
        client._handshake_event = mock.Mock()

        with pytest.raises(RuntimeError):
            await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        assert client._seq == 101
        client._event_manager.consume_raw_event.assert_called_once_with("RESUMED", client, {"some": "test"})
        client._handshake_event.set.assert_called_once_with()

    async def _poll_dispatch(self, client, name, data):
        payload = {"op": 0, "t": name, "d": data, "s": 101}
        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))

        with pytest.raises(RuntimeError):
            await client._poll_events()

    @staticmethod
    def _ready_payload(guild_ids, **extra):
        return {
            "v": 10,
            "session_id": "session",
            "resume_gateway_url": "wss://resume.discord.gg",
            "user": {"id": "42", "username": "me", "discriminator": "0"},
            "guilds": [{"id": guild_id} for guild_id in guild_ids],
            **extra,
        }

    @pytest.mark.parametrize(
        ("data", "wanted", "subscribed"),
        [
            ({"id": "2"}, ["1", "3"], {"1", "3"}),
            ({"id": "2", "unavailable": True}, ["1", "2", "3"], {"1", "3"}),
        ],
    )
    async def test__poll_events_on_GUILD_DELETE_for_user_drops_only_left_guilds(self, client, data, wanted, subscribed):
        client._token_type = applications.TokenType.USER
        client._wanted_guild_ids = dict.fromkeys(("1", "2", "3"))
        client._subscribed_guild_ids = {"1", "2", "3"}
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "GUILD_DELETE", data)

        assert list(client._wanted_guild_ids) == wanted
        assert client._subscribed_guild_ids == subscribed
        assert not client._guild_subscriptions_wakeup.is_set()

    async def test__poll_events_tracks_guild_subscriptions_for_user(self, client):
        client._token_type = applications.TokenType.USER
        client._allowed_guild_ids = frozenset({1, 2, 3})
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "READY", self._ready_payload(["1", "9", "2"]))

        assert list(client._wanted_guild_ids) == ["1", "2"]

        client._subscribed_guild_ids.update({"1", "2"})
        client._guild_subscriptions_wakeup.clear()
        await self._poll_dispatch(client, "GUILD_CREATE", {"id": "8"})

        assert list(client._wanted_guild_ids) == ["1", "2"]
        assert not client._guild_subscriptions_wakeup.is_set()

        await self._poll_dispatch(client, "GUILD_CREATE", {"id": "3"})

        assert list(client._wanted_guild_ids) == ["1", "2", "3"]
        assert client._subscribed_guild_ids == {"1", "2"}
        assert client._guild_subscriptions_wakeup.is_set()

        client._subscribed_guild_ids.add("3")
        client._guild_subscriptions_wakeup.clear()
        await self._poll_dispatch(client, "GUILD_DELETE", {"id": "2", "unavailable": True})
        await self._poll_dispatch(client, "GUILD_CREATE", {"id": "2"})

        assert list(client._wanted_guild_ids) == ["1", "2", "3"]
        assert client._subscribed_guild_ids == {"1", "3"}
        assert client._guild_subscriptions_wakeup.is_set()

        await self._poll_dispatch(client, "READY", self._ready_payload(["3"]))

        assert list(client._wanted_guild_ids) == ["3"]

    async def test__poll_events_survives_malformed_user_dispatch(self, client, caplog):
        client._token_type = applications.TokenType.USER
        client._allowed_guild_ids = frozenset({1})
        client._handshake_event = mock.Mock()
        client._event_manager.consume_raw_event = mock.Mock()

        with caplog.at_level("ERROR", logger=client._logger.name):
            await self._poll_dispatch(client, "GUILD_CREATE", {"id": "not a snowflake"})

        client._event_manager.consume_raw_event.assert_called_once_with(
            "GUILD_CREATE", client, {"id": "not a snowflake"}
        )
        assert "failed to track user session state from GUILD_CREATE" in caplog.text

    async def test__poll_events_does_not_track_guild_subscriptions_for_bot(self, client):
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "READY", self._ready_payload(["1", "2"]))
        await self._poll_dispatch(client, "GUILD_CREATE", {"id": "3"})

        assert client._wanted_guild_ids == {}
        assert not client._guild_subscriptions_wakeup.is_set()

    @pytest.mark.parametrize(
        ("token_type", "expected_token", "expected_calls"),
        [(applications.TokenType.BOT, "lol", []), (applications.TokenType.USER, "rotated", [mock.call("rotated")])],
    )
    async def test__poll_events_on_READY_applies_auth_token_only_for_user(
        self, client, token_type, expected_token, expected_calls
    ):
        client._token_type = token_type
        client._token_refresh_callback = callback = mock.Mock()
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "READY", self._ready_payload([], auth_token="rotated"))

        assert client._token == expected_token
        assert callback.call_args_list == expected_calls
        client._handshake_event.set.assert_called_once_with()

    @pytest.mark.parametrize("token_type", [applications.TokenType.BOT, applications.TokenType.USER])
    async def test__poll_events_on_READY_never_passes_auth_token_on(self, client, token_type):
        client._token_type = token_type
        client._handshake_event = mock.Mock()
        client._event_manager.consume_raw_event = mock.Mock()

        await self._poll_dispatch(client, "READY", self._ready_payload([], auth_token="rotated"))

        name, _, data = client._event_manager.consume_raw_event.call_args.args
        assert name == "READY"
        assert "auth_token" not in data
        assert data["session_id"] == "session"

    async def test__poll_events_on_GUILD_CREATE_for_user_resubscribes_sent_guild(self, client):
        client._token_type = applications.TokenType.USER
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        client._subscribed_guild_ids = {"1", "2"}
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "GUILD_CREATE", {"id": "2"})

        assert client._subscribed_guild_ids == {"1"}
        assert client._guild_subscriptions_wakeup.is_set()

    async def test__poll_events_on_READY_when_token_refresh_callback_raises(self, client):
        client._token_type = applications.TokenType.USER
        client._token_refresh_callback = mock.Mock(side_effect=RuntimeError("boom"))
        client._handshake_event = mock.Mock()

        await self._poll_dispatch(client, "READY", self._ready_payload([], auth_token="rotated"))

        assert client._token == "rotated"
        assert client._session_id == "session"
        client._handshake_event.set.assert_called_once_with()

    async def test__send_guild_subscriptions_sends_unsent_guilds_in_paced_batches(self, client, monkeypatch):
        guild_ids = [str(guild_id) for guild_id in range(10**18, 10**18 + 200)]
        client._wanted_guild_ids = dict.fromkeys(guild_ids)
        client._subscribed_guild_ids = set(guild_ids[:5])
        send_json = mock.AsyncMock()
        sleep = mock.AsyncMock()
        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(asyncio, "sleep", sleep)

        await client._send_guild_subscriptions()

        payloads = [call.args[0] for call in send_json.await_args_list]
        assert len(payloads) > 1
        assert all(payload["op"] == 37 for payload in payloads)
        assert all(len(client._dumps(payload["d"])) <= 4_000 for payload in payloads)
        assert all(call.kwargs == {} for call in send_json.await_args_list)
        sent = [guild_id for payload in payloads for guild_id in payload["d"]["subscriptions"]]
        assert sent == guild_ids[5:]
        assert payloads[0]["d"]["subscriptions"][guild_ids[5]] == {
            "typing": True,
            "threads": True,
            "activities": True,
            "member_updates": True,
            "thread_member_lists": [],
            "members": [],
            "channels": {},
        }
        assert sleep.await_args_list == [mock.call(0.2)] * len(payloads)
        assert client._subscribed_guild_ids == set(guild_ids)

    @pytest.mark.parametrize(
        ("event", "sent", "subscribed"),
        [("GUILD_CREATE", [["1", "2"], ["2"]], {"1", "2"}), ("GUILD_DELETE", [["1", "2"]], {"1"})],
    )
    async def test__send_guild_subscriptions_when_guild_changes_while_sending(
        self, client, monkeypatch, event, sent, subscribed
    ):
        client._token_type = applications.TokenType.USER
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        batches = []

        async def send_json(_self, payload):
            batches.append(list(payload["d"]["subscriptions"]))
            if len(batches) == 1:
                client._handle_user_dispatch(event, {"id": "2"})

        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(asyncio, "sleep", mock.AsyncMock())

        await client._send_guild_subscriptions()

        assert batches == sent
        assert client._subscribed_guild_ids == subscribed

    async def test__send_guild_subscriptions_resets_failures_after_a_sent_batch(self, client, monkeypatch):
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        reset = ConnectionResetError("reset")
        send_json = mock.AsyncMock(side_effect=[reset, reset, reset, None, reset, None])
        sleep = mock.AsyncMock()
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_MAX_SIZE", 0)
        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(asyncio, "sleep", sleep)

        await client._send_guild_subscriptions()

        assert [list(call.args[0]["d"]["subscriptions"]) for call in send_json.await_args_list] == [
            ["1"],
            ["1"],
            ["1"],
            ["1"],
            ["2"],
            ["2"],
        ]
        assert client._subscribed_guild_ids == {"1", "2"}
        assert sleep.await_args_list == [
            mock.call(1.0),
            mock.call(2.0),
            mock.call(3.0),
            mock.call(0.2),
            mock.call(1.0),
            mock.call(0.2),
        ]

    async def test__send_guild_subscriptions_retries_failed_batch(self, client, monkeypatch):
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        send_json = mock.AsyncMock(side_effect=[ConnectionResetError("reset"), None])
        sleep = mock.AsyncMock()
        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(asyncio, "sleep", sleep)

        await client._send_guild_subscriptions()

        assert send_json.await_count == 2
        assert send_json.await_args_list[0] == send_json.await_args_list[1]
        assert client._subscribed_guild_ids == {"1", "2"}
        assert sleep.await_args_list == [mock.call(1.0), mock.call(0.2)]

    async def test__send_guild_subscriptions_gives_up_after_bounded_retries(self, client, monkeypatch, caplog):
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        send_json = mock.AsyncMock(side_effect=ConnectionResetError("reset"))
        sleep = mock.AsyncMock()
        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(asyncio, "sleep", sleep)

        with caplog.at_level("WARNING", logger=client._logger.name):
            await client._send_guild_subscriptions()

        assert send_json.await_count == 4
        assert sleep.await_count == 3
        assert client._subscribed_guild_ids == set()
        assert "gave up sending guild subscriptions" in caplog.text

    @hikari_test_helpers.timeout()
    async def test__subscribe_guilds_sends_only_what_this_connection_has_not_sent(self, client, monkeypatch):
        client._wanted_guild_ids = dict.fromkeys(("1", "2"))
        client._subscribed_guild_ids = {"1", "2"}
        sent = []

        async def send_json(_self, payload):
            sent.append(list(payload["d"]["subscriptions"]))

        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_INTERVAL", 0)

        async def settle():
            for _ in range(10):
                await asyncio.sleep(0)

        worker = asyncio.create_task(client._subscribe_guilds())
        try:
            await settle()
            assert sent == [["1", "2"]]

            await settle()
            assert sent == [["1", "2"]]

            client._wanted_guild_ids["3"] = None
            client._guild_subscriptions_wakeup.set()
            await settle()
            assert sent == [["1", "2"], ["3"]]
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker

    @hikari_test_helpers.timeout()
    async def test__subscribe_guilds_starts_over_after_giving_up_when_a_guild_arrived(self, client, monkeypatch):
        client._token_type = applications.TokenType.USER
        client._wanted_guild_ids = dict.fromkeys(("1",))
        attempts = []

        async def send_json(_self, payload):
            attempts.append(list(payload["d"]["subscriptions"]))
            if len(attempts) == 1:
                client._handle_user_dispatch("GUILD_CREATE", {"id": "2"})
            if len(attempts) <= 4:
                raise ConnectionResetError("reset")

        monkeypatch.setattr(shard.GatewayShardImpl, "_send_json", send_json)
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_INTERVAL", 0)
        monkeypatch.setattr(shard, "_GUILD_SUBSCRIPTIONS_RETRY_DELAY", 0)

        worker = asyncio.create_task(client._subscribe_guilds())
        try:
            for _ in range(50):
                await asyncio.sleep(0)
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker

        assert attempts == [["1"], ["1", "2"], ["1", "2"], ["1", "2"], ["1", "2"]]
        assert client._subscribed_guild_ids == {"1", "2"}

    async def test__poll_events_on_dispatch_when_RATE_LIMITED(self, client):
        data = {"opcode": 8, "retry_after": 12.5, "meta": {"guild_id": "123123", "nonce": "anonce"}}
        payload = {"op": 0, "t": "RATE_LIMITED", "d": data, "s": 102}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._seq = 1000
        client._event_manager.consume_raw_event = mock.Mock(side_effect=[LookupError])
        client._handshake_event = mock.Mock()

        with pytest.raises(RuntimeError):
            await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        assert client._seq == 102
        client._event_manager.consume_raw_event.assert_called_once_with("RATE_LIMITED", client, data)

    async def test__poll_events_on_heartbeat_ack(self, client):
        payload = {"op": 11}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._heartbeat_latency = 0
        client._last_heartbeat_ack_received = 0
        client._last_heartbeat_sent = 1.5
        client._handshake_event = mock.Mock()

        with mock.patch.object(time, "time", return_value=3):
            with pytest.raises(RuntimeError):
                await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        assert client._last_heartbeat_ack_received == 3
        assert client._heartbeat_latency == 1.5
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_heartbeat(self, client):
        payload = {"op": 1}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._handshake_event = mock.Mock()

        with mock.patch.object(shard.GatewayShardImpl, "_send_heartbeat") as send_heartbeat:
            with pytest.raises(RuntimeError):
                await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        send_heartbeat.assert_awaited_once_with()
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_reconnect(self, client):
        payload = {"op": 7}

        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._handshake_event = mock.Mock()

        await client._poll_events()

        assert client._ws.receive_json.await_count == 1
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_invalid_session_when_can_resume(self, client):
        payload = {"op": 9, "d": True}

        client._seq = 123
        client._session_id = 456
        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._handshake_event = mock.Mock()

        await client._poll_events()

        assert client._ws.receive_json.await_count == 1
        assert client._seq == 123
        assert client._session_id == 456
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_invalid_session_when_cant_resume(self, client):
        payload = {"op": 9, "d": False}

        client._seq = 123
        client._session_id = 456
        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._handshake_event = mock.Mock()

        await client._poll_events()

        assert client._ws.receive_json.await_count == 1
        assert client._seq is None
        assert client._session_id is None
        client._handshake_event.set.assert_not_called()

    async def test__poll_events_on_unknown_op(self, client):
        payload = {"op": 69, "d": "DATA"}

        client._logger = mock.Mock()
        client._ws = mock.Mock(receive_json=mock.AsyncMock(side_effect=[payload, RuntimeError]))
        client._handshake_event = mock.Mock()

        with pytest.raises(RuntimeError):
            await client._poll_events()

        assert client._ws.receive_json.await_count == 2
        client._logger.log.assert_called_once_with(ux.TRACE, "unknown opcode %s received, it will be ignored...", 69)
        client._handshake_event.set.assert_not_called()
