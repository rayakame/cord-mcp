"""Native `msgspec`-backed `MCPServer` implementation and JSON-RPC 2.0 request dispatcher."""

from __future__ import annotations

import asyncio
import inspect
import json
import re
import urllib.parse
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, cast, overload

import msgspec

from cord_mcp.mcp.protocol.schema import CompiledSignature, compile_signature
from cord_mcp.mcp.protocol.types import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    LATEST_PROTOCOL_VERSION,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    RESOURCE_NOT_FOUND,
    SUPPORTED_PROTOCOL_VERSIONS,
    CallToolResult,
    MCPError,
    Message,
    PromptInfo,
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
)

__all__ = ["MCPServer", "RequestTracker"]

_TEMPLATE_PARAM_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

type RequestKey = tuple[type[Any], str | int]


def make_request_key(request_id: Any) -> RequestKey | None:
    """Create a type-preserving dictionary key for JSON-RPC request IDs (`1` != `'1'`, rejecting `bool`)."""
    if isinstance(request_id, bool):
        return None
    if isinstance(request_id, str | int):
        return (type(request_id), request_id)
    return None


class _CancelledSentinel:
    __slots__ = ()


_CANCELLED = _CancelledSentinel()


class RequestTracker:
    """Slotted tracker for in-flight JSON-RPC requests supporting `notifications/cancelled`."""

    __slots__ = ("_cancelled", "_tasks")

    def __init__(self) -> None:
        self._tasks: dict[RequestKey, asyncio.Task[Any]] = {}
        self._cancelled: set[RequestKey] = set()

    def register(self, key: RequestKey, task: asyncio.Task[Any]) -> None:
        self._tasks[key] = task

    def unregister(self, key: RequestKey, task: asyncio.Task[Any]) -> None:
        if self._tasks.get(key) is task:
            del self._tasks[key]
        self._cancelled.discard(key)

    def cancel(self, request_id: Any) -> bool:
        key = make_request_key(request_id)
        if key is None:
            return False
        task = self._tasks.get(key)
        if task is not None and not task.done():
            self._cancelled.add(key)
            task.cancel()
            return True
        return False

    def consume_peer_cancel(self, key: RequestKey, task: asyncio.Task[Any] | None) -> bool:
        if key in self._cancelled:
            self._cancelled.discard(key)
            if task is not None:
                task.uncancel()
            return True
        return False

    def cancel_all(self) -> None:
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        self._tasks.clear()
        self._cancelled.clear()


class _RegisteredTool:
    __slots__ = ("fn", "info", "signature")

    def __init__(self, *, fn: Callable[..., Any], info: ToolInfo, signature: CompiledSignature) -> None:
        self.fn = fn
        self.info = info
        self.signature = signature


class _RegisteredResource:
    __slots__ = ("fn", "info")

    def __init__(self, *, fn: Callable[..., Any], info: ResourceInfo) -> None:
        self.fn = fn
        self.info = info


class _RegisteredResourceTemplate:
    __slots__ = ("fn", "info", "pattern", "signature")

    def __init__(
        self,
        *,
        fn: Callable[..., Any],
        info: ResourceTemplateInfo,
        pattern: re.Pattern[str],
        signature: CompiledSignature,
    ) -> None:
        self.fn = fn
        self.info = info
        self.pattern = pattern
        self.signature = signature


class _RegisteredPrompt:
    __slots__ = ("fn", "info", "signature")

    def __init__(self, *, fn: Callable[..., Any], info: PromptInfo, signature: CompiledSignature) -> None:
        self.fn = fn
        self.info = info
        self.signature = signature


def _compile_uri_template(uri_template: str) -> re.Pattern[str]:
    parts: list[str] = ["^"]
    cursor = 0
    for match in _TEMPLATE_PARAM_RE.finditer(uri_template):
        parts.append(re.escape(uri_template[cursor : match.start()]))
        param_name = match.group(1)
        parts.append(f"(?P<{param_name}>[^/]+)")
        cursor = match.end()
    parts.append(re.escape(uri_template[cursor:]))
    parts.append("$")
    return re.compile("".join(parts))


async def _invoke_handler(fn: Callable[..., Any], kwargs: Mapping[str, Any]) -> Any:
    outcome = fn(**kwargs)
    if inspect.isawaitable(outcome):
        return await outcome
    return outcome


