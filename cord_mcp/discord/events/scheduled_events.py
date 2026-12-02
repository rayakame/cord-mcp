"""Events fired for guild scheduled event related changes."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ScheduledEventCreateEvent",
    "ScheduledEventDeleteEvent",
    "ScheduledEventEvent",
    "ScheduledEventUpdateEvent",
    "ScheduledEventUserAddEvent",
    "ScheduledEventUserRemoveEvent",
)

import typing

from cord_mcp.discord import intents, scheduled_events, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any scheduled event related events."""

    @property
    def event_id(self) -> snowflakes.Snowflake:
        """ID of the scheduled event."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventCreateEvent(ScheduledEventEvent, frozen=True, kw_only=True):
    """Event fired when a guild scheduled event is created."""

    event: scheduled_events.ScheduledEvent
    """The scheduled event that was created."""

    @property
    @typing.override
    def event_id(self) -> snowflakes.Snowflake:
        return self.event.id


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventDeleteEvent(ScheduledEventEvent, frozen=True, kw_only=True):
    """Event fired when a guild scheduled event is deleted."""

    event: scheduled_events.ScheduledEvent
    """The scheduled event that was deleted."""

    @property
    @typing.override
    def event_id(self) -> snowflakes.Snowflake:
        return self.event.id


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventUpdateEvent(ScheduledEventEvent, frozen=True, kw_only=True):
    """Event fired when a guild scheduled event is updated."""

    event: scheduled_events.ScheduledEvent
    """The scheduled event that was updated."""

    @property
    @typing.override
    def event_id(self) -> snowflakes.Snowflake:
        return self.event.id


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventUserAddEvent(ScheduledEventEvent, frozen=True, kw_only=True):
    """Event fired when a user subscribes to a guild scheduled event."""

    event_id: snowflakes.Snowflake
    """ID of the scheduled event that the user was added to."""

    user_id: snowflakes.Snowflake
    """ID of the user that was added to the scheduled event."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that the scheduled event belongs to."""


@base_events.requires_intents(intents.Intents.GUILD_SCHEDULED_EVENTS)
class ScheduledEventUserRemoveEvent(ScheduledEventEvent, frozen=True, kw_only=True):
    """Event fired when a user unsubscribes from a guild scheduled event."""

    event_id: snowflakes.Snowflake
    """ID of the scheduled event that the user was removed from."""

    user_id: snowflakes.Snowflake
    """ID of the user that was removed from the scheduled event."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that the scheduled event belongs to."""
