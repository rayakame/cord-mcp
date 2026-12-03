"""Shared MCP helpers, tool annotations, JSON formatting, and error translation for Cord MCP."""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Awaitable, Callable
from typing import Any

from cord_mcp.discord import errors as discord_errors
from cord_mcp.discord.permissions import Permissions
from cord_mcp.mcp.protocol import MCPError, MCPServer, ResourceError, ToolAnnotations, ToolError
from cord_mcp.runtime.engine import CordMCPEngine

type EngineGetter = Callable[[], CordMCPEngine]

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)

WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True
)

IDEMPOTENT_WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)

DESTRUCTIVE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True
)


def to_json_text(payload: Any) -> str:
    """Serialize tool/resource payloads to UTF-8 JSON without escaping Unicode or emojis."""
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def format_discord_exception(exc: BaseException) -> str:
    """Convert Discord HTTP/Gateway/validation exceptions into clear, LLM-actionable messages."""
    if isinstance(exc, PermissionError):
        return f"Permission denied by Cord MCP policy: {exc}"
    if isinstance(exc, discord_errors.ForbiddenError):
        code_part = f" (Discord code {exc.code})" if getattr(exc, "code", None) else ""
        msg_part = getattr(exc, "message", None) or str(exc)
        return (
            f"Discord 403 Forbidden{code_part}: {msg_part}. "
            "Check the authenticated account's role hierarchy and effective channel/guild permissions."
        )
    if isinstance(exc, discord_errors.NotFoundError):
        code_part = f" (Discord code {exc.code})" if getattr(exc, "code", None) else ""
        msg_part = getattr(exc, "message", None) or str(exc)
        return f"Discord 404 Not Found{code_part}: {msg_part}."
    if isinstance(exc, discord_errors.UnauthorizedError):
        return f"Discord 401 Unauthorized: {getattr(exc, 'message', None) or exc}. Verify the token and its type (bot/user/bearer)."
    if isinstance(exc, discord_errors.BadRequestError):
        code_part = f" (Discord code {exc.code})" if getattr(exc, "code", None) else ""
        errors_detail = getattr(exc, "errors", None)
        extra = f" Details: {json.dumps(errors_detail, ensure_ascii=False)}" if errors_detail else ""
        msg_part = getattr(exc, "message", None) or str(exc)
        return f"Discord 400 Bad Request{code_part}: {msg_part}.{extra}"
    if isinstance(exc, discord_errors.RateLimitTooLongError):
        # retry_after can be the sum of several used-up bucket waits, not one delay Discord asked for.
        return (
            f"Discord's rate limits would delay this request by {exc.retry_after:.0f}s in total, more than the "
            f"{exc.max_retry_after:.0f}s this server waits (route {exc.route}). Try again later."
        )
    if isinstance(exc, discord_errors.HTTPResponseError) and int(exc.status) == 429:
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        wait_hint = f" Retry after {retry_after}s." if retry_after else ""
        return (
            f"Discord 429 Too Many Requests: Discord rate limited this request.{wait_hint} "
            "Wait before retrying; repeated rate limits can get the token blocked temporarily."
        )
    if isinstance(exc, discord_errors.HTTPResponseError):
        return f"Discord HTTP {exc.status} error: {getattr(exc, 'message', None) or exc}"
    if isinstance(exc, discord_errors.HikariError):
        return f"Discord client error ({type(exc).__name__}): {exc}"
    if isinstance(exc, (ValueError, FileNotFoundError, KeyError)):
        return f"Invalid input ({type(exc).__name__}): {exc}"
    return f"{type(exc).__name__}: {exc}"


_PERMISSION_ALIASES: dict[str, Permissions] = {
    "MENTION_EVERYONE": Permissions.MENTION_ROLES,
    "MANAGE_EMOJIS_AND_STICKERS": Permissions.MANAGE_GUILD_EXPRESSIONS,
    "MANAGE_EMOJIS": Permissions.MANAGE_GUILD_EXPRESSIONS,
    "USE_SLASH_COMMANDS": Permissions.USE_APPLICATION_COMMANDS,
    "USE_VAD": Permissions.USE_VOICE_ACTIVITY,
    "USE_EMBEDDED_ACTIVITIES": Permissions.START_EMBEDDED_ACTIVITIES,
    "READ_MESSAGES": Permissions.VIEW_CHANNEL,
    "EXTERNAL_EMOJIS": Permissions.USE_EXTERNAL_EMOJIS,
    "TIMEOUT_MEMBERS": Permissions.MODERATE_MEMBERS,
    "VIEW_AUDIT_LOGS": Permissions.VIEW_AUDIT_LOG,
}


def parse_permissions_list(names: list[str] | int | str | None) -> Permissions:
    """Parse a list of permission flag names (e.g. ['SEND_MESSAGES', 'VIEW_CHANNEL']) or integer bitfield."""
    if names is None:
        return Permissions.NONE
    if isinstance(names, int):
        return Permissions(names)
    if isinstance(names, str):
        stripped = names.strip()
        if not stripped:
            return Permissions.NONE
        if stripped.isdigit():
            return Permissions(int(stripped))
        names = [part.strip() for part in stripped.split(",") if part.strip()]

    result = Permissions.NONE
    for raw_name in names:
        key = raw_name.strip().upper()
        if not key:
            continue
        if key == "ALL":
            return Permissions.all_permissions()
        if key in _PERMISSION_ALIASES:
            result |= _PERMISSION_ALIASES[key]
            continue
        try:
            perm = Permissions[key]
        except KeyError as err:
            valid = ", ".join(sorted(p.name for p in Permissions if p.name is not None))
            msg = f"Unknown Discord permission {raw_name!r}. Valid permissions: {valid}"
            raise ValueError(msg) from err
        result |= perm
    return result


def register_tool(
    server: MCPServer[Any],
    *,
    name: str | None = None,
    title: str | None = None,
    description: str | None = None,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[str]]]:
    """Register an async Cord MCP MCP tool with automatic JSON formatting, annotations, and error translation."""
    if read_only:
        annotations = READ_ONLY_ANNOTATIONS
    elif destructive:
        annotations = DESTRUCTIVE_ANNOTATIONS
    elif idempotent:
        annotations = IDEMPOTENT_WRITE_ANNOTATIONS
    else:
        annotations = WRITE_ANNOTATIONS

    def decorator(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[str]]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> str:
            try:
                result = await fn(*args, **kwargs)
                return to_json_text(result)
            except ToolError, MCPError:
                raise
            except (PermissionError, ValueError, FileNotFoundError, discord_errors.HikariError) as exc:
                raise ToolError(format_discord_exception(exc)) from exc

        server.add_tool(
            wrapper,
            name=name or getattr(fn, "__name__", "tool"),
            title=title,
            description=description or inspect.getdoc(fn) or "",
            annotations=annotations,
            structured_output=False,
            schema_fn=fn,
        )
        return wrapper

    return decorator


def wrap_resource_errors(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[str]]:
    """Wrap an async MCP resource handler to serialize dicts to UTF-8 JSON and translate Discord errors."""

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            result = await fn(*args, **kwargs)
            return to_json_text(result)
        except ResourceError, MCPError:
            raise
        except (PermissionError, ValueError, FileNotFoundError, discord_errors.HikariError) as exc:
            raise ResourceError(format_discord_exception(exc)) from exc

    return wrapper
