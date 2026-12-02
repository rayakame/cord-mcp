"""End-to-end protocol, wire-serialization, cancellation, and live HTTP/SSE transport tests for `cord_mcp.mcp.protocol`."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import socket
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiohttp
import aiohttp.client_proto
import msgspec
import pytest
from aiohttp import web

from cord_mcp.mcp.protocol import (
    LATEST_PROTOCOL_VERSION,
    AssistantMessage,
    CallToolResult,
    MCPError,
    MCPServer,
    PromptArgument,
    PromptInfo,
    PromptMessageContent,
    ResourceError,
    ResourceInfo,
    ResourceNotFoundError,
    ResourceTemplateInfo,
    TextContent,
    TextResourceContents,
    ToolAnnotations,
    ToolError,
    ToolInfo,
    UserMessage,
    compile_signature,
    create_sse_app,
    create_streamable_http_app,
)
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.engine import CordMCPEngine
from tests.mcp.conftest import CH_TEXT_ID, GUILD_ID, MCPTestClient, call_tool_json, open_native_mcp_client

FORBIDDEN_RUNTIME_PACKAGES: frozenset[str] = frozenset(
    {
        "orjson",
        "ciso8601",
        "mcp",
        "mcp_types",
        "pydantic",
        "starlette",
        "sse_starlette",
        "uvicorn",
        "anyio",
        "httpx2",
    }
)
FORBIDDEN_AST_PACKAGES: frozenset[str] = FORBIDDEN_RUNTIME_PACKAGES | {"attrs", "attr"}


class _SocketPairConnector(aiohttp.BaseConnector):
    """In-kernel `socket.socketpair()` `aiohttp` connector for network-restricted sandboxes."""

    def __init__(self, server: web.Server[Any]) -> None:
        super().__init__()
        self._server = server

    async def _create_connection(
        self,
        req: aiohttp.ClientRequest,
        traces: list[Any],
        timeout: aiohttp.ClientTimeout,  # noqa: ASYNC109
    ) -> aiohttp.client_proto.ResponseHandler:
        _ = (req, traces, timeout)
        loop = asyncio.get_running_loop()
        s_client, s_server = socket.socketpair()
        s_client.setblocking(False)
        s_server.setblocking(False)
        await loop.create_connection(self._server, sock=s_server)
        _, proto = await loop.create_connection(
            lambda: aiohttp.client_proto.ResponseHandler(loop),
            sock=s_client,
        )
        return proto


def _can_connect_loopback_tcp() -> bool:
    """Return `True` when the OS/sandbox permits outbound loopback `AF_INET` `connect()`."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        try:
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            port = int(srv.getsockname()[1])
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as cli:
                cli.connect(("127.0.0.1", port))
            return True
        except OSError:
            return False


@asynccontextmanager
async def _run_live_app(
    app: web.Application,
) -> AsyncGenerator[tuple[int, Callable[..., aiohttp.ClientSession]]]:
    """Start `app` via `aiohttp.web.AppRunner`.

    Uses loopback TCP when permitted by the OS, falling back to a real kernel
    `socket.socketpair()` HTTP/1.1 connection in network-restricted sandboxes.
    """
    use_tcp = _can_connect_loopback_tcp()
    runner = web.AppRunner(app, handle_signals=False, access_log=None)
    await runner.setup()
    try:
        if use_tcp:
            site = web.TCPSite(runner, host="127.0.0.1", port=0)
            await site.start()
            assert site._server is not None
            sockets = getattr(site._server, "sockets", None)
            assert sockets
            port = int(sockets[0].getsockname()[1])
        else:
            port = 18080

        def make_http_client(headers: dict[str, str] | None = None) -> aiohttp.ClientSession:
            timeout = aiohttp.ClientTimeout(total=10.0, sock_read=60.0)
            if not use_tcp:
                assert runner.server is not None
                connector: aiohttp.BaseConnector = _SocketPairConnector(runner.server)
                return aiohttp.ClientSession(connector=connector, headers=headers, timeout=timeout)
            return aiohttp.ClientSession(headers=headers, timeout=timeout)

        yield port, make_http_client
    finally:
        await runner.cleanup()


