"""Entities that are used to describe auto-moderation on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AutoModActionMetadata",
    "AutoModActionType",
    "AutoModBlockMemberAction",
    "AutoModBlockMessage",
    "AutoModEventType",
    "AutoModKeywordPresetType",
    "AutoModRule",
    "AutoModSendAlertMessage",
    "AutoModTimeout",
    "AutoModTriggerMetadata",
    "AutoModTriggerType",
    "ConcreteAutoModAction",
    "KeywordPresetTrigger",
    "KeywordTrigger",
    "MemberProfileTrigger",
    "MentionSpamTrigger",
    "PartialAutoModAction",
    "PartialAutoModTrigger",
    "SpamTrigger",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import serde, snowflakes
from cord_mcp.discord.internal import enums


class AutoModActionType(int, enums.Enum):
    """The type of an auto-moderation rule action."""

    BLOCK_MESSAGE = 1
    SEND_ALERT_MESSAGE = 2
    TIMEOUT = 3
    BLOCK_MEMBER_INTERACTION = 4


class AutoModEventType(int, enums.Enum):
    """Type of event to check for an auto-moderation rule."""

    MESSAGE_SEND = 1
    MEMBER_UPDATE = 2


class AutoModTriggerType(int, enums.Enum):
    """Type of trigger for an auto-moderation rule."""

    KEYWORD = 1
    SPAM = 3
    KEYWORD_PRESET = 4
    MENTION_SPAM = 5
    MEMBER_PROFILE = 6


class AutoModKeywordPresetType(int, enums.Enum):
    """Discord's KEYWORD_PRESET type."""

    PROFANITY = 1
    SEXUAL_CONTENT = 2
    SLURS = 3


class AutoModActionMetadata(msgspec.Struct, frozen=True, kw_only=True):
    """Wire metadata object nested inside an auto-moderation action payload."""

    custom_message: str | None = None
    channel_id: snowflakes.Snowflake | None = None
    duration_seconds: serde.SecondsDelta | None = None


class PartialAutoModAction(msgspec.Struct, frozen=True, kw_only=True):
    """Base class for an action which is executed when a rule is triggered."""

    @property
    def type(self) -> AutoModActionType:
        """The type of auto-moderation action."""
        raise NotImplementedError


class AutoModBlockMessage(PartialAutoModAction, frozen=True, kw_only=True, tag_field="type", tag=1):
    """Block the content of the triggering message."""

    custom_message: str | None = None
    """Additional explanation shown to members when their message is blocked."""

    metadata: AutoModActionMetadata | None = None
    """Wire action metadata unpacked into `custom_message`."""

    def __post_init__(self) -> None:
        if self.custom_message is None and self.metadata is not None and self.metadata.custom_message is not None:
            msgspec.structs.force_setattr(self, "custom_message", self.metadata.custom_message)

    @property
    @typing.override
    def type(self) -> AutoModActionType:
        return AutoModActionType.BLOCK_MESSAGE


class AutoModSendAlertMessage(PartialAutoModAction, frozen=True, kw_only=True, tag_field="type", tag=2):
    """Log the triggering content to a specific channel."""

    channel_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """ID of the channel to log trigger events to."""

    metadata: AutoModActionMetadata | None = None
    """Wire action metadata unpacked into `channel_id`."""

    def __post_init__(self) -> None:
        if self.channel_id == 0 and self.metadata is not None and self.metadata.channel_id is not None:
            msgspec.structs.force_setattr(self, "channel_id", self.metadata.channel_id)

    @property
    @typing.override
    def type(self) -> AutoModActionType:
        return AutoModActionType.SEND_ALERT_MESSAGE


class AutoModTimeout(PartialAutoModAction, frozen=True, kw_only=True, tag_field="type", tag=3):
    """Timeout the triggering message's author for a specified duration."""

    duration: serde.SecondsDelta = datetime.timedelta(0)
    """The total duration to timeout the user for."""

    metadata: AutoModActionMetadata | None = None
    """Wire action metadata unpacked into `duration`."""

    def __post_init__(self) -> None:
        if (
            self.duration.total_seconds() == 0
            and self.metadata is not None
            and self.metadata.duration_seconds is not None
        ):
            msgspec.structs.force_setattr(self, "duration", self.metadata.duration_seconds)

    @property
    @typing.override
    def type(self) -> AutoModActionType:
        return AutoModActionType.TIMEOUT


class AutoModBlockMemberAction(PartialAutoModAction, frozen=True, kw_only=True, tag_field="type", tag=4):
    """Prevents a member from using text, voice, or other interactions."""

    metadata: AutoModActionMetadata | None = None

    @property
    @typing.override
    def type(self) -> AutoModActionType:
        return AutoModActionType.BLOCK_MEMBER_INTERACTION


type ConcreteAutoModAction = AutoModBlockMessage | AutoModSendAlertMessage | AutoModTimeout | AutoModBlockMemberAction


