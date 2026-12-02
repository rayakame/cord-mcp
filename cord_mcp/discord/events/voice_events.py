"""Events that fire when voice state changes."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "VoiceChannelEffectAnimationType",
    "VoiceChannelEffectSendEvent",
    "VoiceChannelStartTimeUpdateEvent",
    "VoiceChannelStatusUpdateEvent",
    "VoiceEvent",
    "VoiceStateUpdateEvent",
)

import datetime
import typing

from cord_mcp.discord import emojis as emojis_
from cord_mcp.discord import intents, snowflakes, voices
from cord_mcp.discord.events import base_events, shard_events
from cord_mcp.discord.internal import enums


class VoiceEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Base for any voice-related event."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild this event is for."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILD_VOICE_STATES)
class VoiceStateUpdateEvent(VoiceEvent, frozen=True, kw_only=True):
    """Event fired when a user changes their voice state."""

    old_state: voices.VoiceState | None = None
    """The old voice state, or `None` if missing from cache."""

    state: voices.VoiceState
    """Voice state that this update contained."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.state.guild_id


@base_events.requires_intents(intents.Intents.GUILDS)
class VoiceChannelStartTimeUpdateEvent(VoiceEvent, frozen=True, kw_only=True):
    """Event fired when the start time of a voice channel changes."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    channel_id: snowflakes.Snowflake
    """ID of the voice channel this event is for."""

    voice_start_time: datetime.datetime | None = None
    """When the ongoing voice session started, or `None` if ended."""


@base_events.requires_intents(intents.Intents.GUILDS)
class VoiceChannelStatusUpdateEvent(VoiceEvent, frozen=True, kw_only=True):
    """Event fired when the status of a voice channel changes."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    channel_id: snowflakes.Snowflake
    """ID of the voice channel this event is for."""

    status: str | None = None
    """The new voice channel status, or `None` if removed."""


@typing.final
class VoiceChannelEffectAnimationType(int, enums.Enum):
    """The type of animation of a voice channel effect."""

    PREMIUM = 0
    """A fun animation, sent by a Nitro subscriber."""

    BASIC = 1
    """The standard animation."""


@base_events.requires_intents(intents.Intents.GUILD_VOICE_STATES)
class VoiceChannelEffectSendEvent(VoiceEvent, frozen=True, kw_only=True):
    """Event fired when someone sends an effect in a voice channel."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    channel_id: snowflakes.Snowflake
    """ID of the voice channel the effect was sent in."""

    user_id: snowflakes.Snowflake
    """ID of the user who sent the effect."""

    emoji: emojis_.Emoji | None = None
    """The emoji of an emoji reaction or soundboard effect, if any."""

    animation_type: VoiceChannelEffectAnimationType | None = None
    """The animation type of an emoji reaction or soundboard effect, if any."""

    animation_id: int | None = None
    """ID of the emoji animation of an emoji reaction or soundboard effect, if any."""

    sound_id: snowflakes.Snowflake | None = None
    """ID of the soundboard sound of a soundboard effect, if any."""

    sound_volume: float | None = None
    """Volume of the soundboard sound of a soundboard effect, from 0 to 1, if any."""
