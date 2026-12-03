"""Core Cord MCP runtime engine unifying Gateway cache, REST v10 fallback, and SQLite FTS5 indexing."""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import inspect
import logging
from collections.abc import AsyncIterable, Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self, cast

import msgspec

from cord_mcp.config import ConnectionMode, CordMCPConfig
from cord_mcp.discord import serde
from cord_mcp.discord.api.cache import Cache
from cord_mcp.discord.api.rest import RESTClient
from cord_mcp.discord.applications import TokenType, get_token_id
from cord_mcp.discord.channels import (
    ChannelType,
    GuildChannel,
    GuildThreadChannel,
    PartialChannel,
    PermissibleGuildChannel,
    PermissionOverwrite,
)
from cord_mcp.discord.errors import (
    ForbiddenError,
    GatewayServerClosedConnectionError,
    NotFoundError,
    ShardCloseCode,
    UnauthorizedError,
)
from cord_mcp.discord.events.channel_events import (
    GuildChannelCreateEvent,
    GuildChannelUpdateEvent,
    GuildThreadCreateEvent,
    GuildThreadUpdateEvent,
)
from cord_mcp.discord.events.guild_events import GuildAvailableEvent, GuildJoinEvent, GuildUpdateEvent
from cord_mcp.discord.events.message_events import (
    GuildBulkMessageDeleteEvent,
    MessageCreateEvent,
    MessageDeleteEvent,
    MessageUpdateEvent,
)
from cord_mcp.discord.events.reaction_events import (
    ReactionAddEvent,
    ReactionDeleteAllEvent,
    ReactionDeleteEmojiEvent,
    ReactionDeleteEvent,
)
from cord_mcp.discord.events.shard_events import ShardReadyEvent
from cord_mcp.discord.guilds import GatewayGuild, Guild, Member, PartialGuild, RESTGuild, Role
from cord_mcp.discord.impl.client_properties import set_data_dir
from cord_mcp.discord.impl.gateway_bot import GatewayBot
from cord_mcp.discord.impl.rest import RESTApp, RESTClientImpl
from cord_mcp.discord.intents import Intents
from cord_mcp.discord.messages import Message
from cord_mcp.discord.permissions import Permissions, calculate_base_permissions, calculate_channel_permissions
from cord_mcp.discord.snowflakes import Snowflake, Snowflakeish
from cord_mcp.discord.users import OwnUser
from cord_mcp.runtime.converters import (
    channel_to_meta,
    guild_to_meta,
    message_to_stored,
    parse_snowflake,
    partial_message_update_kwargs,
    reaction_emoji_key,
)
from cord_mcp.runtime.serializers import serialize_user
from cord_mcp.store.message_store import MessageStore
from cord_mcp.store.models import StoredMessage
from cord_mcp.token import (
    DEFAULT_PROBE_BUDGET,
    ResolvedTokenType,
    TokenResolutionError,
    TokenTypeSetting,
    confirm_user_token,
    detection_disabled,
    fallback_token_type,
    open_detected_client,
    resolve_token_type,
)

__all__ = ["BackfillMode", "BackfillReport", "CordMCPEngine", "DisallowedIntentsError", "parse_intent_candidates"]

logger = logging.getLogger(__name__)

type BackfillMode = Literal["incremental", "backward", "full"]

_BACKFILLABLE_CHANNEL_TYPES: frozenset[int] = frozenset(
    {
        int(ChannelType.GUILD_TEXT),
        int(ChannelType.GUILD_VOICE),
        int(ChannelType.GUILD_NEWS),
        int(ChannelType.GUILD_STAGE),
    }
)

_REPROBE_DELAYS: tuple[float, ...] = (5.0, 15.0, 30.0, 60.0)
_REPROBE_INTERVAL: float = 300.0

# set_data_dir has no getter and its only callers go through the claims below, so the newest live claim is in effect.
_data_dir_claims: list[tuple[object, Path]] = []

type DataDirClaim = object


def claim_client_data_dir(db_path: Path | str) -> DataDirClaim | None:
    """Keep user-token client state (`installation_id`) next to `db_path` until the claim is released.

    Returns `None` for `:memory:` databases, which keep the XDG default.
    """
    if not isinstance(db_path, Path):
        return None
    claim: DataDirClaim = object()
    _data_dir_claims.append((claim, db_path.parent))
    set_data_dir(db_path.parent)
    return claim


def release_client_data_dir(claim: DataDirClaim | None) -> None:
    """Undo `claim_client_data_dir`; the newest claim still held, or the XDG default, takes effect."""
    for index, (owner, _) in enumerate(_data_dir_claims):
        if owner is claim:
            del _data_dir_claims[index]
            set_data_dir(_data_dir_claims[-1][1] if _data_dir_claims else None)
            return


class DisallowedIntentsError(GatewayServerClosedConnectionError):
    """Raised when Discord closes the Gateway session with close code 4014 (disallowed intents)."""

    def __init__(
        self,
        reason: str = "Disallowed privileged Gateway intent(s) requested.",
        code: ShardCloseCode | int = ShardCloseCode.DISALLOWED_INTENT,
        can_reconnect: bool = False,
    ) -> None:
        super().__init__(reason=reason, code=code, can_reconnect=can_reconnect)


@dataclass(slots=True, frozen=True)
class BackfillReport:
    """Structured summary of a single channel backfill operation."""

    channel_id: str
    guild_id: str | None
    mode: BackfillMode
    fetched_count: int
    oldest_message_id: str | None
    newest_message_id: str | None
    fully_backfilled: bool
    total_indexed_in_channel: int

    def to_dict(self) -> dict[str, Any]:
        """Convert this report into a plain JSON-serializable dictionary."""
        return {
            "channel_id": self.channel_id,
            "guild_id": self.guild_id,
            "mode": self.mode,
            "fetched_count": self.fetched_count,
            "oldest_message_id": self.oldest_message_id,
            "newest_message_id": self.newest_message_id,
            "fully_backfilled": self.fully_backfilled,
            "total_indexed_in_channel": self.total_indexed_in_channel,
        }


def parse_intent_candidates(spec: str) -> list[Intents]:
    """Parse an intents configuration string into an ordered fallback candidate list."""
    cleaned = spec.strip()
    lowered = cleaned.lower()
    if not cleaned or lowered == "auto":
        return [Intents.ALL, Intents.ALL_UNPRIVILEGED | Intents.MESSAGE_CONTENT, Intents.ALL_UNPRIVILEGED]
    if lowered == "all":
        return [Intents.ALL]
    if lowered == "unprivileged":
        return [Intents.ALL_UNPRIVILEGED]

    combined = Intents.NONE
    found_any = False
    for raw_part in cleaned.split(","):
        name = raw_part.strip().upper()
        if not name:
            continue
        try:
            intent_flag = Intents[name]
        except KeyError as exc:
            msg = f"Unknown Discord Gateway intent {raw_part.strip()!r} in CORD_MCP_INTENTS."
            raise ValueError(msg) from exc
        combined |= intent_flag
        found_any = True

    if not found_any:
        msg = f"Invalid empty intents specification {spec!r}."
        raise ValueError(msg)
    return [combined]


def _is_disallowed_intents_error(exc: BaseException) -> bool:
    if isinstance(exc, DisallowedIntentsError):
        return True
    if (
        isinstance(exc, GatewayServerClosedConnectionError)
        and exc.code is not None
        and (exc.code == ShardCloseCode.DISALLOWED_INTENT or int(exc.code) == 4014)
    ):
        return True
    if type(exc).__name__ == "DisallowedIntentsError":
        return True
    return "disallowed intent" in str(exc).lower()


def _is_authentication_failure(exc: BaseException) -> bool:
    if isinstance(exc, UnauthorizedError):
        return True
    return (
        isinstance(exc, GatewayServerClosedConnectionError)
        and exc.code is not None
        and int(exc.code) == ShardCloseCode.AUTHENTICATION_FAILED
    )


def _as_token_type(value: object) -> ResolvedTokenType | None:
    if not isinstance(value, str):
        return None
    match value.lower():
        case "bot":
            return "bot"
        case "user":
            return "user"
        case "bearer":
            return "bearer"
        case _:
            return None


