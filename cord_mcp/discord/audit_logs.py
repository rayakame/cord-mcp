"""Entities that are used to describe audit logs on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AuditLog",
    "AuditLogChange",
    "AuditLogChangeKey",
    "AuditLogEntry",
    "AuditLogEventType",
    "BaseAuditLogEntryInfo",
    "ChannelOverwriteEntryInfo",
    "ChannelPositionUpdateEntryInfo",
    "MemberDisconnectEntryInfo",
    "MemberMoveEntryInfo",
    "MemberPruneEntryInfo",
    "MessageBulkDeleteEntryInfo",
    "MessageDeleteEntryInfo",
    "MessagePinEntryInfo",
    "RolePositionUpdateEntryInfo",
    "VoiceChannelStatusCreateEntryInfo",
    "VoiceChannelStatusDeleteEntryInfo",
    "deserialize_audit_log",
    "deserialize_audit_log_entry",
)

import datetime
import logging
import typing
from collections.abc import Sequence as _SequenceABC

import msgspec

from cord_mcp.discord import auto_mod, channels, colors, errors, permissions, serde, snowflakes, stickers
from cord_mcp.discord import guilds as guild_models
from cord_mcp.discord import users as users_
from cord_mcp.discord import webhooks as webhooks_
from cord_mcp.discord.internal import collections, enums, time

if typing.TYPE_CHECKING:
    from cord_mcp.discord.internal import data_binding

_LOGGER: typing.Final[logging.Logger] = logging.getLogger("cord_mcp.discord.audit_logs")


@typing.final
class AuditLogChangeKey(str, enums.Enum):
    """Commonly known and documented keys for audit log change objects."""

    NAME = "name"
    DESCRIPTION = "description"
    ICON_HASH = "icon_hash"
    SPLASH_HASH = "splash_hash"
    DISCOVERY_SPLASH_HASH = "discovery_splash_hash"
    BANNER_HASH = "banner_hash"
    OWNER_ID = "owner_id"
    REGION = "region"
    PREFERRED_LOCALE = "preferred_locale"
    RTC_REGION = "rtc_region"
    AFK_CHANNEL_ID = "afk_channel_id"
    AFK_TIMEOUT = "afk_timeout"
    RULES_CHANNEL_ID = "rules_channel_id"
    PUBLIC_UPDATES_CHANNEL_ID = "public_updates_channel_id"
    MFA_LEVEL = "mfa_level"
    VERIFICATION_LEVEL = "verification_level"
    EXPLICIT_CONTENT_FILTER = "explicit_content_filter"
    DEFAULT_MESSAGE_NOTIFICATIONS = "default_message_notifications"
    VANITY_URL_CODE = "vanity_url_code"
    PRUNE_DELETE_DAYS = "prune_delete_days"
    WIDGET_ENABLED = "widget_enabled"
    WIDGET_CHANNEL_ID = "widget_channel_id"
    POSITION = "position"
    TOPIC = "topic"
    BITRATE = "bitrate"
    DEFAULT_AUTO_ARCHIVE_DURATION = "default_auto_archive_duration"
    PERMISSION_OVERWRITES = "permission_overwrites"
    NSFW = "nsfw"
    APPLICATION_ID = "application_id"
    ARCHIVED = "archived"
    AUTO_ARCHIVE_DURATION = "auto_archive_duration"
    PERMISSIONS = "permissions"
    USER_LIMIT = "user_limit"
    COLOR = "color"
    COLORS = "colors"
    COMMAND_ID = "command_id"
    HOIST = "hoist"
    MENTIONABLE = "mentionable"
    ALLOW = "allow"
    DENY = "deny"
    INVITE_CODE = "code"
    CHANNEL_ID = "channel_id"
    INVITER_ID = "inviter_id"
    MAX_USES = "max_uses"
    USES = "uses"
    MAX_AGE = "max_age"
    TEMPORARY = "temporary"
    DEAF = "deaf"
    MUTE = "mute"
    NICK = "nick"
    AVATAR_HASH = "avatar_hash"
    ID = "id"
    INVITABLE = "invitable"
    LOCKED = "locked"
    TYPE = "type"
    ENABLE_EMOTICONS = "enable_emoticons"
    EXPIRE_BEHAVIOR = "expire_behavior"
    EXPIRE_GRACE_PERIOD = "expire_grace_period"
    RATE_LIMIT_PER_USER = "rate_limit_per_user"
    SYSTEM_CHANNEL_ID = "system_channel_id"
    TAGS = "tags"
    FORMAT_TYPE = "format_type"
    ASSETS = "asset"
    AVAILABLE = "available"
    GUILD_ID = "guild_id"
    COMMUNICATION_DISABLED_UNTIL = "communication_disabled_until"
    ADD_ROLE_TO_MEMBER = "$add"
    REMOVE_ROLE_FROM_MEMBER = "$remove"
    COLOUR = COLOR
    COLOURS = COLORS


class AuditLogChange(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a change made to an audit log entry's target entity."""

    key: AuditLogChangeKey
    """The name of the audit log change's key."""

    new_value: typing.Any = None
    """The new value of the key, if something was added or changed."""

    old_value: typing.Any = None
    """The old value of the key, if something was removed or changed."""


