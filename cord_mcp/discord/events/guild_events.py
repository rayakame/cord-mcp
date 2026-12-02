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
"""Events that fire when something occurs within a guild."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AuditLogEntryCreateEvent",
    "BanCreateEvent",
    "BanDeleteEvent",
    "BanEvent",
    "EmojisUpdateEvent",
    "GuildAvailableEvent",
    "GuildEvent",
    "GuildJoinEvent",
    "GuildLeaveEvent",
    "GuildUnavailableEvent",
    "GuildUpdateEvent",
    "GuildVisibilityEvent",
    "IntegrationCreateEvent",
    "IntegrationDeleteEvent",
    "IntegrationEvent",
    "IntegrationUpdateEvent",
    "PresenceUpdateEvent",
    "StickersUpdateEvent",
)

import typing

import msgspec

from cord_mcp.discord import audit_logs, guilds, intents, serde, snowflakes, users, voices
from cord_mcp.discord import channels as channels_
from cord_mcp.discord import emojis as emojis_
from cord_mcp.discord import presences as presences_
from cord_mcp.discord import soundboard as soundboard_
from cord_mcp.discord import stickers as stickers_
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(
    intents.Intents.GUILDS,
    intents.Intents.GUILD_MODERATION,
    intents.Intents.GUILD_EMOJIS,
    intents.Intents.GUILD_PRESENCES,
)
class GuildEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any guild-bound event."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event relates to."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildVisibilityEvent(GuildEvent, frozen=True, kw_only=True):
    """Event base for any event that changes the visibility of a guild.

    This includes when a guild becomes available after an outage, when a
    guild becomes available on startup, when a guild becomes unavailable due
    to an outage, when the user is kicked/banned/leaves a guild, or when
    the user joins a new guild.
    """


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildAvailableEvent(GuildVisibilityEvent, frozen=True, kw_only=True):
    """Event fired when a guild becomes available.

    This will occur on startup or after outages.
    """

    guild: guilds.GatewayGuild
    """Guild that just became available."""

    emojis: typing.Mapping[snowflakes.Snowflake, emojis_.KnownCustomEmoji] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of emoji IDs to the emojis in the guild."""

    stickers: typing.Mapping[snowflakes.Snowflake, stickers_.GuildSticker] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of sticker IDs to the stickers in the guild."""

    soundboard_sounds: typing.Mapping[snowflakes.Snowflake, soundboard_.SoundboardSound] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of sound IDs to the soundboard sounds in the guild."""

    roles: typing.Mapping[snowflakes.Snowflake, guilds.Role] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of role IDs to the roles in the guild."""

    channels: typing.Mapping[snowflakes.Snowflake, channels_.PermissibleGuildChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of channel IDs to the channels in the guild."""

    threads: typing.Mapping[snowflakes.Snowflake, channels_.GuildThreadChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of channel IDs to the threads in the guild."""

    members: typing.Mapping[snowflakes.Snowflake, guilds.Member] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of user IDs to the members in the guild."""

    presences: typing.Mapping[snowflakes.Snowflake, presences_.MemberPresence] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of user IDs to the presences for the guild."""

    voice_states: typing.Mapping[snowflakes.Snowflake, voices.VoiceState] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of user IDs to the voice states active in this guild."""

    chunk_nonce: str | None = None
    """Nonce used to request the member chunks for this guild."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.guild.id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildJoinEvent(GuildVisibilityEvent, frozen=True, kw_only=True):
    """Event fired when the bot joins a new guild."""

    guild: guilds.GatewayGuild
    """The guild the bot just joined."""

    emojis: typing.Mapping[snowflakes.Snowflake, emojis_.KnownCustomEmoji] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of emoji IDs to the emojis in the guild."""

    stickers: typing.Mapping[snowflakes.Snowflake, stickers_.GuildSticker] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of sticker IDs to the stickers in the guild."""

    soundboard_sounds: typing.Mapping[snowflakes.Snowflake, soundboard_.SoundboardSound] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of sound IDs to the soundboard sounds in the guild."""

    roles: typing.Mapping[snowflakes.Snowflake, guilds.Role] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of role IDs to the roles in the guild."""

    channels: typing.Mapping[snowflakes.Snowflake, channels_.PermissibleGuildChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of channel IDs to the channels in the guild."""

    threads: typing.Mapping[snowflakes.Snowflake, channels_.GuildThreadChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of channel IDs to the threads in the guild."""

    members: typing.Mapping[snowflakes.Snowflake, guilds.Member] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of user IDs to the members in the guild."""

    presences: typing.Mapping[snowflakes.Snowflake, presences_.MemberPresence] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of user IDs to the presences for the guild."""

    voice_states: typing.Mapping[snowflakes.Snowflake, voices.VoiceState] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of user IDs to the voice states active in this guild."""

    chunk_nonce: str | None = None
    """Nonce used to request the member chunks for this guild."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.guild.id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildLeaveEvent(GuildVisibilityEvent, frozen=True, kw_only=True):
    """Event fired when the bot is banned/kicked/leaves a guild.

    This will also fire if the guild was deleted.
    """

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    old_guild: guilds.GatewayGuild | None = None
    """The old guild object, if previously cached."""


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildUnavailableEvent(GuildVisibilityEvent, frozen=True, kw_only=True):
    """Event fired when a guild becomes unavailable because of an outage."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildUpdateEvent(GuildEvent, frozen=True, kw_only=True):
    """Event fired when an existing guild is updated."""

    guild: guilds.GatewayGuild
    """Guild that was just updated."""

    old_guild: guilds.GatewayGuild | None = None
    """The old guild object, if previously cached."""

    emojis: typing.Mapping[snowflakes.Snowflake, emojis_.KnownCustomEmoji] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of emoji IDs to the emojis in the guild."""

    stickers: typing.Mapping[snowflakes.Snowflake, stickers_.GuildSticker] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of sticker IDs to the stickers in the guild."""

    roles: typing.Mapping[snowflakes.Snowflake, guilds.Role] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of role IDs to the roles in the guild."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.guild.id


@base_events.requires_intents(intents.Intents.GUILD_MODERATION)
class BanEvent(GuildEvent, frozen=True, kw_only=True):
    """Event base for any guild ban or unban."""

    @property
    def user(self) -> users.User:
        """User that this ban event affects."""
        raise NotImplementedError

    @property
    def user_id(self) -> snowflakes.Snowflake:
        """User ID of the user that got banned or unbanned."""
        return self.user.id


@base_events.requires_intents(intents.Intents.GUILD_MODERATION)
class BanCreateEvent(BanEvent, frozen=True, kw_only=True):
    """Event that is fired when a user is banned from a guild."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    user: users.User
    """User that this ban event affects."""


@base_events.requires_intents(intents.Intents.GUILD_MODERATION)
class BanDeleteEvent(BanEvent, frozen=True, kw_only=True):
    """Event that is fired when a user is unbanned from a guild."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    user: users.User
    """User that this ban event affects."""


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class EmojisUpdateEvent(GuildEvent, frozen=True, kw_only=True):
    """Event that is fired when the emojis in a guild are updated."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    emojis: typing.Sequence[emojis_.KnownCustomEmoji]
    """Sequence of all emojis in this guild."""

    old_emojis: typing.Sequence[emojis_.KnownCustomEmoji] | None = None
    """Sequence of all old emojis in this guild, if previously cached."""


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class StickersUpdateEvent(GuildEvent, frozen=True, kw_only=True):
    """Event that is fired when the stickers in a guild are updated."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    stickers: typing.Sequence[stickers_.GuildSticker]
    """Sequence of all stickers in this guild."""

    old_stickers: typing.Sequence[stickers_.GuildSticker] | None = None
    """Sequence of all old stickers in this guild, if previously cached."""


@base_events.requires_intents(intents.Intents.GUILD_INTEGRATIONS)
class IntegrationEvent(GuildEvent, frozen=True, kw_only=True):
    """Event base for any integration related events."""

    @property
    def application_id(self) -> snowflakes.Snowflake | None:
        """ID of Discord bot application this integration is connected to."""
        raise NotImplementedError

    @property
    def id(self) -> snowflakes.Snowflake:
        """ID of the integration."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILD_INTEGRATIONS)
class IntegrationCreateEvent(IntegrationEvent, frozen=True, kw_only=True):
    """Event that is fired when an integration is created in a guild."""

    integration: guilds.Integration
    """Integration that was created."""

    @property
    @typing.override
    def application_id(self) -> snowflakes.Snowflake | None:
        return self.integration.application.id if self.integration.application else None

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.integration.guild_id

    @property
    @typing.override
    def id(self) -> snowflakes.Snowflake:
        return self.integration.id


@base_events.requires_intents(intents.Intents.GUILD_INTEGRATIONS)
class IntegrationDeleteEvent(IntegrationEvent, frozen=True, kw_only=True):
    """Event that is fired when an integration is deleted in a guild."""

    id: snowflakes.Snowflake
    """ID of the integration."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    application_id: snowflakes.Snowflake | None = None
    """ID of Discord bot application this integration is connected to."""


@base_events.requires_intents(intents.Intents.GUILD_INTEGRATIONS)
class IntegrationUpdateEvent(IntegrationEvent, frozen=True, kw_only=True):
    """Event that is fired when an integration is updated in a guild."""

    integration: guilds.Integration
    """Integration that was updated."""

    @property
    @typing.override
    def application_id(self) -> snowflakes.Snowflake | None:
        return self.integration.application.id if self.integration.application else None

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.integration.guild_id

    @property
    @typing.override
    def id(self) -> snowflakes.Snowflake:
        return self.integration.id


@base_events.requires_intents(intents.Intents.GUILD_PRESENCES)
class PresenceUpdateEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event fired when a user in a guild updates their presence in a guild."""

    presence: presences_.MemberPresence
    """Member presence."""

    old_presence: presences_.MemberPresence | None = None
    """The old member presence object, if previously cached."""

    user: users.PartialUser | None = None
    """User that was updated, if user profile fields changed."""

    @property
    def user_id(self) -> snowflakes.Snowflake:
        """User ID of the user that updated their presence."""
        return self.presence.user_id

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """Guild ID that the presence was updated in."""
        return self.presence.guild_id


@base_events.requires_intents(intents.Intents.GUILD_MODERATION)
class AuditLogEntryCreateEvent(GuildEvent, frozen=True, kw_only=True):
    """Event sent when a guild audit log entry was created."""

    entry: audit_logs.AuditLogEntry
    """The created entry."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.entry.guild_id
