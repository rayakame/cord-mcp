"""Native MCP transports (`stdio`, `streamable-http`, `sse`, and bidirectional stream runner) on `aiohttp.web`."""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import signal
import sys
import urllib.parse
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AsyncExitStack
from typing import Any, cast

import msgspec
from aiohttp import web
from aiohttp.typedefs import Middleware

from cord_mcp.mcp.protocol.server import MCPServer, RequestTracker
from cord_mcp.mcp.protocol.types import INVALID_REQUEST, PARSE_ERROR

__all__ = [
    "create_sse_app",
    "create_streamable_http_app",
    "run_sse_async",
    "run_stdio_async",
    "run_streamable_http_async",
    "serve_streams",
]

_LOCALHOST_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
_STDIO_READ_LIMIT = 16 * 1024 * 1024
_SESSION_HEADER = "Mcp-Session-Id"


def _extract_host_name(raw_host: str) -> str:
    stripped = raw_host.strip().lower()
    if not stripped:
        return ""
    if stripped.startswith("["):
        end = stripped.find("]")
        return stripped[1:end] if end != -1 else stripped
    if stripped.count(":") == 1:
        return stripped.partition(":")[0]
    return stripped


def _make_localhost_guard_middleware() -> Middleware:
    @web.middleware
    async def localhost_guard(
        request: web.Request,
        handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
    ) -> web.StreamResponse:
        host_header = request.headers.get("Host", "")
        if _extract_host_name(host_header) not in _LOCALHOST_HOSTS:
            return web.Response(status=403, text="Forbidden: invalid Host header")

        origin_header = request.headers.get("Origin")
        if origin_header is not None:
            parsed_origin = urllib.parse.urlsplit(origin_header)
            origin_host = (parsed_origin.hostname or "").lower()
            if origin_host not in _LOCALHOST_HOSTS:
                return web.Response(status=403, text="Forbidden: invalid Origin header")

        return await handler(request)

    return localhost_guard


def _make_bearer_auth_middleware(
    expected_token: str,
    *,
    exempt_paths: frozenset[str] = frozenset({"/health"}),
) -> Middleware:
    @web.middleware
    async def bearer_auth(
        request: web.Request,
        handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
    ) -> web.StreamResponse:
        if request.path in exempt_paths:
            return await handler(request)

        auth_header = request.headers.get("Authorization", "")
        scheme, sep, credentials = auth_header.partition(" ")
        if not sep or scheme.lower() != "bearer" or not secrets.compare_digest(credentials.strip(), expected_token):
            return web.Response(
                status=401,
                headers={"WWW-Authenticate": "Bearer"},
                text="Unauthorized: invalid or missing Bearer token",
            )
        return await handler(request)

    return bearer_auth


def _make_health_handler(server: MCPServer[Any]) -> Callable[[web.Request], Awaitable[web.StreamResponse]]:
    payload = msgspec.json.encode(
        {
            "status": "ok",
            "server": server.name,
            "version": server.version,
        }
    )

    async def handle_health(_request: web.Request) -> web.StreamResponse:
        return web.Response(status=200, body=payload, content_type="application/json")

    return handle_health


def _is_notification_or_response_only(decoded: Any) -> bool:
    items: list[Any] = cast("list[Any]", decoded) if isinstance(decoded, list) else [decoded]
    if not items:
        return False
    for raw_item in items:
        if not isinstance(raw_item, Mapping):
            return False
        item = cast("Mapping[str, Any]", raw_item)
        if item.get("jsonrpc") != "2.0":
            return False
        if "method" in item:
            if "id" in item:
                return False
        elif not ("id" in item and ("result" in item or "error" in item)):
            return False
    return True


def _contains_initialize_request(decoded: Any) -> bool:
    items: list[Any] = cast("list[Any]", decoded) if isinstance(decoded, list) else [decoded]
    for raw_item in items:
        if isinstance(raw_item, Mapping):
            item = cast("Mapping[str, Any]", raw_item)
            if item.get("method") == "initialize" and "id" in item:
                return True
    return False


def _encode_simple_error(code: int, message: str) -> bytes:
    return msgspec.json.encode({"jsonrpc": "2.0", "id": None, "error": {"code": code, "message": message}})