@typing.final
class AuditLogEventType(int, enums.Enum):
    """The type of event that occurred."""

    GUILD_UPDATE = 1
    CHANNEL_CREATE = 10
    CHANNEL_UPDATE = 11
    CHANNEL_DELETE = 12
    CHANNEL_OVERWRITE_CREATE = 13
    CHANNEL_OVERWRITE_UPDATE = 14
    CHANNEL_OVERWRITE_DELETE = 15
    CHANNEL_POSITION_UPDATE = 16
    MEMBER_KICK = 20
    MEMBER_PRUNE = 21
    MEMBER_BAN_ADD = 22
    MEMBER_BAN_REMOVE = 23
    MEMBER_UPDATE = 24
    MEMBER_ROLE_UPDATE = 25
    MEMBER_MOVE = 26
    MEMBER_DISCONNECT = 27
    BOT_ADD = 28
    ROLE_CREATE = 30
    ROLE_UPDATE = 31
    ROLE_DELETE = 32
    ROLE_POSITION_UPDATE = 33
    INVITE_CREATE = 40
    INVITE_UPDATE = 41
    INVITE_DELETE = 42
    WEBHOOK_CREATE = 50
    WEBHOOK_UPDATE = 51
    WEBHOOK_DELETE = 52
    EMOJI_CREATE = 60
    EMOJI_UPDATE = 61
    EMOJI_DELETE = 62
    MESSAGE_DELETE = 72
    MESSAGE_BULK_DELETE = 73
    MESSAGE_PIN = 74
    MESSAGE_UNPIN = 75
    INTEGRATION_CREATE = 80
    INTEGRATION_UPDATE = 81
    INTEGRATION_DELETE = 82
    STAGE_INSTANCE_CREATE = 83
    STAGE_INSTANCE_UPDATE = 84
    STAGE_INSTANCE_DELETE = 85
    STICKER_CREATE = 90
    STICKER_UPDATE = 91
    STICKER_DELETE = 92
    GUILD_SCHEDULED_EVENT_CREATE = 100
    GUILD_SCHEDULED_EVENT_UPDATE = 101
    GUILD_SCHEDULED_EVENT_DELETE = 102
    THREAD_CREATE = 110
    THREAD_UPDATE = 111
    THREAD_DELETE = 112
    APPLICATION_COMMAND_PERMISSION_UPDATE = 121
    SOUNDBOARD_SOUND_CREATE = 130
    SOUNDBOARD_SOUND_UPDATE = 131
    SOUNDBOARD_SOUND_DELETE = 132
    AUTO_MODERATION_RULE_CREATE = 140
    AUTO_MODERATION_RULE_UPDATE = 141
    AUTO_MODERATION_RULE_DELETE = 142
    AUTO_MODERATION_BLOCK_MESSAGE = 143
    AUTO_MODERATION_FLAG_TO_CHANNEL = 144
    AUTO_MODERATION_USER_COMMUNICATION_DISABLED = 145
    CREATOR_MONETIZATION_REQUEST_CREATED = 150
    CREATOR_MONETIZATION_TERMS_ACCEPTED = 151
    ONBOARDING_PROMPT_CREATE = 163
    ONBOARDING_PROMPT_UPDATE = 164
    ONBOARDING_PROMPT_DELETE = 165
    ONBOARDING_CREATE = 166
    ONBOARDING_UPDATE = 167
    HOME_SETTINGS_CREATE = 190
    HOME_SETTINGS_UPDATE = 191
    VOICE_CHANNEL_STATUS_CREATE = 192
    VOICE_CHANNEL_STATUS_DELETE = 193


