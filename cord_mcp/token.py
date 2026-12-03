"""Token type detection for Discord bot, user, and OAuth2 bearer tokens."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import typing

import aiohttp

from cord_mcp.discord.urls import REST_API_URL

__all__: typing.Sequence[str] = ("ResolvedTokenType", "TokenResolutionError", "TokenTypeSetting", "resolve_token_type")

type ResolvedTokenType = typing.Literal["bot", "user", "bearer"]
type TokenTypeSetting = typing.Literal["auto", "bot", "user", "bearer"]

_TIMEOUT: typing.Final[float] = 5.0
_MAX_429_RETRIES: typing.Final[int] = 1
_MAX_PROBE_WAIT: typing.Final[float] = 10.0
_PROBE_SUPER_PROPERTIES: typing.Final[str] = base64.b64encode(
    json.dumps(
        {
            "os": "Windows",
            "browser": "Chrome",
            "browser_version": "142.0.0.0",
            "os_version": "10",
            "release_channel": "stable",
            "system_locale": "en-US",
            "client_build_number": 684718,
        },
        separators=(",", ":"),
    ).encode()
).decode()


class TokenResolutionError(ValueError):
    """Raised when a token type cannot be determined or the token is rejected."""


async def resolve_token_type(token: str, configured: TokenTypeSetting = "auto") -> ResolvedTokenType:
    """Resolve the token type, probing Discord when the type is set to ``auto``."""
    if configured != "auto":
        return configured

    # Offline deployments skip the probe entirely; pass an explicit type for non-bot tokens there.
    if os.environ.get("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}:
        return "bot"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
        ),
        "X-Super-Properties": _PROBE_SUPER_PROPERTIES,
    }
    timeout = aiohttp.ClientTimeout(total=_TIMEOUT)
    attempts: list[tuple[str, typing.Literal["bearer"] | None]] = [(f"Bot {token}", None), (token, None)]
    if "." not in token:
        attempts = [(f"Bot {token}", None), (f"Bearer {token}", "bearer"), (token, None)]

    last_status = 0
    inconclusive_status: int | None = None
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            for authorization, fixed_type in attempts:
                for attempt in range(_MAX_429_RETRIES + 1):
                    async with session.get(
                        f"{REST_API_URL}/users/@me", headers={"Authorization": authorization}
                    ) as response:
                        last_status = response.status
                        if response.status == 200:
                            if fixed_type is not None:
                                return fixed_type
                            try:
                                payload = typing.cast("dict[str, typing.Any]", await response.json())
                            except ValueError, aiohttp.ContentTypeError:
                                inconclusive_status = response.status
                                break
                            return "bot" if payload.get("bot") is True else "user"

                        if response.status == 429 and attempt < _MAX_429_RETRIES:
                            try:
                                body = typing.cast("dict[str, typing.Any]", await response.json(content_type=None))
                                retry_after = float(body.get("retry_after", 1.0))
                            except ValueError, TypeError:
                                retry_after = 1.0
                            if retry_after > _MAX_PROBE_WAIT:
                                msg = (
                                    f"Discord rate limited the token probe for {retry_after:.0f}s. "
                                    "Pass --token-type to skip it."
                                )
                                raise TokenResolutionError(msg)
                            await asyncio.sleep(retry_after)
                            continue

                        break

                if last_status != 401:
                    inconclusive_status = last_status
    except (aiohttp.ClientError, TimeoutError, OSError) as exc:
        msg = (
            f"Could not reach Discord to detect the token type ({type(exc).__name__}). "
            "Pass --token-type bot, user, or bearer to skip the probe."
        )
        raise TokenResolutionError(msg) from exc

    if inconclusive_status is not None:
        msg = (
            f"Discord returned HTTP {inconclusive_status} while detecting the token type. "
            "Pass --token-type bot, user, or bearer to skip the probe."
        )
        raise TokenResolutionError(msg)
    msg = "Discord rejected the token. Pass a valid token or the matching --token-type."
    raise TokenResolutionError(msg)