def _jsonrpc_error_dict(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err_obj: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err_obj["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err_obj}


class MCPServer[LifespanT = Any]:
    """Slotted, zero-bloat native Model Context Protocol (MCP) server."""

    __slots__ = (
        "_prompts",
        "_resource_templates",
        "_resources",
        "_tools",
        "description",
        "instructions",
        "lifespan",
        "log_level",
        "name",
        "title",
        "version",
    )

    def __init__(
        self,
        name: str = "cord-mcp",
        *,
        title: str | None = None,
        description: str | None = None,
        instructions: str | None = None,
        version: str = "0.1.0",
        log_level: str = "WARNING",
        lifespan: Callable[[MCPServer[LifespanT]], AbstractAsyncContextManager[LifespanT]] | None = None,
    ) -> None:
        self.name = name
        self.title = title
        self.description = description
        self.instructions = instructions
        self.version = version
        self.log_level = log_level
        self.lifespan = lifespan

        self._tools: dict[str, _RegisteredTool] = {}
        self._resources: dict[str, _RegisteredResource] = {}
        self._resource_templates: list[_RegisteredResourceTemplate] = []
        self._prompts: dict[str, _RegisteredPrompt] = {}

    def add_tool(
        self,
        fn: Callable[..., Any],
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: ToolAnnotations | None = None,
        structured_output: bool = False,
        schema_fn: Callable[..., Any] | None = None,
    ) -> None:
        """Register a sync or async callable as an MCP tool."""
        _ = structured_output
        target_for_meta = schema_fn if schema_fn is not None else inspect.unwrap(fn)
        tool_name = name or getattr(target_for_meta, "__name__", "tool")
        tool_desc = description if description is not None else (inspect.getdoc(target_for_meta) or "")
        compiled = compile_signature(target_for_meta, name=tool_name)
        info = ToolInfo(
            name=tool_name,
            title=title,
            description=tool_desc,
            input_schema=compiled.input_schema,
            annotations=annotations,
        )
        self._tools[tool_name] = _RegisteredTool(fn=fn, info=info, signature=compiled)

    @overload
    def tool[**P, R](self, fn: Callable[P, R], /) -> Callable[P, R]: ...

    @overload
    def tool[**P, R](
        self,
        fn: None = None,
        /,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: ToolAnnotations | None = None,
        structured_output: bool = False,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]: ...

    def tool(
        self,
        fn: Callable[..., Any] | None = None,
        /,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        annotations: ToolAnnotations | None = None,
        structured_output: bool = False,
    ) -> Any:
        """Decorator registering a sync or async function as an MCP tool."""

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_tool(
                func,
                name=name,
                title=title,
                description=description,
                annotations=annotations,
                structured_output=structured_output,
            )
            return func

        if fn is not None:
            return decorator(fn)
        return decorator

    def resource[**P, R](
        self,
        uri: str,
        *,
        name: str | None = None,
        title: str | None = None,
        description: str | None = None,
        mime_type: str = "application/json",
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """Decorator registering a static URI or `{param}` URI-template MCP resource."""

        def decorator(fn: Callable[P, R]) -> Callable[P, R]:
            unwrapped = inspect.unwrap(fn)
            res_name = name or getattr(unwrapped, "__name__", uri)
            res_desc = description if description is not None else inspect.getdoc(unwrapped)
            if "{" in uri and "}" in uri:
                pattern = _compile_uri_template(uri)
                compiled = compile_signature(unwrapped, name=res_name)
                tmpl_info = ResourceTemplateInfo(
                    uri_template=uri,
                    name=res_name,
                    title=title,
                    description=res_desc,
                    mime_type=mime_type,
                )
                self._resource_templates.append(
                    _RegisteredResourceTemplate(fn=fn, info=tmpl_info, pattern=pattern, signature=compiled)
                )
            else:
                res_info = ResourceInfo(
                    uri=uri,
                    name=res_name,
                    title=title,
                    description=res_desc,
                    mime_type=mime_type,
                )
                self._resources[uri] = _RegisteredResource(fn=fn, info=res_info)
            return fn

        return decorator

    def prompt[**P, R](
        self,
        name: str | None = None,
        *,
        title: str | None = None,
        description: str | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """Decorator registering a sync or async function as an MCP workflow prompt."""

        def decorator(fn: Callable[P, R]) -> Callable[P, R]:
            unwrapped = inspect.unwrap(fn)
            prompt_name = name or getattr(unwrapped, "__name__", "prompt")
            prompt_desc = description if description is not None else inspect.getdoc(unwrapped)
            compiled = compile_signature(unwrapped, name=prompt_name)
            info = PromptInfo(
                name=prompt_name,
                title=title,
                description=prompt_desc,
                arguments=list(compiled.prompt_arguments),
            )
            self._prompts[prompt_name] = _RegisteredPrompt(fn=fn, info=info, signature=compiled)
            return fn

        return decorator

    # ------------------------------------------------------------------
    # Async Introspection Surface
    # ------------------------------------------------------------------

    async def list_tools(self) -> list[ToolInfo]:
        """Return metadata for all registered tools."""
        return [entry.info for entry in self._tools.values()]

    async def list_resources(self) -> list[ResourceInfo]:
        """Return metadata for all registered static resources."""
        return [entry.info for entry in self._resources.values()]

    async def list_resource_templates(self) -> list[ResourceTemplateInfo]:
        """Return metadata for all registered URI-template resources."""
        return [entry.info for entry in self._resource_templates]

    async def list_prompts(self) -> list[PromptInfo]:
        """Return metadata for all registered prompts."""
        return [entry.info for entry in self._prompts.values()]

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 Method Dispatcher
    # ------------------------------------------------------------------

    async def handle_request(self, method: str, params: Mapping[str, Any] | None = None) -> Any:
        """Dispatch a single MCP JSON-RPC 2.0 request method and return its result payload."""
        match method:
            case "initialize":
                return self._handle_initialize(params)
            case "ping":
                return {}
            case "tools/list":
                return {"tools": [entry.info for entry in self._tools.values()]}
            case "tools/call":
                return await self._handle_tools_call(params)
            case "resources/list":
                return {"resources": [entry.info for entry in self._resources.values()]}
            case "resources/templates/list":
                return {"resourceTemplates": [entry.info for entry in self._resource_templates]}
            case "resources/read":
                return await self._handle_resources_read(params)
            case "prompts/list":
                return {"prompts": [entry.info for entry in self._prompts.values()]}
            case "prompts/get":
                return await self._handle_prompts_get(params)
            case _:
                raise MCPError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def handle_notification(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        tracker: RequestTracker | None = None,
    ) -> None:
        """Process a client-to-server JSON-RPC 2.0 notification (`notifications/initialized`, `notifications/cancelled`)."""
        if method == "notifications/cancelled" and tracker is not None and isinstance(params, Mapping):
            tracker.cancel(params.get("requestId"))

    def _handle_initialize(self, params: Mapping[str, Any] | None) -> dict[str, Any]:
        requested = params.get("protocolVersion") if isinstance(params, Mapping) else None
        negotiated = (
            requested
            if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS
            else LATEST_PROTOCOL_VERSION
        )
        server_info: dict[str, Any] = {"name": self.name, "version": self.version}
        if self.title is not None:
            server_info["title"] = self.title
        if self.description is not None:
            server_info["description"] = self.description

        result: dict[str, Any] = {
            "protocolVersion": negotiated,
            "capabilities": {
                "tools": {},
                "resources": {},
                "prompts": {},
            },
            "serverInfo": server_info,
        }
        if self.instructions is not None:
            result["instructions"] = self.instructions
        return result

    async def _handle_tools_call(self, params: Mapping[str, Any] | None) -> CallToolResult:
        if not isinstance(params, Mapping):
            raise MCPError(INVALID_PARAMS, "Missing params object for tools/call")
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            raise MCPError(INVALID_PARAMS, "Missing or invalid tool name")

        entry = self._tools.get(tool_name)
        if entry is None:
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {tool_name}")

        raw_arguments = params.get("arguments")
        try:
            kwargs = entry.signature.bind_arguments(raw_arguments)
            raw_result = await _invoke_handler(entry.fn, kwargs)
        except MCPError:
            raise
        except (msgspec.ValidationError, ToolError) as exc:
            return CallToolResult(
                content=[TextContent(text=f"Error executing tool {tool_name}: {exc}")],
                is_error=True,
            )
        except Exception as exc:
            return CallToolResult(
                content=[TextContent(text=f"Error executing tool {tool_name}: {exc}")],
                is_error=True,
            )

        if isinstance(raw_result, CallToolResult):
            return raw_result
        text = raw_result if isinstance(raw_result, str) else json.dumps(raw_result, ensure_ascii=False, default=str)
        return CallToolResult(content=[TextContent(text=text)], is_error=False)

    async def _handle_resources_read(self, params: Mapping[str, Any] | None) -> dict[str, Any]:
        if not isinstance(params, Mapping):
            raise MCPError(INVALID_PARAMS, "Missing params object for resources/read")
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            raise MCPError(INVALID_PARAMS, "Missing or invalid resource uri")

        static_entry = self._resources.get(uri)
        if static_entry is not None:
            mime_type = static_entry.info.mime_type
            try:
                raw_result = await _invoke_handler(static_entry.fn, {})
            except MCPError:
                raise
            except ResourceNotFoundError as exc:
                raise MCPError(RESOURCE_NOT_FOUND, str(exc)) from exc
            except ResourceError as exc:
                raise MCPError(INTERNAL_ERROR, str(exc)) from exc
            text = (
                raw_result if isinstance(raw_result, str) else json.dumps(raw_result, ensure_ascii=False, default=str)
            )
            return {"contents": [TextResourceContents(uri=uri, text=text, mime_type=mime_type)]}

        for tmpl_entry in self._resource_templates:
            match = tmpl_entry.pattern.match(uri)
            if match is None:
                continue
            decoded_params = {k: urllib.parse.unquote(v) for k, v in match.groupdict().items()}
            try:
                kwargs = tmpl_entry.signature.bind_arguments(decoded_params)
                raw_result = await _invoke_handler(tmpl_entry.fn, kwargs)
            except MCPError:
                raise
            except msgspec.ValidationError as exc:
                raise MCPError(INVALID_PARAMS, f"Invalid resource URI parameters for {uri}: {exc}") from exc
            except ResourceNotFoundError as exc:
                raise MCPError(RESOURCE_NOT_FOUND, str(exc)) from exc
            except ResourceError as exc:
                raise MCPError(INTERNAL_ERROR, str(exc)) from exc
            text = (
                raw_result if isinstance(raw_result, str) else json.dumps(raw_result, ensure_ascii=False, default=str)
            )
            return {"contents": [TextResourceContents(uri=uri, text=text, mime_type=tmpl_entry.info.mime_type)]}

        raise MCPError(RESOURCE_NOT_FOUND, f"Unknown resource: {uri}")

    async def _handle_prompts_get(self, params: Mapping[str, Any] | None) -> dict[str, Any]:
        if not isinstance(params, Mapping):
            raise MCPError(INVALID_PARAMS, "Missing params object for prompts/get")
        prompt_name = params.get("name")
        if not isinstance(prompt_name, str) or not prompt_name:
            raise MCPError(INVALID_PARAMS, "Missing or invalid prompt name")

        entry = self._prompts.get(prompt_name)
        if entry is None:
            raise MCPError(INVALID_PARAMS, f"Unknown prompt: {prompt_name}")

        raw_arguments = params.get("arguments")
        try:
            kwargs = entry.signature.bind_arguments(raw_arguments)
            raw_result = await _invoke_handler(entry.fn, kwargs)
        except MCPError:
            raise
        except msgspec.ValidationError as exc:
            raise MCPError(INVALID_PARAMS, f"Invalid arguments for prompt {prompt_name}: {exc}") from exc

        if isinstance(raw_result, str):
            messages: list[Message] = [UserMessage(raw_result)]
        elif isinstance(raw_result, Message):
            messages = [raw_result]
        elif isinstance(raw_result, Sequence):
            seq_items = cast("Sequence[Any]", raw_result)
            messages = [UserMessage(item) if isinstance(item, str) else cast("Message", item) for item in seq_items]
        else:
            messages = [UserMessage(str(raw_result))]

        result: dict[str, Any] = {"messages": messages}
        if entry.info.description is not None:
            result["description"] = entry.info.description
        return result

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 Envelope Execution (Single & Batch)
    # ------------------------------------------------------------------

    async def execute_jsonrpc_item(
        self,
        item: Any,
        *,
        tracker: RequestTracker | None = None,
    ) -> dict[str, Any] | _CancelledSentinel | None:
        """Execute a single decoded JSON-RPC object, returning a response dict, `_CANCELLED`, or `None`."""
        if not isinstance(item, Mapping):
            return _jsonrpc_error_dict(None, INVALID_REQUEST, "Invalid Request: expected JSON object")

        obj = cast("Mapping[str, Any]", item)
        if obj.get("jsonrpc") != "2.0":
            return _jsonrpc_error_dict(obj.get("id"), INVALID_REQUEST, "Invalid Request: jsonrpc must be '2.0'")

        has_id = "id" in obj
        req_id: Any = obj.get("id")
        method: Any = obj.get("method")

        # Client response/error to server-initiated request (ignored)
        if method is None and has_id and ("result" in obj or "error" in obj):
            return None

        if not isinstance(method, str) or not method:
            return _jsonrpc_error_dict(req_id if has_id else None, INVALID_REQUEST, "Invalid Request: missing method")

        raw_params: Any = obj.get("params")
        if raw_params is not None and not isinstance(raw_params, Mapping):
            if not has_id:
                return None
            return _jsonrpc_error_dict(req_id, INVALID_PARAMS, "Invalid params: expected object")

        params_map = cast("Mapping[str, Any] | None", raw_params)

        if not has_id:
            self.handle_notification(method, params_map, tracker=tracker)
            return None

        req_key = make_request_key(req_id)
        current_task = asyncio.current_task()
        if tracker is not None and req_key is not None and current_task is not None:
            tracker.register(req_key, current_task)

        try:
            result = await self.handle_request(method, params_map)
        except asyncio.CancelledError:
            if tracker is not None and req_key is not None and tracker.consume_peer_cancel(req_key, current_task):
                return _CANCELLED
            raise
        except MCPError as exc:
            return _jsonrpc_error_dict(req_id, exc.code, exc.message, exc.data)
        except Exception as exc:
            return _jsonrpc_error_dict(req_id, INTERNAL_ERROR, f"Internal error: {exc}")
        finally:
            if tracker is not None and req_key is not None and current_task is not None:
                tracker.unregister(req_key, current_task)

        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    async def process_jsonrpc_bytes(
        self,
        raw_bytes: bytes,
        *,
        tracker: RequestTracker | None = None,
    ) -> tuple[bytes | None, bool]:
        """Decode, execute, and encode a JSON-RPC 2.0 payload.

        Returns `(encoded_response_or_none, was_peer_cancelled)`.
        """
        try:
            decoded: Any = msgspec.json.decode(raw_bytes)
        except msgspec.DecodeError as exc:
            return msgspec.json.encode(_jsonrpc_error_dict(None, PARSE_ERROR, f"Parse error: {exc}")), False

        if isinstance(decoded, list):
            batch = cast("list[Any]", decoded)
            if not batch:
                return (
                    msgspec.json.encode(_jsonrpc_error_dict(None, INVALID_REQUEST, "Invalid Request: empty batch")),
                    False,
                )
            tasks = [asyncio.create_task(self.execute_jsonrpc_item(entry, tracker=tracker)) for entry in batch]
            outcomes = await asyncio.gather(*tasks)
            responses = [out for out in outcomes if isinstance(out, dict)]
            if not responses:
                any_cancelled = any(isinstance(out, _CancelledSentinel) for out in outcomes)
                return None, any_cancelled
            return msgspec.json.encode(responses), False

        outcome = await self.execute_jsonrpc_item(decoded, tracker=tracker)
        if isinstance(outcome, _CancelledSentinel):
            return None, True
        if outcome is None:
            return None, False
        return msgspec.json.encode(outcome), False

    # ------------------------------------------------------------------
    # Transport Entrypoint Helpers
    # ------------------------------------------------------------------

    async def serve_streams(
        self,
        read_message_bytes: Callable[[], Awaitable[bytes | None]],
        write_message_bytes: Callable[[bytes], Awaitable[None]],
    ) -> None:
        """Serve bidirectional JSON-RPC byte streams within this server's lifespan."""
        from cord_mcp.mcp.protocol.transports import serve_streams

        await serve_streams(self, read_message_bytes, write_message_bytes)

    async def run_stdio_async(self) -> None:
        """Run the MCP server over non-blocking `stdin` / `stdout` JSON-RPC lines."""
        from cord_mcp.mcp.protocol.transports import run_stdio_async

        await run_stdio_async(self)

    async def run_streamable_http_async(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        path: str = "/mcp",
        auth_token: str | None = None,
    ) -> None:
        """Run the MCP server over `aiohttp.web` Streamable HTTP transport."""
        from cord_mcp.mcp.protocol.transports import run_streamable_http_async

        await run_streamable_http_async(self, host=host, port=port, path=path, auth_token=auth_token)

    async def run_sse_async(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
        sse_path: str = "/sse",
        message_path: str = "/messages/",
        auth_token: str | None = None,
    ) -> None:
        """Run the MCP server over `aiohttp.web` HTTP + SSE transport."""
        from cord_mcp.mcp.protocol.transports import run_sse_async

        await run_sse_async(
            self,
            host=host,
            port=port,
            sse_path=sse_path,
            message_path=message_path,
            auth_token=auth_token,
        )