class BaseAuditLogEntryInfo(msgspec.Struct, frozen=True, kw_only=True):
    """Base struct that all audit log entry info objects inherit from."""


class ChannelOverwriteEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for channel overwrite audit log entries."""

    id: snowflakes.Snowflake
    """The ID of this entity."""

    type: channels.PermissionOverwriteType
    """The type of entity this overwrite targets."""

    role_name: str | None = None
    """The name of the role this overwrite targets, if it targets a role."""

    @property
    def created_at(self) -> datetime.datetime:
        """When the target entity was created."""
        return self.id.created_at

    def __int__(self) -> int:
        return int(self.id)

    def __index__(self) -> int:
        return int(self.id)

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ChannelOverwriteEntryInfo):
            return self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class ChannelPositionUpdateEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for channel position update audit log entries."""

    count: int
    """The number of channel position updates."""


class MessagePinEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for message pin and unpin audit log entries."""

    channel_id: snowflakes.Snowflake
    """The ID of the text based channel where a pinned message is being targeted."""

    message_id: snowflakes.Snowflake
    """The ID of the message that's being pinned or unpinned."""


class MemberPruneEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information attached to guild prune log entries."""

    delete_member_days: serde.DaysDelta
    """The timedelta of how many days members were pruned for inactivity based on."""

    members_removed: int
    """The number of members who were removed by this prune."""


class MessageBulkDeleteEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for the message bulk delete audit entry."""

    count: int
    """The amount of messages that were deleted."""


class MessageDeleteEntryInfo(MessageBulkDeleteEntryInfo, frozen=True, kw_only=True):
    """Extra information attached to the message delete audit entry."""

    channel_id: snowflakes.Snowflake
    """The ID of guild text based channel where these message(s) were deleted."""


class MemberDisconnectEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for the voice chat member disconnect entry."""

    count: int
    """The amount of members who were disconnected from voice in this entry."""


class MemberMoveEntryInfo(MemberDisconnectEntryInfo, frozen=True, kw_only=True):
    """Extra information for the voice chat based member move entry."""

    channel_id: snowflakes.Snowflake
    """The channel that the member(s) have been moved to."""


class RolePositionUpdateEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for role position update audit log entries."""

    count: int
    """The number of role position updates."""


class VoiceChannelStatusDeleteEntryInfo(BaseAuditLogEntryInfo, frozen=True, kw_only=True):
    """Extra information for the voice channel status delete entry."""

    channel_id: snowflakes.Snowflake
    """The channel the voice channel status was deleted from."""


class VoiceChannelStatusCreateEntryInfo(VoiceChannelStatusDeleteEntryInfo, frozen=True, kw_only=True):
    """Extra information for the voice channel status create entry."""

    status: str
    """The new voice channel status."""