# ---------------------------------------------------------------------------
# 1. Bidirectional Stream Runner & Stdio Transport
# ---------------------------------------------------------------------------


async def serve_streams(
    server: MCPServer[Any],
    read_message_bytes: Callable[[], Awaitable[bytes | None]],
    write_message_bytes: Callable[[bytes], Awaitable[None]],
) -> None:
    """Process incoming JSON-RPC payloads concurrently over arbitrary async byte streams."""
    tracker = RequestTracker()
    write_lock = asyncio.Lock()

    async def _handle_one(payload: bytes) -> None:
        response_bytes, _ = await server.process_jsonrpc_bytes(payload, tracker=tracker)
        if response_bytes is not None:
            async with write_lock:
                await write_message_bytes(response_bytes)

    async with AsyncExitStack() as stack:
        if server.lifespan is not None:
            await stack.enter_async_context(server.lifespan(server))

        in_flight_bg: set[asyncio.Task[None]] = set()
        try:
            while True:
                raw = await read_message_bytes()
                if raw is None:
                    break
                stripped = raw.strip()
                if not stripped:
                    continue
                task = asyncio.create_task(_handle_one(stripped))
                in_flight_bg.add(task)
                task.add_done_callback(in_flight_bg.discard)
        finally:
            tracker.cancel_all()
            for task in list(in_flight_bg):
                if not task.done():
                    task.cancel()
            if in_flight_bg:
                await asyncio.gather(*in_flight_bg, return_exceptions=True)


async def run_stdio_async(server: MCPServer[Any]) -> None:
    """Run `server` over `sys.stdin.buffer` / `sys.stdout.buffer` newline-delimited JSON-RPC."""
    loop = asyncio.get_running_loop()
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer

    pipe_transport: asyncio.BaseTransport | None = None
    reader: asyncio.StreamReader | None = asyncio.StreamReader(limit=_STDIO_READ_LIMIT)
    protocol = asyncio.StreamReaderProtocol(reader)
    try:
        pipe_transport, _ = await loop.connect_read_pipe(lambda: protocol, stdin_buf)
    except ValueError, OSError, NotImplementedError:
        reader = None

    async def read_line() -> bytes | None:
        if reader is not None:
            line = await reader.readline()
        else:
            line = await loop.run_in_executor(None, stdin_buf.readline)
        if not line:
            return None
        return line

    def _sync_write(line_bytes: bytes) -> None:
        stdout_buf.write(line_bytes + b"\n")
        stdout_buf.flush()

    async def write_line(payload: bytes) -> None:
        await loop.run_in_executor(None, _sync_write, payload)

    try:
        await serve_streams(server, read_line, write_line)
    finally:
        if pipe_transport is not None:
            pipe_transport.close()


# ---------------------------------------------------------------------------
# 2. Streamable HTTP Transport (`aiohttp.web`)
# ---------------------------------------------------------------------------


class _HttpSession:
    __slots__ = ("session_id", "tracker")

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.tracker = RequestTracker()