@asynccontextmanager
async def _open_streamable_http_mcp_client(
    http: aiohttp.ClientSession, endpoint_url: str, *, mode: str = "auto"
) -> AsyncGenerator[tuple[MCPTestClient, dict[str, str | None]]]:
    """Connect `MCPTestClient` to a live `streamable-http` HTTP/1.1 endpoint."""
    inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
    state: dict[str, str | None] = {"session_id": None}

    async def send_bytes(payload: bytes) -> None:
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if state["session_id"]:
            headers["Mcp-Session-Id"] = state["session_id"]
        async with http.post(endpoint_url, data=payload, headers=headers) as resp:
            if sid := resp.headers.get("Mcp-Session-Id"):
                state["session_id"] = sid
            body = await resp.read()
            if resp.status == 200 and body:
                await inbox.put(body)

    client = MCPTestClient(send_bytes, inbox.get)
    client.start_reader()
    try:
        await client.initialize(probe_discover=(mode == "auto"))
        yield client, state
    finally:
        if state["session_id"]:
            async with http.delete(endpoint_url, headers={"Mcp-Session-Id": state["session_id"]}) as del_resp:
                assert del_resp.status == 200
        await inbox.put(None)
        await client.stop_reader()


@asynccontextmanager
async def _open_sse_mcp_client(
    http: aiohttp.ClientSession, base_url: str, sse_url: str
) -> AsyncGenerator[tuple[MCPTestClient, str]]:
    """Connect `MCPTestClient` to a live MCP EventSource (`GET /sse` + `POST /messages/`) server."""
    inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
    endpoint_ready: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    async def _sse_reader() -> None:
        async with http.get(sse_url, headers={"Accept": "text/event-stream"}) as resp:
            assert resp.status == 200
            event_type = "message"
            data_lines: list[str] = []
            async for raw_line in resp.content:
                line = raw_line.decode("utf-8").rstrip("\r\n")
                if not line:
                    if data_lines:
                        data = "\n".join(data_lines)
                        if event_type == "endpoint" and not endpoint_ready.done():
                            endpoint_ready.set_result(data)
                        elif event_type == "message":
                            await inbox.put(data.encode("utf-8"))
                    event_type = "message"
                    data_lines = []
                elif line.startswith("event:"):
                    event_type = line.removeprefix("event:").strip()
                elif line.startswith("data:"):
                    data_lines.append(line.removeprefix("data:").lstrip(" "))

    sse_task = asyncio.create_task(_sse_reader())
    rel_endpoint = await asyncio.wait_for(endpoint_ready, timeout=5.0)
    post_url = f"{base_url}{rel_endpoint}" if rel_endpoint.startswith("/") else rel_endpoint

    async def send_bytes(payload: bytes) -> None:
        async with http.post(post_url, data=payload, headers={"Content-Type": "application/json"}) as resp:
            assert resp.status in (200, 202)

    client = MCPTestClient(send_bytes, inbox.get)
    client.start_reader()
    try:
        await client.initialize()
        yield client, rel_endpoint
    finally:
        sse_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sse_task
        await inbox.put(None)
        await client.stop_reader()


# ---------------------------------------------------------------------------
# 1. Zero-Bloat Dependency Isolation & Wire Round-Trip Tests
# ---------------------------------------------------------------------------