class AuditLogEntry(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents an entry in a guild's audit log."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """ID of the guild this audit log entry is for."""

    target_id: snowflakes.Snowflake | None = None
    """The ID of the entity affected by this change, if applicable."""

    changes: typing.Sequence[AuditLogChange] = ()
    """A sequence of the changes made to `target_id`."""

    user_id: snowflakes.Snowflake | None = None
    """The ID of the user who made this change."""

    action_type: AuditLogEventType
    """The type of action this entry represents."""

    options: BaseAuditLogEntryInfo | None = None
    """Extra information about this entry, when provided."""

    reason: str | None = None
    """The reason for this change, if set (between 0-512 characters)."""


class AuditLog(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a guild audit log page."""

    auto_mod_rules: typing.Mapping[snowflakes.Snowflake, auto_mod.AutoModRule] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """A mapping of auto-moderation rule objects referenced in this audit log."""

    entries: typing.Mapping[snowflakes.Snowflake, AuditLogEntry] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of snowflake IDs to the audit log's entries."""

    integrations: typing.Mapping[snowflakes.Snowflake, guild_models.PartialIntegration] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """A mapping of the partial objects of integrations found in this audit log."""

    threads: typing.Mapping[snowflakes.Snowflake, channels.GuildThreadChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """A mapping of the objects of threads found in this audit log."""

    users: typing.Mapping[snowflakes.Snowflake, users_.User] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of the objects of users found in this audit log."""

    webhooks: typing.Mapping[snowflakes.Snowflake, webhooks_.PartialWebhook] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """A mapping of the objects of webhooks found in this audit log."""

    @typing.overload
    def __getitem__(self, index: int, /) -> AuditLogEntry: ...

    @typing.overload
    def __getitem__(self, slice_: slice, /) -> typing.Sequence[AuditLogEntry]: ...

    def __getitem__(self, index_or_slice: int | slice, /) -> AuditLogEntry | typing.Sequence[AuditLogEntry]:
        return collections.get_index_or_slice(self.entries, index_or_slice)

    def __iter__(self) -> typing.Iterator[AuditLogEntry]:
        return iter(self.entries.values())

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, item: object) -> bool:
        return item in self.entries.values()

    def __reversed__(self) -> typing.Iterator[AuditLogEntry]:
        return reversed(tuple(self.entries.values()))

    def index(self, value: AuditLogEntry, start: int = 0, stop: int | None = None) -> int:
        seq = tuple(self.entries.values())
        return seq.index(value, start) if stop is None else seq.index(value, start, stop)

    def count(self, value: AuditLogEntry) -> int:
        return tuple(self.entries.values()).count(value)


if not typing.TYPE_CHECKING:
    _SequenceABC.register(AuditLog)


_OPTION_TYPES: typing.Final[dict[int, type[BaseAuditLogEntryInfo]]] = {
    AuditLogEventType.CHANNEL_OVERWRITE_CREATE: ChannelOverwriteEntryInfo,
    AuditLogEventType.CHANNEL_OVERWRITE_UPDATE: ChannelOverwriteEntryInfo,
    AuditLogEventType.CHANNEL_OVERWRITE_DELETE: ChannelOverwriteEntryInfo,
    AuditLogEventType.CHANNEL_POSITION_UPDATE: ChannelPositionUpdateEntryInfo,
    AuditLogEventType.MESSAGE_PIN: MessagePinEntryInfo,
    AuditLogEventType.MESSAGE_UNPIN: MessagePinEntryInfo,
    AuditLogEventType.MEMBER_PRUNE: MemberPruneEntryInfo,
    AuditLogEventType.MESSAGE_BULK_DELETE: MessageBulkDeleteEntryInfo,
    AuditLogEventType.MESSAGE_DELETE: MessageDeleteEntryInfo,
    AuditLogEventType.MEMBER_DISCONNECT: MemberDisconnectEntryInfo,
    AuditLogEventType.MEMBER_MOVE: MemberMoveEntryInfo,
    AuditLogEventType.ROLE_POSITION_UPDATE: RolePositionUpdateEntryInfo,
    AuditLogEventType.VOICE_CHANNEL_STATUS_CREATE: VoiceChannelStatusCreateEntryInfo,
    AuditLogEventType.VOICE_CHANNEL_STATUS_DELETE: VoiceChannelStatusDeleteEntryInfo,
}


def _convert_change_value(key: str, raw_val: typing.Any) -> typing.Any:
    if raw_val is None:
        return None
    if key in {
        AuditLogChangeKey.OWNER_ID,
        AuditLogChangeKey.AFK_CHANNEL_ID,
        AuditLogChangeKey.RULES_CHANNEL_ID,
        AuditLogChangeKey.PUBLIC_UPDATES_CHANNEL_ID,
        AuditLogChangeKey.WIDGET_CHANNEL_ID,
        AuditLogChangeKey.APPLICATION_ID,
        AuditLogChangeKey.COMMAND_ID,
        AuditLogChangeKey.CHANNEL_ID,
        AuditLogChangeKey.INVITER_ID,
        AuditLogChangeKey.ID,
        AuditLogChangeKey.SYSTEM_CHANNEL_ID,
        AuditLogChangeKey.GUILD_ID,
    }:
        return snowflakes.Snowflake(raw_val)
    if key in {AuditLogChangeKey.AFK_TIMEOUT, AuditLogChangeKey.RATE_LIMIT_PER_USER}:
        return datetime.timedelta(seconds=int(raw_val))
    if key in {AuditLogChangeKey.PRUNE_DELETE_DAYS, AuditLogChangeKey.EXPIRE_GRACE_PERIOD}:
        return datetime.timedelta(days=int(raw_val))
    if key in {AuditLogChangeKey.DEFAULT_AUTO_ARCHIVE_DURATION, AuditLogChangeKey.AUTO_ARCHIVE_DURATION}:
        return datetime.timedelta(minutes=int(raw_val))
    if key == AuditLogChangeKey.MFA_LEVEL:
        return serde.convert(raw_val, guild_models.GuildMFALevel)
    if key == AuditLogChangeKey.VERIFICATION_LEVEL:
        return serde.convert(raw_val, guild_models.GuildVerificationLevel)
    if key == AuditLogChangeKey.EXPLICIT_CONTENT_FILTER:
        return serde.convert(raw_val, guild_models.GuildExplicitContentFilterLevel)
    if key == AuditLogChangeKey.DEFAULT_MESSAGE_NOTIFICATIONS:
        return serde.convert(raw_val, guild_models.GuildMessageNotificationsLevel)
    if key in {AuditLogChangeKey.POSITION, AuditLogChangeKey.BITRATE, AuditLogChangeKey.USES}:
        return int(raw_val)
    if key == AuditLogChangeKey.MAX_USES:
        val = int(raw_val)
        return val if val > 0 else None
    if key == AuditLogChangeKey.MAX_AGE:
        secs = int(raw_val)
        return datetime.timedelta(seconds=secs) if secs > 0 else None
    if key in {AuditLogChangeKey.PERMISSIONS, AuditLogChangeKey.ALLOW, AuditLogChangeKey.DENY}:
        return permissions.Permissions(int(raw_val))
    if key == AuditLogChangeKey.COLOR:
        return colors.Color(raw_val)
    if key == AuditLogChangeKey.COLORS:
        return serde.convert(raw_val, colors.ColorGradient)
    if key == AuditLogChangeKey.TYPE:
        return str(raw_val)
    if key == AuditLogChangeKey.ENABLE_EMOTICONS:
        return bool(raw_val)
    if key == AuditLogChangeKey.EXPIRE_BEHAVIOR:
        return serde.convert(raw_val, guild_models.IntegrationExpireBehaviour)
    if key == AuditLogChangeKey.FORMAT_TYPE:
        return serde.convert(raw_val, stickers.StickerFormatType)
    if key in {AuditLogChangeKey.ADD_ROLE_TO_MEMBER, AuditLogChangeKey.REMOVE_ROLE_FROM_MEMBER}:
        return serde.convert(raw_val, serde.IdMap[guild_models.PartialRole])
    if key == AuditLogChangeKey.PERMISSION_OVERWRITES:
        return serde.convert(raw_val, serde.IdMap[channels.PermissionOverwrite])
    if key == AuditLogChangeKey.COMMUNICATION_DISABLED_UNTIL:
        return time.iso8601_datetime_string_to_datetime(raw_val)
    return raw_val


def deserialize_audit_log_entry(
    payload: data_binding.JSONObject,
    *,
    guild_id: serde.UnsetOr[snowflakes.Snowflake] = msgspec.UNSET,
) -> AuditLogEntry:
    """Deserialize a single Discord audit log entry payload."""
    resolved_guild_id = (
        snowflakes.Snowflake(payload["guild_id"]) if guild_id is msgspec.UNSET else snowflakes.Snowflake(guild_id)
    )
    entry_id = snowflakes.Snowflake(payload["id"])

    changes: list[AuditLogChange] = []
    if (change_payloads := payload.get("changes")) is not None:
        for change_payload in change_payloads:
            key = serde.convert(change_payload["key"], AuditLogChangeKey)
            new_value = _convert_change_value(key, change_payload.get("new_value"))
            old_value = _convert_change_value(key, change_payload.get("old_value"))
            changes.append(AuditLogChange(key=key, new_value=new_value, old_value=old_value))

    raw_target_id = payload.get("target_id")
    target_id = snowflakes.Snowflake(raw_target_id) if raw_target_id is not None else None

    raw_user_id = payload.get("user_id")
    user_id = snowflakes.Snowflake(raw_user_id) if raw_user_id is not None else None

    action_type = serde.convert(payload["action_type"], AuditLogEventType)

    options: BaseAuditLogEntryInfo | None = None
    if (raw_option := payload.get("options")) is not None:
        option_cls = _OPTION_TYPES.get(int(action_type))
        if option_cls is None:
            msg = f"Unknown audit log action type found {action_type!r}"
            raise errors.UnrecognisedEntityError(msg)
        options = serde.convert(raw_option, option_cls, strict=False)

    return AuditLogEntry(
        id=entry_id,
        guild_id=resolved_guild_id,
        target_id=target_id,
        changes=changes,
        user_id=user_id,
        action_type=action_type,
        options=options,
        reason=payload.get("reason"),
    )


def deserialize_audit_log(payload: data_binding.JSONObject, *, guild_id: snowflakes.Snowflake) -> AuditLog:
    """Deserialize a guild `AuditLog` page payload."""
    entries: dict[snowflakes.Snowflake, AuditLogEntry] = {}
    for entry_payload in payload.get("audit_log_entries", ()):
        try:
            entry = deserialize_audit_log_entry(entry_payload, guild_id=guild_id)
        except errors.UnrecognisedEntityError as exc:
            _LOGGER.debug(exc.reason)
        else:
            entries[entry.id] = entry

    auto_mod_rules: dict[snowflakes.Snowflake, auto_mod.AutoModRule] = {}
    for rule_payload in payload.get("auto_moderation_rules", ()):
        try:
            rule = serde.convert(rule_payload, auto_mod.AutoModRule)
        except msgspec.ValidationError, errors.UnrecognisedEntityError:
            continue
        auto_mod_rules[rule.id] = rule

    integrations = serde.convert(payload.get("integrations", ()), serde.IdMap[guild_models.PartialIntegration])
    users = serde.convert(payload.get("users", ()), serde.IdMap[users_.User])

    threads: dict[snowflakes.Snowflake, channels.GuildThreadChannel] = {}
    for thread_payload in payload.get("threads", ()):
        try:
            thread = serde.convert(thread_payload, channels.ConcreteThreadChannel)
        except msgspec.ValidationError, errors.UnrecognisedEntityError:
            continue
        threads[thread.id] = thread

    webhooks: dict[snowflakes.Snowflake, webhooks_.PartialWebhook] = {}
    for webhook_payload in payload.get("webhooks", ()):
        try:
            webhook = serde.convert(webhook_payload, webhooks_.ConcreteWebhook)
        except msgspec.ValidationError, errors.UnrecognisedEntityError:
            continue
        webhooks[webhook.id] = webhook

    return AuditLog(
        auto_mod_rules=auto_mod_rules,
        entries=entries,
        integrations=integrations,
        threads=threads,
        users=users,
        webhooks=webhooks,
    )
