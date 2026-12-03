"""Shared realistic fixtures and `create_autospec(RESTClientImpl)` doubles for Cord MCP MCP tests."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from typing import Any, TypeVar
from unittest.mock import AsyncMock, MagicMock, create_autospec

import msgspec
import pytest

from cord_mcp.config import CordMCPConfig
from cord_mcp.discord import serde
from cord_mcp.discord.api.cache import Cache
from cord_mcp.discord.applications import OwnGuild, TokenType
from cord_mcp.discord.audit_logs import (
    AuditLog,
    AuditLogChange,
    AuditLogEntry,
    AuditLogEventType,
    MessageDeleteEntryInfo,
)
from cord_mcp.discord.auto_mod import (
    AutoModBlockMemberAction,
    AutoModBlockMessage,
    AutoModEventType,
    AutoModRule,
    AutoModSendAlertMessage,
    AutoModTimeout,
    AutoModTriggerType,
    KeywordTrigger,
)
from cord_mcp.discord.channels import (
    ChannelFlag,
    ChannelType,
    ForumLayoutType,
    ForumSortOrderType,
    ForumTag,
    GuildCategory,
    GuildForumChannel,
    GuildMediaChannel,
    GuildNewsChannel,
    GuildPrivateThread,
    GuildPublicThread,
    GuildStageChannel,
    GuildTextChannel,
    GuildVoiceChannel,
    PermissionOverwrite,
    PermissionOverwriteType,
    ThreadMember,
    ThreadMetadata,
    VideoQualityMode,
)
from cord_mcp.discord.colors import Color, ColorGradient
from cord_mcp.discord.components import (
    ContainerComponent,
    MediaResource,
    SectionComponent,
    TextDisplayComponent,
    ThumbnailComponent,
)
from cord_mcp.discord.embeds import Embed
from cord_mcp.discord.emojis import CustomEmoji, KnownCustomEmoji, UnicodeEmoji
from cord_mcp.discord.files import URL
from cord_mcp.discord.guilds import (
    BulkBanResponse,
    GatewayGuild,
    GuildBan,
    GuildExplicitContentFilterLevel,
    GuildIncidents,
    GuildMemberFlags,
    GuildMessageNotificationsLevel,
    GuildMFALevel,
    GuildNSFWLevel,
    GuildOnboarding,
    GuildOnboardingMode,
    GuildOnboardingPrompt,
    GuildOnboardingPromptOption,
    GuildOnboardingPromptType,
    GuildPremiumTier,
    GuildSystemChannelFlag,
    GuildVerificationLevel,
    GuildWidget,
    GuildWidgetChannel,
    GuildWidgetMember,
    GuildWidgetSettings,
    Member,
    RESTGuild,
    Role,
)
from cord_mcp.discord.impl.gateway_bot import GatewayBot
from cord_mcp.discord.impl.rest import RESTClientImpl
from cord_mcp.discord.impl.special_endpoints import ChannelRepositioner, TypingIndicator
from cord_mcp.discord.intents import Intents
from cord_mcp.discord.invites import InviteFlags, InviteType, InviteWithMetadata, TargetType
from cord_mcp.discord.iterators import LazyIterator
from cord_mcp.discord.messages import (
    Attachment,
    AttachmentFlag,
    Message,
    MessageFlag,
    MessageReference,
    MessageReferenceType,
    MessageSnapshot,
    MessageType,
    PinnedMessage,
    Reaction,
    ReactionCountDetails,
)
from cord_mcp.discord.permissions import Permissions
from cord_mcp.discord.polls import Poll, PollAnswer, PollAnswerCount, PollLayoutType, PollMedia, PollResult
from cord_mcp.discord.presences import ActivityType, ClientStatus, MemberPresence, RichActivity, Status
from cord_mcp.discord.scheduled_events import (
    EventPrivacyLevel,
    ScheduledEventStatus,
    ScheduledEventUser,
    ScheduledExternalEvent,
    ScheduledStageEvent,
    ScheduledVoiceEvent,
)
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.soundboard import SoundboardSound
from cord_mcp.discord.stage_instances import StageInstance, StageInstancePrivacyLevel
from cord_mcp.discord.stickers import GuildSticker, StickerFormatType
from cord_mcp.discord.users import OwnUser, UserFlag, UserImpl
from cord_mcp.discord.voices import VoiceState
from cord_mcp.discord.webhooks import IncomingWebhook
from cord_mcp.mcp.protocol import (
    LATEST_PROTOCOL_VERSION,
    CallToolResult,
    MCPError,
    MCPServer,
    PromptInfo,
    ResourceInfo,
    ResourceTemplateInfo,
    TextResourceContents,
    ToolInfo,
)
from cord_mcp.mcp.protocol import (
    Message as PromptMessage,
)
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.engine import CordMCPEngine

# ---------------------------------------------------------------------------
# 64-bit Discord Snowflake Constants (> 2**53 JS MAX_SAFE_INTEGER)
# ---------------------------------------------------------------------------

GUILD_ID = 1_234_567_890_123_456_789
OTHER_GUILD_ID = 1_234_567_890_123_456_999
OWNER_ID = 1_111_222_333_444_555_666
BOT_ID = 1_111_222_333_444_555_777
USER_ID = 1_111_222_333_444_555_888
SECOND_USER_ID = 1_111_222_333_444_555_889

ROLE_EVERYONE_ID = GUILD_ID
ROLE_MOD_ID = 1_222_333_444_555_666_777
ROLE_BOT_ID = 1_222_333_444_555_666_778

CAT_ID = 1_300_000_000_000_000_001
CH_TEXT_ID = 1_300_000_000_000_000_010
CH_LOCKED_ID = 1_300_000_000_000_000_011
CH_VOICE_ID = 1_300_000_000_000_000_012
CH_STAGE_ID = 1_300_000_000_000_000_013
CH_FORUM_ID = 1_300_000_000_000_000_014
CH_NEWS_ID = 1_300_000_000_000_000_015
CH_MEDIA_ID = 1_300_000_000_000_000_016
OTHER_GUILD_CH_ID = 1_300_000_000_000_000_999

TAG_BUG_ID = 1_350_000_000_000_000_001
TAG_FEATURE_ID = 1_350_000_000_000_000_002

THREAD_ID = 1_360_000_000_000_000_001
ARCHIVED_PUB_THREAD_ID = 1_360_000_000_000_000_002
ARCHIVED_PRIV_THREAD_ID = 1_360_000_000_000_000_003
FORUM_POST_THREAD_ID = 1_360_000_000_000_000_004

MSG_ROOT_ID = 1_400_000_000_000_000_001
MSG_REPLY_ID = 1_400_000_000_000_000_002
MSG_TARGET_ID = 1_400_000_000_000_000_003
MSG_V2_ID = 1_400_000_000_000_000_004
MSG_POLL_ID = 1_400_000_000_000_000_005
MSG_FORWARD_ID = 1_400_000_000_000_000_006

WEBHOOK_ID = 1_500_000_000_000_000_001
EVENT_ID = 1_510_000_000_000_000_001
STAGE_INSTANCE_ID = 1_520_000_000_000_000_001
AUTOMOD_RULE_ID = 1_530_000_000_000_000_001
EMOJI_ID = 1_540_000_000_000_000_001
STICKER_ID = 1_550_000_000_000_000_001
SOUND_ID = 1_560_000_000_000_000_001
DEFAULT_SOUND_ID = 1_560_000_000_000_000_002
AUDIT_ENTRY_ID = 1_570_000_000_000_000_001
ATTACHMENT_ID = 1_580_000_000_000_000_001
PROMPT_ID = 1_590_000_000_000_000_001
PROMPT_OPT_ID = 1_590_000_000_000_000_002

_ItemT = TypeVar("_ItemT")


class InMemoryLazyIterator(LazyIterator[_ItemT]):
    """Concrete `LazyIterator` backed by an in-memory sequence for signature-checked REST mocks."""

    def __init__(self, items: Sequence[_ItemT]) -> None:
        self._items = list(items)
        self._index = 0

    async def __anext__(self) -> _ItemT:
        if self._index >= len(self._items):
            self._complete()
        value = self._items[self._index]
        self._index += 1
        return value


async def call_tool_json(client: MCPTestClient, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Invoke an MCP tool over `client` and parse its UTF-8 JSON text response."""
    result = await client.call_tool(name, arguments or {})
    assert not result.is_error, f"Tool {name!r} failed unexpectedly: {result.content}"
    assert result.content, f"Tool {name!r} returned empty content"
    first = result.content[0]
    assert hasattr(first, "text")
    parsed = json.loads(first.text)
    assert isinstance(parsed, dict)
    return parsed


