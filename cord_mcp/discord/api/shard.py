# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Provides an interface for gateway shard implementations to conform to."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("ChannelInfoField", "GatewayShard")

import abc
import typing

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.internal import enums

if typing.TYPE_CHECKING:
    import datetime

    from cord_mcp.discord import capabilities as capabilities_
    from cord_mcp.discord import channels, guilds, presences, snowflakes
    from cord_mcp.discord import intents as intents_
    from cord_mcp.discord import users as users_


@typing.final
class ChannelInfoField(str, enums.Enum):
    """Fields which can be requested through [`cord_mcp.discord.api.shard.GatewayShard.request_channel_info`][]."""

    STATUS = "status"
    """The voice channel status."""

    VOICE_START_TIME = "voice_start_time"
    """When the ongoing voice session in the voice channel started."""


class GatewayShard(abc.ABC):
    """Interface for a definition of a v10 compatible websocket gateway.

    Each instance should represent a single shard.
    """

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def capabilities(self) -> capabilities_.GatewayCapabilities:
        """Capabilities set on this shard."""

    @property
    @abc.abstractmethod
    def heartbeat_latency(self) -> float:
        """Shard's most recent heartbeat latency.

        If the information is not yet available, then this will be
        `float('nan')` instead.
        """

    @property
    @abc.abstractmethod
    def id(self) -> int:
        """0-based shard ID for this shard."""

    @property
    @abc.abstractmethod
    def intents(self) -> intents_.Intents:
        """Intents set on this shard."""

    @property
    @abc.abstractmethod
    def is_alive(self) -> bool:
        """Whether the shard is alive."""

    @property
    @abc.abstractmethod
    def is_connected(self) -> bool:
        """Whether the shard is connected."""

    @property
    @abc.abstractmethod
    def shard_count(self) -> int:
        """Return the total number of shards expected in the entire application."""

    @abc.abstractmethod
    def get_user_id(self) -> snowflakes.Snowflake:
        """Return the user ID.

        Returns
        -------
        cord_mcp.discord.snowflakes.Snowflake
            The user ID for the application user.

        Raises
        ------
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        """

    @abc.abstractmethod
    async def close(self) -> None:
        """Close the websocket if it is connected."""

    @abc.abstractmethod
    async def join(self) -> None:
        """Wait indefinitely until the websocket closes.

        This can be placed in a task and cancelled without affecting the
        websocket runtime itself.
        """

    @abc.abstractmethod
    async def start(self) -> None:
        """Start the shard, wait for it to become ready."""

    @abc.abstractmethod
    async def update_presence(
        self,
        *,
        idle_since: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        afk: serde.UnsetOr[bool] = msgspec.UNSET,
        activity: serde.UnsetNoneOr[presences.Activity] = msgspec.UNSET,
        status: serde.UnsetOr[presences.Status] = msgspec.UNSET,
    ) -> None:
        """Update the presence of the shard user.

        If the shard is not alive, no physical data will be sent, however,
        the new presence settings will be remembered for when the shard
        does connect.

        Parameters
        ----------
        idle_since
            The datetime that the user started being idle. If unset, this
            will not be changed.
        afk
            Whether to mark the user as AFK. If unset, this will not be
            changed.
        activity
            The activity to appear to be playing. If unset, this will not be
            changed.
        status
            The web status to show. If unset, this will not be changed.

        Raises
        ------
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        """

    @abc.abstractmethod
    async def update_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels.GuildVoiceChannel] | None,
        *,
        self_mute: serde.UnsetOr[bool] = msgspec.UNSET,
        self_deaf: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        """Update the voice state for this shard in a given guild.

        Parameters
        ----------
        guild
            The guild or guild ID to update the voice state for.
        channel
            The channel or channel ID to update the voice state for. If [`None`][]
            then the bot will leave the voice channel that it is in for the
            given guild.
        self_mute
            If specified and [`True`][], the bot will mute itself in that
            voice channel. If [`False`][], then it will unmute itself.
        self_deaf
            If specified and [`True`][], the bot will deafen itself in that
            voice channel. If [`False`][], then it will undeafen itself.

        Raises
        ------
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        cord_mcp.discord.errors.SessionInvalidatedError
            If a new session was started while waiting to send the payload.
        """

    @abc.abstractmethod
    async def request_guild_members(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        include_presences: serde.UnsetOr[bool] = msgspec.UNSET,
        query: str = "",
        limit: int = 0,
        users: serde.UnsetOr[snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        nonce: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Request for a guild chunk.

        !!! note
            To request the full list of members, set `query` to `""` (empty
            string) and `limit` to `0`.

        Parameters
        ----------
        guild
            The guild to request chunk for.
        include_presences
            If provided, whether to request presences.
        query
            If not `""`, request the members which username starts with the string.
        limit
            Maximum number of members to send matching the query.
        users
            If provided, the users to request for.
        nonce
            If provided, the nonce to be sent with guild chunks.

        Raises
        ------
        ValueError
            If trying to specify `users` with `query`/`limit`, if `limit` is not between
            0 and 100, both inclusive or if `users` length is over 100.
        cord_mcp.discord.errors.MissingIntentError
            When trying to request presences without the [`cord_mcp.discord.intents.Intents.GUILD_MEMBERS`][] or when trying to
            request the full list of members without [`cord_mcp.discord.intents.Intents.GUILD_PRESENCES`][].
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        cord_mcp.discord.errors.SessionInvalidatedError
            If a new session was started while waiting to send the payload.
        """

    @abc.abstractmethod
    async def request_soundboard_sounds(self, guilds: snowflakes.SnowflakeishSequence[guilds.PartialGuild], /) -> None:
        """Request the soundboard sounds of the given guilds.

        The response arrives as one [`cord_mcp.discord.events.soundboard_events.SoundboardSoundsEvent`][] per guild.

        Parameters
        ----------
        guilds
            The guilds to request sounds for.

        Raises
        ------
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        """

    @abc.abstractmethod
    async def request_channel_info(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], *, fields: typing.Sequence[ChannelInfoField]
    ) -> None:
        """Request ephemeral channel data for the channels of a guild.

        The response will be dispatched as a
        [`cord_mcp.discord.events.shard_events.ChannelInfoEvent`][].

        Parameters
        ----------
        guild
            The guild to request channel info for.
        fields
            The fields to request.

        Raises
        ------
        cord_mcp.discord.errors.ComponentStateConflictError
            When the shard is not connected so it cannot be interacted with.
        cord_mcp.discord.errors.SessionInvalidatedError
            If a new session was started while waiting to send the payload.
        """