def _token_account(token: str) -> Snowflake | None:
    try:
        return get_token_id(token)
    except ValueError:
        return None


def _reprobe_delay(attempt: int) -> float:
    return _REPROBE_DELAYS[attempt] if attempt < len(_REPROBE_DELAYS) else _REPROBE_INTERVAL


def _intent_names(intents: Intents) -> list[str]:
    return [flag.name for flag in Intents if flag and flag.name is not None and (intents & flag) == flag]


def _to_snowflake(value: Snowflakeish | str) -> Snowflake:
    if isinstance(value, Snowflake):
        return value
    return parse_snowflake(value)


async def _collect_iterator(source: Any, *, limit: int | None = None) -> list[Any]:
    """Collect items from a Hikari `LazyIterator`, async iterable, awaitable sequence, or list."""
    if limit is not None and hasattr(source, "limit") and callable(source.limit):
        limited = source.limit(limit)
        if inspect.isawaitable(limited):
            return list(await limited)
        if isinstance(limited, AsyncIterable):
            typed_limited = cast("AsyncIterable[Any]", limited)
            return [item async for item in typed_limited]

    if isinstance(source, AsyncIterable):
        typed_source = cast("AsyncIterable[Any]", source)
        out: list[Any] = []
        async for item in typed_source:
            out.append(item)
            if limit is not None and len(out) >= limit:
                break
        return out

    if inspect.isawaitable(source):
        resolved = await source
        if isinstance(resolved, AsyncIterable):
            return await _collect_iterator(resolved, limit=limit)
        items = list(resolved)
        return items[:limit] if limit is not None else items

    items = list(source)
    return items[:limit] if limit is not None else items


