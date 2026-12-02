"""Events pertaining to soundboard sounds within guilds."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "SoundboardSoundCreateEvent",
    "SoundboardSoundDeleteEvent",
    "SoundboardSoundEvent",
    "SoundboardSoundUpdateEvent",
    "SoundboardSoundsEvent",
    "SoundboardSoundsUpdateEvent",
)

import typing

from cord_mcp.discord import intents, snowflakes, soundboard
from cord_mcp.discord.events import base_events, guild_events, shard_events


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class SoundboardSoundEvent(guild_events.GuildEvent, frozen=True, kw_only=True):
    """Event base for any event that involves guild soundboard sounds."""


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class SoundboardSoundCreateEvent(SoundboardSoundEvent, frozen=True, kw_only=True):
    """Event fired when a guild soundboard sound is created."""

    sound: soundboard.SoundboardSound
    """The created sound."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        assert self.sound.guild_id is not None
        return self.sound.guild_id


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class SoundboardSoundUpdateEvent(SoundboardSoundEvent, frozen=True, kw_only=True):
    """Event fired when a guild soundboard sound is updated."""

    sound: soundboard.SoundboardSound
    """The sound after the update."""

    old_sound: soundboard.SoundboardSound | None = None
    """The sound before the update, or `None` if missing from cache."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        assert self.sound.guild_id is not None
        return self.sound.guild_id


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class SoundboardSoundDeleteEvent(SoundboardSoundEvent, frozen=True, kw_only=True):
    """Event fired when a guild soundboard sound is deleted."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    sound_id: snowflakes.Snowflake
    """ID of the deleted sound."""

    old_sound: soundboard.SoundboardSound | None = None
    """The deleted sound, or `None` if missing from cache."""


@base_events.requires_intents(intents.Intents.GUILD_EMOJIS)
class SoundboardSoundsUpdateEvent(SoundboardSoundEvent, frozen=True, kw_only=True):
    """Event fired when multiple guild soundboard sounds are updated at once."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    sounds: typing.Sequence[soundboard.SoundboardSound]
    """The updated sounds."""

    old_sounds: typing.Sequence[soundboard.SoundboardSound] | None = None
    """The updated sounds as they were before the update, or `None` if soundboard cache is disabled."""


class SoundboardSoundsEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event fired with a guild's soundboard sounds after they were requested."""

    guild_id: snowflakes.Snowflake
    """ID of the guild the sounds belong to."""

    sounds: typing.Sequence[soundboard.SoundboardSound]
    """All soundboard sounds of the guild."""