def create_streamable_http_app(
    server: MCPServer[Any],
    *,
    path: str = "/mcp",
    host: str = "127.0.0.1",
    auth_token: str | None = None,
) -> web.Application:
    """Build an `aiohttp.web.Application` serving MCP Streamable HTTP at `path`."""
    middlewares: list[Middleware] = []
    if host.strip().lower() in _LOCALHOST_HOSTS:
        middlewares.append(_make_localhost_guard_middleware())
    if auth_token:
        middlewares.append(_make_bearer_auth_middleware(auth_token))

    app = web.Application(middlewares=middlewares, client_max_size=16 * 1024 * 1024)
    sessions: dict[str, _HttpSession] = {}
    stateless_tracker = RequestTracker()
    shutdown_event = asyncio.Event()

    async def _lifespan_ctx(_app: web.Application) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if server.lifespan is not None:
                await stack.enter_async_context(server.lifespan(server))
            yield

    async def _on_shutdown(_app: web.Application) -> None:
        shutdown_event.set()
        stateless_tracker.cancel_all()
        for sess in list(sessions.values()):
            sess.tracker.cancel_all()
        sessions.clear()

    app.cleanup_ctx.append(_lifespan_ctx)
    app.on_shutdown.append(_on_shutdown)

    async def handle_post(request: web.Request) -> web.StreamResponse:
        raw_body = await request.read()
        try:
            decoded = msgspec.json.decode(raw_body)
        except msgspec.DecodeError as exc:
            return web.Response(
                status=400,
                body=_encode_simple_error(PARSE_ERROR, f"Parse error: {exc}"),
                content_type="application/json",
            )

        if not isinstance(decoded, Mapping | list) or (isinstance(decoded, list) and not decoded):
            return web.Response(
                status=400,
                body=_encode_simple_error(INVALID_REQUEST, "Invalid Request"),
                content_type="application/json",
            )

        incoming_session_id = request.headers.get(_SESSION_HEADER)
        if _contains_initialize_request(decoded):
            session_id = secrets.token_hex(16)
            session = _HttpSession(session_id)
            sessions[session_id] = session
            tracker = session.tracker
            resp_headers: dict[str, str] | None = {_SESSION_HEADER: session_id}
        elif incoming_session_id is not None:
            existing = sessions.get(incoming_session_id)
            if existing is None:
                return web.Response(status=404, text="Session not found")
            tracker = existing.tracker
            resp_headers = {_SESSION_HEADER: incoming_session_id}
        else:
            tracker = stateless_tracker
            resp_headers = None

        if _is_notification_or_response_only(decoded):
            await server.process_jsonrpc_bytes(raw_body, tracker=tracker)
            return web.Response(status=202, headers=resp_headers)

        response_bytes, peer_cancelled = await server.process_jsonrpc_bytes(raw_body, tracker=tracker)
        if peer_cancelled or response_bytes is None:
            return web.Response(status=204, headers=resp_headers)

        return web.Response(
            status=200,
            body=response_bytes,
            content_type="application/json",
            headers=resp_headers,
        )

    async def handle_get(request: web.Request) -> web.StreamResponse:
        accept = request.headers.get("Accept", "")
        if "text/event-stream" not in accept.lower():
            return web.Response(
                status=405,
                headers={"Allow": "GET, POST, DELETE"},
                text="Method Not Allowed: Accept must include text/event-stream",
            )

        incoming_session_id = request.headers.get(_SESSION_HEADER)
        if incoming_session_id is not None and incoming_session_id not in sessions:
            return web.Response(status=404, text="Session not found")

        stream = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                **({_SESSION_HEADER: incoming_session_id} if incoming_session_id is not None else {}),
            },
        )
        await stream.prepare(request)
        with contextlib.suppress(ConnectionError, asyncio.CancelledError):
            await stream.write(b": connected\n\n")
            await shutdown_event.wait()
        return stream

    async def handle_delete(request: web.Request) -> web.StreamResponse:
        incoming_session_id = request.headers.get(_SESSION_HEADER)
        if not incoming_session_id or incoming_session_id not in sessions:
            return web.Response(status=404, text="Session not found")
        removed = sessions.pop(incoming_session_id)
        removed.tracker.cancel_all()
        return web.Response(status=200, text="OK")

    app.router.add_post(path, handle_post)
    app.router.add_get(path, handle_get)
    app.router.add_delete(path, handle_delete)
    if path != "/health":
        app.router.add_get("/health", _make_health_handler(server))
    return app


async def _serve_aiohttp_app(app: web.Application, *, host: str, port: int) -> None:
    runner = web.AppRunner(app, handle_signals=False, access_log=None)
    await runner.setup()
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, stop_event.set)
    try:
        site = web.TCPSite(runner, host=host, port=port)
        await site.start()
        await stop_event.wait()
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError, RuntimeError):
                loop.remove_signal_handler(sig)
        await runner.cleanup()


async def run_streamable_http_async(
    server: MCPServer[Any],
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    path: str = "/mcp",
    auth_token: str | None = None,
) -> None:
    """Run `server` over `aiohttp.web` Streamable HTTP until cancelled or signalled."""
    app = create_streamable_http_app(server, path=path, host=host, auth_token=auth_token)
    await _serve_aiohttp_app(app, host=host, port=port)


