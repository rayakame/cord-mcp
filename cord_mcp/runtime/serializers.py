"""Token-efficient, LLM-friendly Discord & Store entity serializers.

Every 64-bit Discord Snowflake ID is serialized as a `str` (`str(int(id))`) so
JavaScript and JSON clients never lose integer precision.
"""

from __future__ import annotations

import datetime
import enum
from collections.abc import Mapping, Sequence
from typing import Any, cast

import msgspec

from cord_mcp.discord.audit_logs import AuditLogChange, AuditLogEntry, AuditLogEventType, BaseAuditLogEntryInfo
from cord_mcp.discord.auto_mod import (
    AutoModActionType,
    AutoModBlockMessage,
    AutoModEventType,
    AutoModKeywordPresetType,
    AutoModRule,
    AutoModSendAlertMessage,
    AutoModTimeout,
    AutoModTriggerType,
    KeywordPresetTrigger,
    KeywordTrigger,
    MemberProfileTrigger,
    MentionSpamTrigger,
    PartialAutoModAction,
    PartialAutoModTrigger,
)
from cord_mcp.discord.channels import (
    ChannelType,
    DMChannel,
    ForumTag,
    GroupDMChannel,
    GuildCategory,
    GuildChannel,
    GuildForumChannel,
    GuildMediaChannel,
    GuildStageChannel,
    GuildTextChannel,
    GuildThreadChannel,
    GuildVoiceChannel,
    PartialChannel,
    PermissibleGuildChannel,
    PermissionOverwrite,
    PermissionOverwriteType,
)
from cord_mcp.discord.emojis import CustomEmoji, Emoji, KnownCustomEmoji
from cord_mcp.discord.guilds import (
    GatewayGuild,
    Guild,
    GuildOnboarding,
    GuildOnboardingMode,
    GuildPreview,
    Member,
    PartialGuild,
    RESTGuild,
    Role,
)
from cord_mcp.discord.invites import Invite, InviteCode, InviteType, InviteWithMetadata
from cord_mcp.discord.messages import Message, PartialMessage
from cord_mcp.discord.permissions import Permissions
from cord_mcp.discord.presences import ActivityType, MemberPresence, Status
from cord_mcp.discord.scheduled_events import (
    ScheduledEvent,
    ScheduledEventStatus,
    ScheduledEventType,
    ScheduledExternalEvent,
    ScheduledStageEvent,
    ScheduledVoiceEvent,
)
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.soundboard import SoundboardSound
from cord_mcp.discord.stage_instances import StageInstance, StageInstancePrivacyLevel
from cord_mcp.discord.stickers import GuildSticker, PartialSticker, StandardSticker, StickerFormatType, StickerType
from cord_mcp.discord.users import OwnUser, PartialUser, User
from cord_mcp.discord.voices import VoiceState
from cord_mcp.discord.webhooks import ChannelFollowerWebhook, IncomingWebhook, PartialWebhook, WebhookType
from cord_mcp.runtime.converters import message_to_stored
from cord_mcp.store.models import StoredMessage

type StickerItem = PartialSticker

__all__ = [
    "StickerItem",
    "serialize_audit_log_entry",
    "serialize_auto_mod_rule",
    "serialize_channel",
    "serialize_channel_tree",
    "serialize_discord_message",
    "serialize_emoji",
    "serialize_guild",
    "serialize_invite",
    "serialize_member",
    "serialize_onboarding",
    "serialize_permissions",
    "serialize_presence",
    "serialize_role",
    "serialize_scheduled_event",
    "serialize_soundboard_sound",
    "serialize_stage_instance",
    "serialize_sticker",
    "serialize_stored_message",
    "serialize_user",
    "serialize_voice_state",
    "serialize_webhook",
]


def _sf(value: int | Snowflake) -> str:
    return str(int(value))


def _opt_sf(value: int | Snowflake | None) -> str | None:
    if value is None:
        return None
    return str(int(value))


