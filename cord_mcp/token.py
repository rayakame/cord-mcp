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
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            for index, (authorization, fixed_type) in enumerate(attempts):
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
                            await asyncio.sleep(min(retry_after, 2.0))
                            continue

                        break

                if last_status != 401 and index == len(attempts) - 1:
                    msg = (
                        f"Discord returned HTTP {last_status} while detecting the token type. "
                        "Pass --token-type bot, user, or bearer to skip the probe."
                    )
                    raise TokenResolutionError(msg)
    except (aiohttp.ClientError, TimeoutError, OSError) as exc:
        msg = (
            f"Could not reach Discord to detect the token type ({type(exc).__name__}). "
            "Pass --token-type bot, user, or bearer to skip the probe."
        )
        raise TokenResolutionError(msg) from exc

    msg = "Discord rejected the token. Pass a valid token or the matching --token-type."
    raise TokenResolutionError(msg)