def test_zero_forbidden_imports_in_cord_mcp_ast_and_runtime() -> None:
    """Verify `cord_mcp/` has ZERO static or runtime imports of `attrs`, `orjson`, `mcp`, `pydantic`, etc."""
    pkg_root = Path(__file__).resolve().parents[2] / "cord_mcp"
    py_files = sorted(pkg_root.rglob("*.py"))
    assert len(py_files) >= 20

    offenders: list[str] = []
    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in FORBIDDEN_AST_PACKAGES:
                        offenders.append(f"{py_file}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top in FORBIDDEN_AST_PACKAGES:
                    offenders.append(f"{py_file}:{node.lineno}: from {node.module} import ...")

    assert offenders == []

    probe_code = (
        "import json, sys; "
        "import cord_mcp, cord_mcp.cli, cord_mcp.discord, cord_mcp.mcp, cord_mcp.mcp.protocol; "
        "loaded = sorted({m.split('.', 1)[0] for m in sys.modules}); "
        "print(json.dumps(loaded))"
    )
    proc = subprocess.run([sys.executable, "-c", probe_code], check=True, capture_output=True, text=True)
    loaded_top_levels = set(json.loads(proc.stdout))
    assert loaded_top_levels.isdisjoint(FORBIDDEN_RUNTIME_PACKAGES), (
        f"Forbidden runtime modules loaded: {loaded_top_levels & FORBIDDEN_RUNTIME_PACKAGES}"
    )


async def test_wire_models_and_all_77_tool_schemas_conformance(engine: CordMCPEngine) -> None:
    """Verify every `msgspec.Struct` wire payload matches exact MCP 2025-11-25 camelCase wire format."""
    tc_raw = msgspec.json.decode(msgspec.json.encode(TextContent(text="hello")))
    assert tc_raw == {"text": "hello", "type": "text"}

    ctr_raw = msgspec.json.decode(msgspec.json.encode(CallToolResult(content=[TextContent(text="ok")])))
    assert ctr_raw == {"content": [{"text": "ok", "type": "text"}], "isError": False}

    pmc_raw = msgspec.json.decode(msgspec.json.encode(PromptMessageContent(text="prompt body")))
    assert pmc_raw == {"text": "prompt body", "type": "text"}
    um_raw = msgspec.json.decode(msgspec.json.encode(UserMessage("hi")))
    am_raw = msgspec.json.decode(msgspec.json.encode(AssistantMessage("hello")))
    assert um_raw == {"role": "user", "content": {"text": "hi", "type": "text"}}
    assert am_raw == {"role": "assistant", "content": {"text": "hello", "type": "text"}}

    res_raw = msgspec.json.decode(
        msgspec.json.encode(ResourceInfo(uri="discord://status", name="status", mime_type="application/json"))
    )
    assert res_raw == {"uri": "discord://status", "name": "status", "mimeType": "application/json"}

    tmpl_raw = msgspec.json.decode(
        msgspec.json.encode(
            ResourceTemplateInfo(
                uri_template="discord://guilds/{guild_id}/channels",
                name="channels",
                mime_type="application/json",
            )
        )
    )
    assert tmpl_raw == {
        "uriTemplate": "discord://guilds/{guild_id}/channels",
        "name": "channels",
        "mimeType": "application/json",
    }

    trc_raw = msgspec.json.decode(
        msgspec.json.encode(TextResourceContents(uri="discord://status", text="{}", mime_type="application/json"))
    )
    assert trc_raw == {"uri": "discord://status", "text": "{}", "mimeType": "application/json"}

    prompt_raw = msgspec.json.decode(
        msgspec.json.encode(
            PromptInfo(
                name="demo",
                description="Demo prompt",
                arguments=[PromptArgument(name="guild_id", required=True)],
            )
        )
    )
    assert prompt_raw == {
        "name": "demo",
        "description": "Demo prompt",
        "arguments": [{"name": "guild_id", "required": True}],
    }

    tool_raw = msgspec.json.decode(
        msgspec.json.encode(
            ToolInfo(
                name="demo_tool",
                description="",
                input_schema={"type": "object", "properties": {}},
                annotations=ToolAnnotations(read_only_hint=True),
            )
        )
    )
    assert tool_raw == {
        "name": "demo_tool",
        "description": "",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    }

    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)
    tools = await server.list_tools()
    assert len(tools) == 77
    for tool_info in tools:
        encoded = msgspec.json.decode(msgspec.json.encode(tool_info))
        assert isinstance(encoded["name"], str) and encoded["name"]
        assert encoded["inputSchema"]["type"] == "object"
        assert isinstance(encoded["inputSchema"]["properties"], dict)
        roundtripped = msgspec.convert(encoded, ToolInfo)
        assert roundtripped.name == tool_info.name

    def _sample_mentions(
        channel_id: str,
        allow_user_mentions: bool | list[str] | None = None,
        count: int = 10,
    ) -> None:
        _ = (channel_id, allow_user_mentions, count)

    sig = compile_signature(_sample_mentions)
    assert sig.bind_arguments({"channel_id": "1", "allow_user_mentions": True})["allow_user_mentions"] is True
    assert sig.bind_arguments({"channel_id": "1", "allow_user_mentions": False})["allow_user_mentions"] is False
    assert sig.bind_arguments({"channel_id": "1", "allow_user_mentions": ["42"]})["allow_user_mentions"] == ["42"]
    assert sig.bind_arguments({"channel_id": "1", "count": "25"})["count"] == 25
    with pytest.raises(msgspec.ValidationError):
        sig.bind_arguments({"channel_id": "1", "count": "not-an-int"})


# ---------------------------------------------------------------------------
# 2. Live `streamable-http` HTTP/1.1 Transport + DNS Rebinding Protection
# ---------------------------------------------------------------------------


