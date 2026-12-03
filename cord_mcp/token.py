"""Token type detection for Discord bot, user, and OAuth2 bearer tokens."""

from __future__ import annotations

import asyncio
import os
import typing

import aiohttp

from cord_mcp.discord.impl.client_properties import get_client_properties
from cord_mcp.discord.urls import REST_API_URL

__all__: typing.Sequence[str] = ("ResolvedTokenType", "TokenResolutionError", "TokenTypeSetting", "resolve_token_type")

type ResolvedTokenType = typing.Literal["bot", "user", "bearer"]
type TokenTypeSetting = typing.Literal["auto", "bot", "user", "bearer"]

_TIMEOUT: typing.Final[float] = 10.0
_MAX_429_RETRIES: typing.Final[int] = 1
_MAX_PROBE_WAIT: typing.Final[float] = 10.0


class TokenResolutionError(ValueError):
    """Raised when a token type cannot be determined or the token is rejected."""


async def resolve_token_type(token: str, configured: TokenTypeSetting = "auto") -> ResolvedTokenType:
    """Resolve the token type, probing Discord when the type is set to ``auto``."""
    if configured != "auto":
        return configured

    # Offline deployments skip the probe entirely; pass an explicit type for non-bot tokens there.
    if os.environ.get("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "").strip().lower() in {"1", "true", "yes", "on"}:
        return "bot"

    properties = await get_client_properties()
    headers = {
        "User-Agent": properties.user_agent,
        "X-Super-Properties": properties.encoded_super_properties,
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
                            payload = typing.cast("dict[str, typing.Any]", await response.json())
                            return "bot" if payload.get("bot") is True else "user"

                        if response.status == 429 and attempt < _MAX_429_RETRIES:
                            body = typing.cast("dict[str, typing.Any]", await response.json(content_type=None))
                            retry_after = float(body.get("retry_after", 1.0))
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
