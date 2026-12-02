"""Events that fire for auto-moderation related changes."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AutoModActionExecutionEvent",
    "AutoModEvent",
    "AutoModRuleCreateEvent",
    "AutoModRuleDeleteEvent",
    "AutoModRuleUpdateEvent",
)

import typing

from cord_mcp.discord import auto_mod, intents, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.AUTO_MODERATION_CONFIGURATION, intents.Intents.AUTO_MODERATION_EXECUTION)
class AutoModEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Base class for auto-moderation gateway events."""


@base_events.requires_intents(intents.Intents.AUTO_MODERATION_CONFIGURATION)
class AutoModRuleCreateEvent(AutoModEvent, frozen=True, kw_only=True):
    """Event that's fired when an auto-moderation rule is created."""

    rule: auto_mod.AutoModRule
    """Object of the auto-moderation rule which was created."""


@base_events.requires_intents(intents.Intents.AUTO_MODERATION_CONFIGURATION)
class AutoModRuleUpdateEvent(AutoModEvent, frozen=True, kw_only=True):
    """Event that's fired when an auto-moderation rule is updated."""

    rule: auto_mod.AutoModRule
    """Object of the auto-moderation rule which was updated."""


@base_events.requires_intents(intents.Intents.AUTO_MODERATION_CONFIGURATION)
class AutoModRuleDeleteEvent(AutoModEvent, frozen=True, kw_only=True):
    """Event that's fired when an auto-moderation rule is deleted."""

    rule: auto_mod.AutoModRule
    """Object of the auto-moderation rule which was deleted."""


@base_events.requires_intents(intents.Intents.AUTO_MODERATION_EXECUTION)
class AutoModActionExecutionEvent(AutoModEvent, frozen=True, kw_only=True):
    """Event that's fired when an auto-mod action is executed."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this action was executed in."""

    action: auto_mod.PartialAutoModAction
    """Object of the action which was executed."""

    rule_id: snowflakes.Snowflake
    """ID of the rule which was triggered."""

    rule_trigger_type: auto_mod.AutoModTriggerType | None = None
    """Type of the rule which was triggered."""

    user_id: snowflakes.Snowflake
    """ID of the user who generated the context which triggered this."""

    channel_id: snowflakes.Snowflake | None = None
    """ID of the channel the matching context was sent to."""

    message_id: snowflakes.Snowflake | None = None
    """ID of the message the matching context was sent in."""

    alert_system_message_id: snowflakes.Snowflake | None = None
    """ID of any system auto-moderation messages posted as a result of this action."""

    content: str | None = None
    """The user generated content which matched this rule."""

    matched_keyword: str | None = None
    """The word or phrase configured in the rule which was triggered, if it's a keyword trigger."""

    matched_content: str | None = None
    """The substring in content which triggered the rule."""