async def test_live_streamable_http_transport_and_dns_rebinding_guard(engine: CordMCPEngine) -> None:
    """Drive `create_streamable_http_app` over live `aiohttp.web.AppRunner` kernel sockets."""
    lifespan_entered = 0
    lifespan_exited = 0

    @asynccontextmanager
    async def _tracked_lifespan(_srv: MCPServer[Any]) -> AsyncGenerator[None]:
        nonlocal lifespan_entered, lifespan_exited
        lifespan_entered += 1
        try:
            yield
        finally:
            lifespan_exited += 1

    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)
    server.lifespan = _tracked_lifespan  # type: ignore[assignment]

    app = create_streamable_http_app(server, path="/mcp", host="127.0.0.1")
    async with _run_live_app(app) as (port, make_http_client):
        assert lifespan_entered == 1
        endpoint_url = f"http://127.0.0.1:{port}/mcp"

        # 1. Full client handshake (including `server/discover` probe fallback), tools, resources, prompts, session DELETE
        async with make_http_client() as hc_auto:
            async with _open_streamable_http_mcp_client(hc_auto, endpoint_url, mode="auto") as (auto_client, state):
                assert state["session_id"]
                assert auto_client.init_result is not None
                assert auto_client.init_result.protocol_version == LATEST_PROTOCOL_VERSION
                assert auto_client.init_result.server_info.name == "cord-mcp"
                assert await auto_client.send_ping() == {}

                tools_res = await auto_client.list_tools()
                assert len(tools_res.tools) == 77

                status = await call_tool_json(auto_client, "get_bot_status")
                assert status["mode"] == "rest"

                bad_call = await auto_client.call_tool(
                    "read_channel_messages",
                    {"channel_id": str(CH_TEXT_ID), "limit": "bad"},
                )
                assert bad_call.is_error is True
                assert bad_call.content[0].text.startswith("Error executing tool read_channel_messages:")

                res_status = await auto_client.read_resource("discord://status")
                assert json.loads(res_status.contents[0].text)["mode"] == "rest"

                encoded_gid = f"%31{str(GUILD_ID)[1:]}"
                res_overview = await auto_client.read_resource(f"discord://guilds/{encoded_gid}/overview")
                assert json.loads(res_overview.contents[0].text)["guild"]["id"] == str(GUILD_ID)

                prompt_res = await auto_client.get_prompt(
                    "draft_rich_announcement",
                    {"channel_id": str(CH_TEXT_ID), "topic": "Native MCP", "use_components_v2": "true"},
                )
                assert "Components V2" in prompt_res.messages[0].content.text

        # 2. DNS-rebinding protection (403 on spoofed Host / Origin), 405 on plain GET, 404 on unknown session
        async with make_http_client() as http:
            async with http.post(
                endpoint_url,
                headers={"Host": "evil.com", "Content-Type": "application/json"},
                data=b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
            ) as resp_host:
                assert resp_host.status == 403

            async with http.post(
                endpoint_url,
                headers={"Origin": "http://evil.com", "Content-Type": "application/json"},
                data=b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
            ) as resp_origin:
                assert resp_origin.status == 403

            async with http.post(
                endpoint_url,
                headers={"Origin": f"http://localhost:{port}", "Content-Type": "application/json"},
                data=b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
            ) as resp_ok_origin:
                assert resp_ok_origin.status == 200

            async with http.get(endpoint_url, headers={"Accept": "application/json"}) as resp_405:
                assert resp_405.status == 405

            async with http.post(
                endpoint_url,
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            ) as resp_init:
                assert resp_init.status == 200
                sid = resp_init.headers.get("Mcp-Session-Id")
                assert sid

            async with http.post(
                endpoint_url,
                headers={"Mcp-Session-Id": sid},
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            ) as resp_notif:
                assert resp_notif.status == 202

            async with http.post(
                endpoint_url,
                headers={"Mcp-Session-Id": sid},
                json=[
                    {"jsonrpc": "2.0", "id": 10, "method": "ping"},
                    {"jsonrpc": "2.0", "id": 11, "method": "ping"},
                ],
            ) as resp_batch:
                assert resp_batch.status == 200
                batch_data = await resp_batch.json()
                assert len(batch_data) == 2

            async with http.delete(endpoint_url, headers={"Mcp-Session-Id": sid}) as resp_del:
                assert resp_del.status == 200

            async with http.post(
                endpoint_url,
                headers={"Mcp-Session-Id": sid},
                json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
            ) as resp_after_del:
                assert resp_after_del.status == 404

    assert lifespan_exited == 1


