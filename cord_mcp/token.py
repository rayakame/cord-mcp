"""Token type detection for Discord bot, user, and OAuth2 bearer tokens."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import os
import typing
from collections.abc import Awaitable, Callable

from cord_mcp.discord import errors
from cord_mcp.discord.applications import TokenType
from cord_mcp.discord.impl.rest import RESTApp, RESTClientImpl

if typing.TYPE_CHECKING:
    from cord_mcp.discord.users import OwnUser

__all__: typing.Sequence[str] = (
    "DEFAULT_PROBE_BUDGET",
    "DetectedClient",
    "RESTClientOpener",
    "ResolvedTokenType",
    "TokenResolutionError",
    "TokenTypeSetting",
    "confirm_user_token",
    "detection_disabled",
    "fallback_token_type",
    "open_detected_client",
    "resolve_token_type",
)

type ResolvedTokenType = typing.Literal["bot", "user", "bearer"]
type TokenTypeSetting = typing.Literal["auto", "bot", "user", "bearer"]
type RESTClientOpener = Callable[[ResolvedTokenType], Awaitable[tuple[RESTApp, RESTClientImpl]]]

DEFAULT_PROBE_BUDGET: typing.Final[float] = 10.0
"""Total seconds `resolve_token_type` may spend probing Discord by default."""

_SKIP_PROBE_HINT: typing.Final[str] = "Pass --token-type bot, user, or bearer to skip detection."
_NOT_A_BOT_HINT: typing.Final[str] = (
    "Pass --token-type user for a user token or --token-type bearer for an OAuth2 access token."
)
_BEARER_REJECTED: typing.Final[str] = (
    "Discord rejected the token as an OAuth2 bearer token (HTTP 401). Check the token. Without the identify scope "
    "GET /users/@me always answers 401: check-token cannot verify such a token, and serve needs --token-type bearer."
)
_OFFLINE_VALUES: typing.Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})


class TokenResolutionError(ValueError):
    """Raised when the token type cannot be determined.

    `rejected` is true when Discord refused every form of the token, so retrying the probe cannot help.
    """

    def __init__(self, message: str, *, rejected: bool = False) -> None:
        super().__init__(message)
        self.rejected = rejected


@dataclasses.dataclass(slots=True, frozen=True)
class DetectedClient:
    """A started REST client and the token type it authenticates as.

    `user` is the account from `GET /users/@me`, or `None` when that request failed with `error`.
    `unconfirmed` is set when auto-detection could not confirm `token_type` and assumed it.
    """

    token_type: ResolvedTokenType
    rest_app: RESTApp
    client: RESTClientImpl
    user: OwnUser | None = None
    error: Exception | None = None
    unconfirmed: TokenResolutionError | None = None


def detection_disabled() -> bool:
    """Return True when `CORD_MCP_CLIENT_PROPERTIES_OFFLINE` turns token type detection off."""
    return os.environ.get("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "").strip().lower() in _OFFLINE_VALUES


def fallback_token_type(token: str) -> ResolvedTokenType:
    """Return the type to assume when detection fails: bot, or bearer for tokens without a dot."""
    # Bot and user tokens are always three dot-separated segments; OAuth2 access tokens have none.
    return "bot" if "." in token else "bearer"


async def resolve_token_type(
    token: str,
    configured: TokenTypeSetting = "auto",
    *,
    budget: float = DEFAULT_PROBE_BUDGET,
    rest_url: str | None = None,
    max_retries: int = 3,
) -> ResolvedTokenType:
    """Resolve the token type, probing `GET /users/@me` for at most `budget` seconds when set to `auto`.

    Raises `TokenResolutionError` when the probe is inconclusive or Discord rejects the token.
    """
    if configured != "auto":
        return configured

    if detection_disabled():
        return fallback_token_type(token)

    try:
        async with asyncio.timeout(budget):
            return await _probe(token, rest_url, max_retries)
    except TokenResolutionError:
        raise
    except Exception as exc:
        msg = f"Could not detect the token type: {_describe(exc, budget)}. {_SKIP_PROBE_HINT}"
        raise TokenResolutionError(msg) from exc


async def confirm_user_token(
    token: str, bot_error: BaseException, *, budget: float, rest_url: str | None = None
) -> None:
    """Check a token that Discord rejected as a bot token with one user-token request.

    Returns when Discord accepts it and raises `TokenResolutionError` otherwise (`rejected` on a 401).
    """
    reason = _rejection_reason(bot_error)
    try:
        async with asyncio.timeout(budget):
            # One retry rides out a blip; more backoff would hide a persistent 5xx behind the budget timeout.
            accepted = await _accepts(token, "user", rest_url=rest_url, max_retries=1)
    except Exception as exc:
        msg = (
            f"Discord rejected the token as a bot token ({reason}), and checking it as a user token failed: "
            f"{_describe(exc, budget)}. {_NOT_A_BOT_HINT}"
        )
        raise TokenResolutionError(msg) from bot_error
    if not accepted:
        raise TokenResolutionError(_both_rejected(reason), rejected=True) from bot_error


async def open_detected_client(
    token: str,
    configured: TokenTypeSetting,
    open_client: RESTClientOpener,
    *,
    budget: float,
    rest_url: str | None = None,
) -> DetectedClient:
    """Open a REST client with `open_client` and fetch `GET /users/@me` with it.

    In `auto` mode the first client uses the form a deployment without detection would use (bot, or
    bearer for tokens without a dot). Only a 401 there leads to a user check like the Gateway one, and
    then to a user-typed client that replaces the first one. The bot request has no time limit; the
    bearer request and the user check get `budget` seconds. Raises `TokenResolutionError` with
    `rejected` set when Discord refuses every form.
    """
    if configured == "auto" and detection_disabled():
        configured = fallback_token_type(token)
    first: ResolvedTokenType = fallback_token_type(token) if configured == "auto" else configured
    timeout = budget if configured == "auto" and first == "bearer" else None

    rest_app, client = await open_client(first)
    try:
        async with asyncio.timeout(timeout):
            user = await client.fetch_my_user()
    except errors.UnauthorizedError as exc:
        if configured != "auto":
            return DetectedClient(first, rest_app, client, error=exc)
        await _close(rest_app, client)
        if first == "bearer":
            raise TokenResolutionError(_BEARER_REJECTED, rejected=True) from exc
    except Exception as exc:
        if configured != "auto":
            return DetectedClient(first, rest_app, client, error=exc)
        msg = f"Could not detect the token type: {_describe(exc, timeout)}. {_SKIP_PROBE_HINT}"
        return DetectedClient(first, rest_app, client, error=exc, unconfirmed=TokenResolutionError(msg))
    except BaseException:
        await _close(rest_app, client)
        raise
    else:
        return DetectedClient(first, rest_app, client, user=user)

    try:
        async with asyncio.timeout(budget):
            user = await _fetch_as(token, "user", rest_url=rest_url, max_retries=1)
    except Exception as exc:
        msg = (
            "Discord rejected the token as a bot token (HTTP 401), and checking it as a user token failed: "
            f"{_describe(exc, budget)}. {_NOT_A_BOT_HINT}"
        )
        rest_app, client = await open_client("user")
        return DetectedClient("user", rest_app, client, error=exc, unconfirmed=TokenResolutionError(msg))
    if user is None:
        raise TokenResolutionError(_both_rejected("HTTP 401"), rejected=True)
    rest_app, client = await open_client("user")
    return DetectedClient("user", rest_app, client, user=user)


async def _probe(token: str, rest_url: str | None, max_retries: int) -> ResolvedTokenType:
    # Bots go first so a bot deployment sends exactly the request it always sent; only a 401 there
    # means the token may be a user token.
    attempts: tuple[ResolvedTokenType, ...] = ("bot", "user") if "." in token else ("bearer",)
    for token_type in attempts:
        if await _accepts(token, token_type, rest_url=rest_url, max_retries=max_retries):
            return token_type

    if attempts == ("bearer",):
        raise TokenResolutionError(_BEARER_REJECTED, rejected=True)
    raise TokenResolutionError(_both_rejected("HTTP 401"), rejected=True)


async def _accepts(token: str, token_type: ResolvedTokenType, *, rest_url: str | None, max_retries: int) -> bool:
    return await _fetch_as(token, token_type, rest_url=rest_url, max_retries=max_retries) is not None


async def _fetch_as(
    token: str, token_type: ResolvedTokenType, *, rest_url: str | None, max_retries: int
) -> OwnUser | None:
    # A zero rate-limit cap turns any 429 into an error at once.
    rest_app = RESTApp(max_rate_limit=0.0, max_retries=max_retries, url=rest_url)
    await rest_app.start()
    try:
        async with rest_app.acquire(token, TokenType(token_type.title())) as client:
            try:
                return await client.fetch_my_user()
            except errors.UnauthorizedError:
                return None
    finally:
        await rest_app.close()


async def _close(rest_app: RESTApp, client: RESTClientImpl) -> None:
    with contextlib.suppress(Exception):
        await client.close()
    with contextlib.suppress(Exception):
        await rest_app.close()


def _both_rejected(bot_reason: str) -> str:
    return f"Discord rejected the token as a bot token ({bot_reason}) and as a user token (HTTP 401). Check the token."


def _rejection_reason(exc: BaseException) -> str:
    if isinstance(exc, errors.GatewayServerClosedConnectionError) and exc.code is not None:
        return f"Gateway close code {int(exc.code)}"
    if isinstance(exc, errors.HTTPResponseError):
        return f"HTTP {int(exc.status)}"
    return type(exc).__name__


def _describe(exc: Exception, budget: float | None) -> str:
    if isinstance(exc, TimeoutError) and budget is not None:
        return f"Discord did not answer within {budget:g}s (TimeoutError)"
    if isinstance(exc, errors.RateLimitTooLongError):
        return f"Discord rate limited the request for {exc.retry_after:.0f}s (RateLimitTooLongError)"
    if isinstance(exc, errors.HTTPResponseError) and exc.status == 429:
        return f"Discord rate limited the request (HTTP 429, {type(exc).__name__})"
    if isinstance(exc, errors.HTTPResponseError):
        return f"Discord answered HTTP {int(exc.status)} ({type(exc).__name__})"
    detail = str(exc)
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__