# ---------------------------------------------------------------------------
# Entity Factories
# ---------------------------------------------------------------------------


def make_mock_app() -> Any:
    return MagicMock(name="RESTAwareApp")


def make_user(
    user_id: int = USER_ID, username: str = "odin", global_name: str | None = "Allfather", *, is_bot: bool = False
) -> UserImpl:
    return UserImpl(
        id=Snowflake(user_id),
        discriminator="0",
        username=username,
        global_name=global_name,
        avatar_decoration=None,
        collectibles=None,
        avatar_hash="abcdef123456",
        banner_hash=None,
        accent_color=Color(0x5865F2),
        is_bot=is_bot,
        is_system=False,
        flags=UserFlag.NONE,
        primary_guild=None,
    )


def make_bot_user(user_id: int = BOT_ID, username: str = "cord-mcp-bot") -> OwnUser:
    return OwnUser(
        id=Snowflake(user_id),
        discriminator="0",
        username=username,
        global_name="Cord MCP",
        avatar_decoration=None,
        collectibles=None,
        avatar_hash="fedcba654321",
        banner_hash=None,
        accent_color=None,
        is_bot=True,
        is_system=False,
        flags=UserFlag.NONE,
        primary_guild=None,
        is_mfa_enabled=True,
        locale="en-US",
        is_verified=True,
        email=None,
        premium_type=None,
    )


def make_role(
    role_id: int,
    name: str,
    permissions: Permissions,
    *,
    guild_id: int = GUILD_ID,
    position: int = 1,
    color: int = 0x5865F2,
    hoist: bool = True,
    mentionable: bool = False,
) -> Role:
    c = Color(color)
    return Role(
        id=Snowflake(role_id),
        name=name,
        color=c,
        colors=ColorGradient(primary_color=c, secondary_color=None, tertiary_color=None),
        guild_id=Snowflake(guild_id),
        is_hoisted=hoist,
        icon_hash=None,
        unicode_emoji=None,
        is_managed=False,
        is_mentionable=mentionable,
        permissions=permissions,
        position=position,
        bot_id=None,
        integration_id=None,
        is_premium_subscriber_role=False,
        subscription_listing_id=None,
        is_available_for_purchase=False,
        is_guild_linked_role=False,
    )


def make_member(
    user: UserImpl | OwnUser | None = None,
    *,
    guild_id: int = GUILD_ID,
    nickname: str | None = "RavenKeeper",
    role_ids: Sequence[int] = (ROLE_MOD_ID,),
    communication_disabled_until: datetime.datetime | None = None,
) -> Member:
    u = user or make_user()
    return Member(
        guild_id=Snowflake(guild_id),
        is_deaf=False,
        is_mute=False,
        is_pending=False,
        joined_at=datetime.datetime(2025, 1, 15, 12, 0, tzinfo=datetime.UTC),
        nickname=nickname,
        premium_since=None,
        raw_communication_disabled_until=communication_disabled_until,
        role_ids=[Snowflake(r) for r in role_ids],
        user=u,
        guild_avatar_decoration=None,
        guild_collectibles=None,
        guild_avatar_hash=None,
        guild_banner_hash=None,
        guild_flags=GuildMemberFlags.NONE,
    )


def make_rest_guild(
    guild_id: int = GUILD_ID,
    name: str = "Asgard",
    *,
    owner_id: int = OWNER_ID,
    roles: dict[Snowflake, Role] | None = None,
    emojis: dict[Snowflake, KnownCustomEmoji] | None = None,
    stickers: dict[Snowflake, GuildSticker] | None = None,
) -> RESTGuild:
    return RESTGuild(
        id=Snowflake(guild_id),
        icon_hash="112233",
        name=name,
        features=["COMMUNITY"],
        incidents=GuildIncidents(
            invites_disabled_until=None, dms_disabled_until=None, dm_spam_detected_at=None, raid_detected_at=None
        ),
        application_id=None,
        afk_channel_id=Snowflake(CH_VOICE_ID),
        afk_timeout=datetime.timedelta(seconds=300),
        banner_hash="aabbcc",
        default_message_notifications=GuildMessageNotificationsLevel.ONLY_MENTIONS,
        description="Realm of the Aesir",
        discovery_splash_hash=None,
        explicit_content_filter=GuildExplicitContentFilterLevel.ALL_MEMBERS,
        is_widget_enabled=True,
        max_video_channel_users=25,
        mfa_level=GuildMFALevel.NONE,
        owner_id=Snowflake(owner_id),
        preferred_locale="en-US",
        premium_subscription_count=7,
        premium_tier=GuildPremiumTier.TIER_2,
        public_updates_channel_id=None,
        rules_channel_id=Snowflake(CH_TEXT_ID),
        splash_hash=None,
        system_channel_flags=GuildSystemChannelFlag.NONE,
        system_channel_id=Snowflake(CH_TEXT_ID),
        vanity_url_code="asgard",
        verification_level=GuildVerificationLevel.HIGH,
        widget_channel_id=Snowflake(CH_VOICE_ID),
        nsfw_level=GuildNSFWLevel.DEFAULT,
        emojis=emojis or {},
        stickers=stickers or {},
        roles=roles or {},
        approximate_active_member_count=12,
        approximate_member_count=42,
        max_presences=None,
        max_members=500_000,
    )


def make_gateway_guild(
    guild_id: int = GUILD_ID, name: str = "Asgard", *, owner_id: int = OWNER_ID, member_count: int = 42
) -> GatewayGuild:
    return GatewayGuild(
        id=Snowflake(guild_id),
        icon_hash="112233",
        name=name,
        features=["COMMUNITY"],
        incidents=GuildIncidents(
            invites_disabled_until=None, dms_disabled_until=None, dm_spam_detected_at=None, raid_detected_at=None
        ),
        application_id=None,
        afk_channel_id=Snowflake(CH_VOICE_ID),
        afk_timeout=datetime.timedelta(seconds=300),
        banner_hash="aabbcc",
        default_message_notifications=GuildMessageNotificationsLevel.ONLY_MENTIONS,
        description="Realm of the Aesir",
        discovery_splash_hash=None,
        explicit_content_filter=GuildExplicitContentFilterLevel.ALL_MEMBERS,
        is_widget_enabled=True,
        max_video_channel_users=25,
        mfa_level=GuildMFALevel.NONE,
        owner_id=Snowflake(owner_id),
        preferred_locale="en-US",
        premium_subscription_count=7,
        premium_tier=GuildPremiumTier.TIER_2,
        public_updates_channel_id=None,
        rules_channel_id=Snowflake(CH_TEXT_ID),
        splash_hash=None,
        system_channel_flags=GuildSystemChannelFlag.NONE,
        system_channel_id=Snowflake(CH_TEXT_ID),
        vanity_url_code="asgard",
        verification_level=GuildVerificationLevel.HIGH,
        widget_channel_id=Snowflake(CH_VOICE_ID),
        nsfw_level=GuildNSFWLevel.DEFAULT,
        is_large=False,
        joined_at=datetime.datetime(2025, 1, 1, 0, 0, tzinfo=datetime.UTC),
        member_count=member_count,
    )


def make_own_guild(guild_id: int = GUILD_ID, name: str = "Asgard") -> OwnGuild:
    return OwnGuild(
        id=Snowflake(guild_id),
        icon_hash="112233",
        name=name,
        features=["COMMUNITY"],
        is_owner=False,
        my_permissions=Permissions.ADMINISTRATOR,
        approximate_member_count=42,
        approximate_active_member_count=12,
    )


def make_category(
    cat_id: int = CAT_ID, name: str = "Core Realm", position: int = 0, *, guild_id: int = GUILD_ID
) -> GuildCategory:
    return GuildCategory(
        id=Snowflake(cat_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        parent_id=None,
    )


def make_text_channel(
    ch_id: int = CH_TEXT_ID,
    name: str = "general",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 1,
    topic: str | None = "Main hall discussions",
    overwrites: dict[Snowflake, PermissionOverwrite] | None = None,
) -> GuildTextChannel:
    return GuildTextChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites=overwrites or {},
        flags=ChannelFlag.NONE,
        topic=topic,
        last_message_id=Snowflake(MSG_TARGET_ID),
        rate_limit_per_user=datetime.timedelta(seconds=0),
        last_pin_timestamp=None,
        default_auto_archive_duration=datetime.timedelta(minutes=1440),
    )


