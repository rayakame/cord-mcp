"""Core app interface for application implementations."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "CacheAware",
    "EventFactoryAware",
    "EventManagerAware",
    "ExecutorAware",
    "GatewayBotAware",
    "IntentsAware",
    "NetworkSettingsAware",
    "RESTAware",
    "Runnable",
    "ShardAware",
)

import abc
import typing

import msgspec

from cord_mcp.discord import presences, serde
from cord_mcp.discord.internal import fast_protocol

if typing.TYPE_CHECKING:
    import datetime
    from concurrent import futures

    from cord_mcp.discord import channels, guilds, snowflakes
    from cord_mcp.discord import intents as intents_
    from cord_mcp.discord import users as users_
    from cord_mcp.discord.api import cache as cache_
    from cord_mcp.discord.api import config
    from cord_mcp.discord.api import event_factory as event_factory_
    from cord_mcp.discord.api import event_manager as event_manager_
    from cord_mcp.discord.api import rest as rest_
    from cord_mcp.discord.api import shard as gateway_shard


@typing.runtime_checkable
class NetworkSettingsAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for any component aware of network settings."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def http_settings(self) -> config.HTTPSettings:
        """HTTP settings in use by this component."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def proxy_settings(self) -> config.ProxySettings:
        """Proxy settings in use by this component."""
        raise NotImplementedError


@typing.runtime_checkable
class EventManagerAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for an event manager-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def event_manager(self) -> event_manager_.EventManager:
        """Event manager for this object."""
        raise NotImplementedError


@typing.runtime_checkable
class ExecutorAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for an executor-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def executor(self) -> futures.Executor | None:
        """Executor to use for blocking operations."""
        raise NotImplementedError


@typing.runtime_checkable
class EventFactoryAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for an event factory-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def event_factory(self) -> event_factory_.EventFactory:
        """Event factory component."""
        raise NotImplementedError


@typing.runtime_checkable
class IntentsAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """A component that is aware of the application intents."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def intents(self) -> intents_.Intents:
        """Intents registered for the application."""
        raise NotImplementedError


@typing.runtime_checkable
class RESTAware(NetworkSettingsAware, ExecutorAware, fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for a REST-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def rest(self) -> rest_.RESTClient:
        """REST client to use for HTTP requests."""
        raise NotImplementedError


@typing.runtime_checkable
class ShardAware(
    IntentsAware, NetworkSettingsAware, ExecutorAware, fast_protocol.FastProtocolChecking, typing.Protocol
):
    """Structural supertype for a shard-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def heartbeat_latencies(self) -> typing.Mapping[int, float]:
        """Mapping of shard ID to heartbeat latency."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def heartbeat_latency(self) -> float:
        """Average heartbeat latency of all started shards."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def shards(self) -> typing.Mapping[int, gateway_shard.GatewayShard]:
        """Mapping of shards in this application instance."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def shard_count(self) -> int:
        """Number of shards in the total application."""
        raise NotImplementedError

    @abc.abstractmethod
    def get_me(self) -> users_.OwnUser | None:
        """Return the bot user, if known."""
        raise NotImplementedError

    @abc.abstractmethod
    async def update_presence(
        self,
        *,
        idle_since: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        status: serde.UnsetOr[presences.Status] = msgspec.UNSET,
        activity: serde.UnsetNoneOr[presences.Activity] = msgspec.UNSET,
        afk: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        """Update the presence on all shards."""
        raise NotImplementedError

    @abc.abstractmethod
    async def update_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels.GuildVoiceChannel] | None,
        *,
        self_mute: serde.UnsetOr[bool] = msgspec.UNSET,
        self_deaf: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        """Update the voice state for this bot in a given guild."""

    @abc.abstractmethod
    async def request_guild_members(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        include_presences: serde.UnsetOr[bool] = msgspec.UNSET,
        query: str = "",
        limit: int = 0,
        users: serde.UnsetOr[snowflakes.SnowflakeishSequence[users_.User]] = msgspec.UNSET,
        nonce: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Request for a guild chunk."""

    @abc.abstractmethod
    async def request_soundboard_sounds(self, guilds: snowflakes.SnowflakeishSequence[guilds.PartialGuild], /) -> None:
        """Request the soundboard sounds of the given guilds."""

    @abc.abstractmethod
    async def request_channel_info(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        fields: typing.Sequence[gateway_shard.ChannelInfoField],
    ) -> None:
        """Request ephemeral channel data for the channels of a guild."""


@typing.runtime_checkable
class CacheAware(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for a cache-aware object."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def cache(self) -> cache_.Cache:
        """Cache implementation for this object."""
        raise NotImplementedError


@typing.runtime_checkable
class Runnable(fast_protocol.FastProtocolChecking, typing.Protocol):
    """Structural supertype for an application which can be run independently."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def is_alive(self) -> bool:
        """Whether the application is running or not."""
        raise NotImplementedError

    @abc.abstractmethod
    async def close(self) -> None:
        """Kill the application by shutting all components down."""

    @abc.abstractmethod
    async def join(self) -> None:
        """Wait indefinitely until the application closes."""
        raise NotImplementedError

    @abc.abstractmethod
    def run(self) -> None:
        """Start the application and block until it's finished running."""
        raise NotImplementedError

    @abc.abstractmethod
    async def start(self) -> None:
        """Start the application and then return."""
        raise NotImplementedError


@typing.runtime_checkable
class GatewayBotAware(
    RESTAware,
    Runnable,
    ShardAware,
    EventFactoryAware,
    EventManagerAware,
    CacheAware,
    fast_protocol.FastProtocolChecking,
    typing.Protocol,
):
    """Structural supertype for a component that has all the gateway components."""

    __slots__ = ()