# ---------------------------------------------------------------------------
# 3. Legacy HTTP + SSE Transport (`aiohttp.web`)
# ---------------------------------------------------------------------------


class _SseSession:
    __slots__ = ("bg_tasks", "queue", "session_id", "tracker")

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.tracker = RequestTracker()
        self.bg_tasks: set[asyncio.Task[None]] = set()

    def close(self) -> None:
        self.tracker.cancel_all()
        for task in list(self.bg_tasks):
            if not task.done():
                task.cancel()
        self.bg_tasks.clear()
        self.queue.put_nowait(None)


def create_sse_app(
    server: MCPServer[Any],
    *,
    sse_path: str = "/sse",
    message_path: str = "/messages/",
    host: str = "127.0.0.1",
    auth_token: str | None = None,
) -> web.Application:
    """Build an `aiohttp.web.Application` serving MCP HTTP + SSE at `sse_path` and `message_path`."""
    middlewares: list[Middleware] = []
    if host.strip().lower() in _LOCALHOST_HOSTS:
        middlewares.append(_make_localhost_guard_middleware())
    if auth_token:
        middlewares.append(_make_bearer_auth_middleware(auth_token))

    app = web.Application(middlewares=middlewares, client_max_size=16 * 1024 * 1024)
    sessions: dict[str, _SseSession] = {}

    async def _lifespan_ctx(_app: web.Application) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            if server.lifespan is not None:
                await stack.enter_async_context(server.lifespan(server))
            yield

    async def _on_shutdown(_app: web.Application) -> None:
        for sess in list(sessions.values()):
            sess.close()
        sessions.clear()

    app.cleanup_ctx.append(_lifespan_ctx)
    app.on_shutdown.append(_on_shutdown)

    async def handle_sse_get(request: web.Request) -> web.StreamResponse:
        session_id = secrets.token_hex(16)
        session = _SseSession(session_id)
        sessions[session_id] = session

        stream = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
        await stream.prepare(request)

        endpoint_uri = f"{message_path}?session_id={session_id}"
        try:
            await stream.write(f"event: endpoint\ndata: {endpoint_uri}\n\n".encode())
            while True:
                payload = await session.queue.get()
                if payload is None:
                    break
                await stream.write(b"event: message\ndata: " + payload + b"\n\n")
        except ConnectionError, asyncio.CancelledError:
            pass
        finally:
            removed = sessions.pop(session_id, None)
            if removed is not None:
                removed.close()
        return stream

    async def handle_message_post(request: web.Request) -> web.StreamResponse:
        session_id = request.query.get("session_id") or request.query.get("sessionId")
        if not session_id:
            return web.Response(status=400, text="Missing session_id query parameter")

        session = sessions.get(session_id)
        if session is None:
            return web.Response(status=404, text="Session not found")

        raw_body = await request.read()

        async def _dispatch_to_queue() -> None:
            response_bytes, _ = await server.process_jsonrpc_bytes(raw_body, tracker=session.tracker)
            if response_bytes is not None and session_id in sessions:
                await session.queue.put(response_bytes)

        task = asyncio.create_task(_dispatch_to_queue())
        session.bg_tasks.add(task)
        task.add_done_callback(session.bg_tasks.discard)
        return web.Response(status=202, body=b"Accepted", content_type="text/plain")

    app.router.add_get(sse_path, handle_sse_get)
    normalized_msg_path = message_path.rstrip("/") or "/messages"
    app.router.add_post(normalized_msg_path, handle_message_post)
    app.router.add_post(f"{normalized_msg_path}/", handle_message_post)
    if sse_path != "/health" and normalized_msg_path != "/health":
        app.router.add_get("/health", _make_health_handler(server))
    return app


async def run_sse_async(
    server: MCPServer[Any],
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    sse_path: str = "/sse",
    message_path: str = "/messages/",
    auth_token: str | None = None,
) -> None:
    """Run `server` over `aiohttp.web` HTTP + SSE until cancelled or signalled."""
    app = create_sse_app(
        server,
        sse_path=sse_path,
        message_path=message_path,
        host=host,
        auth_token=auth_token,
    )
    await _serve_aiohttp_app(app, host=host, port=port)