def _iso(dt: datetime.datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def _ms_to_iso(timestamp_ms: int | None) -> str | None:
    if timestamp_ms is None:
        return None
    return datetime.datetime.fromtimestamp(timestamp_ms / 1000.0, tz=datetime.UTC).isoformat()


def _enum_name(value: Any, enum_cls: type[enum.Enum] | None = None) -> str:
    if isinstance(value, enum.Enum) and value.name:
        return value.name.lower()
    if enum_cls is not None and isinstance(value, int):
        try:
            member = enum_cls(value)
            if member.name:
                return member.name.lower()
        except ValueError:
            pass
    return str(value)


def _emoji_str(emoji: Emoji | str | None) -> str | None:
    if emoji is None:
        return None
    if isinstance(emoji, CustomEmoji):
        return f"{emoji.name}:{int(emoji.id)}"
    return str(emoji)


def _perm_flag_names(perms: Permissions) -> list[str]:
    return [flag.name for flag in Permissions if flag and flag.name is not None and (perms & flag) == flag]


def serialize_permissions(perms: Permissions) -> dict[str, Any]:
    """Serialize a `Permissions` bitfield with string value, admin check, and flag names."""
    return {
        "value": str(int(perms)),
        "is_administrator": bool(perms & Permissions.ADMINISTRATOR),
        "allowed": _perm_flag_names(perms),
    }


def serialize_guild(
    guild: PartialGuild,
    *,
    channels_count: int | None = None,
    roles_count: int | None = None,
    cached_members_count: int | None = None,
) -> dict[str, Any]:
    """Serialize a Discord guild summary with stringified Snowflake IDs."""
    icon_url = guild.make_icon_url()
    out: dict[str, Any] = {
        "id": _sf(guild.id),
        "name": guild.name,
        "icon_url": str(icon_url) if icon_url is not None else None,
    }

    if isinstance(guild, Guild):
        out["owner_id"] = _sf(guild.owner_id)
        if guild.description:
            out["description"] = guild.description
        out["preferred_locale"] = str(guild.preferred_locale)
        out["premium_tier"] = int(guild.premium_tier)
        if guild.premium_subscription_count is not None:
            out["boost_count"] = guild.premium_subscription_count
        out["verification_level"] = _enum_name(guild.verification_level)
        if guild.vanity_url_code:
            out["vanity_url_code"] = guild.vanity_url_code
        if guild.features:
            out["features"] = [str(f) for f in guild.features]
        if guild.rules_channel_id is not None:
            out["rules_channel_id"] = _sf(guild.rules_channel_id)
        if guild.system_channel_id is not None:
            out["system_channel_id"] = _sf(guild.system_channel_id)

    if isinstance(guild, GatewayGuild):
        if guild.member_count is not None:
            out["member_count"] = guild.member_count
        if guild.joined_at is not None:
            out["joined_at"] = _iso(guild.joined_at)
        if guild.is_large is not None:
            out["is_large"] = guild.is_large
    elif isinstance(guild, (RESTGuild, GuildPreview)):
        if guild.approximate_member_count is not None:
            out["member_count"] = guild.approximate_member_count
        if guild.approximate_active_member_count is not None:
            out["active_member_count"] = guild.approximate_active_member_count
    else:
        approx = getattr(guild, "approximate_member_count", None)
        if isinstance(approx, int):
            out["member_count"] = approx
        is_owner = getattr(guild, "is_owner", None)
        if isinstance(is_owner, bool):
            out["is_owner"] = is_owner

    if channels_count is not None:
        out["channels_count"] = channels_count
    if roles_count is not None:
        out["roles_count"] = roles_count
    if cached_members_count is not None:
        out["cached_members_count"] = cached_members_count

    return out


def _serialize_overwrite(ow: PermissionOverwrite) -> dict[str, Any]:
    return {
        "id": _sf(ow.id),
        "type": _enum_name(ow.type, PermissionOverwriteType),
        "allow": str(int(ow.allow)),
        "deny": str(int(ow.deny)),
        "allow_names": _perm_flag_names(ow.allow),
        "deny_names": _perm_flag_names(ow.deny),
    }


def _serialize_forum_tag(tag: ForumTag) -> dict[str, Any]:
    emoji_repr: str | None = None
    if tag.emoji_id is not None:
        emoji_repr = _sf(tag.emoji_id)
    elif tag.unicode_emoji is not None:
        emoji_repr = str(tag.unicode_emoji)
    return {"id": _sf(tag.id), "name": tag.name, "moderated": tag.moderated, "emoji": emoji_repr}


def serialize_channel(channel: PartialChannel) -> dict[str, Any]:
    """Serialize any Discord channel or thread with type details and overwrites summary."""
    out: dict[str, Any] = {
        "id": _sf(channel.id),
        "name": channel.name,
        "type": _enum_name(channel.type, ChannelType),
        "type_id": int(channel.type),
    }

    if isinstance(channel, (GuildChannel, GuildThreadChannel)):
        out["guild_id"] = _sf(channel.guild_id)
        out["parent_id"] = _opt_sf(channel.parent_id)

    if isinstance(channel, PermissibleGuildChannel):
        out["position"] = channel.position
        out["nsfw"] = channel.is_nsfw
        if channel.permission_overwrites:
            out["permission_overwrites"] = [_serialize_overwrite(ow) for ow in channel.permission_overwrites.values()]
        else:
            out["permission_overwrites"] = []

    if isinstance(channel, GuildTextChannel):
        out["topic"] = channel.topic
        out["rate_limit_per_user"] = int(channel.rate_limit_per_user.total_seconds())
        out["last_message_id"] = _opt_sf(channel.last_message_id)

    elif isinstance(channel, (GuildVoiceChannel, GuildStageChannel)):
        out["bitrate"] = channel.bitrate
        out["user_limit"] = channel.user_limit
        out["region"] = channel.region
        out["last_message_id"] = _opt_sf(channel.last_message_id)

    elif isinstance(channel, (GuildForumChannel, GuildMediaChannel)):
        out["topic"] = channel.topic
        out["rate_limit_per_user"] = int(channel.rate_limit_per_user.total_seconds())
        out["default_thread_rate_limit_per_user"] = int(channel.default_thread_rate_limit_per_user.total_seconds())
        out["available_tags"] = [_serialize_forum_tag(t) for t in channel.available_tags]
        out["last_thread_id"] = _opt_sf(channel.last_thread_id)

    elif isinstance(channel, GuildThreadChannel):
        out["owner_id"] = _sf(channel.owner_id)
        out["rate_limit_per_user"] = int(channel.rate_limit_per_user.total_seconds())
        out["last_message_id"] = _opt_sf(channel.last_message_id)
        out["approximate_message_count"] = channel.approximate_message_count
        out["approximate_member_count"] = channel.approximate_member_count
        meta = channel.metadata
        out["thread_metadata"] = {
            "archived": meta.is_archived,
            "locked": meta.is_locked,
            "invitable": meta.is_invitable,
            "auto_archive_duration_minutes": int(meta.auto_archive_duration.total_seconds() // 60),
            "archive_timestamp": _iso(meta.archive_timestamp),
            "created_at": _iso(meta.created_at),
        }

    elif isinstance(channel, GroupDMChannel):
        out["owner_id"] = _sf(channel.owner_id)
        out["recipient_ids"] = [_sf(uid) for uid in channel.recipients]
    elif isinstance(channel, DMChannel):
        out["recipient_id"] = _sf(channel.recipient.id)

    return out


def _channel_sort_key(ch: GuildChannel) -> tuple[int, int]:
    pos = ch.position if isinstance(ch, PermissibleGuildChannel) else 0
    return (pos, int(ch.id))


def serialize_channel_tree(
    channels: Sequence[GuildChannel], active_threads: Sequence[GuildThreadChannel] = ()
) -> dict[str, Any]:
    """Organize guild channels into sorted categories, uncategorized channels, and attached active threads."""
    categories: list[GuildChannel] = []
    non_categories: list[GuildChannel] = []
    for ch in channels:
        if isinstance(ch, GuildCategory) or int(ch.type) == int(ChannelType.GUILD_CATEGORY):
            categories.append(ch)
        else:
            non_categories.append(ch)

    categories.sort(key=_channel_sort_key)
    category_ids = {int(cat.id) for cat in categories}

    threads_by_parent: dict[int, list[dict[str, Any]]] = {}
    for thread in sorted(active_threads, key=lambda t: int(t.id)):
        parent_key = int(thread.parent_id)
        threads_by_parent.setdefault(parent_key, []).append(serialize_channel(thread))

    children_by_category: dict[int, list[GuildChannel]] = {cid: [] for cid in category_ids}
    uncategorized: list[GuildChannel] = []

    for ch in non_categories:
        pid = int(ch.parent_id) if ch.parent_id is not None else None
        if pid is not None and pid in children_by_category:
            children_by_category[pid].append(ch)
        else:
            uncategorized.append(ch)

    uncategorized.sort(key=_channel_sort_key)
    uncategorized_serialized: list[dict[str, Any]] = []
    for ch in uncategorized:
        entry = serialize_channel(ch)
        attached = threads_by_parent.get(int(ch.id))
        if attached:
            entry["threads"] = attached
        uncategorized_serialized.append(entry)

    categories_serialized: list[dict[str, Any]] = []
    for cat in categories:
        cat_children = sorted(children_by_category[int(cat.id)], key=_channel_sort_key)
        serialized_children: list[dict[str, Any]] = []
        for child in cat_children:
            child_entry = serialize_channel(child)
            attached = threads_by_parent.get(int(child.id))
            if attached:
                child_entry["threads"] = attached
            serialized_children.append(child_entry)

        cat_dict = serialize_channel(cat)
        cat_dict["channels"] = serialized_children
        categories_serialized.append(cat_dict)

    return {
        "uncategorized": uncategorized_serialized,
        "categories": categories_serialized,
        "total_channels": len(channels),
        "total_active_threads": len(active_threads),
    }


def serialize_role(role: Role) -> dict[str, Any]:
    """Serialize a guild `Role` with hex color and permission details."""
    color_int = int(role.color)
    out: dict[str, Any] = {
        "id": _sf(role.id),
        "guild_id": _sf(role.guild_id),
        "name": role.name,
        "position": role.position,
        "color": f"#{color_int:06x}" if color_int else None,
        "hoist": role.is_hoisted,
        "managed": role.is_managed,
        "mentionable": role.is_mentionable,
        "permissions": serialize_permissions(role.permissions),
    }
    if role.unicode_emoji is not None:
        out["unicode_emoji"] = str(role.unicode_emoji)
    if role.bot_id is not None:
        out["bot_id"] = _sf(role.bot_id)
    if role.integration_id is not None:
        out["integration_id"] = _sf(role.integration_id)
    if role.is_premium_subscriber_role:
        out["is_booster_role"] = True
    return out


def serialize_user(user: PartialUser) -> dict[str, Any]:
    """Serialize a `PartialUser`, `User`, or `OwnUser`."""
    username = user.username if user.username is not msgspec.UNSET else None
    global_name = user.global_name if user.global_name is not msgspec.UNSET else None
    discriminator = user.discriminator if user.discriminator is not msgspec.UNSET else None
    is_bot = bool(user.is_bot) if user.is_bot is not msgspec.UNSET else False
    is_system = bool(user.is_system) if user.is_system is not msgspec.UNSET else False

    out: dict[str, Any] = {
        "id": _sf(user.id),
        "username": username,
        "global_name": global_name,
        "display_name": global_name or username,
        "is_bot": is_bot,
        "created_at": user.created_at.isoformat(),
    }
    if discriminator and discriminator != "0":
        out["discriminator"] = discriminator
    if is_system:
        out["is_system"] = True
    if isinstance(user, User):
        out["avatar_url"] = str(user.display_avatar_url)
    if isinstance(user, OwnUser):
        out["mfa_enabled"] = user.is_mfa_enabled
        if user.is_verified is not None:
            out["verified"] = user.is_verified
    return out


def serialize_presence(presence: MemberPresence) -> dict[str, Any]:
    """Serialize a `MemberPresence` including status, platforms, and rich activities."""
    status_str = presence.visible_status.value
    platforms: dict[str, str] = {}
    for platform_name in ("desktop", "mobile", "web", "vr"):
        plat_status = getattr(presence.client_status, platform_name, Status.OFFLINE)
        plat_val = plat_status.value if isinstance(plat_status, Status) else str(plat_status)
        if plat_val != Status.OFFLINE.value:
            platforms[platform_name] = plat_val

    activities: list[dict[str, Any]] = []
    for act in presence.activities:
        act_dict: dict[str, Any] = {"name": act.name, "type": _enum_name(act.type, ActivityType)}
        if act.state is not None:
            act_dict["state"] = act.state
        if act.details is not None:
            act_dict["details"] = act.details
        if act.url is not None:
            act_dict["url"] = act.url
        if act.application_id is not None:
            act_dict["application_id"] = _sf(act.application_id)
        if act.emoji is not None:
            act_dict["emoji"] = _emoji_str(act.emoji)
        activities.append(act_dict)

    return {
        "user_id": _sf(presence.user_id),
        "guild_id": _sf(presence.guild_id),
        "status": status_str,
        "platforms": platforms,
        "activities": activities,
    }


def serialize_member(member: Member, *, presence: MemberPresence | None = None) -> dict[str, Any]:
    """Serialize a guild `Member` with roles, timeout info, and optional live presence."""
    out: dict[str, Any] = {
        "id": _sf(member.user.id),
        "guild_id": _sf(member.guild_id),
        "username": member.user.username,
        "global_name": member.user.global_name,
        "nickname": member.nickname,
        "display_name": member.display_name,
        "is_bot": member.user.is_bot,
        "joined_at": _iso(member.joined_at),
        "role_ids": [_sf(rid) for rid in member.role_ids],
        "avatar_url": str(member.display_avatar_url),
    }
    if member.premium_since is not None:
        out["premium_since"] = _iso(member.premium_since)
    if member.raw_communication_disabled_until is not None:
        out["communication_disabled_until"] = _iso(member.raw_communication_disabled_until)
    if member.is_pending is not msgspec.UNSET and member.is_pending:
        out["is_pending"] = True
    if presence is not None:
        out["presence"] = serialize_presence(presence)
    return out


def serialize_voice_state(vs: VoiceState) -> dict[str, Any]:
    """Serialize a `VoiceState` entry."""
    out: dict[str, Any] = {
        "user_id": _sf(vs.user_id),
        "guild_id": _sf(vs.guild_id),
        "channel_id": _opt_sf(vs.channel_id),
        "session_id": vs.session_id,
        "self_mute": vs.is_self_muted,
        "self_deaf": vs.is_self_deafened,
        "guild_mute": vs.is_guild_muted,
        "guild_deaf": vs.is_guild_deafened,
        "streaming": vs.is_streaming,
        "video": vs.is_video_enabled,
        "suppressed": vs.is_suppressed,
    }
    if vs.requested_to_speak_at is not None:
        out["requested_to_speak_at"] = _iso(vs.requested_to_speak_at)
    if vs.member is not None:
        out["member_display_name"] = vs.member.display_name
    return out


def serialize_stored_message(
    msg: StoredMessage, *, channel_name: str | None = None, guild_name: str | None = None
) -> dict[str, Any]:
    """Serialize a `StoredMessage` into a consistent JSON-ready dict with string Snowflake IDs."""
    out: dict[str, Any] = {
        "id": _sf(msg.message_id),
        "message_id": _sf(msg.message_id),
        "channel_id": _sf(msg.channel_id),
        "guild_id": _opt_sf(msg.guild_id),
        "author": {
            "id": _sf(msg.author_id),
            "username": msg.author_name,
            "display_name": msg.author_display_name or msg.author_name,
            "is_bot": msg.author_is_bot,
        },
        "content": msg.content,
        "created_at": _ms_to_iso(msg.created_at_ms),
        "created_at_ms": msg.created_at_ms,
        "edited_at": _ms_to_iso(msg.edited_at_ms),
        "pinned": msg.is_pinned,
        "type": msg.message_type,
        "reply_to_id": _opt_sf(msg.reply_to_id),
        "is_forwarded": msg.is_forwarded,
        "mention_everyone": msg.mention_everyone,
        "mention_user_ids": [_sf(uid) for uid in msg.mention_user_ids],
        "mention_role_ids": [_sf(rid) for rid in msg.mention_role_ids],
    }

    if channel_name is not None:
        out["channel_name"] = channel_name
    if guild_name is not None:
        out["guild_name"] = guild_name
    if msg.attachments:
        out["attachments"] = [{**att, "id": str(att["id"])} if "id" in att else dict(att) for att in msg.attachments]
    if msg.embeds:
        out["embeds"] = msg.embeds
    if msg.reactions:
        out["reactions"] = msg.reactions
    if msg.poll is not None:
        out["poll"] = msg.poll
    if msg.components_summary:
        out["components"] = msg.components_summary
    if msg.snapshots:
        out["snapshots"] = msg.snapshots

    return out


def serialize_discord_message(msg: PartialMessage | Message) -> dict[str, Any]:
    """Serialize a live Discord `Message` or `PartialMessage` using the unified `StoredMessage` schema."""
    return serialize_stored_message(message_to_stored(msg))


def serialize_emoji(emoji: CustomEmoji | KnownCustomEmoji) -> dict[str, Any]:
    """Serialize a custom guild emoji."""
    out: dict[str, Any] = {
        "id": _sf(emoji.id),
        "name": emoji.name,
        "animated": emoji.is_animated,
        "mention": emoji.mention,
        "url": str(emoji.url),
    }
    if isinstance(emoji, KnownCustomEmoji):
        out["guild_id"] = _opt_sf(emoji.guild_id)
        out["available"] = emoji.is_available
        out["managed"] = emoji.is_managed
        out["role_ids"] = [_sf(rid) for rid in emoji.role_ids]
        if emoji.user is not None:
            out["creator_id"] = _sf(emoji.user.id)
    return out


def serialize_sticker(sticker: GuildSticker | StandardSticker | StickerItem) -> dict[str, Any]:
    """Serialize a guild, standard, or partial message sticker."""
    out: dict[str, Any] = {
        "id": _sf(sticker.id),
        "name": sticker.name,
        "format": _enum_name(sticker.format_type, StickerFormatType),
        "url": str(sticker.make_url()),
    }
    if isinstance(sticker, GuildSticker):
        out["type"] = _enum_name(sticker.type, StickerType)
        out["guild_id"] = _sf(sticker.guild_id)
        out["description"] = sticker.description
        out["tag"] = sticker.tag
        out["available"] = sticker.is_available
        if sticker.user is not None:
            out["creator_id"] = _sf(sticker.user.id)
    elif isinstance(sticker, StandardSticker):
        out["type"] = _enum_name(sticker.type, StickerType)
        out["pack_id"] = _sf(sticker.pack_id)
        out["description"] = sticker.description
    return out


def serialize_soundboard_sound(sound: SoundboardSound) -> dict[str, Any]:
    """Serialize a `SoundboardSound`."""
    out: dict[str, Any] = {
        "id": _sf(sound.id),
        "name": sound.name,
        "volume": sound.volume,
        "emoji": _emoji_str(sound.emoji),
        "guild_id": _opt_sf(sound.guild_id),
        "available": sound.is_available,
        "url": str(sound.url),
    }
    if sound.user is not None:
        out["creator_id"] = _sf(sound.user.id)
    return out


def serialize_invite(invite: InviteCode | Invite | InviteWithMetadata) -> dict[str, Any]:
    """Serialize a Discord `InviteCode`, `Invite`, or `InviteWithMetadata`."""
    out: dict[str, Any] = {"code": invite.code, "url": f"https://discord.gg/{invite.code}"}
    if isinstance(invite, Invite):
        out["type"] = _enum_name(invite.type, InviteType)
        out["guild_id"] = _opt_sf(invite.guild_id)
        out["channel_id"] = _opt_sf(invite.channel_id)
        if invite.channel is not None and invite.channel.name is not None:
            out["channel_name"] = invite.channel.name
        if invite.inviter is not None:
            out["inviter_id"] = _sf(invite.inviter.id)
            out["inviter_username"] = invite.inviter.username
        out["expires_at"] = _iso(invite.expires_at)
        if invite.approximate_member_count is not None:
            out["approximate_member_count"] = invite.approximate_member_count
        if invite.approximate_active_member_count is not None:
            out["approximate_active_member_count"] = invite.approximate_active_member_count
        if invite.role_ids:
            out["role_ids"] = [_sf(rid) for rid in invite.role_ids]
    if isinstance(invite, InviteWithMetadata):
        out["uses"] = invite.uses
        out["max_uses"] = invite.max_uses
        out["max_age_seconds"] = int(invite.max_age.total_seconds()) if invite.max_age is not None else 0
        out["temporary"] = invite.is_temporary
        out["created_at"] = _iso(invite.created_at)
    return out


def serialize_webhook(webhook: PartialWebhook) -> dict[str, Any]:
    """Serialize a Discord webhook (never exposing secret tokens unless needed; omits raw token)."""
    out: dict[str, Any] = {
        "id": _sf(webhook.id),
        "type": _enum_name(webhook.type, WebhookType),
        "name": webhook.name,
        "application_id": _opt_sf(webhook.application_id),
    }
    if isinstance(webhook, (IncomingWebhook, ChannelFollowerWebhook)):
        out["guild_id"] = _sf(webhook.guild_id)
        out["channel_id"] = _sf(webhook.channel_id)
        if webhook.author is not None:
            out["creator_id"] = _sf(webhook.author.id)
            out["creator_username"] = webhook.author.username
    if isinstance(webhook, IncomingWebhook):
        out["has_token"] = webhook.token is not None
    if isinstance(webhook, ChannelFollowerWebhook):
        if webhook.source_guild is not None:
            out["source_guild_id"] = _sf(webhook.source_guild.id)
        if webhook.source_channel is not None:
            out["source_channel_id"] = _sf(webhook.source_channel.id)
    return out


def serialize_scheduled_event(event: ScheduledEvent) -> dict[str, Any]:
    """Serialize a guild `ScheduledEvent`."""
    cover_url = event.make_image_url()
    out: dict[str, Any] = {
        "id": _sf(event.id),
        "guild_id": _sf(event.guild_id),
        "name": event.name,
        "description": event.description,
        "status": _enum_name(event.status, ScheduledEventStatus),
        "entity_type": _enum_name(event.entity_type, ScheduledEventType),
        "start_time": _iso(event.start_time),
        "end_time": _iso(event.end_time),
        "user_count": event.user_count,
        "cover_image_url": str(cover_url) if cover_url is not None else None,
    }
    if event.creator is not None:
        out["creator_id"] = _sf(event.creator.id)
        out["creator_username"] = event.creator.username
    if isinstance(event, (ScheduledStageEvent, ScheduledVoiceEvent)):
        out["channel_id"] = _sf(event.channel_id)
    elif isinstance(event, ScheduledExternalEvent):
        out["location"] = event.location
    return out


def serialize_stage_instance(stage: StageInstance) -> dict[str, Any]:
    """Serialize a `StageInstance`."""
    sched_id: str | None = None
    if stage.scheduled_event_id is not None:
        sched_id = _sf(int(stage.scheduled_event_id))
    return {
        "id": _sf(stage.id),
        "guild_id": _sf(stage.guild_id),
        "channel_id": _sf(stage.channel_id),
        "topic": stage.topic,
        "privacy_level": _enum_name(stage.privacy_level, StageInstancePrivacyLevel),
        "discoverable_disabled": stage.discoverable_disabled,
        "scheduled_event_id": sched_id,
    }


def _jsonify_audit_value(val: Any) -> Any:
    if val is None or isinstance(val, (bool, str, float)):
        return val
    if isinstance(val, Snowflake):
        return _sf(val)
    if isinstance(val, Permissions):
        return str(int(val))
    if isinstance(val, enum.Enum):
        return val.name.lower() if val.name else val.value
    if isinstance(val, int):
        if val > (1 << 53) - 1:
            return str(val)
        return val
    if isinstance(val, datetime.datetime):
        return val.isoformat()
    if isinstance(val, datetime.timedelta):
        return int(val.total_seconds())
    if isinstance(val, PermissionOverwrite):
        return _serialize_overwrite(val)
    if isinstance(val, Mapping):
        typed_map = cast("Mapping[Any, Any]", val)
        return {str(k): _jsonify_audit_value(v) for k, v in typed_map.items()}
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        typed_seq = cast("Sequence[Any]", val)
        return [_jsonify_audit_value(item) for item in typed_seq]
    entity_id = getattr(val, "id", None)
    if isinstance(entity_id, Snowflake):
        res: dict[str, Any] = {"id": _sf(entity_id)}
        entity_name = getattr(val, "name", None)
        if entity_name is not None:
            res["name"] = str(entity_name)
        return res
    return str(val)


def _serialize_audit_change(change: AuditLogChange) -> dict[str, Any]:
    key_str = str(getattr(change.key, "value", change.key))
    out: dict[str, Any] = {"key": key_str}
    if change.old_value is not None:
        out["old_value"] = _jsonify_audit_value(change.old_value)
    if change.new_value is not None:
        out["new_value"] = _jsonify_audit_value(change.new_value)
    return out


def _serialize_audit_options(info: BaseAuditLogEntryInfo) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field_name in info.__struct_fields__:
        if field_name.startswith("_"):
            continue
        raw_val = getattr(info, field_name, None)
        if raw_val is not None and raw_val is not msgspec.UNSET:
            out[field_name] = _jsonify_audit_value(raw_val)
    return out


def serialize_audit_log_entry(
    entry: AuditLogEntry, *, users: Mapping[Snowflake, User] = {}, webhooks: Mapping[Snowflake, PartialWebhook] = {}
) -> dict[str, Any]:
    """Serialize an `AuditLogEntry` enriched with actor/target names when available."""
    out: dict[str, Any] = {
        "id": _sf(entry.id),
        "guild_id": _sf(entry.guild_id),
        "action_type": _enum_name(entry.action_type, AuditLogEventType),
        "action_type_id": int(entry.action_type),
        "user_id": _opt_sf(entry.user_id),
        "target_id": _opt_sf(entry.target_id),
        "reason": entry.reason,
        "created_at": entry.created_at.isoformat(),
        "changes": [_serialize_audit_change(c) for c in entry.changes],
    }

    if entry.user_id is not None and entry.user_id in users:
        actor = users[entry.user_id]
        out["user_username"] = actor.username

    if entry.target_id is not None:
        if entry.target_id in users:
            out["target_username"] = users[entry.target_id].username
        elif entry.target_id in webhooks:
            out["target_webhook_name"] = webhooks[entry.target_id].name

    if entry.options is not None:
        opts = _serialize_audit_options(entry.options)
        if opts:
            out["options"] = opts

    return out


def _serialize_automod_trigger(trigger: PartialAutoModTrigger) -> dict[str, Any]:
    out: dict[str, Any] = {"type": _enum_name(trigger.type, AutoModTriggerType)}
    if isinstance(trigger, (KeywordTrigger, MemberProfileTrigger)):
        out["keyword_filter"] = list(trigger.keyword_filter)
        out["regex_patterns"] = list(trigger.regex_patterns)
        out["allow_list"] = list(trigger.allow_list)
    elif isinstance(trigger, KeywordPresetTrigger):
        out["presets"] = [_enum_name(p, AutoModKeywordPresetType) for p in trigger.presets]
        out["allow_list"] = list(trigger.allow_list)
    elif isinstance(trigger, MentionSpamTrigger):
        out["mention_total_limit"] = trigger.mention_total_limit
        out["mention_raid_protection_enabled"] = trigger.mention_raid_protection_enabled
    return out


def _serialize_automod_action(action: PartialAutoModAction) -> dict[str, Any]:
    out: dict[str, Any] = {"type": _enum_name(action.type, AutoModActionType)}
    if isinstance(action, AutoModBlockMessage) and action.custom_message is not None:
        out["custom_message"] = action.custom_message
    elif isinstance(action, AutoModSendAlertMessage):
        out["channel_id"] = _sf(action.channel_id)
    elif isinstance(action, AutoModTimeout):
        out["duration_seconds"] = int(action.duration.total_seconds())
    return out


def serialize_auto_mod_rule(rule: AutoModRule) -> dict[str, Any]:
    """Serialize an `AutoModRule` with triggers, actions, and exemptions."""
    return {
        "id": _sf(rule.id),
        "guild_id": _sf(rule.guild_id),
        "name": rule.name,
        "creator_id": _sf(rule.creator_id),
        "enabled": rule.is_enabled,
        "event_type": _enum_name(rule.event_type, AutoModEventType),
        "trigger": _serialize_automod_trigger(rule.trigger),
        "actions": [_serialize_automod_action(act) for act in rule.actions],
        "exempt_role_ids": [_sf(rid) for rid in rule.exempt_role_ids],
        "exempt_channel_ids": [_sf(cid) for cid in rule.exempt_channel_ids],
    }


def serialize_onboarding(onboarding: GuildOnboarding) -> dict[str, Any]:
    """Serialize `GuildOnboarding` configuration, prompts, and options."""
    prompts_out: list[dict[str, Any]] = []
    for prompt in onboarding.prompts:
        opts_out: list[dict[str, Any]] = []
        for opt in prompt.options:
            opts_out.append(
                {
                    "id": _sf(opt.id),
                    "title": opt.title,
                    "description": opt.description,
                    "emoji": _emoji_str(opt.emoji),
                    "channel_ids": [_sf(cid) for cid in opt.channel_ids],
                    "role_ids": [_sf(rid) for rid in opt.role_ids],
                }
            )
        prompts_out.append(
            {
                "id": _sf(prompt.id),
                "title": prompt.title,
                "type": _enum_name(prompt.type),
                "single_select": prompt.single_select,
                "required": prompt.required,
                "in_onboarding": prompt.in_onboarding,
                "options": opts_out,
            }
        )

    return {
        "guild_id": _sf(onboarding.guild_id),
        "enabled": onboarding.enabled,
        "mode": _enum_name(onboarding.mode, GuildOnboardingMode),
        "default_channel_ids": [_sf(cid) for cid in onboarding.default_channel_ids],
        "prompts": prompts_out,
    }