class PartialAutoModTrigger(msgspec.Struct, frozen=True, kw_only=True):
    """Base class representing the content a rule triggers on."""

    type: AutoModTriggerType
    """The type of trigger."""


class KeywordTrigger(PartialAutoModTrigger, frozen=True, kw_only=True):
    """A trigger based on matching message content against a list of keywords."""

    type: AutoModTriggerType = AutoModTriggerType.KEYWORD
    keyword_filter: typing.Sequence[str] = ()
    regex_patterns: typing.Sequence[str] = ()
    allow_list: typing.Sequence[str] = ()


class SpamTrigger(PartialAutoModTrigger, frozen=True, kw_only=True):
    """A trigger based on Discord's spam detection."""

    type: AutoModTriggerType = AutoModTriggerType.SPAM


class KeywordPresetTrigger(PartialAutoModTrigger, frozen=True, kw_only=True):
    """A trigger based on a predefined set of presets provided by Discord."""

    type: AutoModTriggerType = AutoModTriggerType.KEYWORD_PRESET
    allow_list: typing.Sequence[str] = ()
    presets: typing.Sequence[AutoModKeywordPresetType] = ()


class MentionSpamTrigger(PartialAutoModTrigger, frozen=True, kw_only=True):
    """A trigger based on matching mention spams in message content."""

    type: AutoModTriggerType = AutoModTriggerType.MENTION_SPAM
    mention_total_limit: int = 0
    mention_raid_protection_enabled: bool = False


class MemberProfileTrigger(PartialAutoModTrigger, frozen=True, kw_only=True):
    """A trigger based on matching user profile content against a list of keywords."""

    type: AutoModTriggerType = AutoModTriggerType.MEMBER_PROFILE
    keyword_filter: typing.Sequence[str] = ()
    regex_patterns: typing.Sequence[str] = ()
    allow_list: typing.Sequence[str] = ()


class AutoModTriggerMetadata(msgspec.Struct, frozen=True, kw_only=True):
    """Wire `trigger_metadata` payload unpacked into `AutoModRule.trigger`."""

    keyword_filter: typing.Sequence[str] = ()
    regex_patterns: typing.Sequence[str] = ()
    presets: typing.Sequence[AutoModKeywordPresetType] = ()
    allow_list: typing.Sequence[str] = ()
    mention_total_limit: int = 0
    mention_raid_protection_enabled: bool = False


def _build_trigger(trigger_type: AutoModTriggerType, meta: AutoModTriggerMetadata | None) -> PartialAutoModTrigger:
    m = meta or AutoModTriggerMetadata()
    if trigger_type == AutoModTriggerType.KEYWORD:
        return KeywordTrigger(keyword_filter=m.keyword_filter, regex_patterns=m.regex_patterns, allow_list=m.allow_list)
    if trigger_type == AutoModTriggerType.SPAM:
        return SpamTrigger()
    if trigger_type == AutoModTriggerType.KEYWORD_PRESET:
        return KeywordPresetTrigger(allow_list=m.allow_list, presets=m.presets)
    if trigger_type == AutoModTriggerType.MENTION_SPAM:
        return MentionSpamTrigger(
            mention_total_limit=m.mention_total_limit,
            mention_raid_protection_enabled=m.mention_raid_protection_enabled,
        )
    if trigger_type == AutoModTriggerType.MEMBER_PROFILE:
        return MemberProfileTrigger(
            keyword_filter=m.keyword_filter, regex_patterns=m.regex_patterns, allow_list=m.allow_list
        )
    return PartialAutoModTrigger(type=trigger_type)


class AutoModRule(snowflakes.Unique, frozen=True, kw_only=True):
    """Auto moderation rule which defines how user content is filtered."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this rule belongs to."""

    name: str
    """The rule's name."""

    creator_id: snowflakes.Snowflake
    """ID of the user who originally created this rule."""

    event_type: AutoModEventType
    """The type of event this rule triggers on."""

    trigger: PartialAutoModTrigger = msgspec.field(default_factory=SpamTrigger)
    """The content this rule triggers on."""

    trigger_type: AutoModTriggerType | None = None
    """Wire `trigger_type` field unpacked into `trigger` when decoding from JSON."""

    trigger_metadata: AutoModTriggerMetadata | None = None
    """Wire `trigger_metadata` field unpacked into `trigger` when decoding from JSON."""

    actions: typing.Sequence[ConcreteAutoModAction] = ()
    """Sequence of the actions which will execute when this rule is triggered."""

    is_enabled: bool = msgspec.field(name="enabled", default=True)
    """Whether this rule is enabled."""

    exempt_role_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="exempt_roles", default=())
    """A sequence of IDs of roles which aren't affected by this rule."""

    exempt_channel_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="exempt_channels", default=())
    """A sequence of IDs of channels which aren't affected by this rule."""

    def __post_init__(self) -> None:
        if self.trigger_type is not None:
            msgspec.structs.force_setattr(self, "trigger", _build_trigger(self.trigger_type, self.trigger_metadata))
