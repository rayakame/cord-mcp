"""Entities that are used to describe stage instances on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("StageInstance", "StageInstancePrivacyLevel")

import typing

import msgspec

from cord_mcp.discord import snowflakes
from cord_mcp.discord.internal import enums


@typing.final
class StageInstancePrivacyLevel(int, enums.Enum):
    """The privacy level of a stage instance."""

    PUBLIC = 1
    """The Stage instance is visible publicly."""

    GUILD_ONLY = 2
    """The Stage instance is visible to only guild members."""


class StageInstance(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a stage instance."""

    channel_id: snowflakes.Snowflake
    """The channel ID of the stage instance."""

    guild_id: snowflakes.Snowflake
    """The guild ID of the stage instance."""

    topic: str
    """The topic of the stage instance."""

    privacy_level: StageInstancePrivacyLevel
    """The privacy level of the stage instance."""

    discoverable_disabled: bool = False
    """Whether or not stage discovery is disabled."""

    scheduled_event_id: snowflakes.Snowflake | None = msgspec.field(name="guild_scheduled_event_id", default=None)
    """The ID of the scheduled event for this stage instance, if it exists."""