# ---------------------------------------------------------------------------
# 3. Live `sse` HTTP/1.1 + EventSource Transport
# ---------------------------------------------------------------------------


async def test_live_sse_transport(engine: CordMCPEngine) -> None:
    """Drive `create_sse_app` over live `aiohttp.web.AppRunner` sockets and SSE EventSource streams."""
    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)
    app = create_sse_app(server, sse_path="/sse", message_path="/messages/", host="127.0.0.1")

    async with _run_live_app(app) as (port, make_http_client):
        base_url = f"http://127.0.0.1:{port}"
        sse_url = f"{base_url}/sse"

        async with make_http_client() as http:
            async with _open_sse_mcp_client(http, base_url, sse_url) as (session, rel_endpoint):
                assert "session_id=" in rel_endpoint
                assert session.init_result is not None
                assert session.init_result.server_info.name == "cord-mcp"

                tools_res = await session.list_tools()
                assert len(tools_res.tools) == 77

                call_res = await session.call_tool("get_bot_status", {})
                assert not call_res.is_error
                parsed = json.loads(call_res.content[0].text)
                assert parsed["mode"] == "rest"

            async with http.post(f"{base_url}/messages", data=b"{}") as r_400:
                assert r_400.status == 400
            async with http.post(f"{base_url}/messages/?session_id=nonexistent", data=b"{}") as r_404:
                assert r_404.status == 404
            async with http.get(sse_url, headers={"Host": "evil.example"}) as r_403:
                assert r_403.status == 403
            async with http.get(f"{base_url}/health") as r_health:
                assert r_health.status == 200
                health_json = await r_health.json()
                assert health_json["status"] == "ok"


async def test_bearer_auth_and_health_on_streamable_http_and_sse(engine: CordMCPEngine) -> None:
    """Verify `CORD_MCP_HTTP_BEARER_TOKEN` protects `/mcp` and `/sse` while keeping `/health` open."""
    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)

    # 1. Streamable HTTP bound on 0.0.0.0 (Docker daemon mode) with Bearer auth
    http_app = create_streamable_http_app(server, path="/mcp", host="0.0.0.0", auth_token="docker-secret-token")
    async with _run_live_app(http_app) as (port, make_http_client):
        base_url = f"http://127.0.0.1:{port}"
        endpoint_url = f"{base_url}/mcp"

        async with make_http_client() as unauth_http:
            # /health stays unauthenticated for container HEALTHCHECK probes
            async with unauth_http.get(f"{base_url}/health") as health_resp:
                assert health_resp.status == 200
                assert (await health_resp.json())["status"] == "ok"

            # Missing header -> 401
            async with unauth_http.post(
                endpoint_url,
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            ) as r_missing:
                assert r_missing.status == 401
                assert r_missing.headers.get("WWW-Authenticate") == "Bearer"

            # Wrong scheme or wrong token -> 401
            async with unauth_http.post(
                endpoint_url,
                headers={"Authorization": "Basic ZG9ja2VyLXNlY3JldC10b2tlbg=="},
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            ) as r_scheme:
                assert r_scheme.status == 401

            async with unauth_http.post(
                endpoint_url,
                headers={"Authorization": "Bearer wrong-token"},
                json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            ) as r_wrong:
                assert r_wrong.status == 401

        # Valid Bearer header -> full MCP session succeeds even with custom Host header on 0.0.0.0
        async with make_http_client(
            headers={"Authorization": "bearer docker-secret-token", "Host": "cord-mcp.internal:8000"}
        ) as auth_http:
            async with _open_streamable_http_mcp_client(auth_http, endpoint_url) as (session, state):
                assert state["session_id"] is not None
                tools_res = await session.list_tools()
                assert len(tools_res.tools) == 77

    # 2. SSE bound on 0.0.0.0 with Bearer auth
    sse_app = create_sse_app(
        server, sse_path="/sse", message_path="/messages/", host="0.0.0.0", auth_token="sse-secret-token"
    )
    async with _run_live_app(sse_app) as (port, make_http_client):
        base_url = f"http://127.0.0.1:{port}"
        sse_url = f"{base_url}/sse"

        async with make_http_client() as unauth_http:
            async with unauth_http.get(f"{base_url}/health") as health_resp:
                assert health_resp.status == 200
            async with unauth_http.get(sse_url, headers={"Accept": "text/event-stream"}) as r_unauth_sse:
                assert r_unauth_sse.status == 401

        async with make_http_client(headers={"Authorization": "Bearer sse-secret-token"}) as auth_http:
            async with _open_sse_mcp_client(auth_http, base_url, sse_url) as (session, _):
                status_data = await call_tool_json(session, "get_bot_status", {})
                assert status_data["mode"] == "rest"


