"""Events fired when users begin typing in channels."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("DMTypingEvent", "GuildTypingEvent", "TypingEvent")

import datetime
import typing

from cord_mcp.discord import guilds, intents, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_TYPING, intents.Intents.DM_MESSAGE_TYPING)
class TypingEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Base event fired when a user begins typing in a channel."""

    channel_id: snowflakes.Snowflake
    """ID of the channel that this event concerns."""

    timestamp: datetime.datetime
    """Timestamp of when this typing event started."""

    @property
    def user_id(self) -> snowflakes.Snowflake:
        """ID of the user who triggered this typing event."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_TYPING)
class GuildTypingEvent(TypingEvent, frozen=True, kw_only=True):
    """Event fired when a user starts typing in a guild channel."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    member: guilds.Member
    """Object of the member who triggered this typing event."""

    @property
    @typing.override
    def user_id(self) -> snowflakes.Snowflake:
        return self.member.id


@base_events.requires_intents(intents.Intents.DM_MESSAGE_TYPING)
class DMTypingEvent(TypingEvent, frozen=True, kw_only=True):
    """Event fired when a user starts typing in a DM channel."""

    user_id: snowflakes.Snowflake
    """ID of the user who triggered this typing event."""
