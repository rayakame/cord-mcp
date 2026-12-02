"""Events that fire when stage instances are created/updated/deleted."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "StageInstanceCreateEvent",
    "StageInstanceDeleteEvent",
    "StageInstanceEvent",
    "StageInstanceUpdateEvent",
)

import typing

from cord_mcp.discord import intents
from cord_mcp.discord.events import base_events, shard_events
from cord_mcp.discord.stage_instances import StageInstance


@base_events.requires_intents(intents.Intents.GUILDS)
class StageInstanceEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any event that involves stage instances."""

    stage_instance: StageInstance
    """Stage instance that this event relates to."""


@base_events.requires_intents(intents.Intents.GUILDS)
class StageInstanceCreateEvent(StageInstanceEvent, frozen=True, kw_only=True):
    """Event fired when a stage instance is created."""


@base_events.requires_intents(intents.Intents.GUILDS)
class StageInstanceUpdateEvent(StageInstanceEvent, frozen=True, kw_only=True):
    """Event fired when a stage instance is updated."""


@base_events.requires_intents(intents.Intents.GUILDS)
class StageInstanceDeleteEvent(StageInstanceEvent, frozen=True, kw_only=True):
    """Event fired when a stage instance is deleted."""