# ---------------------------------------------------------------------------
# 4. In-Flight Request Cancellation (`notifications/cancelled`) & Custom Server Features
# ---------------------------------------------------------------------------


async def test_request_cancellation_and_custom_decorators() -> None:
    """Verify `notifications/cancelled` cancels slow in-flight tool tasks without breaking the session."""
    server: MCPServer[None] = MCPServer(name="cancel-test-server", version="1.0.0")
    started = asyncio.Event()
    cancelled = asyncio.Event()

    @server.tool
    async def slow_operation(label: str = "work") -> str:
        _ = label
        started.set()
        try:
            await asyncio.Future[None]()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return "unreachable"

    @server.tool(name="echo_sync")
    def echo_sync(text: str) -> str:
        return f"echo:{text}"

    @server.tool
    def failing_tool() -> str:
        msg = "deliberate tool failure"
        raise ToolError(msg)

    @server.resource("custom://missing")
    def missing_res() -> str:
        msg = "item 404"
        raise ResourceNotFoundError(msg)

    @server.resource("custom://broken")
    def broken_res() -> str:
        msg = "storage offline"
        raise ResourceError(msg)

    async with open_native_mcp_client(server, mode="legacy") as client:

        async def _invoke_and_timeout() -> None:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(0.15):
                    await client.call_tool("slow_operation", {"label": "hang"})

        caller = asyncio.create_task(_invoke_and_timeout())
        await asyncio.wait_for(started.wait(), timeout=2.0)
        await caller
        await asyncio.wait_for(cancelled.wait(), timeout=2.0)
        assert cancelled.is_set()

        echo_res = await client.call_tool("echo_sync", {"text": "alive"})
        assert not echo_res.is_error
        assert echo_res.content[0].text == "echo:alive"

        fail_res = await client.call_tool("failing_tool", {})
        assert fail_res.is_error is True
        assert "Error executing tool failing_tool: deliberate tool failure" in fail_res.content[0].text

        with pytest.raises(MCPError, match="item 404"):
            await client.read_resource("custom://missing")

        with pytest.raises(MCPError, match="storage offline"):
            await client.read_resource("custom://broken")

        with pytest.raises(MCPError, match="Unknown resource"):
            await client.read_resource("custom://does-not-exist")

    # Also verify explicit `notifications/cancelled` over Streamable HTTP cancels an in-flight POST!
    started.clear()
    cancelled.clear()
    app = create_streamable_http_app(server, path="/mcp", host="127.0.0.1")
    async with _run_live_app(app) as (port, make_http_client):
        url = f"http://127.0.0.1:{port}/mcp"
        async with make_http_client() as http:
            async with http.post(
                url,
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            ) as init_resp:
                sid = init_resp.headers["Mcp-Session-Id"]

            async def _slow_post() -> int:
                async with http.post(
                    url,
                    headers={"Mcp-Session-Id": sid},
                    json={
                        "jsonrpc": "2.0",
                        "id": "req-slow-42",
                        "method": "tools/call",
                        "params": {"name": "slow_operation", "arguments": {}},
                    },
                ) as resp:
                    return resp.status

            post_task = asyncio.create_task(_slow_post())
            await asyncio.wait_for(started.wait(), timeout=2.0)

            async with http.post(
                url,
                headers={"Mcp-Session-Id": sid},
                json={
                    "jsonrpc": "2.0",
                    "method": "notifications/cancelled",
                    "params": {"requestId": "req-slow-42", "reason": "user cancelled"},
                },
            ) as cancel_resp:
                assert cancel_resp.status == 202

            await asyncio.wait_for(cancelled.wait(), timeout=2.0)
            status_code = await asyncio.wait_for(post_task, timeout=2.0)
            assert status_code == 204
            async with http.delete(url, headers={"Mcp-Session-Id": sid}) as del_resp:
                assert del_resp.status == 200