def make_news_channel(
    ch_id: int = CH_NEWS_ID,
    name: str = "announcements",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 2,
) -> GuildNewsChannel:
    return GuildNewsChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        topic="Official dispatches",
        last_message_id=None,
        last_pin_timestamp=None,
        default_auto_archive_duration=datetime.timedelta(minutes=1440),
    )


def make_voice_channel(
    ch_id: int = CH_VOICE_ID,
    name: str = "mead-hall",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 3,
) -> GuildVoiceChannel:
    return GuildVoiceChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        bitrate=64_000,
        region=None,
        user_limit=10,
        video_quality_mode=VideoQualityMode.AUTO,
        last_message_id=None,
    )


def make_stage_channel(
    ch_id: int = CH_STAGE_ID,
    name: str = "town-hall",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 4,
) -> GuildStageChannel:
    return GuildStageChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        bitrate=64_000,
        region=None,
        user_limit=100,
        video_quality_mode=VideoQualityMode.AUTO,
        last_message_id=None,
    )


def make_forum_channel(
    ch_id: int = CH_FORUM_ID,
    name: str = "support-forum",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 5,
) -> GuildForumChannel:
    tags = [
        ForumTag(id=Snowflake(TAG_BUG_ID), name="Bug Report", moderated=False, emoji=UnicodeEmoji("🐛")),
        ForumTag(
            id=Snowflake(TAG_FEATURE_ID),
            name="Feature Request",
            moderated=True,
            emoji=CustomEmoji(id=Snowflake(EMOJI_ID), name="raven", is_animated=False),
        ),
    ]
    return GuildForumChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        topic="Post bugs and feature ideas",
        last_thread_id=Snowflake(FORUM_POST_THREAD_ID),
        rate_limit_per_user=datetime.timedelta(seconds=5),
        default_thread_rate_limit_per_user=datetime.timedelta(seconds=0),
        default_auto_archive_duration=datetime.timedelta(minutes=1440),
        available_tags=tags,
        default_sort_order=ForumSortOrderType.LATEST_ACTIVITY,
        default_layout=ForumLayoutType.LIST_VIEW,
        default_reaction_emoji_id=None,
        default_reaction_emoji_name=UnicodeEmoji("👍"),
    )