class CordMCPEngine:
    """Unified Discord Gateway + REST v10 + SQLite FTS5 runtime engine."""

    __slots__ = (
        "_active_intents",
        "_bot",
        "_config",
        "_data_dir_claim",
        "_degraded_intents_warning",
        "_gateway_ready",
        "_injected_bot",
        "_injected_rest",
        "_lifecycle_lock",
        "_me",
        "_mode",
        "_owns_bot",
        "_owns_rest",
        "_owns_store",
        "_reprobe_task",
        "_rest_app",
        "_rest_client",
        "_retired_rest",
        "_started",
        "_started_injected_rest",
        "_store",
        "_subscribed_bot",
        "_subscriptions",
        "_token",
        "_token_refresh_bot",
        "_token_type",
        "_token_type_error",
    )

    def __init__(
        self,
        config: CordMCPConfig,
        *,
        store: MessageStore | None = None,
        rest_client: RESTClient | None = None,
        gateway_bot: GatewayBot | None = None,
    ) -> None:
        self._config = config
        # Survives restarts, so a token Discord rotated keeps being used instead of the configured one.
        self._token = config.token
        self._data_dir_claim: DataDirClaim | None = None
        self._store = store if store is not None else MessageStore(config.db_path)
        self._owns_store = store is None

        self._injected_rest = rest_client is not None
        self._rest_client: RESTClient | None = rest_client
        self._rest_app: RESTApp | None = None
        self._owns_rest = False
        self._started_injected_rest = False
        self._retired_rest: list[tuple[RESTApp, RESTClientImpl]] = []
        self._reprobe_task: asyncio.Task[None] | None = None

        self._injected_bot = gateway_bot is not None
        self._bot: GatewayBot | None = gateway_bot
        self._owns_bot = False

        if self._rest_client is None and self._bot is not None:
            self._rest_client = self._bot.rest

        self._me: OwnUser | None = None
        self._mode: ConnectionMode = config.mode
        self._token_type: ResolvedTokenType | None = None
        self._token_type_error: TokenResolutionError | None = None
        self._gateway_ready = False
        self._active_intents: Intents | None = (
            getattr(gateway_bot, "intents", None) if gateway_bot is not None else None
        )
        self._degraded_intents_warning: str | None = None
        self._started = False
        self._lifecycle_lock = asyncio.Lock()
        self._subscribed_bot: GatewayBot | None = None
        self._token_refresh_bot: GatewayBot | None = None
        self._subscriptions: list[tuple[type[Any], Callable[[Any], Coroutine[Any, Any, None]]]] = []

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def config(self) -> CordMCPConfig:
        """Immutable `CordMCPConfig` governing this engine."""
        return self._config

    @property
    def store(self) -> MessageStore:
        """Local SQLite + FTS5 `MessageStore`."""
        return self._store

    @property
    def rest(self) -> RESTClient:
        """Active Discord API v10 `RESTClient`."""
        if self._rest_client is None:
            msg = "CordMCPEngine REST client is not initialized; call `await engine.start()` first."
            raise RuntimeError(msg)
        return self._rest_client

    @property
    def cache(self) -> Cache | None:
        """In-memory Hikari `Cache` if running with a `GatewayBot`, else `None`."""
        if self._bot is None:
            return None
        return getattr(self._bot, "cache", None)

    @property
    def bot(self) -> GatewayBot | None:
        """Active `GatewayBot` instance if in gateway mode, else `None`."""
        return self._bot

    @property
    def me(self) -> OwnUser | None:
        """Authenticated bot `OwnUser`, if resolved."""
        if self._me is not None:
            return self._me
        if self._bot is not None and hasattr(self._bot, "get_me"):
            bot_me = self._bot.get_me()
            if bot_me is not None:
                self._me = bot_me
                return bot_me
        return None

    @property
    def is_gateway_ready(self) -> bool:
        """Return `True` if a Gateway shard has completed `READY`."""
        if self._gateway_ready:
            return True
        if self._bot is not None and getattr(self._bot, "is_alive", False):
            bot_me = self._bot.get_me() if hasattr(self._bot, "get_me") else None
            if bot_me is not None:
                return True
        return False

    @property
    def active_intents(self) -> Intents | None:
        """Active `Intents` negotiated for the Gateway connection, or `None` in REST-only mode."""
        return self._active_intents

    @property
    def token_type(self) -> ResolvedTokenType | None:
        """Resolved token type (`bot`, `user`, or `bearer`) after startup."""
        return self._token_type

    @property
    def mode(self) -> ConnectionMode:
        """Effective connection mode; bearer tokens fall back to `rest`."""
        return self._mode

    @property
    def degraded_intents_warning(self) -> str | None:
        """Human-readable warning if `"auto"` intent negotiation degraded due to missing privileged intents."""
        return self._degraded_intents_warning

    # ------------------------------------------------------------------
    # Lifecycle & Smart Gateway Intent Negotiation
    # ------------------------------------------------------------------

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.close()

    def _hikari_token_type(self) -> TokenType:
        return TokenType((self._token_type or "bot").title())

    def _create_gateway_bot(self, intents: Intents) -> GatewayBot:
        safe = self._config.uses_safe_rate_limits(self._token_type or self._config.token_type)
        return GatewayBot(
            self._token,
            token_type=self._hikari_token_type(),
            allowed_guild_ids=self._config.allowed_guild_ids,
            intents=intents,
            logs=None,
            banner=None,
            suppress_optimization_warning=True,
            auto_chunk_members=self._token_type != "user",
            max_rate_limit=900.0 if safe else 300.0,
            user_safe_defaults=safe,
        )

    async def start(self) -> None:
        """Open the SQLite store and start the Gateway bot (with intent negotiation) or REST client."""
        async with self._lifecycle_lock:
            if self._started:
                return

            try:
                self._claim_data_dir()
                if not self._store.is_open:
                    await self._store.open()

                detect = self._resolve_token_type()
                self._check_injected_clients()
                self._start_injected_rest()
                if self._token_type == "bearer" and self._mode == "gateway":
                    logger.warning("OAuth2 bearer tokens cannot use the Gateway; falling back to REST mode")
                    self._mode = "rest"

                fetched_me = False
                if self._mode == "gateway":
                    if self._injected_bot and self._bot is not None:
                        self._register_gateway_listeners(self._bot)
                        self._active_intents = getattr(self._bot, "intents", self._active_intents)
                        if self._token_type == "user":
                            self._active_intents = Intents.ALL
                        if not self._injected_rest and getattr(self._bot, "rest", None) is not None:
                            self._rest_client = self._bot.rest
                        self._apply_safe_pacing()
                        if self._token_type == "user":
                            self._wire_token_refresh(self._bot)
                        if not getattr(self._bot, "is_alive", True) and hasattr(self._bot, "start"):
                            start_res = self._bot.start()
                            if inspect.isawaitable(start_res):
                                if self._config.startup_sync_timeout > 0:
                                    await asyncio.wait_for(start_res, timeout=self._config.startup_sync_timeout)
                                else:
                                    await start_res
                        await self._sync_existing_cache_to_store()
                    else:
                        self._apply_safe_pacing()
                        await self._start_owned_gateway(detect=detect)
                else:
                    # REST-only mode
                    if self._bot is not None:
                        self._register_gateway_listeners(self._bot)
                        await self._sync_existing_cache_to_store()
                    if self._rest_client is None:
                        await self._open_owned_rest(detect=detect)
                        fetched_me = True
                    else:
                        self._apply_safe_pacing()

                if not fetched_me and self.me is None and self._rest_client is not None:
                    with contextlib.suppress(Exception):
                        fetched_me_res = self._rest_client.fetch_my_user()
                        if inspect.isawaitable(fetched_me_res):
                            self._me = await fetched_me_res

                # Only an owned client can be swapped; Gateway sessions fail loudly on a wrong type instead.
                if self._owns_rest and self._token_type_error is not None and not self._token_type_error.rejected:
                    self._reprobe_task = asyncio.create_task(self._reprobe_token_type())
                self._started = True
            except BaseException:
                await self._cleanup_resources()
                raise

    def _probe_budget(self) -> float:
        startup_timeout = self._config.startup_sync_timeout
        if startup_timeout <= 0:
            return DEFAULT_PROBE_BUDGET
        return min(DEFAULT_PROBE_BUDGET, startup_timeout * 0.8)

    def _injected_token_types(self) -> list[tuple[str, ResolvedTokenType]]:
        known: list[tuple[str, ResolvedTokenType]] = []
        if self._injected_bot and self._bot is not None:
            bot_type = _as_token_type(getattr(self._bot, "token_type", None))
            if bot_type is not None:
                known.append(("GatewayBot", bot_type))
        if self._injected_rest and self._rest_client is not None:
            rest_type = _as_token_type(self._rest_client.token_type)
            if rest_type is not None:
                known.append((type(self._rest_client).__name__, rest_type))
        return known

    def _resolve_token_type(self) -> bool:
        configured = self._config.token_type
        if configured != "auto":
            self._token_type = configured
            return False
        injected = self._injected_token_types()
        if injected:
            self._token_type = injected[0][1]
            return False
        self._token_type = fallback_token_type(self._token)
        return not detection_disabled()

    def _check_injected_clients(self) -> None:
        injected = self._injected_token_types()
        if len(injected) == 2 and injected[0][1] != injected[1][1]:
            msg = (
                f"The injected GatewayBot was created for a {injected[0][1]} token and the injected "
                f"{injected[1][0]} for a {injected[1][1]} token; create both for the same token type."
            )
            raise ValueError(msg)
        resolved = self._token_type or fallback_token_type(self._token)
        for name, token_type in injected:
            if token_type != resolved:
                msg = (
                    f"The injected {name} was created for a {token_type} token, but the token type is {resolved}. "
                    f"Create it with token_type={resolved.title()!r}."
                )
                raise ValueError(msg)
        bot_token = getattr(self._bot, "token", None) if self._injected_bot else None
        if (
            resolved == "user"
            and self._mode == "gateway"
            and self._rest_client is not getattr(self._bot, "rest", None)
            and isinstance(bot_token, str)
            and _token_account(bot_token) != _token_account(self._token)
        ):
            # A user bot hands rotated tokens to the separate REST client, which must stay on one account.
            msg = (
                "The injected GatewayBot is logged in to another account than the configured token; "
                "inject a GatewayBot and REST client of the same account."
            )
            raise ValueError(msg)

    def _start_injected_rest(self) -> None:
        # Only a client passed as rest_client; an injected bot starts and closes its own REST client.
        if self._bot is not None and self._rest_client is getattr(self._bot, "rest", None):
            return
        if self._injected_rest and isinstance(self._rest_client, RESTClientImpl) and not self._rest_client.is_alive:
            self._rest_client.start()
            self._started_injected_rest = True

    def _apply_safe_pacing(self) -> None:
        if isinstance(self._rest_client, RESTClientImpl) and self._config.uses_safe_rate_limits(
            self._token_type or "bot"
        ):
            self._rest_client.apply_safe_defaults()

    async def _open_rest_client(self, token_type: ResolvedTokenType) -> tuple[RESTApp, RESTClientImpl]:
        safe = self._config.uses_safe_rate_limits(token_type)
        rest_app = RESTApp(max_rate_limit=900.0 if safe else 300.0, user_safe_defaults=safe)
        await rest_app.start()
        try:
            client = rest_app.acquire(self._token, TokenType(token_type.title()))
            client.start()
        except BaseException:
            with contextlib.suppress(Exception):
                await rest_app.close()
            raise
        return rest_app, client

    async def _open_owned_rest(self, *, detect: bool) -> None:
        configured: TokenTypeSetting = "auto" if detect else self._token_type or "bot"
        detected = await open_detected_client(
            self._token, configured, self._open_rest_client, budget=self._probe_budget()
        )
        self._rest_app, self._rest_client, self._owns_rest = detected.rest_app, detected.client, True
        self._token_type = detected.token_type
        self._me = detected.user
        if detected.unconfirmed is not None:
            self._token_type_error = detected.unconfirmed
            logger.warning(
                "could not confirm the token type, assuming %s: %s", detected.token_type, detected.unconfirmed
            )

    async def _reprobe_token_type(self) -> None:
        attempt = 0
        while True:
            await asyncio.sleep(_reprobe_delay(attempt))
            attempt += 1
            try:
                resolved = await resolve_token_type(
                    self._token, self._config.token_type, budget=self._probe_budget(), max_retries=0
                )
            except TokenResolutionError as exc:
                if exc.rejected:
                    self._token_type_error = exc
                    logger.warning("stopped detecting the token type: %s", exc)
                    return
                logger.info("token type still unknown, next try in %.0fs: %s", _reprobe_delay(attempt), exc)
                continue

            if resolved != self._token_type:
                try:
                    await self._switch_rest_client(resolved)
                except Exception:
                    logger.exception(
                        "could not switch the REST client to a %s token, next try in %.0fs",
                        resolved,
                        _reprobe_delay(attempt),
                    )
                    continue
            elif self._me is None and self._rest_client is not None:
                with contextlib.suppress(Exception):
                    self._me = await self._rest_client.fetch_my_user()
            self._token_type_error = None
            return

    async def _switch_rest_client(self, token_type: ResolvedTokenType) -> None:
        rest_app, client = await self._open_rest_client(token_type)
        if self._rest_app is not None and isinstance(self._rest_client, RESTClientImpl):
            # Callers may still hold the old client mid-request, so it stays open until the engine closes.
            self._retired_rest.append((self._rest_app, self._rest_client))
        previous_type = self._token_type
        self._rest_app, self._rest_client = rest_app, client
        self._token_type = token_type
        logger.warning(
            "Discord accepted the token as a %s token after startup; REST requests now authenticate as %s "
            "instead of %s. Pass --token-type %s to skip detection.",
            token_type,
            token_type,
            previous_type,
            token_type,
        )
        self._me = None
        with contextlib.suppress(Exception):
            self._me = await client.fetch_my_user()

    def _claim_data_dir(self) -> None:
        if self._data_dir_claim is None:
            self._data_dir_claim = claim_client_data_dir(self._config.db_path)

    def _release_data_dir(self) -> None:
        claim, self._data_dir_claim = self._data_dir_claim, None
        release_client_data_dir(claim)

    async def _start_bot(self, bot: GatewayBot) -> None:
        try:
            if self._config.startup_sync_timeout > 0:
                await asyncio.wait_for(bot.start(), timeout=self._config.startup_sync_timeout)
            else:
                await bot.start()
        except BaseException:
            self._unregister_gateway_listeners()
            with contextlib.suppress(Exception):
                if getattr(bot, "is_alive", False):
                    await bot.close()
                else:
                    bot_rest = getattr(bot, "rest", None)
                    if isinstance(bot_rest, RESTClientImpl) and bot_rest.is_alive:
                        await bot_rest.close()
            raise

    def _on_token_rotated(self, token: str) -> None:
        self._token = token
        bot_rest = getattr(self._token_refresh_bot, "rest", None)
        if self._rest_client is not None and self._rest_client is not bot_rest:
            self._rest_client.set_token(token)

    def _wire_token_refresh(self, bot: GatewayBot) -> None:
        if self._token_refresh_bot is not bot:
            self._unwire_token_refresh()
        bot.add_token_refresh_listener(self._on_token_rotated)
        self._token_refresh_bot = bot
        current = getattr(bot, "token", None)
        if (
            self._injected_bot
            and getattr(bot, "is_alive", False)
            and isinstance(current, str)
            and current != self._token
        ):
            self._on_token_rotated(current)

    def _unwire_token_refresh(self) -> None:
        bot, self._token_refresh_bot = self._token_refresh_bot, None
        if bot is not None:
            with contextlib.suppress(Exception):
                bot.remove_token_refresh_listener(self._on_token_rotated)

    async def _start_owned_gateway(self, *, detect: bool) -> None:
        if self._token_type == "user":
            await self._start_user_gateway()
            return
        try:
            await self._start_negotiated_gateway()
        except Exception as exc:
            if not detect or not _is_authentication_failure(exc):
                raise
            await confirm_user_token(self._token, exc, budget=self._probe_budget())
            logger.warning(
                "Discord rejected the token as a bot token and accepted it as a user token; starting a user "
                "session. Pass --token-type user to skip the bot attempt."
            )
            self._token_type = "user"
            self._apply_safe_pacing()
            await self._start_user_gateway()

    async def _start_user_gateway(self) -> None:
        bot = self._create_gateway_bot(Intents.ALL)
        self._wire_token_refresh(bot)
        self._register_gateway_listeners(bot)
        await self._start_bot(bot)

        self._bot = bot
        self._owns_bot = True
        self._active_intents = Intents.ALL
        if not self._injected_rest:
            self._rest_client = bot.rest
        await self._sync_existing_cache_to_store()

    async def _start_negotiated_gateway(self) -> None:
        candidates = parse_intent_candidates(self._config.intents)
        initial_intents = candidates[0]

        for idx, candidate in enumerate(candidates):
            bot = self._create_gateway_bot(candidate)
            self._wire_token_refresh(bot)
            self._register_gateway_listeners(bot)
            try:
                await self._start_bot(bot)
            except BaseException as exc:
                if isinstance(exc, Exception) and _is_disallowed_intents_error(exc) and idx + 1 < len(candidates):
                    next_candidate = candidates[idx + 1]
                    dropped = initial_intents & ~next_candidate
                    dropped_names = ", ".join(_intent_names(dropped)) or str(dropped)
                    active_names = ", ".join(_intent_names(next_candidate)) or str(next_candidate)
                    self._degraded_intents_warning = (
                        f"Discord rejected privileged Gateway intents ({dropped_names}); "
                        f"automatically degraded to ({active_names}). Enable Privileged Gateway "
                        f"Intents in the Discord Developer Portal for full member/presence/content access."
                    )
                    logger.warning("%s", self._degraded_intents_warning)
                    continue
                raise

            self._bot = bot
            self._owns_bot = True
            self._active_intents = candidate
            if not self._injected_rest:
                self._rest_client = bot.rest
            await self._sync_existing_cache_to_store()
            return

    async def _cleanup_resources(self) -> None:
        if self._reprobe_task is not None:
            reprobe_task, self._reprobe_task = self._reprobe_task, None
            reprobe_task.cancel()
            await asyncio.wait({reprobe_task})

        self._unregister_gateway_listeners()
        self._unwire_token_refresh()

        if self._started_injected_rest and isinstance(self._rest_client, RESTClientImpl):
            with contextlib.suppress(Exception):
                await self._rest_client.close()
            self._started_injected_rest = False

        if self._owns_bot and self._bot is not None:
            with contextlib.suppress(Exception):
                if getattr(self._bot, "is_alive", False):
                    await self._bot.close()
            self._bot = None
            self._owns_bot = False
            if not self._injected_rest:
                self._rest_client = None

        if self._owns_rest:
            if isinstance(self._rest_client, RESTClientImpl):
                with contextlib.suppress(Exception):
                    await self._rest_client.close()
            if self._rest_app is not None:
                with contextlib.suppress(Exception):
                    await self._rest_app.close()
            self._rest_client = None
            self._rest_app = None
            self._owns_rest = False

        for retired_app, retired_client in self._retired_rest:
            with contextlib.suppress(Exception):
                await retired_client.close()
            with contextlib.suppress(Exception):
                await retired_app.close()
        self._retired_rest.clear()

        if self._owns_store and self._store.is_open:
            await self._store.close()

        self._gateway_ready = False
        self._me = None
        self._release_data_dir()
        self._mode = self._config.mode
        self._token_type = None
        self._token_type_error = None
        self._started = False

    async def close(self) -> None:
        """Cleanly unsubscribe Gateway listeners, close owned network clients, and close SQLite."""
        async with self._lifecycle_lock:
            await self._cleanup_resources()

    # ------------------------------------------------------------------
    # Gateway Live Event Ingestion -> MessageStore
    # ------------------------------------------------------------------

    def _register_gateway_listeners(self, bot: GatewayBot) -> None:
        self._unregister_gateway_listeners()
        if not hasattr(bot, "subscribe"):
            return

        registrations: list[tuple[type[Any], Callable[[Any], Coroutine[Any, Any, None]]]] = [
            (ShardReadyEvent, self._on_shard_ready),
            (GuildAvailableEvent, self._on_guild_available),
            (GuildJoinEvent, self._on_guild_available),
            (GuildUpdateEvent, self._on_guild_update),
            (GuildChannelCreateEvent, self._on_guild_channel_upsert),
            (GuildChannelUpdateEvent, self._on_guild_channel_upsert),
            (GuildThreadCreateEvent, self._on_guild_thread_upsert),
            (GuildThreadUpdateEvent, self._on_guild_thread_upsert),
            (MessageCreateEvent, self._on_message_create),
            (MessageUpdateEvent, self._on_message_update),
            (MessageDeleteEvent, self._on_message_delete),
            (GuildBulkMessageDeleteEvent, self._on_bulk_message_delete),
            (ReactionAddEvent, self._on_reaction_add),
            (ReactionDeleteEvent, self._on_reaction_delete),
            (ReactionDeleteAllEvent, self._on_reaction_delete_all),
            (ReactionDeleteEmojiEvent, self._on_reaction_delete_emoji),
        ]

        for event_type, callback in registrations:
            bot.subscribe(event_type, callback)
        self._subscribed_bot = bot
        self._subscriptions = registrations

    def _unregister_gateway_listeners(self) -> None:
        if self._subscribed_bot is not None and hasattr(self._subscribed_bot, "unsubscribe"):
            for event_type, callback in self._subscriptions:
                with contextlib.suppress(Exception):
                    self._subscribed_bot.unsubscribe(event_type, callback)
        self._subscribed_bot = None
        self._subscriptions = []

    async def _sync_existing_cache_to_store(self) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open or self.cache is None:
            return

        guilds = [
            guild_to_meta(g) for g in self.cache.get_guilds_view().values() if self._config.is_guild_allowed(int(g.id))
        ]
        if guilds:
            await self._store.upsert_guilds_meta(guilds)

        channels_meta = [
            channel_to_meta(ch)
            for ch in self.cache.get_guild_channels_view().values()
            if self._config.is_guild_allowed(int(ch.guild_id))
        ]
        threads_meta = [
            channel_to_meta(th)
            for th in self.cache.get_threads_view().values()
            if self._config.is_guild_allowed(int(th.guild_id))
        ]
        all_channels = [*channels_meta, *threads_meta]
        if all_channels:
            await self._store.upsert_channels_meta(all_channels)

    async def _resolve_known_channel_guild_id(self, channel_id: int) -> int | None:
        if self.cache is not None:
            ch = self.cache.get_guild_channel(Snowflake(channel_id)) or self.cache.get_thread(Snowflake(channel_id))
            if ch is not None:
                return int(ch.guild_id)
        if self._store.is_open:
            meta = await self._store.get_channel_meta(channel_id)
            if meta is not None:
                return meta.guild_id
        return None

    def _is_event_guild_allowed(self, guild_id: int | None) -> bool:
        if self._config.allowed_guild_ids is None:
            return True
        if guild_id is None:
            return False
        return self._config.is_guild_allowed(guild_id)

    async def _on_shard_ready(self, event: ShardReadyEvent) -> None:
        self._me = event.my_user
        self._gateway_ready = True
        if self._token_type == "user":
            await self._sync_existing_cache_to_store()

    async def _on_guild_available(self, event: GuildAvailableEvent | GuildJoinEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        gid = int(event.guild.id)
        if not self._config.is_guild_allowed(gid):
            return

        await self._store.upsert_guild_meta(guild_to_meta(event.guild))
        metas = [channel_to_meta(ch) for ch in event.channels.values()]
        metas.extend(channel_to_meta(th) for th in event.threads.values())
        if metas:
            await self._store.upsert_channels_meta(metas)

    async def _on_guild_update(self, event: GuildUpdateEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        if not self._config.is_guild_allowed(int(event.guild.id)):
            return
        await self._store.upsert_guild_meta(guild_to_meta(event.guild))

    async def _on_guild_channel_upsert(self, event: GuildChannelCreateEvent | GuildChannelUpdateEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        if not self._config.is_guild_allowed(int(event.channel.guild_id)):
            return
        await self._store.upsert_channel_meta(channel_to_meta(event.channel))

    async def _on_guild_thread_upsert(self, event: GuildThreadCreateEvent | GuildThreadUpdateEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        if not self._config.is_guild_allowed(int(event.thread.guild_id)):
            return
        await self._store.upsert_channel_meta(channel_to_meta(event.thread))

    async def _on_message_create(self, event: MessageCreateEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        raw_gid = event.message.guild_id
        guild_id = (
            int(raw_gid) if raw_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        stored = message_to_stored(event.message, guild_id_override=guild_id)
        await self._store.upsert_message(stored)

    async def _on_message_update(self, event: MessageUpdateEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        raw_gid = event.message.guild_id
        guild_id = (
            int(raw_gid) if raw_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return

        has_snapshots = event.message.message_snapshots is not msgspec.UNSET and bool(event.message.message_snapshots)
        needs_existing = (
            event.message.attachments is not msgspec.UNSET
            or event.message.embeds is not msgspec.UNSET
            or event.message.components is not msgspec.UNSET
            or event.message.poll is not msgspec.UNSET
            or event.message.stickers is not msgspec.UNSET
            or has_snapshots
        ) and (
            event.message.attachments is msgspec.UNSET
            or event.message.embeds is msgspec.UNSET
            or event.message.components is msgspec.UNSET
            or event.message.poll is msgspec.UNSET
            or not has_snapshots
        )
        existing_stored = await self._store.get_message(int(event.message_id)) if needs_existing else None
        kwargs = partial_message_update_kwargs(event.message, existing=existing_stored)
        updated = await self._store.apply_partial_update(int(event.message_id), **kwargs)
        if not updated and event.message.author is not msgspec.UNSET:
            await self._store.upsert_message(message_to_stored(event.message, guild_id_override=guild_id))

    async def _on_message_delete(self, event: MessageDeleteEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        ev_gid = getattr(event, "guild_id", None)
        guild_id = (
            int(ev_gid) if ev_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        await self._store.delete_message(int(event.message_id))

    async def _on_bulk_message_delete(self, event: GuildBulkMessageDeleteEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        if not self._config.is_guild_allowed(int(event.guild_id)):
            return
        await self._store.bulk_delete_messages([int(mid) for mid in event.message_ids])

    async def _on_reaction_add(self, event: ReactionAddEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        ev_gid = getattr(event, "guild_id", None)
        guild_id = (
            int(ev_gid) if ev_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        key = reaction_emoji_key(event.emoji_name, event.emoji_id)
        if key:
            await self._store.adjust_reaction(int(event.message_id), key, delta=1)

    async def _on_reaction_delete(self, event: ReactionDeleteEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        ev_gid = getattr(event, "guild_id", None)
        guild_id = (
            int(ev_gid) if ev_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        key = reaction_emoji_key(event.emoji_name, event.emoji_id)
        if key:
            await self._store.adjust_reaction(int(event.message_id), key, delta=-1)

    async def _on_reaction_delete_all(self, event: ReactionDeleteAllEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        ev_gid = getattr(event, "guild_id", None)
        guild_id = (
            int(ev_gid) if ev_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        await self._store.clear_reactions(int(event.message_id))

    async def _on_reaction_delete_emoji(self, event: ReactionDeleteEmojiEvent) -> None:
        if not self._config.auto_index_gateway or not self._store.is_open:
            return
        ev_gid = getattr(event, "guild_id", None)
        guild_id = (
            int(ev_gid) if ev_gid is not None else await self._resolve_known_channel_guild_id(int(event.channel_id))
        )
        if not self._is_event_guild_allowed(guild_id):
            return
        key = reaction_emoji_key(event.emoji_name, event.emoji_id)
        if key:
            await self._store.clear_reactions(int(event.message_id), emoji_key=key)

    # ------------------------------------------------------------------
    # Guardrail Helpers
    # ------------------------------------------------------------------

    def require_write(self) -> None:
        """Raise `PermissionError` if `config.read_only` is enabled."""
        if self._config.read_only:
            msg = "Write operation denied: Cord MCP is configured in read-only mode (CORD_MCP_READ_ONLY=true)."
            raise PermissionError(msg)

    def require_guild_allowed(self, guild_id: Snowflakeish | str | None) -> None:
        """Raise `PermissionError` if `guild_id` is not permitted by `config.allowed_guild_ids`."""
        resolved_gid = int(_to_snowflake(guild_id)) if guild_id is not None else None
        if not self._config.is_guild_allowed(resolved_gid):
            msg = f"Access to guild {resolved_gid!r} is denied by CORD_MCP_ALLOWED_GUILDS."
            raise PermissionError(msg)

    async def ensure_channel_access(self, channel_id: Snowflakeish | str) -> int | None:
        """Resolve `channel_id`'s parent `guild_id` (cache -> store -> REST) and enforce guild allowlist."""
        cid = _to_snowflake(channel_id)
        int_cid = int(cid)

        if self.cache is not None:
            cached = self.cache.get_guild_channel(cid) or self.cache.get_thread(cid)
            if cached is not None:
                gid = int(cached.guild_id)
                self.require_guild_allowed(gid)
                return gid

        if self._store.is_open:
            meta = await self._store.get_channel_meta(int_cid)
            if meta is not None:
                self.require_guild_allowed(meta.guild_id)
                return meta.guild_id

        channel = await self.rest.fetch_channel(cid)
        raw_gid = (
            int(channel.guild_id)
            if isinstance(channel, (GuildChannel, GuildThreadChannel))
            else getattr(channel, "guild_id", None)
        )
        resolved_gid = int(raw_gid) if raw_gid is not None else None
        self.require_guild_allowed(resolved_gid)

        if isinstance(channel, (GuildChannel, GuildThreadChannel)) and self._store.is_open:
            await self._store.upsert_channel_meta(channel_to_meta(channel))

        return resolved_gid

    # ------------------------------------------------------------------
    # Cache-First + REST-Fallback Read Helpers
    # ------------------------------------------------------------------

    async def _ensure_me(self) -> OwnUser:
        if self.me is not None:
            return self.me
        me_user = await self.rest.fetch_my_user()
        self._me = me_user
        return me_user

    async def get_status(self) -> dict[str, Any]:
        """Return comprehensive runtime, Gateway, cache, security guardrail, and SQLite FTS5 store status."""
        store_stats_dict: dict[str, Any] | None = None
        if self._store.is_open:
            stats = await self._store.get_stats(guild_ids=self._config.allowed_guild_ids)
            store_stats_dict = dataclasses.asdict(stats)

        cache_summary: dict[str, int] | None = None
        if self.cache is not None:
            allowed_guilds = [
                g for g in self.cache.get_guilds_view().values() if self._config.is_guild_allowed(int(g.id))
            ]
            if self._config.allowed_guild_ids is None:
                channels_count = len(self.cache.get_guild_channels_view())
                threads_count = len(self.cache.get_threads_view())
                messages_count = len(self.cache.get_messages_view())
            else:
                channels_count = sum(
                    1
                    for ch in self.cache.get_guild_channels_view().values()
                    if self._config.is_guild_allowed(int(ch.guild_id))
                )
                threads_count = sum(
                    1
                    for th in self.cache.get_threads_view().values()
                    if self._config.is_guild_allowed(int(th.guild_id))
                )
                messages_count = 0
                for cached_msg in self.cache.get_messages_view().values():
                    msg_gid_raw = getattr(cached_msg, "guild_id", None)
                    if msg_gid_raw is not None:
                        msg_gid: int | None = int(msg_gid_raw)
                    else:
                        msg_ch = self.cache.get_guild_channel(cached_msg.channel_id) or self.cache.get_thread(
                            cached_msg.channel_id
                        )
                        msg_gid = int(msg_ch.guild_id) if msg_ch is not None else None
                    if self._config.is_guild_allowed(msg_gid):
                        messages_count += 1

            cache_summary = {
                "guilds": len(allowed_guilds),
                "channels": channels_count,
                "threads": threads_count,
                "users": len(self.cache.get_users_view()),
                "messages": messages_count,
            }

        me_user = self.me
        active_intent_list = _intent_names(self._active_intents) if self._active_intents is not None else None
        allowed_guilds_list = (
            sorted(str(gid) for gid in self._config.allowed_guild_ids)
            if self._config.allowed_guild_ids is not None
            else None
        )

        return {
            "mode": self._mode,
            "token_type": self._token_type,
            "token_rotated": self._token != self._config.token,
            "gateway_ready": self.is_gateway_ready,
            "bot_user": serialize_user(me_user) if me_user is not None else None,
            "user": serialize_user(me_user) if me_user is not None else None,
            "active_intents": active_intent_list,
            "degraded_intents_warning": self._degraded_intents_warning,
            "read_only": self._config.read_only,
            "allowed_guilds": allowed_guilds_list,
            "cache": cache_summary,
            "store": store_stats_dict,
        }

    async def list_guilds(self) -> list[PartialGuild]:
        """List accessible guilds (cache-first, falling back to REST `fetch_my_guilds`), filtered by allowlist."""
        if self.cache is not None:
            cached_guilds = [
                g for g in self.cache.get_guilds_view().values() if self._config.is_guild_allowed(int(g.id))
            ]
            if cached_guilds:
                return sorted(cached_guilds, key=lambda g: (g.name.lower(), int(g.id)))

        fetched: list[PartialGuild] = await _collect_iterator(self.rest.fetch_my_guilds())
        allowed = [g for g in fetched if self._config.is_guild_allowed(int(g.id))]
        if self._config.auto_index_rest and self._store.is_open and allowed:
            await self._store.upsert_guilds_meta([guild_to_meta(g) for g in allowed])
        return sorted(allowed, key=lambda g: (g.name.lower(), int(g.id)))

    async def get_guild(self, guild_id: Snowflakeish | str) -> Guild | RESTGuild:
        """Fetch a guild by ID (cache-first, falling back to `rest.fetch_guild`)."""
        gid = _to_snowflake(guild_id)
        self.require_guild_allowed(gid)

        if self.cache is not None:
            cached = self.cache.get_guild(gid)
            if cached is not None:
                return cached

        guild = await self.rest.fetch_guild(gid)
        if self._config.auto_index_rest and self._store.is_open:
            await self._store.upsert_guild_meta(guild_to_meta(guild))
        return guild

    async def get_guild_channels(self, guild_id: Snowflakeish | str) -> list[GuildChannel]:
        """List all channels in a guild sorted by `(position, id)` (cache-first + REST fallback)."""
        gid = _to_snowflake(guild_id)
        self.require_guild_allowed(gid)

        if self.cache is not None:
            cached_view = self.cache.get_guild_channels_view_for_guild(gid)
            if cached_view:
                return sorted(
                    cached_view.values(),
                    key=lambda ch: (ch.position if isinstance(ch, PermissibleGuildChannel) else 0, int(ch.id)),
                )

        fetched = list(await self.rest.fetch_guild_channels(gid))
        if self._config.auto_index_rest and self._store.is_open and fetched:
            await self._store.upsert_channels_meta([channel_to_meta(ch) for ch in fetched])
        return sorted(
            fetched, key=lambda ch: (ch.position if isinstance(ch, PermissibleGuildChannel) else 0, int(ch.id))
        )

    async def get_channel(self, channel_id: Snowflakeish | str) -> PartialChannel:
        """Fetch a channel or thread by ID (cache-first + REST fallback), enforcing guild allowlist."""
        cid = _to_snowflake(channel_id)

        if self.cache is not None:
            cached = self.cache.get_guild_channel(cid) or self.cache.get_thread(cid)
            if cached is not None:
                self.require_guild_allowed(cached.guild_id)
                return cached

        channel = await self.rest.fetch_channel(cid)
        raw_gid = (
            int(channel.guild_id)
            if isinstance(channel, (GuildChannel, GuildThreadChannel))
            else getattr(channel, "guild_id", None)
        )
        self.require_guild_allowed(int(raw_gid) if raw_gid is not None else None)

        if (
            isinstance(channel, (GuildChannel, GuildThreadChannel))
            and self._config.auto_index_rest
            and self._store.is_open
        ):
            await self._store.upsert_channel_meta(channel_to_meta(channel))
        return channel

    async def get_guild_roles(self, guild_id: Snowflakeish | str) -> dict[Snowflake, Role]:
        """Return `{role_id: Role}` mapping for a guild (cache-first + REST fallback)."""
        gid = _to_snowflake(guild_id)
        self.require_guild_allowed(gid)

        if self.cache is not None:
            cached_roles = self.cache.get_roles_view_for_guild(gid)
            if cached_roles:
                return dict(cached_roles)

        roles = await self.rest.fetch_roles(gid)
        return {r.id: r for r in roles}

    async def get_member(self, guild_id: Snowflakeish | str, user_id: Snowflakeish | str) -> Member:
        """Fetch a guild `Member` (cache-first + REST fallback)."""
        gid = _to_snowflake(guild_id)
        uid = _to_snowflake(user_id)
        self.require_guild_allowed(gid)

        if self.cache is not None:
            cached = self.cache.get_member(gid, uid)
            if cached is not None:
                return cached

        return await self.rest.fetch_member(gid, uid)

    async def list_members(
        self, guild_id: Snowflakeish | str, *, limit: int = 100, query: str | None = None
    ) -> list[Member]:
        """List or search guild members (uses `search_members` for queries, cache if sufficient, else `fetch_members`)."""
        gid = _to_snowflake(guild_id)
        self.require_guild_allowed(gid)
        clamped_limit = max(1, min(1000, int(limit)))

        if query is not None and query.strip():
            found = await self.rest.search_members(gid, query.strip())
            return list(found)[:clamped_limit]

        if self.cache is not None:
            view = self.cache.get_members_view_for_guild(gid)
            guild_obj = self.cache.get_guild(gid)
            expected_count = guild_obj.member_count if isinstance(guild_obj, GatewayGuild) else None
            if len(view) >= clamped_limit or (
                expected_count is not None and len(view) >= expected_count and len(view) > 0
            ):
                return list(view.values())[:clamped_limit]

        fetched_members: list[Member] = await _collect_iterator(self.rest.fetch_members(gid), limit=clamped_limit)
        return fetched_members

    async def get_effective_permissions(
        self,
        guild_id: Snowflakeish | str,
        user_id: Snowflakeish | str | None = None,
        *,
        channel_id: Snowflakeish | str | None = None,
    ) -> Permissions:
        """Compute effective Discord API v10 guild or channel permissions (defaults `user_id` to bot's own ID)."""
        gid = _to_snowflake(guild_id)
        self.require_guild_allowed(gid)

        target_uid = _to_snowflake(user_id) if user_id is not None else (await self._ensure_me()).id

        guild = await self.get_guild(gid)
        if int(target_uid) == int(guild.owner_id):
            return Permissions.all_permissions()

        roles: dict[Snowflake, Role] = (
            dict(guild.roles) if isinstance(guild, RESTGuild) and guild.roles else await self.get_guild_roles(gid)
        )
        member = await self.get_member(gid, target_uid)

        if channel_id is None:
            base = calculate_base_permissions(
                member.id, member.role_ids, guild_id=gid, owner_id=guild.owner_id, roles=roles
            )
            if not (base & Permissions.ADMINISTRATOR) and member.raw_communication_disabled_until is not None:
                import datetime

                if member.raw_communication_disabled_until > datetime.datetime.now(datetime.UTC):
                    base &= Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY
            return base

        ch = await self.get_channel(channel_id)
        if isinstance(ch, GuildThreadChannel):
            parent = await self.get_channel(ch.parent_id)
            overwrites: dict[Snowflake, PermissionOverwrite] = (
                dict(parent.permission_overwrites) if isinstance(parent, PermissibleGuildChannel) else {}
            )
            return calculate_channel_permissions(
                member.id,
                member.role_ids,
                guild_id=gid,
                owner_id=guild.owner_id,
                roles=roles,
                permission_overwrites=overwrites,
                channel_type=ch.type,
                is_thread=True,
                is_thread_locked=ch.metadata.is_locked,
                communication_disabled_until=member.raw_communication_disabled_until,
            )

        if isinstance(ch, PermissibleGuildChannel):
            return calculate_channel_permissions(
                member.id,
                member.role_ids,
                guild_id=gid,
                owner_id=guild.owner_id,
                roles=roles,
                permission_overwrites=ch.permission_overwrites,
                channel_type=ch.type,
                is_thread=False,
                communication_disabled_until=member.raw_communication_disabled_until,
            )

        return calculate_base_permissions(
            member.id, member.role_ids, guild_id=gid, owner_id=guild.owner_id, roles=roles
        )

    # ------------------------------------------------------------------
    # High-Throughput Message Reading & Incremental Backfill
    # ------------------------------------------------------------------

    async def read_channel_messages(
        self,
        channel_id: Snowflakeish | str,
        *,
        limit: int = 50,
        before: Snowflakeish | str | None = None,
        after: Snowflakeish | str | None = None,
        around: Snowflakeish | str | None = None,
    ) -> list[StoredMessage]:
        """Read `1..1000` messages from a channel, auto-indexing into SQLite FTS5 and sorting oldest->newest."""
        provided_cursors = sum(x is not None for x in (before, after, around))
        if provided_cursors > 1:
            msg = "Only one of 'before', 'after', or 'around' may be specified at a time."
            raise ValueError(msg)

        cid = _to_snowflake(channel_id)
        guild_id = await self.ensure_channel_access(cid)

        effective_limit = max(1, min(1000, int(limit)))
        if around is not None:
            effective_limit = min(effective_limit, 100)

        before_arg: serde.UnsetOr[Snowflake] = _to_snowflake(before) if before is not None else msgspec.UNSET
        after_arg: serde.UnsetOr[Snowflake] = _to_snowflake(after) if after is not None else msgspec.UNSET
        around_arg: serde.UnsetOr[Snowflake] = _to_snowflake(around) if around is not None else msgspec.UNSET

        iterator = self.rest.fetch_messages(cid, before=before_arg, after=after_arg, around=around_arg)
        fetch_limit = 100 if around is not None else effective_limit
        raw_messages: list[Message] = await _collect_iterator(iterator, limit=fetch_limit)

        stored = [message_to_stored(m, guild_id_override=guild_id) for m in raw_messages]
        stored.sort(key=lambda m: m.message_id)

        if self._config.auto_index_rest and self._store.is_open and stored:
            await self._store.upsert_messages(stored)

        if around is not None and len(stored) > effective_limit:
            target_id = int(_to_snowflake(around))
            idx = next((i for i, sm in enumerate(stored) if sm.message_id >= target_id), len(stored) - 1)
            start = max(0, min(idx - (effective_limit // 2), len(stored) - effective_limit))
            stored = stored[start : start + effective_limit]

        return stored

    async def _fetch_message_batch(
        self, channel_id: Snowflake, *, limit: int, before: Snowflake | None = None, after: Snowflake | None = None
    ) -> list[Message]:
        before_arg: serde.UnsetOr[Snowflake] = before if before is not None else msgspec.UNSET
        after_arg: serde.UnsetOr[Snowflake] = after if after is not None else msgspec.UNSET
        iterator = self.rest.fetch_messages(channel_id, before=before_arg, after=after_arg)
        return await _collect_iterator(iterator, limit=limit)

    async def backfill_channel(
        self, channel_id: Snowflakeish | str, *, max_messages: int = 500, mode: BackfillMode = "incremental"
    ) -> dict[str, Any]:
        """Backfill message history for a channel into SQLite FTS5 using watermark-aware pagination."""
        if mode not in ("incremental", "backward", "full"):
            msg = f"Invalid backfill mode {mode!r}; expected 'incremental', 'backward', or 'full'."
            raise ValueError(msg)

        budget = max(1, min(int(max_messages), self._config.max_backfill_per_call))
        cid = _to_snowflake(channel_id)
        int_cid = int(cid)
        guild_id = await self.ensure_channel_access(cid)

        sync_state = await self._store.get_sync_state(int_cid)
        oldest_seen: int | None = sync_state.oldest_message_id if sync_state is not None else None
        newest_seen: int | None = sync_state.newest_message_id if sync_state is not None else None
        fully_backfilled = bool(sync_state.fully_backfilled) if sync_state is not None else False
        fetched_ids: set[int] = set()

        def _record_bounds(batch_stored: Sequence[StoredMessage]) -> None:
            nonlocal oldest_seen, newest_seen
            for sm in batch_stored:
                fetched_ids.add(sm.message_id)
                if oldest_seen is None or sm.message_id < oldest_seen:
                    oldest_seen = sm.message_id
                if newest_seen is None or sm.message_id > newest_seen:
                    newest_seen = sm.message_id

        async def _ingest_batch(raw_batch: Sequence[Message]) -> list[StoredMessage]:
            fresh = [
                message_to_stored(m, guild_id_override=guild_id) for m in raw_batch if int(m.id) not in fetched_ids
            ]
            if fresh:
                _record_bounds(fresh)
                await self._store.upsert_messages(fresh)
            return fresh

        remaining = budget

        # 1. Incremental phase (for "incremental" or "full")
        if mode in ("incremental", "full"):
            if sync_state is not None and sync_state.newest_message_id is not None:
                after_cursor = sync_state.newest_message_id
                while remaining > 0:
                    batch_limit = min(100, remaining)
                    raw_batch = await self._fetch_message_batch(cid, limit=batch_limit, after=Snowflake(after_cursor))
                    if not raw_batch:
                        break
                    ingested = await _ingest_batch(raw_batch)
                    remaining -= len(ingested)
                    max_batch_id = max(int(m.id) for m in raw_batch)
                    if len(raw_batch) < batch_limit or max_batch_id <= after_cursor:
                        break
                    after_cursor = max_batch_id
            else:
                # Never synced before: pull latest messages up to `remaining`
                before_cursor: int | None = None
                requested_initial = remaining
                pulled_initial = 0
                while remaining > 0:
                    batch_limit = min(100, remaining)
                    raw_batch = await self._fetch_message_batch(
                        cid, limit=batch_limit, before=Snowflake(before_cursor) if before_cursor is not None else None
                    )
                    if not raw_batch:
                        fully_backfilled = True
                        break
                    ingested = await _ingest_batch(raw_batch)
                    pulled_initial += len(ingested)
                    remaining -= len(ingested)
                    min_batch_id = min(int(m.id) for m in raw_batch)
                    if len(raw_batch) < batch_limit:
                        if pulled_initial < requested_initial:
                            fully_backfilled = True
                        break
                    if before_cursor is not None and min_batch_id >= before_cursor:
                        break
                    before_cursor = min_batch_id

        # 2. Backward phase (for "backward", or remaining budget in "full")
        if (mode == "backward" or (mode == "full" and not fully_backfilled)) and remaining > 0:
            backward_cursor: int | None = oldest_seen
            requested_backward = remaining
            pulled_backward = 0
            while remaining > 0:
                batch_limit = min(100, remaining)
                raw_batch = await self._fetch_message_batch(
                    cid, limit=batch_limit, before=Snowflake(backward_cursor) if backward_cursor is not None else None
                )
                if not raw_batch:
                    fully_backfilled = True
                    break
                ingested = await _ingest_batch(raw_batch)
                pulled_backward += len(ingested)
                remaining -= len(ingested)
                min_batch_id = min(int(m.id) for m in raw_batch)
                if len(raw_batch) < batch_limit:
                    if batch_limit == 100 or pulled_backward < requested_backward:
                        fully_backfilled = True
                    break
                if backward_cursor is not None and min_batch_id >= backward_cursor:
                    break
                backward_cursor = min_batch_id

        updated_state = await self._store.update_sync_state(
            int_cid,
            guild_id=guild_id,
            oldest_message_id=oldest_seen,
            newest_message_id=newest_seen,
            fully_backfilled=fully_backfilled,
        )

        report = BackfillReport(
            channel_id=str(int_cid),
            guild_id=str(guild_id) if guild_id is not None else None,
            mode=mode,
            fetched_count=len(fetched_ids),
            oldest_message_id=(
                str(updated_state.oldest_message_id) if updated_state.oldest_message_id is not None else None
            ),
            newest_message_id=(
                str(updated_state.newest_message_id) if updated_state.newest_message_id is not None else None
            ),
            fully_backfilled=updated_state.fully_backfilled,
            total_indexed_in_channel=updated_state.indexed_count,
        )
        return report.to_dict()

    async def backfill_guild(
        self,
        guild_id: Snowflakeish | str,
        *,
        max_messages_per_channel: int = 200,
        channel_ids: Sequence[Snowflakeish | str] | None = None,
        include_active_threads: bool = True,
        mode: BackfillMode = "incremental",
    ) -> dict[str, Any]:
        """Backfill all accessible text/announcement/voice/stage channels and active threads in a guild."""
        if mode not in ("incremental", "backward", "full"):
            msg = f"Invalid backfill mode {mode!r}; expected 'incremental', 'backward', or 'full'."
            raise ValueError(msg)

        gid = _to_snowflake(guild_id)
        int_gid = int(gid)
        self.require_guild_allowed(gid)

        guild = await self.get_guild(gid)
        if self._store.is_open:
            await self._store.upsert_guild_meta(guild_to_meta(guild))

        all_guild_channels = await self.get_guild_channels(gid)
        channels_by_id: dict[int, GuildChannel] = {int(ch.id): ch for ch in all_guild_channels}

        eligible_channels: list[GuildChannel | GuildThreadChannel] = [
            ch for ch in all_guild_channels if int(ch.type) in _BACKFILLABLE_CHANNEL_TYPES
        ]

        if include_active_threads:
            active_threads: list[GuildThreadChannel] = []
            with contextlib.suppress(ForbiddenError, NotFoundError):
                fetched_threads = await self.rest.fetch_active_threads(gid)
                active_threads = list(fetched_threads)
            if active_threads and self._store.is_open:
                await self._store.upsert_channels_meta([channel_to_meta(th) for th in active_threads])
            seen_ids = {int(c.id) for c in eligible_channels}
            for th in active_threads:
                if int(th.id) not in seen_ids:
                    eligible_channels.append(th)
                    seen_ids.add(int(th.id))

        if channel_ids is not None:
            requested_ids = {int(_to_snowflake(c)) for c in channel_ids}
            filtered: list[GuildChannel | GuildThreadChannel] = [
                ch for ch in eligible_channels if int(ch.id) in requested_ids
            ]
            found_ids = {int(ch.id) for ch in filtered}
            for missing_id in requested_ids - found_ids:
                with contextlib.suppress(ForbiddenError, NotFoundError):
                    fetched_ch = await self.get_channel(missing_id)
                    if (
                        isinstance(fetched_ch, (GuildChannel, GuildThreadChannel))
                        and int(fetched_ch.guild_id) == int_gid
                    ):
                        filtered.append(fetched_ch)
            eligible_channels = filtered

        # Attempt to resolve bot member & roles once for fast local permission filtering
        bot_member: Member | None = None
        roles: dict[Snowflake, Role] | None = None
        with contextlib.suppress(Exception):
            me_user = await self._ensure_me()
            bot_member = await self.get_member(gid, me_user.id)
            roles = (
                dict(guild.roles) if isinstance(guild, RESTGuild) and guild.roles else await self.get_guild_roles(gid)
            )

        required_perms = Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY
        remaining_total_budget = self._config.max_backfill_per_call
        per_channel_cap = max(1, int(max_messages_per_channel))

        channel_reports: list[dict[str, Any]] = []
        skipped_channels: list[dict[str, Any]] = []
        total_fetched = 0

        for ch in eligible_channels:
            ch_id_str = str(int(ch.id))
            if bot_member is not None and roles:
                if int(bot_member.id) == int(guild.owner_id):
                    perms = Permissions.all_permissions()
                elif isinstance(ch, GuildThreadChannel):
                    parent_ch = channels_by_id.get(int(ch.parent_id))
                    overwrites: Mapping[Snowflake, PermissionOverwrite] = (
                        parent_ch.permission_overwrites if isinstance(parent_ch, PermissibleGuildChannel) else {}
                    )
                    perms = calculate_channel_permissions(
                        bot_member.id,
                        bot_member.role_ids,
                        guild_id=gid,
                        owner_id=guild.owner_id,
                        roles=roles,
                        permission_overwrites=overwrites,
                        channel_type=ch.type,
                        is_thread=True,
                        is_thread_locked=ch.metadata.is_locked,
                        communication_disabled_until=bot_member.raw_communication_disabled_until,
                    )
                elif isinstance(ch, PermissibleGuildChannel):
                    perms = calculate_channel_permissions(
                        bot_member.id,
                        bot_member.role_ids,
                        guild_id=gid,
                        owner_id=guild.owner_id,
                        roles=roles,
                        permission_overwrites=ch.permission_overwrites,
                        channel_type=ch.type,
                        is_thread=False,
                        communication_disabled_until=bot_member.raw_communication_disabled_until,
                    )
                else:
                    perms = required_perms

                if (perms & required_perms) != required_perms:
                    skipped_channels.append({"channel_id": ch_id_str, "name": ch.name, "reason": "missing_permissions"})
                    continue

            if remaining_total_budget <= 0:
                skipped_channels.append({"channel_id": ch_id_str, "name": ch.name, "reason": "budget_exhausted"})
                continue

            ch_budget = min(per_channel_cap, remaining_total_budget)
            try:
                report = await self.backfill_channel(ch.id, max_messages=ch_budget, mode=mode)
            except ForbiddenError:
                skipped_channels.append({"channel_id": ch_id_str, "name": ch.name, "reason": "forbidden"})
                continue
            except NotFoundError:
                skipped_channels.append({"channel_id": ch_id_str, "name": ch.name, "reason": "not_found"})
                continue

            report_with_name = {**report, "channel_name": ch.name}
            channel_reports.append(report_with_name)
            fetched_here = int(report["fetched_count"])
            total_fetched += fetched_here
            remaining_total_budget -= fetched_here

        return {
            "guild_id": str(int_gid),
            "guild_name": guild.name,
            "mode": mode,
            "total_fetched": total_fetched,
            "backfilled_channels_count": len(channel_reports),
            "skipped_channels_count": len(skipped_channels),
            "channels": channel_reports,
            "skipped_channels": skipped_channels,
        }