def make_media_channel(
    ch_id: int = CH_MEDIA_ID,
    name: str = "screenshots",
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = CAT_ID,
    position: int = 6,
) -> GuildMediaChannel:
    return GuildMediaChannel(
        id=Snowflake(ch_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        parent_id=Snowflake(parent_id) if parent_id is not None else None,
        position=position,
        is_nsfw=False,
        permission_overwrites={},
        flags=ChannelFlag.NONE,
        topic="Share media",
        last_thread_id=None,
        rate_limit_per_user=datetime.timedelta(seconds=0),
        default_thread_rate_limit_per_user=datetime.timedelta(seconds=0),
        default_auto_archive_duration=datetime.timedelta(minutes=1440),
        available_tags=[],
        default_sort_order=ForumSortOrderType.CREATION_DATE,
        default_layout=ForumLayoutType.GALLERY_VIEW,
        default_reaction_emoji_id=None,
        default_reaction_emoji_name=None,
    )


def make_public_thread(
    thread_id: int = THREAD_ID,
    name: str = "release-planning",
    *,
    parent_id: int = CH_TEXT_ID,
    guild_id: int = GUILD_ID,
    archived: bool = False,
    locked: bool = False,
    pinned: bool = False,
    applied_tag_ids: Sequence[int] = (),
) -> GuildPublicThread:
    now = datetime.datetime(2025, 6, 1, 12, 0, tzinfo=datetime.UTC)
    flags = ChannelFlag.PINNED if pinned else ChannelFlag.NONE
    return GuildPublicThread(
        id=Snowflake(thread_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        last_message_id=Snowflake(MSG_TARGET_ID),
        last_pin_timestamp=None,
        rate_limit_per_user=datetime.timedelta(seconds=0),
        approximate_message_count=5,
        approximate_member_count=2,
        member=None,
        owner_id=Snowflake(USER_ID),
        parent_id=Snowflake(parent_id),
        metadata=ThreadMetadata(
            is_archived=archived,
            is_invitable=True,
            auto_archive_duration=datetime.timedelta(minutes=1440),
            archive_timestamp=now,
            is_locked=locked,
            created_at=now,
        ),
        applied_tag_ids=[Snowflake(t) for t in applied_tag_ids],
        flags=flags,
    )


def make_private_thread(
    thread_id: int = ARCHIVED_PRIV_THREAD_ID,
    name: str = "incident-room",
    *,
    parent_id: int = CH_TEXT_ID,
    guild_id: int = GUILD_ID,
    archived: bool = True,
) -> GuildPrivateThread:
    now = datetime.datetime(2025, 6, 1, 12, 0, tzinfo=datetime.UTC)
    return GuildPrivateThread(
        id=Snowflake(thread_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        last_message_id=None,
        last_pin_timestamp=None,
        rate_limit_per_user=datetime.timedelta(seconds=0),
        approximate_message_count=2,
        approximate_member_count=2,
        member=None,
        owner_id=Snowflake(USER_ID),
        parent_id=Snowflake(parent_id),
        metadata=ThreadMetadata(
            is_archived=archived,
            is_invitable=True,
            auto_archive_duration=datetime.timedelta(minutes=1440),
            archive_timestamp=now,
            is_locked=False,
            created_at=now,
        ),
    )


def make_message(
    message_id: int = MSG_TARGET_ID,
    *,
    channel_id: int = CH_TEXT_ID,
    guild_id: int | None = GUILD_ID,
    content: str | None = "Hello Midgard!",
    author: UserImpl | OwnUser | None = None,
    member: Member | None = None,
    embeds: Sequence[Embed] = (),
    attachments: Sequence[Attachment] = (),
    components: Sequence[Any] = (),
    poll: Poll | None = None,
    reactions: Sequence[Reaction] = (),
    reply_to_id: int | None = None,
    forwarded: bool = False,
    snapshots: Sequence[MessageSnapshot] = (),
    is_pinned: bool = False,
    flags: MessageFlag = MessageFlag.NONE,
    timestamp: datetime.datetime | None = None,
) -> Message:
    u = author or make_user()
    ts = timestamp or datetime.datetime(2025, 6, 1, 10, 0, tzinfo=datetime.UTC)
    msg_ref: MessageReference | None = None
    if forwarded:
        msg_ref = MessageReference(
            type=MessageReferenceType.FORWARD,
            id=Snowflake(MSG_ROOT_ID),
            channel_id=Snowflake(channel_id),
            guild_id=Snowflake(guild_id) if guild_id is not None else None,
        )
    elif reply_to_id is not None:
        msg_ref = MessageReference(
            type=MessageReferenceType.DEFAULT,
            id=Snowflake(reply_to_id),
            channel_id=Snowflake(channel_id),
            guild_id=Snowflake(guild_id) if guild_id is not None else None,
        )

    return Message(
        id=Snowflake(message_id),
        channel_id=Snowflake(channel_id),
        guild_id=Snowflake(guild_id) if guild_id is not None else None,
        author=u,
        member=member,
        channel_type=ChannelType.GUILD_TEXT,
        content=content,
        timestamp=ts,
        edited_timestamp=None,
        is_tts=False,
        user_mentions={},
        role_mention_ids=[],
        channel_mentions={},
        mentions_everyone=False,
        attachments=list(attachments),
        embeds=list(embeds),
        poll=poll,
        shared_client_theme=None,
        reactions=list(reactions),
        is_pinned=is_pinned,
        webhook_id=None,
        type=MessageType.DEFAULT,
        activity=None,
        application=None,
        message_reference=msg_ref,
        flags=flags,
        stickers=[],
        nonce=None,
        referenced_message=None,
        message_snapshots=list(snapshots),
        application_id=None,
        components=list(components),
        interaction_metadata=None,
        thread=None,
    )


# ---------------------------------------------------------------------------
# Pytest Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_entities() -> dict[str, Any]:
    """Build a rich, coherent graph of real Discord domain entities."""
    bot_user = make_bot_user()
    odin_user = make_user(USER_ID, "odin", "Allfather")
    thor_user = make_user(SECOND_USER_ID, "thor", "Thunderer")

    role_everyone = make_role(
        ROLE_EVERYONE_ID,
        "@everyone",
        Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY | Permissions.SEND_MESSAGES,
        position=0,
        color=0,
        hoist=False,
    )
    role_mod = make_role(
        ROLE_MOD_ID,
        "Moderators",
        Permissions.MANAGE_MESSAGES
        | Permissions.KICK_MEMBERS
        | Permissions.BAN_MEMBERS
        | Permissions.VIEW_CHANNEL
        | Permissions.SEND_MESSAGES
        | Permissions.READ_MESSAGE_HISTORY,
        position=5,
        color=0x57F287,
    )
    role_bot = make_role(
        ROLE_BOT_ID,
        "Cord MCP Bot",
        Permissions.MANAGE_CHANNELS
        | Permissions.MANAGE_ROLES
        | Permissions.MANAGE_WEBHOOKS
        | Permissions.MANAGE_GUILD
        | Permissions.VIEW_CHANNEL
        | Permissions.SEND_MESSAGES
        | Permissions.READ_MESSAGE_HISTORY,
        position=10,
        color=0x5865F2,
    )
    roles_map: dict[Snowflake, Role] = {role_everyone.id: role_everyone, role_mod.id: role_mod, role_bot.id: role_bot}

    emoji = KnownCustomEmoji(
        id=Snowflake(EMOJI_ID),
        name="raven",
        is_animated=False,
        guild_id=Snowflake(GUILD_ID),
        role_ids=[],
        user=odin_user,
        is_colons_required=True,
        is_managed=False,
        is_available=True,
    )
    sticker = GuildSticker(
        id=Snowflake(STICKER_ID),
        name="cord_wave",
        format_type=StickerFormatType.PNG,
        description="Cord MCP waving",
        guild_id=Snowflake(GUILD_ID),
        is_available=True,
        tag="🐦",
        user=odin_user,
    )
    sound = SoundboardSound(
        id=Snowflake(SOUND_ID),
        name="horn_blast",
        volume=0.8,
        emoji=UnicodeEmoji("📯"),
        guild_id=Snowflake(GUILD_ID),
        is_available=True,
        user=odin_user,
    )
    default_sound = SoundboardSound(
        id=Snowflake(DEFAULT_SOUND_ID),
        name="quack",
        volume=1.0,
        emoji=UnicodeEmoji("🦆"),
        guild_id=None,
        is_available=True,
        user=None,
    )

    rest_guild = make_rest_guild(roles=roles_map, emojis={emoji.id: emoji}, stickers={sticker.id: sticker})
    gateway_guild = make_gateway_guild()
    own_guild = make_own_guild()
    other_own_guild = make_own_guild(OTHER_GUILD_ID, "Jotunheim")

    category = make_category()
    text_channel = make_text_channel()
    # Channel where @everyone AND bot role lack VIEW_CHANNEL
    locked_overwrites = {
        Snowflake(ROLE_EVERYONE_ID): PermissionOverwrite(
            id=Snowflake(ROLE_EVERYONE_ID),
            type=PermissionOverwriteType.ROLE,
            allow=Permissions.NONE,
            deny=Permissions.VIEW_CHANNEL,
        ),
        Snowflake(ROLE_BOT_ID): PermissionOverwrite(
            id=Snowflake(ROLE_BOT_ID),
            type=PermissionOverwriteType.ROLE,
            allow=Permissions.NONE,
            deny=Permissions.VIEW_CHANNEL,
        ),
    }
    locked_channel = make_text_channel(
        CH_LOCKED_ID, "council-chamber", position=2, topic="Restricted council logs", overwrites=locked_overwrites
    )
    news_channel = make_news_channel()
    voice_channel = make_voice_channel()
    stage_channel = make_stage_channel()
    forum_channel = make_forum_channel()
    media_channel = make_media_channel()
    other_guild_channel = make_text_channel(OTHER_GUILD_CH_ID, "frost-giants", guild_id=OTHER_GUILD_ID, parent_id=None)

    public_thread = make_public_thread()
    archived_pub_thread = make_public_thread(ARCHIVED_PUB_THREAD_ID, "old-discussion", archived=True)
    archived_priv_thread = make_private_thread()
    forum_post_thread = make_public_thread(
        FORUM_POST_THREAD_ID, "Fix memory leak in worker", parent_id=CH_FORUM_ID, applied_tag_ids=(TAG_BUG_ID,)
    )

    odin_member = make_member(odin_user, nickname="Allfather", role_ids=(ROLE_MOD_ID,))
    thor_member = make_member(thor_user, nickname="Odinson", role_ids=())
    bot_member = make_member(bot_user, nickname="Cord MCP", role_ids=(ROLE_BOT_ID,))

    thread_member = ThreadMember(
        thread_id=Snowflake(THREAD_ID),
        user_id=Snowflake(USER_ID),
        joined_at=datetime.datetime(2025, 6, 1, 12, 5, tzinfo=datetime.UTC),
        flags=0,
        member=odin_member,
    )

    # Rich messages: reply chain (root -> reply -> target), V2 container, poll, forwarded snapshot
    embed = Embed(title="Build Green", description="All 256 checks passed", color=0x57F287)
    embed.add_field(name="Duration", value="1.8s", inline=True)
    attachment = Attachment(
        id=Snowflake(ATTACHMENT_ID),
        url="https://cdn.discordapp.com/attachments/1/2/report.txt",
        filename="report.txt",
        title=None,
        description="CI summary report",
        media_type="text/plain",
        size=128,
        proxy_url="https://media.discordapp.net/attachments/1/2/report.txt",
        height=None,
        width=None,
        is_ephemeral=False,
        duration=None,
        waveform=None,
        placeholder=None,
        placeholder_version=None,
        flags=AttachmentFlag.NONE,
    )
    reaction = Reaction(
        count=3,
        count_details=ReactionCountDetails(normal=3, burst=0),
        emoji=UnicodeEmoji("🔥"),
        is_me=True,
        is_me_burst=False,
        burst_colors=[],
    )

    msg_root = make_message(
        MSG_ROOT_ID,
        content="We observed consensus latency spikes in eu-north-1.",
        author=odin_user,
        member=odin_member,
        timestamp=datetime.datetime(2025, 6, 1, 10, 0, tzinfo=datetime.UTC),
    )
    msg_reply = make_message(
        MSG_REPLY_ID,
        content="Investigating raft heartbeat interval https://status.example.dev",
        author=thor_user,
        member=thor_member,
        reply_to_id=MSG_ROOT_ID,
        embeds=[embed],
        attachments=[attachment],
        reactions=[reaction],
        is_pinned=True,
        timestamp=datetime.datetime(2025, 6, 1, 10, 1, tzinfo=datetime.UTC),
    )
    msg_target = make_message(
        MSG_TARGET_ID,
        content="Deployed the Raft election timeout patch to production.",
        author=odin_user,
        member=odin_member,
        reply_to_id=MSG_REPLY_ID,
        timestamp=datetime.datetime(2025, 6, 1, 10, 2, tzinfo=datetime.UTC),
    )

    v2_container = ContainerComponent(
        id=1,
        accent_color=Color(0x5865F2),
        is_spoiler=False,
        components=[
            SectionComponent(
                id=2,
                components=[
                    TextDisplayComponent(
                        id=3,
                        content="## Cord MCP v0.1.0 Released\nZero-latency Gateway cache + FTS5.",
                    )
                ],
                accessory=ThumbnailComponent(
                    id=4,
                    media=MediaResource(
                        resource=URL("https://cdn.discordapp.com/icons/1/banner.png"),
                        width=128,
                        height=128,
                        content_type="image/png",
                        loading_state=None,
                    ),
                    description="Release badge",
                    is_spoiler=False,
                ),
            )
        ],
    )
    msg_v2 = make_message(
        MSG_V2_ID,
        content="",
        author=bot_user,
        member=bot_member,
        components=[v2_container],
        flags=MessageFlag.IS_COMPONENTS_V2,
        timestamp=datetime.datetime(2025, 6, 1, 10, 3, tzinfo=datetime.UTC),
    )

    poll_obj = Poll(
        question=PollMedia(text="Which transport should be default?"),
        answers=[
            PollAnswer(answer_id=1, poll_media=PollMedia(text="stdio", emoji=UnicodeEmoji("⚡"))),
            PollAnswer(answer_id=2, poll_media=PollMedia(text="streamable-http", emoji=UnicodeEmoji("🌐"))),
        ],
        expiry=datetime.datetime(2025, 6, 2, 10, 0, tzinfo=datetime.UTC),
        allow_multiselect=False,
        layout_type=PollLayoutType.DEFAULT,
        results=PollResult(
            is_finalized=False,
            answer_counts=[
                PollAnswerCount(id=1, count=2, me_voted=True),
                PollAnswerCount(id=2, count=1, me_voted=False),
            ],
        ),
    )
    msg_poll = make_message(
        MSG_POLL_ID,
        content="Vote on the default MCP transport!",
        author=odin_user,
        member=odin_member,
        poll=poll_obj,
        timestamp=datetime.datetime(2025, 6, 1, 10, 4, tzinfo=datetime.UTC),
    )

    snapshot = MessageSnapshot(
        type=MessageType.DEFAULT,
        content="Forwarded incident postmortem summary",
        embeds=[],
        attachments=[],
        timestamp=datetime.datetime(2025, 6, 1, 9, 30, tzinfo=datetime.UTC),
        edited_timestamp=None,
        flags=MessageFlag.NONE,
        stickers=[],
        user_mentions={},
        role_mention_ids=[],
        components=[],
    )
    msg_forward = make_message(
        MSG_FORWARD_ID,
        content="",
        author=bot_user,
        member=bot_member,
        forwarded=True,
        snapshots=[snapshot],
        timestamp=datetime.datetime(2025, 6, 1, 10, 5, tzinfo=datetime.UTC),
    )

    pinned_message = PinnedMessage(
        pinned_at=datetime.datetime(2025, 6, 1, 10, 10, tzinfo=datetime.UTC), message=msg_reply
    )

    webhook = IncomingWebhook(
        id=Snowflake(WEBHOOK_ID),
        name="CI Alerts",
        avatar_hash=None,
        application_id=None,
        channel_id=Snowflake(CH_TEXT_ID),
        guild_id=Snowflake(GUILD_ID),
        author=odin_user,
        token="wh_secret_token_123",
    )

    invite = InviteWithMetadata(
        code="asgard-welcome",
        type=InviteType.GUILD,
        guild=None,
        guild_id=Snowflake(GUILD_ID),
        channel=text_channel,
        channel_id=Snowflake(CH_TEXT_ID),
        inviter=odin_user,
        target_type=TargetType.STREAM,
        target_user=thor_user,
        target_application=None,
        guild_scheduled_event=None,
        flags=InviteFlags.NONE,
        roles=[],
        role_ids=[Snowflake(ROLE_MOD_ID)],
        approximate_active_member_count=12,
        approximate_member_count=42,
        uses=3,
        max_uses=10,
        max_age=datetime.timedelta(hours=24),
        is_temporary=False,
        created_at=datetime.datetime(2025, 6, 1, 8, 0, tzinfo=datetime.UTC),
        expires_at=datetime.datetime(2025, 6, 2, 8, 0, tzinfo=datetime.UTC),
    )

    scheduled_event = ScheduledExternalEvent(
        id=Snowflake(EVENT_ID),
        guild_id=Snowflake(GUILD_ID),
        name="Bifrost Summit",
        description="Quarterly architecture sync",
        start_time=datetime.datetime(2026, 7, 1, 17, 0, tzinfo=datetime.UTC),
        end_time=datetime.datetime(2026, 7, 1, 18, 30, tzinfo=datetime.UTC),
        privacy_level=EventPrivacyLevel.GUILD_ONLY,
        status=ScheduledEventStatus.SCHEDULED,
        creator=odin_user,
        user_count=9,
        image_hash=None,
        recurrence_rule=None,
        location="Heimdall Observatory",
    )
    stage_event = ScheduledStageEvent(
        id=Snowflake(EVENT_ID + 1),
        guild_id=Snowflake(GUILD_ID),
        name="Town Hall Live",
        description="Monthly Q&A",
        start_time=datetime.datetime(2026, 7, 2, 17, 0, tzinfo=datetime.UTC),
        end_time=None,
        privacy_level=EventPrivacyLevel.GUILD_ONLY,
        status=ScheduledEventStatus.SCHEDULED,
        creator=odin_user,
        user_count=5,
        image_hash=None,
        recurrence_rule=None,
        channel_id=Snowflake(CH_STAGE_ID),
    )
    voice_event = ScheduledVoiceEvent(
        id=Snowflake(EVENT_ID + 2),
        guild_id=Snowflake(GUILD_ID),
        name="Game Night",
        description="Co-op session",
        start_time=datetime.datetime(2026, 7, 3, 19, 0, tzinfo=datetime.UTC),
        end_time=None,
        privacy_level=EventPrivacyLevel.GUILD_ONLY,
        status=ScheduledEventStatus.SCHEDULED,
        creator=odin_user,
        user_count=4,
        image_hash=None,
        recurrence_rule=None,
        channel_id=Snowflake(CH_VOICE_ID),
    )
    event_subscriber = ScheduledEventUser(event_id=Snowflake(EVENT_ID), user=odin_user, member=odin_member)

    stage_instance = StageInstance(
        id=Snowflake(STAGE_INSTANCE_ID),
        channel_id=Snowflake(CH_STAGE_ID),
        guild_id=Snowflake(GUILD_ID),
        topic="Architecture Q&A",
        privacy_level=StageInstancePrivacyLevel.GUILD_ONLY,
        discoverable_disabled=False,
        scheduled_event_id=Snowflake(EVENT_ID + 1),
    )

    onboarding = GuildOnboarding(
        guild_id=Snowflake(GUILD_ID),
        default_channel_ids=[Snowflake(CH_TEXT_ID)],
        enabled=True,
        mode=GuildOnboardingMode.ONBOARDING_ADVANCED,
        prompts=[
            GuildOnboardingPrompt(
                id=Snowflake(PROMPT_ID),
                type=GuildOnboardingPromptType.MULTIPLE_CHOICE,
                title="Choose your realm role",
                single_select=False,
                required=True,
                in_onboarding=True,
                options=[
                    GuildOnboardingPromptOption(
                        id=Snowflake(PROMPT_OPT_ID),
                        channel_ids=[Snowflake(CH_TEXT_ID)],
                        role_ids=[Snowflake(ROLE_MOD_ID)],
                        title="Ravens",
                        description="Receive server updates",
                        emoji=UnicodeEmoji("🐦"),
                    )
                ],
            )
        ],
    )

    audit_entry = AuditLogEntry(
        id=Snowflake(AUDIT_ENTRY_ID),
        guild_id=Snowflake(GUILD_ID),
        target_id=Snowflake(SECOND_USER_ID),
        changes=[AuditLogChange(key="nick", old_value="Thor", new_value="Odinson")],
        user_id=Snowflake(USER_ID),
        action_type=AuditLogEventType.MESSAGE_DELETE,
        options=MessageDeleteEntryInfo(channel_id=Snowflake(CH_TEXT_ID), count=2),
        reason="Spam cleanup",
    )
    audit_log_page = AuditLog(
        auto_mod_rules={},
        entries={audit_entry.id: audit_entry},
        integrations={},
        threads={},
        users={odin_user.id: odin_user, thor_user.id: thor_user},
        webhooks={webhook.id: webhook},
    )

    automod_rule = AutoModRule(
        id=Snowflake(AUTOMOD_RULE_ID),
        guild_id=Snowflake(GUILD_ID),
        name="Block Scam Links",
        creator_id=Snowflake(USER_ID),
        event_type=AutoModEventType.MESSAGE_SEND,
        trigger=KeywordTrigger(
            type=AutoModTriggerType.KEYWORD,
            keyword_filter=["free-nitro*"],
            regex_patterns=[r"discord-gift\.\w+"],
            allow_list=["discord.com"],
        ),
        actions=[
            AutoModBlockMessage(custom_message="Blocked by Cord MCP AutoMod"),
            AutoModSendAlertMessage(channel_id=Snowflake(CH_TEXT_ID)),
            AutoModTimeout(duration=datetime.timedelta(seconds=300)),
            AutoModBlockMemberAction(),
        ],
        is_enabled=True,
        exempt_role_ids=[Snowflake(ROLE_MOD_ID)],
        exempt_channel_ids=[],
    )

    widget_settings = GuildWidgetSettings(channel_id=Snowflake(CH_VOICE_ID), is_enabled=True)
    widget = GuildWidget(
        id=Snowflake(GUILD_ID),
        name="Asgard",
        instant_invite="https://discord.gg/asgard",
        channels=[GuildWidgetChannel(id=Snowflake(CH_VOICE_ID), name="mead-hall", position=3)],
        members=[
            GuildWidgetMember(
                username="odin", status=Status.ONLINE, avatar_url=URL("https://cdn.discordapp.com/embed/avatars/0.png")
            )
        ],
        presence_count=7,
    )

    ban = GuildBan(reason="Phishing links", user=thor_user)
    bulk_ban_response = BulkBanResponse(banned_users=[Snowflake(SECOND_USER_ID)], failed_users=[])

    presence = MemberPresence(
        user_id=Snowflake(USER_ID),
        guild_id=Snowflake(GUILD_ID),
        visible_status=Status.ONLINE,
        activities=[
            RichActivity(
                name="Monitoring Midgard",
                state="In Council",
                url=None,
                type=ActivityType.PLAYING,
                created_at=datetime.datetime(2025, 6, 1, 9, 0, tzinfo=datetime.UTC),
                timestamps=None,
                application_id=None,
                details="99.99% uptime",
                emoji=None,
                party=None,
                assets=None,
                secrets=None,
                is_instance=False,
                flags=None,
                buttons=[],
            )
        ],
        client_status=ClientStatus(desktop=Status.ONLINE, mobile=Status.IDLE, web=Status.OFFLINE, vr=Status.OFFLINE),
    )

    voice_state = VoiceState(
        channel_id=Snowflake(CH_VOICE_ID),
        guild_id=Snowflake(GUILD_ID),
        is_guild_deafened=False,
        is_guild_muted=False,
        is_self_deafened=False,
        is_self_muted=True,
        is_streaming=True,
        is_suppressed=False,
        is_video_enabled=False,
        user_id=Snowflake(USER_ID),
        member=odin_member,
        session_id="vs_session_abc",
        requested_to_speak_at=None,
    )

    channels_by_id: dict[int, Any] = {
        CAT_ID: category,
        CH_TEXT_ID: text_channel,
        CH_LOCKED_ID: locked_channel,
        CH_NEWS_ID: news_channel,
        CH_VOICE_ID: voice_channel,
        CH_STAGE_ID: stage_channel,
        CH_FORUM_ID: forum_channel,
        CH_MEDIA_ID: media_channel,
        OTHER_GUILD_CH_ID: other_guild_channel,
        THREAD_ID: public_thread,
        ARCHIVED_PUB_THREAD_ID: archived_pub_thread,
        ARCHIVED_PRIV_THREAD_ID: archived_priv_thread,
        FORUM_POST_THREAD_ID: forum_post_thread,
    }

    messages_by_id: dict[int, Message] = {
        MSG_ROOT_ID: msg_root,
        MSG_REPLY_ID: msg_reply,
        MSG_TARGET_ID: msg_target,
        MSG_V2_ID: msg_v2,
        MSG_POLL_ID: msg_poll,
        MSG_FORWARD_ID: msg_forward,
    }

    members_by_id: dict[int, Member] = {BOT_ID: bot_member, USER_ID: odin_member, SECOND_USER_ID: thor_member}

    users_by_id: dict[int, UserImpl | OwnUser] = {BOT_ID: bot_user, USER_ID: odin_user, SECOND_USER_ID: thor_user}

    return {
        "bot_user": bot_user,
        "odin_user": odin_user,
        "thor_user": thor_user,
        "role_everyone": role_everyone,
        "role_mod": role_mod,
        "role_bot": role_bot,
        "roles_map": roles_map,
        "emoji": emoji,
        "sticker": sticker,
        "sound": sound,
        "default_sound": default_sound,
        "rest_guild": rest_guild,
        "gateway_guild": gateway_guild,
        "own_guild": own_guild,
        "other_own_guild": other_own_guild,
        "category": category,
        "text_channel": text_channel,
        "locked_channel": locked_channel,
        "news_channel": news_channel,
        "voice_channel": voice_channel,
        "stage_channel": stage_channel,
        "forum_channel": forum_channel,
        "media_channel": media_channel,
        "other_guild_channel": other_guild_channel,
        "public_thread": public_thread,
        "archived_pub_thread": archived_pub_thread,
        "archived_priv_thread": archived_priv_thread,
        "forum_post_thread": forum_post_thread,
        "odin_member": odin_member,
        "thor_member": thor_member,
        "bot_member": bot_member,
        "thread_member": thread_member,
        "msg_root": msg_root,
        "msg_reply": msg_reply,
        "msg_target": msg_target,
        "msg_v2": msg_v2,
        "msg_poll": msg_poll,
        "msg_forward": msg_forward,
        "pinned_message": pinned_message,
        "webhook": webhook,
        "invite": invite,
        "scheduled_event": scheduled_event,
        "stage_event": stage_event,
        "voice_event": voice_event,
        "event_subscriber": event_subscriber,
        "stage_instance": stage_instance,
        "onboarding": onboarding,
        "audit_entry": audit_entry,
        "audit_log_page": audit_log_page,
        "automod_rule": automod_rule,
        "widget_settings": widget_settings,
        "widget": widget,
        "ban": ban,
        "bulk_ban_response": bulk_ban_response,
        "presence": presence,
        "voice_state": voice_state,
        "channels_by_id": channels_by_id,
        "messages_by_id": messages_by_id,
        "members_by_id": members_by_id,
        "users_by_id": users_by_id,
    }


@pytest.fixture
def spec_rest_client(sample_entities: dict[str, Any]) -> Any:
    """Signature-enforced `RESTClientImpl` autospec wired with realistic Discord entities."""
    rest = create_autospec(RESTClientImpl, instance=True)
    rest.token_type = TokenType.BOT
    e = sample_entities

    guild_channels = [
        e["category"],
        e["text_channel"],
        e["locked_channel"],
        e["news_channel"],
        e["voice_channel"],
        e["stage_channel"],
        e["forum_channel"],
        e["media_channel"],
    ]

    # Identity & Guilds
    rest.fetch_my_user.return_value = e["bot_user"]
    rest.fetch_my_guilds.side_effect = lambda **_kw: InMemoryLazyIterator([e["own_guild"]])
    rest.fetch_guild.return_value = e["rest_guild"]
    rest.edit_guild.return_value = e["rest_guild"]

    # Channels & Threads
    async def _fetch_channel(channel: Any) -> Any:
        cid = int(channel)
        if cid in e["channels_by_id"]:
            return e["channels_by_id"][cid]
        return e["text_channel"]

    rest.fetch_channel.side_effect = _fetch_channel
    rest.fetch_guild_channels.return_value = guild_channels
    rest.fetch_active_threads.return_value = [e["public_thread"]]
    rest.fetch_public_archived_threads.side_effect = lambda _ch, **_kw: InMemoryLazyIterator([e["archived_pub_thread"]])
    rest.fetch_private_archived_threads.side_effect = lambda _ch, **_kw: InMemoryLazyIterator(
        [e["archived_priv_thread"]]
    )
    rest.fetch_joined_private_archived_threads.side_effect = lambda _ch, **_kw: InMemoryLazyIterator(
        [e["archived_priv_thread"]]
    )
    rest.create_guild_text_channel.return_value = e["text_channel"]
    rest.create_guild_news_channel.return_value = e["news_channel"]
    rest.create_guild_voice_channel.return_value = e["voice_channel"]
    rest.create_guild_stage_channel.return_value = e["stage_channel"]
    rest.create_guild_category.return_value = e["category"]
    rest.create_guild_forum_channel.return_value = e["forum_channel"]
    rest.create_guild_media_channel.return_value = e["media_channel"]
    rest.edit_channel.return_value = e["text_channel"]
    rest.delete_channel.return_value = e["text_channel"]

    mock_request_call = AsyncMock(return_value=None)
    rest._mock_request_call = mock_request_call

    def _reposition_channels(
        guild: Any, positions: Any = serde.UNSET, reason: Any = serde.UNSET
    ) -> ChannelRepositioner:
        _ = positions
        return ChannelRepositioner(guild=guild, request_call=mock_request_call, reason=reason)

    rest.reposition_channels.side_effect = _reposition_channels
    rest.create_thread.return_value = e["public_thread"]
    rest.create_message_thread.return_value = e["public_thread"]
    rest.create_forum_post.return_value = e["forum_post_thread"]
    rest.fetch_thread_members.side_effect = lambda _ch, *_a, **_kw: InMemoryLazyIterator([e["thread_member"]])

    # Roles & Members & Users
    rest.fetch_roles.return_value = list(e["roles_map"].values())
    rest.create_role.return_value = e["role_mod"]
    rest.edit_role.return_value = e["role_mod"]

    async def _fetch_member(_guild: Any, user: Any) -> Member:
        uid = int(user)
        return e["members_by_id"].get(uid, e["odin_member"])

    rest.fetch_member.side_effect = _fetch_member
    rest.fetch_members.side_effect = lambda _g, **_kw: InMemoryLazyIterator(
        [e["bot_member"], e["odin_member"], e["thor_member"]]
    )
    rest.search_members.return_value = [e["odin_member"]]
    rest.edit_member.return_value = e["odin_member"]

    async def _fetch_user(user: Any) -> Any:
        return e["users_by_id"].get(int(user), e["odin_user"])

    rest.fetch_user.side_effect = _fetch_user

    # Assets & Widget
    rest.fetch_guild_emojis.return_value = [e["emoji"]]
    rest.create_emoji.return_value = e["emoji"]
    rest.edit_emoji.return_value = e["emoji"]

    rest.fetch_guild_stickers.return_value = [e["sticker"]]
    rest.create_sticker.return_value = e["sticker"]
    rest.edit_sticker.return_value = e["sticker"]

    rest.fetch_guild_soundboard_sounds.return_value = [e["sound"]]
    rest.fetch_default_soundboard_sounds.return_value = [e["default_sound"]]
    rest.create_soundboard_sound.return_value = e["sound"]
    rest.edit_soundboard_sound.return_value = e["sound"]

    rest.fetch_widget_settings.return_value = e["widget_settings"]
    rest.fetch_widget.return_value = e["widget"]

    # Messages, Pins, Reactions, Polls, Typing
    channel_messages_default = [e["msg_target"], e["msg_reply"], e["msg_root"]]

    def _fetch_messages(
        channel: Any,
        *,
        before: Any = serde.UNSET,
        after: Any = serde.UNSET,
        around: Any = serde.UNSET,
    ) -> LazyIterator[Message]:
        _ = channel
        msgs = list(channel_messages_default)
        if before is not serde.UNSET:
            b_id = int(before)
            msgs = [m for m in msgs if int(m.id) < b_id]
        elif after is not serde.UNSET:
            a_id = int(after)
            msgs = [m for m in msgs if int(m.id) > a_id]
        elif around is not serde.UNSET:
            pass
        return InMemoryLazyIterator(msgs)

    rest.fetch_messages.side_effect = _fetch_messages

    async def _fetch_message(_channel: Any, message: Any) -> Message:
        mid = int(message)
        return e["messages_by_id"].get(mid, e["msg_target"])

    rest.fetch_message.side_effect = _fetch_message
    rest.fetch_pins.side_effect = lambda _ch, **_kw: InMemoryLazyIterator([e["pinned_message"]])
    rest.fetch_reactions_for_emoji.side_effect = lambda *_a, **_kw: InMemoryLazyIterator(
        [e["odin_user"], e["thor_user"]]
    )
    rest.fetch_poll_voters.return_value = [e["odin_user"]]

    rest.create_message.return_value = e["msg_target"]
    rest.forward_message.return_value = e["msg_forward"]
    rest.edit_message.return_value = e["msg_target"]
    rest.end_poll.return_value = e["msg_poll"]
    rest.crosspost_message.return_value = e["msg_target"]
    rest.trigger_typing.side_effect = lambda ch: TypingIndicator(
        request_call=mock_request_call, channel=ch, rest_close_event=asyncio.Event()
    )

    # Webhooks, Invites, Scheduled Events, Stage, Onboarding
    rest.fetch_channel_webhooks.return_value = [e["webhook"]]
    rest.fetch_guild_webhooks.return_value = [e["webhook"]]
    rest.fetch_webhook.return_value = e["webhook"]
    rest.create_webhook.return_value = e["webhook"]
    rest.edit_webhook.return_value = e["webhook"]
    rest.execute_webhook.return_value = e["msg_v2"]

    rest.fetch_invite.return_value = e["invite"]
    rest.fetch_channel_invites.return_value = [e["invite"]]
    rest.fetch_guild_invites.return_value = [e["invite"]]
    rest.create_invite.return_value = e["invite"]
    rest.delete_invite.return_value = e["invite"]

    rest.fetch_scheduled_events.return_value = [e["scheduled_event"]]
    rest.fetch_scheduled_event.return_value = e["scheduled_event"]
    rest.fetch_scheduled_event_users.side_effect = lambda _g, _ev, **_kw: InMemoryLazyIterator([e["event_subscriber"]])
    rest.create_external_event.return_value = e["scheduled_event"]
    rest.create_stage_event.return_value = e["stage_event"]
    rest.create_voice_event.return_value = e["voice_event"]
    rest.edit_scheduled_event.return_value = e["scheduled_event"]

    rest.fetch_stage_instance.return_value = e["stage_instance"]
    rest.create_stage_instance.return_value = e["stage_instance"]
    rest.edit_stage_instance.return_value = e["stage_instance"]

    rest.fetch_guild_onboarding.return_value = e["onboarding"]
    rest.edit_guild_onboarding.return_value = e["onboarding"]

    # Moderation, Prune, Audit Logs, AutoMod
    rest.bulk_ban_users.return_value = e["bulk_ban_response"]
    rest.fetch_ban.return_value = e["ban"]
    rest.fetch_bans.side_effect = lambda _g, **_kw: InMemoryLazyIterator([e["ban"]])
    rest.estimate_guild_prune_count.return_value = 4
    rest.begin_guild_prune.return_value = 4
    rest.fetch_audit_log.side_effect = lambda _g, **_kw: InMemoryLazyIterator([e["audit_log_page"]])
    rest.fetch_auto_mod_rules.return_value = [e["automod_rule"]]
    rest.fetch_auto_mod_rule.return_value = e["automod_rule"]
    rest.create_auto_mod_rule.return_value = e["automod_rule"]
    rest.edit_auto_mod_rule.return_value = e["automod_rule"]

    return rest


@pytest.fixture
async def engine(spec_rest_client: Any) -> AsyncGenerator[CordMCPEngine]:
    """Started `CordMCPEngine` with `:memory:` SQLite FTS5 store and `spec_rest_client`."""
    config = CordMCPConfig(token="test-bot-token", mode="rest", db_path=":memory:")
    async with CordMCPEngine(config, rest_client=spec_rest_client) as eng:
        yield eng


class ServerInfoPayload(msgspec.Struct, rename="camel"):
    name: str
    version: str


class InitializeResultPayload(msgspec.Struct, rename="camel"):
    protocol_version: str
    server_info: ServerInfoPayload
    capabilities: dict[str, Any] = msgspec.field(default_factory=dict)


class ListToolsResultPayload(msgspec.Struct, rename="camel"):
    tools: list[ToolInfo]


class ListResourcesResultPayload(msgspec.Struct, rename="camel"):
    resources: list[ResourceInfo]


class ListResourceTemplatesResultPayload(msgspec.Struct, rename="camel"):
    resource_templates: list[ResourceTemplateInfo]


class ReadResourceResultPayload(msgspec.Struct, rename="camel"):
    contents: list[TextResourceContents]


class ListPromptsResultPayload(msgspec.Struct, rename="camel"):
    prompts: list[PromptInfo]


class GetPromptResultPayload(msgspec.Struct, rename="camel"):
    messages: list[PromptMessage]
    description: str | None = None


class MCPTestClient:
    """Zero-dependency async JSON-RPC 2.0 MCP client driving native byte/HTTP transports in tests."""

    def __init__(
        self,
        send_bytes: Callable[[bytes], Awaitable[None]],
        recv_bytes: Callable[[], Awaitable[bytes | None]],
    ) -> None:
        self._send_bytes = send_bytes
        self._recv_bytes = recv_bytes
        self._next_id = 0
        self._pending: dict[int | str, asyncio.Future[Any]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self.init_result: InitializeResultPayload | None = None

    def start_reader(self) -> None:
        self._reader_task = asyncio.create_task(self._read_loop())

    async def stop_reader(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader_task
            self._reader_task = None

    async def _read_loop(self) -> None:
        try:
            while (raw := await self._recv_bytes()) is not None:
                msg = msgspec.json.decode(raw)
                if not isinstance(msg, dict) or "id" not in msg:
                    continue
                fut = self._pending.pop(msg["id"], None)
                if fut is None or fut.done():
                    continue
                if "error" in msg and msg["error"] is not None:
                    err = msg["error"]
                    fut.set_exception(MCPError(int(err["code"]), str(err["message"]), err.get("data")))
                else:
                    fut.set_result(msg.get("result"))
        except BaseException as exc:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(exc)
            self._pending.clear()

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        req_id = self._next_id
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        envelope: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            envelope["params"] = params
        await self._send_bytes(msgspec.json.encode(envelope))
        try:
            return await fut
        except asyncio.CancelledError:
            self._pending.pop(req_id, None)
            cancel_notif = {
                "jsonrpc": "2.0",
                "method": "notifications/cancelled",
                "params": {"requestId": req_id, "reason": "client cancelled"},
            }
            with contextlib.suppress(Exception):
                await self._send_bytes(msgspec.json.encode(cancel_notif))
            raise

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        envelope: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            envelope["params"] = params
        await self._send_bytes(msgspec.json.encode(envelope))

    async def initialize(self, *, probe_discover: bool = False) -> InitializeResultPayload:
        if probe_discover:
            with contextlib.suppress(MCPError):
                await self.request("server/discover", {})
        raw = await self.request(
            "initialize",
            {
                "protocolVersion": LATEST_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "cord-mcp-test-client", "version": "0.1.0"},
            },
        )
        res = msgspec.convert(raw, InitializeResultPayload)
        await self.notify("notifications/initialized")
        self.init_result = res
        return res

    async def send_ping(self) -> dict[str, Any]:
        res = await self.request("ping")
        assert isinstance(res, dict)
        return res

    async def list_tools(self) -> ListToolsResultPayload:
        return msgspec.convert(await self.request("tools/list"), ListToolsResultPayload)

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> CallToolResult:
        raw = await self.request("tools/call", {"name": name, "arguments": arguments or {}})
        return msgspec.convert(raw, CallToolResult)

    async def list_resources(self) -> ListResourcesResultPayload:
        return msgspec.convert(await self.request("resources/list"), ListResourcesResultPayload)

    async def list_resource_templates(self) -> ListResourceTemplatesResultPayload:
        return msgspec.convert(await self.request("resources/templates/list"), ListResourceTemplatesResultPayload)

    async def read_resource(self, uri: str) -> ReadResourceResultPayload:
        return msgspec.convert(await self.request("resources/read", {"uri": uri}), ReadResourceResultPayload)

    async def list_prompts(self) -> ListPromptsResultPayload:
        return msgspec.convert(await self.request("prompts/list"), ListPromptsResultPayload)

    async def get_prompt(self, name: str, arguments: dict[str, str] | None = None) -> GetPromptResultPayload:
        params: dict[str, Any] = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        return msgspec.convert(await self.request("prompts/get", params), GetPromptResultPayload)


@asynccontextmanager
async def open_native_mcp_client(server: MCPServer[Any], *, mode: str = "auto") -> AsyncGenerator[MCPTestClient]:
    """Connect `MCPTestClient` directly to `server.serve_streams` over real JSON-RPC UTF-8 byte queues."""
    c2s: asyncio.Queue[bytes | None] = asyncio.Queue()
    s2c: asyncio.Queue[bytes | None] = asyncio.Queue()

    async def read_server_in() -> bytes | None:
        return await c2s.get()

    async def write_server_out(payload: bytes) -> None:
        await s2c.put(payload)

    server_task = asyncio.create_task(server.serve_streams(read_server_in, write_server_out))
    client = MCPTestClient(c2s.put, s2c.get)
    client.start_reader()
    try:
        await client.initialize(probe_discover=(mode == "auto"))
        yield client
    finally:
        await c2s.put(None)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(server_task, timeout=2.0)
        if not server_task.done():
            server_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await server_task
        await s2c.put(None)
        await client.stop_reader()


@asynccontextmanager
async def open_stdio_mcp_client(command: str, args: Sequence[str]) -> AsyncGenerator[MCPTestClient]:
    """Spawn a child process speaking MCP NDJSON over OS `stdin`/`stdout` pipes."""
    proc = await asyncio.create_subprocess_exec(
        command,
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=16 * 1024 * 1024,
    )
    assert proc.stdin is not None and proc.stdout is not None
    stdin = proc.stdin
    stdout = proc.stdout

    async def send_line(payload: bytes) -> None:
        stdin.write(payload + b"\n")
        await stdin.drain()

    async def recv_line() -> bytes | None:
        while True:
            line = await stdout.readline()
            if not line:
                return None
            stripped = line.strip()
            if stripped:
                return stripped

    client = MCPTestClient(send_line, recv_line)
    client.start_reader()
    try:
        await client.initialize()
        yield client
    finally:
        stdin.close()
        await client.stop_reader()
        with contextlib.suppress(ProcessLookupError):
            proc.terminate()
        await proc.wait()


@pytest.fixture
async def mcp_client(engine: CordMCPEngine) -> AsyncGenerator[MCPTestClient]:
    """MCP test client connected over full JSON-RPC byte streams."""
    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)
    async with open_native_mcp_client(server, mode="legacy") as client:
        yield client


@pytest.fixture
async def gateway_engine(spec_rest_client: Any, sample_entities: dict[str, Any]) -> AsyncGenerator[CordMCPEngine]:
    """Started `CordMCPEngine` in Gateway mode with `create_autospec(Cache)` for presence/voice tests."""
    e = sample_entities
    cache = create_autospec(Cache, instance=True)
    gid_sf = Snowflake(GUILD_ID)

    cache.get_guilds_view.return_value = {gid_sf: e["gateway_guild"]}
    cache.get_guild.side_effect = lambda g: e["gateway_guild"] if int(g) == GUILD_ID else None

    guild_ch_map = {
        Snowflake(CH_TEXT_ID): e["text_channel"],
        Snowflake(CH_VOICE_ID): e["voice_channel"],
        Snowflake(CAT_ID): e["category"],
    }
    cache.get_guild_channels_view.return_value = guild_ch_map
    cache.get_guild_channels_view_for_guild.side_effect = lambda g: guild_ch_map if int(g) == GUILD_ID else {}
    cache.get_guild_channel.side_effect = lambda cid: guild_ch_map.get(Snowflake(int(cid)))

    thread_map = {Snowflake(THREAD_ID): e["public_thread"]}
    cache.get_threads_view.return_value = thread_map
    cache.get_threads_view_for_guild.side_effect = lambda g: thread_map if int(g) == GUILD_ID else {}
    cache.get_thread.side_effect = lambda tid: thread_map.get(Snowflake(int(tid)))

    cache.get_roles_view_for_guild.side_effect = lambda g: e["roles_map"] if int(g) == GUILD_ID else {}
    members_map = {
        Snowflake(BOT_ID): e["bot_member"],
        Snowflake(USER_ID): e["odin_member"],
        Snowflake(SECOND_USER_ID): e["thor_member"],
    }
    cache.get_members_view_for_guild.side_effect = lambda g: members_map if int(g) == GUILD_ID else {}
    cache.get_member.side_effect = lambda g, u: members_map.get(Snowflake(int(u))) if int(g) == GUILD_ID else None
    cache.get_users_view.return_value = {Snowflake(USER_ID): e["odin_user"]}
    cache.get_user.side_effect = lambda u: e["users_by_id"].get(int(u))
    cache.get_messages_view.return_value = {Snowflake(MSG_TARGET_ID): e["msg_target"]}
    cache.get_emojis_view_for_guild.return_value = {Snowflake(EMOJI_ID): e["emoji"]}
    cache.get_stickers_view_for_guild.return_value = {Snowflake(STICKER_ID): e["sticker"]}
    cache.get_soundboard_sounds_view_for_guild.return_value = {Snowflake(SOUND_ID): e["sound"]}

    presences_map = {Snowflake(USER_ID): e["presence"]}
    cache.get_presences_view_for_guild.side_effect = lambda g: presences_map if int(g) == GUILD_ID else {}
    cache.get_presence.side_effect = lambda g, u: presences_map.get(Snowflake(int(u))) if int(g) == GUILD_ID else None

    vs_map = {Snowflake(USER_ID): e["voice_state"]}
    cache.get_voice_states_view_for_guild.side_effect = lambda g: vs_map if int(g) == GUILD_ID else {}
    cache.get_voice_states_view_for_channel.side_effect = lambda g, c: (
        vs_map if (int(g) == GUILD_ID and int(c) == CH_VOICE_ID) else {}
    )
    cache.get_voice_state.side_effect = lambda g, u: vs_map.get(Snowflake(int(u))) if int(g) == GUILD_ID else None

    bot = create_autospec(GatewayBot, instance=True)
    bot.token_type = TokenType.BOT
    bot.cache = cache
    bot.rest = spec_rest_client
    bot.intents = Intents.ALL
    bot.is_alive = True
    bot.get_me.return_value = e["bot_user"]

    config = CordMCPConfig(token="test-bot-token", mode="gateway", db_path=":memory:")
    async with CordMCPEngine(config, rest_client=spec_rest_client, gateway_bot=bot) as eng:
        yield eng
