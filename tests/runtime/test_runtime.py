"""Comprehensive unit and async integration tests for `cord_mcp.runtime`."""

from __future__ import annotations

import base64
import datetime
import types
from collections.abc import Callable, Coroutine, Mapping, Sequence
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from cord_mcp.config import CordMCPConfig
from cord_mcp.discord import serde
from cord_mcp.discord.applications import TokenType
from cord_mcp.discord.audit_logs import AuditLogChange, AuditLogEntry, AuditLogEventType, MessageDeleteEntryInfo
from cord_mcp.discord.auto_mod import (
    AutoModBlockMessage,
    AutoModEventType,
    AutoModRule,
    AutoModSendAlertMessage,
    AutoModTimeout,
    AutoModTriggerType,
    KeywordTrigger,
)
from cord_mcp.discord.capabilities import GatewayCapabilities
from cord_mcp.discord.channels import (
    ChannelFlag,
    ChannelType,
    GuildCategory,
    GuildPublicThread,
    GuildTextChannel,
    GuildThreadChannel,
    GuildVoiceChannel,
    PermissionOverwrite,
    PermissionOverwriteType,
    ThreadMetadata,
    VideoQualityMode,
)
from cord_mcp.discord.colors import Color, ColorGradient
from cord_mcp.discord.components import (
    ActionRowComponent,
    ButtonComponent,
    ButtonStyle,
    ComponentType,
    ContainerComponent,
    FileComponent,
    MediaGalleryComponent,
    MediaGalleryItem,
    MediaResource,
    SectionComponent,
    TextDisplayComponent,
    ThumbnailComponent,
)
from cord_mcp.discord.embeds import Embed
from cord_mcp.discord.emojis import CustomEmoji, KnownCustomEmoji, UnicodeEmoji
from cord_mcp.discord.errors import ForbiddenError, GatewayServerClosedConnectionError, ShardCloseCode
from cord_mcp.discord.events.guild_events import GuildAvailableEvent
from cord_mcp.discord.events.message_events import (
    GuildBulkMessageDeleteEvent,
    GuildMessageCreateEvent,
    GuildMessageDeleteEvent,
    GuildMessageUpdateEvent,
)
from cord_mcp.discord.events.reaction_events import (
    GuildReactionAddEvent,
    GuildReactionDeleteAllEvent,
    GuildReactionDeleteEmojiEvent,
    GuildReactionDeleteEvent,
)
from cord_mcp.discord.events.shard_events import ShardReadyEvent
from cord_mcp.discord.files import URL, Bytes, File
from cord_mcp.discord.guilds import (
    GatewayGuild,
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
    Member,
    RESTGuild,
    Role,
)
from cord_mcp.discord.impl.rest import RESTClientImpl
from cord_mcp.discord.intents import Intents
from cord_mcp.discord.invites import InviteType, InviteWithMetadata
from cord_mcp.discord.messages import (
    Attachment,
    AttachmentFlag,
    Message,
    MessageFlag,
    MessageReference,
    MessageReferenceType,
    MessageSnapshot,
    MessageType,
    PartialMessage,
    Reaction,
    ReactionCountDetails,
)
from cord_mcp.discord.permissions import Permissions
from cord_mcp.discord.polls import Poll, PollAnswer, PollAnswerCount, PollLayoutType, PollMedia, PollResult
from cord_mcp.discord.presences import ActivityType, ClientStatus, MemberPresence, RichActivity, Status
from cord_mcp.discord.scheduled_events import (
    EventPrivacyLevel,
    ScheduledEventStatus,
    ScheduledExternalEvent,
)
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.soundboard import SoundboardSound
from cord_mcp.discord.stage_instances import StageInstance, StageInstancePrivacyLevel
from cord_mcp.discord.stickers import GuildSticker, PartialSticker, StickerFormatType
from cord_mcp.discord.users import OwnUser, UserFlag, UserImpl
from cord_mcp.discord.voices import VoiceState
from cord_mcp.discord.webhooks import IncomingWebhook
from cord_mcp.runtime import (
    CordMCPEngine,
    DisallowedIntentsError,
    build_attachment,
    build_components,
    build_embed,
    build_poll,
    build_safe_mentions,
    channel_to_meta,
    guild_to_meta,
    message_to_stored,
    parse_color,
    parse_emoji_input,
    parse_intent_candidates,
    parse_optional_snowflake,
    parse_snowflake,
    partial_message_update_kwargs,
    serialize_audit_log_entry,
    serialize_auto_mod_rule,
    serialize_channel,
    serialize_channel_tree,
    serialize_discord_message,
    serialize_emoji,
    serialize_guild,
    serialize_invite,
    serialize_member,
    serialize_onboarding,
    serialize_permissions,
    serialize_presence,
    serialize_role,
    serialize_scheduled_event,
    serialize_soundboard_sound,
    serialize_stage_instance,
    serialize_sticker,
    serialize_stored_message,
    serialize_user,
    serialize_voice_state,
    serialize_webhook,
)
from cord_mcp.store import SearchQuery
from cord_mcp.token import TokenResolutionError

# Large 64-bit Snowflakes (> 2**53 JS MAX_SAFE_INTEGER = 9_007_199_254_740_991)
GUILD_ID = 1_234_567_890_123_456_789
OTHER_GUILD_ID = 1_234_567_890_123_456_999
OWNER_ID = 1_111_222_333_444_555_666
BOT_ID = 1_111_222_333_444_555_777
USER_ID = 1_111_222_333_444_555_888
ROLE_MOD_ID = 1_222_333_444_555_666_777
CAT_GENERAL_ID = 1_300_000_000_000_000_001
CAT_DEV_ID = 1_300_000_000_000_000_002
CH_WELCOME_ID = 1_300_000_000_000_000_010
CH_GENERAL_ID = 1_300_000_000_000_000_011
CH_SECRET_ID = 1_300_000_000_000_000_012
CH_DEV_ID = 1_300_000_000_000_000_013
THREAD_BUG_ID = 1_300_000_000_000_000_099
MSG_BASE_ID = 1_400_000_000_000_000_000


# ---------------------------------------------------------------------------
# Test Model Factories
# ---------------------------------------------------------------------------


def _mock_app() -> Any:
    return MagicMock(name="RESTAwareApp")


def _make_user(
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


def _make_own_user(user_id: int = BOT_ID, username: str = "cord-mcp-bot") -> OwnUser:
    return OwnUser(
        id=Snowflake(user_id),
        discriminator="0",
        username=username,
        global_name="Cord MCP",
        avatar_decoration=None,
        collectibles=None,
        avatar_hash=None,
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


def _make_member(
    user: UserImpl | None = None,
    *,
    guild_id: int = GUILD_ID,
    nickname: str | None = "RavenKeeper",
    role_ids: Sequence[int] = (),
) -> Member:
    u = user or _make_user()
    return Member(
        guild_id=Snowflake(guild_id),
        is_deaf=False,
        is_mute=False,
        is_pending=False,
        joined_at=datetime.datetime(2025, 1, 15, 12, 0, tzinfo=datetime.UTC),
        nickname=nickname,
        premium_since=None,
        raw_communication_disabled_until=None,
        role_ids=[Snowflake(r) for r in role_ids],
        user=u,
        guild_avatar_decoration=None,
        guild_collectibles=None,
        guild_avatar_hash=None,
        guild_banner_hash=None,
        guild_flags=GuildMemberFlags.NONE,
    )


def _make_role(
    role_id: int,
    name: str,
    permissions: Permissions,
    *,
    guild_id: int = GUILD_ID,
    position: int = 1,
    color: int = 0x5865F2,
) -> Role:
    c = Color(color)
    return Role(
        id=Snowflake(role_id),
        name=name,
        color=c,
        colors=ColorGradient(primary_color=c, secondary_color=None, tertiary_color=None),
        guild_id=Snowflake(guild_id),
        is_hoisted=True,
        icon_hash=None,
        unicode_emoji=None,
        is_managed=False,
        is_mentionable=False,
        permissions=permissions,
        position=position,
        bot_id=None,
        integration_id=None,
        is_premium_subscriber_role=False,
        subscription_listing_id=None,
        is_available_for_purchase=False,
        is_guild_linked_role=False,
    )


def _make_gateway_guild(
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
        afk_channel_id=None,
        afk_timeout=datetime.timedelta(seconds=300),
        banner_hash=None,
        default_message_notifications=GuildMessageNotificationsLevel.ONLY_MENTIONS,
        description="Realm of the Aesir",
        discovery_splash_hash=None,
        explicit_content_filter=GuildExplicitContentFilterLevel.ALL_MEMBERS,
        is_widget_enabled=False,
        max_video_channel_users=25,
        mfa_level=GuildMFALevel.NONE,
        owner_id=Snowflake(owner_id),
        preferred_locale="en-US",
        premium_subscription_count=7,
        premium_tier=GuildPremiumTier.TIER_2,
        public_updates_channel_id=None,
        rules_channel_id=Snowflake(CH_WELCOME_ID),
        splash_hash=None,
        system_channel_flags=GuildSystemChannelFlag.NONE,
        system_channel_id=Snowflake(CH_GENERAL_ID),
        vanity_url_code="asgard",
        verification_level=GuildVerificationLevel.HIGH,
        widget_channel_id=None,
        nsfw_level=GuildNSFWLevel.DEFAULT,
        is_large=False,
        joined_at=datetime.datetime(2025, 1, 1, 0, 0, tzinfo=datetime.UTC),
        member_count=member_count,
    )


def _make_rest_guild(
    guild_id: int = GUILD_ID,
    name: str = "Asgard",
    *,
    owner_id: int = OWNER_ID,
    roles: Mapping[Snowflake, Role] | None = None,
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
        afk_channel_id=None,
        afk_timeout=datetime.timedelta(seconds=300),
        banner_hash=None,
        default_message_notifications=GuildMessageNotificationsLevel.ONLY_MENTIONS,
        description="Realm of the Aesir",
        discovery_splash_hash=None,
        explicit_content_filter=GuildExplicitContentFilterLevel.ALL_MEMBERS,
        is_widget_enabled=False,
        max_video_channel_users=25,
        mfa_level=GuildMFALevel.NONE,
        owner_id=Snowflake(owner_id),
        preferred_locale="en-US",
        premium_subscription_count=7,
        premium_tier=GuildPremiumTier.TIER_2,
        public_updates_channel_id=None,
        rules_channel_id=None,
        splash_hash=None,
        system_channel_flags=GuildSystemChannelFlag.NONE,
        system_channel_id=None,
        vanity_url_code=None,
        verification_level=GuildVerificationLevel.MEDIUM,
        widget_channel_id=None,
        nsfw_level=GuildNSFWLevel.DEFAULT,
        emojis={},
        stickers={},
        roles=roles or {},
        approximate_active_member_count=12,
        approximate_member_count=42,
        max_presences=None,
        max_members=500_000,
    )


def _make_category(cat_id: int, name: str, position: int, *, guild_id: int = GUILD_ID) -> GuildCategory:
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


def _make_text_channel(
    ch_id: int,
    name: str,
    *,
    guild_id: int = GUILD_ID,
    parent_id: int | None = None,
    position: int = 0,
    topic: str | None = None,
    overwrites: Mapping[Snowflake, PermissionOverwrite] | None = None,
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
        last_message_id=None,
        rate_limit_per_user=datetime.timedelta(seconds=0),
        last_pin_timestamp=None,
        default_auto_archive_duration=datetime.timedelta(minutes=1440),
    )


def _make_voice_channel(
    ch_id: int, name: str, *, guild_id: int = GUILD_ID, parent_id: int | None = None, position: int = 0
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


def _make_thread(
    thread_id: int, name: str, parent_id: int, *, guild_id: int = GUILD_ID, is_locked: bool = False
) -> GuildThreadChannel:
    now = datetime.datetime(2025, 6, 1, 12, 0, tzinfo=datetime.UTC)
    return GuildPublicThread(
        id=Snowflake(thread_id),
        name=name,
        guild_id=Snowflake(guild_id),
        application_id=None,
        last_message_id=None,
        last_pin_timestamp=None,
        rate_limit_per_user=datetime.timedelta(seconds=0),
        approximate_message_count=8,
        approximate_member_count=3,
        member=None,
        owner_id=Snowflake(USER_ID),
        parent_id=Snowflake(parent_id),
        metadata=ThreadMetadata(
            is_archived=False,
            is_invitable=True,
            auto_archive_duration=datetime.timedelta(minutes=1440),
            archive_timestamp=now,
            is_locked=is_locked,
            created_at=now,
        ),
    )


def _make_message(
    message_id: int,
    *,
    channel_id: int = CH_GENERAL_ID,
    guild_id: int | None = GUILD_ID,
    content: str | None = "Hello Midgard!",
    author: UserImpl | None = None,
    member: Member | None = None,
    embeds: Sequence[Embed] = (),
    attachments: Sequence[Attachment] = (),
    components: Sequence[Any] = (),
    poll: Poll | None = None,
    reactions: Sequence[Reaction] = (),
    message_reference: MessageReference | None = None,
    message_snapshots: Sequence[MessageSnapshot] = (),
    user_mentions: Mapping[Snowflake, UserImpl] | None = None,
    role_mention_ids: Sequence[Snowflake] = (),
    mentions_everyone: bool = False,
    is_pinned: bool = False,
) -> Message:
    u = author or _make_user()
    ts = datetime.datetime(2025, 6, 1, 10, 0, tzinfo=datetime.UTC)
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
        user_mentions=user_mentions if user_mentions is not None else {},
        role_mention_ids=list(role_mention_ids),
        channel_mentions={},
        mentions_everyone=mentions_everyone,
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
        message_reference=message_reference,
        flags=MessageFlag.NONE,
        stickers=[],
        nonce=None,
        referenced_message=None,
        message_snapshots=list(message_snapshots),
        application_id=None,
        components=list(components),
        interaction_metadata=None,
        thread=None,
    )


def _make_partial_message(
    message_id: int,
    *,
    channel_id: int = CH_GENERAL_ID,
    guild_id: int | None = GUILD_ID,
    content: serde.UnsetNoneOr[str] = serde.UNSET,
    edited_timestamp: serde.UnsetNoneOr[datetime.datetime] = serde.UNSET,
    is_pinned: serde.UnsetOr[bool] = serde.UNSET,
    embeds: serde.UnsetOr[Sequence[Embed]] = serde.UNSET,
) -> PartialMessage:
    return PartialMessage(
        id=Snowflake(message_id),
        channel_id=Snowflake(channel_id),
        guild_id=Snowflake(guild_id) if guild_id is not None else None,
        author=serde.UNSET,
        member=serde.UNSET,
        content=content,
        timestamp=serde.UNSET,
        edited_timestamp=edited_timestamp,
        is_tts=serde.UNSET,
        user_mentions=serde.UNSET,
        role_mention_ids=serde.UNSET,
        channel_mentions=serde.UNSET,
        mentions_everyone=serde.UNSET,
        attachments=serde.UNSET,
        embeds=embeds,
        poll=serde.UNSET,
        shared_client_theme=serde.UNSET,
        reactions=serde.UNSET,
        is_pinned=is_pinned,
        webhook_id=serde.UNSET,
        type=serde.UNSET,
        activity=serde.UNSET,
        application=serde.UNSET,
        message_reference=serde.UNSET,
        flags=serde.UNSET,
        stickers=serde.UNSET,
        nonce=serde.UNSET,
        referenced_message=serde.UNSET,
        message_snapshots=[],
        application_id=serde.UNSET,
        components=serde.UNSET,
        interaction_metadata=None,
    )


class FakeGatewayBot:
    """In-memory fake `GatewayBot` supporting `subscribe`, `unsubscribe`, `dispatch`, and `cache`."""

    def __init__(
        self,
        *,
        rest: Any,
        cache: Any = None,
        intents: Intents = Intents.ALL,
        me: OwnUser | None = None,
        start_error: BaseException | None = None,
    ) -> None:
        self.rest = rest
        self.cache = cache
        self.intents = intents
        self._me = me
        self._start_error = start_error
        self.is_alive = False
        self._token_type = TokenType.BOT
        self._is_user = False
        self._capabilities = GatewayCapabilities.NONE
        self._event_manager = types.SimpleNamespace(_auto_chunk_members=True)
        self._listeners: list[tuple[type[Any], Callable[[Any], Coroutine[Any, Any, None]]]] = []

    def get_me(self) -> OwnUser | None:
        return self._me

    def subscribe(self, event_type: type[Any], callback: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
        self._listeners.append((event_type, callback))

    def unsubscribe(self, event_type: type[Any], callback: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
        self._listeners = [pair for pair in self._listeners if pair != (event_type, callback)]

    async def start(self) -> None:
        if self._start_error is not None:
            raise self._start_error
        self.is_alive = True

    async def close(self) -> None:
        self.is_alive = False

    async def dispatch(self, event: Any) -> None:
        for registered_type, cb in list(self._listeners):
            if isinstance(event, registered_type):
                await cb(event)


class FakeCache:
    """Minimal Hikari `Cache` test double."""

    def __init__(self) -> None:
        self.guilds: dict[Snowflake, GatewayGuild] = {}
        self.channels: dict[Snowflake, GuildTextChannel | GuildVoiceChannel | GuildCategory] = {}
        self.threads: dict[Snowflake, GuildThreadChannel] = {}
        self.roles: dict[Snowflake, dict[Snowflake, Role]] = {}
        self.members: dict[Snowflake, dict[Snowflake, Member]] = {}
        self.users: dict[Snowflake, UserImpl] = {}
        self.messages: dict[Snowflake, Message] = {}

    def get_guilds_view(self) -> Mapping[Snowflake, GatewayGuild]:
        return self.guilds

    def get_guild(self, guild_id: Snowflake) -> GatewayGuild | None:
        return self.guilds.get(Snowflake(guild_id))

    def get_guild_channels_view(self) -> Mapping[Snowflake, Any]:
        return self.channels

    def get_guild_channels_view_for_guild(self, guild_id: Snowflake) -> Mapping[Snowflake, Any]:
        gid = Snowflake(guild_id)
        return {cid: ch for cid, ch in self.channels.items() if ch.guild_id == gid}

    def get_guild_channel(self, channel_id: Snowflake) -> Any | None:
        return self.channels.get(Snowflake(channel_id))

    def get_threads_view(self) -> Mapping[Snowflake, GuildThreadChannel]:
        return self.threads

    def get_thread(self, thread_id: Snowflake) -> GuildThreadChannel | None:
        return self.threads.get(Snowflake(thread_id))

    def get_roles_view_for_guild(self, guild_id: Snowflake) -> Mapping[Snowflake, Role]:
        return self.roles.get(Snowflake(guild_id), {})

    def get_member(self, guild_id: Snowflake, user_id: Snowflake) -> Member | None:
        return self.members.get(Snowflake(guild_id), {}).get(Snowflake(user_id))

    def get_members_view_for_guild(self, guild_id: Snowflake) -> Mapping[Snowflake, Member]:
        return self.members.get(Snowflake(guild_id), {})

    def get_users_view(self) -> Mapping[Snowflake, UserImpl]:
        return self.users

    def get_messages_view(self) -> Mapping[Snowflake, Message]:
        return self.messages


# ---------------------------------------------------------------------------
# 1. Parsers & Converters Tests
# ---------------------------------------------------------------------------


def test_parse_snowflake_variants_and_errors() -> None:
    assert parse_snowflake(GUILD_ID) == Snowflake(GUILD_ID)
    assert parse_snowflake(str(GUILD_ID)) == Snowflake(GUILD_ID)
    assert parse_snowflake(f"  <@{USER_ID}> ") == Snowflake(USER_ID)
    assert parse_snowflake(f"<@!{USER_ID}>") == Snowflake(USER_ID)
    assert parse_snowflake(f"<#{CH_GENERAL_ID}>") == Snowflake(CH_GENERAL_ID)
    assert parse_snowflake(f"<@&{ROLE_MOD_ID}>") == Snowflake(ROLE_MOD_ID)

    assert parse_optional_snowflake(None) is None
    assert parse_optional_snowflake("   ") is None
    assert parse_optional_snowflake(f"<#{CH_DEV_ID}>") == Snowflake(CH_DEV_ID)

    for bad in ("", "abc", "<@abc>", "<:emoji:123>", 0, -42, True, False, 1 << 63):
        with pytest.raises(ValueError):
            parse_snowflake(bad)  # type: ignore[arg-type]


def test_parse_emoji_input_and_parse_color() -> None:
    static = parse_emoji_input("<:yay:123456>")
    assert isinstance(static, CustomEmoji)
    assert int(static.id) == 123456
    assert static.name == "yay"
    assert static.is_animated is False

    animated = parse_emoji_input("<a:party_parrot:789012>")
    assert isinstance(animated, CustomEmoji)
    assert int(animated.id) == 789012
    assert animated.name == "party_parrot"
    assert animated.is_animated is True

    short_colon = parse_emoji_input("yay:123456")
    assert isinstance(short_colon, CustomEmoji)
    assert int(short_colon.id) == 123456
    assert short_colon.name == "yay"

    numeric = parse_emoji_input("987654321")
    assert isinstance(numeric, CustomEmoji)
    assert int(numeric.id) == 987654321

    uni = parse_emoji_input("👍")
    assert uni == "👍"
    assert isinstance(uni, UnicodeEmoji)

    with pytest.raises(ValueError):
        parse_emoji_input("   ")

    assert parse_color(None) is None
    assert parse_color("") is None
    assert parse_color(0x5865F2) == Color(0x5865F2)
    assert parse_color("#5865F2") == Color(0x5865F2)
    assert parse_color("5865f2") == Color(0x5865F2)
    assert parse_color("0x5865F2") == Color(0x5865F2)
    assert parse_color("#fff") == Color(0xFFFFFF)

    for bad_color in (-1, 0x1000000, "#GGGGGG", "not-a-color", True):
        with pytest.raises(ValueError):
            parse_color(bad_color)  # type: ignore[arg-type]


def test_message_to_stored_rich_extraction_v2_polls_embeds_forwards() -> None:
    embed = Embed(title="Deployment Report", description="Canary rollout succeeded", color=0x57F287)
    embed.set_author(name="CI Pipeline")
    embed.set_footer(text="Cluster eu-north-1")
    embed.add_field(name="LatencyP99", value="14.2ms", inline=True)

    media_thumb = MediaResource(
        resource=URL("https://cdn.example.com/graph.png"),
        width=400,
        height=300,
        content_type="image/png",
        loading_state=serde.UNSET,
    )
    media_pdf = MediaResource(
        resource=URL("attachment://postmortem.pdf"),
        width=None,
        height=None,
        content_type="application/pdf",
        loading_state=serde.UNSET,
    )

    container = ContainerComponent(
        id=1,
        accent_color=Color(0x5865F2),
        is_spoiler=False,
        components=[
            SectionComponent(
                id=2,
                components=[TextDisplayComponent(id=3, content="Bifrost bridge telemetry nominal")],
                accessory=ThumbnailComponent(
                    id=4,
                    media=media_thumb,
                    description="Grafana throughput sparkline",
                    is_spoiler=False,
                ),
            ),
            MediaGalleryComponent(
                id=5,
                items=[MediaGalleryItem(media=media_thumb, description="Flamegraph snapshot", is_spoiler=False)],
            ),
            FileComponent(id=6, file=media_pdf, is_spoiler=False, name="postmortem.pdf", size=8192),
            ActionRowComponent(
                id=7,
                components=[
                    ButtonComponent(
                        id=8,
                        style=ButtonStyle.LINK,
                        label="Open Runbook",
                        emoji=None,
                        custom_id=None,
                        url="https://runbooks.example.com/bifrost",
                        is_disabled=False,
                    )
                ],
            ),
        ],
    )

    poll = Poll(
        question=PollMedia(text="Promote release v2.4 to production?"),
        answers=[
            PollAnswer(answer_id=1, poll_media=PollMedia(text="Ship immediately", emoji=UnicodeEmoji("🚀"))),
            PollAnswer(answer_id=2, poll_media=PollMedia(text="Hold for QA")),
        ],
        expiry=datetime.datetime(2025, 6, 2, 10, 0, tzinfo=datetime.UTC),
        allow_multiselect=False,
        layout_type=PollLayoutType.DEFAULT,
        results=PollResult(is_finalized=False, answer_counts=[PollAnswerCount(id=1, count=9, me_voted=True)]),
    )

    attachment = Attachment(
        id=Snowflake(MSG_BASE_ID + 55),
        url="https://cdn.discordapp.com/attachments/1/2/metrics_dump.csv",
        filename="metrics_dump.csv",
        title=None,
        description="Hourly shard latency histogram",
        media_type="text/csv",
        size=2048,
        proxy_url="https://media.discordapp.net/attachments/1/2/metrics_dump.csv",
        height=None,
        width=None,
        is_ephemeral=False,
        duration=None,
        waveform=None,
        placeholder=None,
        placeholder_version=None,
        flags=AttachmentFlag.NONE,
    )

    snapshot_embed = Embed(title="Incident #404", description="Upstream DNSblip")
    snapshot = MessageSnapshot(
        type=MessageType.DEFAULT,
        content="Forwarded alert from Heimdall",
        embeds=[snapshot_embed],
        attachments=[],
        timestamp=datetime.datetime(2025, 6, 1, 9, 30, tzinfo=datetime.UTC),
        edited_timestamp=None,
        flags=MessageFlag.NONE,
        stickers=[],
        user_mentions={},
        role_mention_ids=[],
        components=[TextDisplayComponent(id=99, content="Snapshot V2 note")],
    )

    reaction = Reaction(
        count=4,
        count_details=ReactionCountDetails(normal=4, burst=0),
        emoji=CustomEmoji(id=Snowflake(555666), name="shipit", is_animated=False),
        is_me=True,
        is_me_burst=False,
        burst_colors=[],
    )

    mentioned_user = _make_user(USER_ID + 1, "thor", "Thor")
    msg = _make_message(
        MSG_BASE_ID + 1,
        guild_id=None,  # simulate REST message missing guild_id
        content="See https://status.example.com for details",
        member=_make_member(nickname="Odin-Ops"),
        embeds=[embed],
        attachments=[attachment],
        components=[container],
        poll=poll,
        reactions=[reaction],
        message_reference=MessageReference(
            type=MessageReferenceType.FORWARD,
            id=Snowflake(MSG_BASE_ID - 10),
            channel_id=Snowflake(CH_DEV_ID),
            guild_id=Snowflake(GUILD_ID),
        ),
        message_snapshots=[snapshot],
        user_mentions={mentioned_user.id: mentioned_user},
        role_mention_ids=[Snowflake(ROLE_MOD_ID)],
    )

    stored = message_to_stored(msg, guild_id_override=GUILD_ID)
    assert stored.guild_id == GUILD_ID
    assert stored.author_display_name == "Odin-Ops"
    assert stored.has_links is True
    assert stored.has_embeds is True
    assert stored.has_attachments is True
    assert stored.has_components is True
    assert stored.has_poll is True
    assert stored.is_forwarded is True
    assert stored.reply_to_id is None
    assert stored.mention_user_ids == (USER_ID + 1,)
    assert stored.mention_role_ids == (ROLE_MOD_ID,)
    assert stored.reactions == [{"emoji": "shipit:555666", "count": 4, "me": True}]
    assert stored.poll is not None
    assert stored.poll["answers"][0]["votes"] == 9

    for expected_phrase in (
        "Deployment Report",
        "Canary rollout succeeded",
        "CI Pipeline",
        "Cluster eu-north-1",
        "LatencyP99",
        "14.2ms",
        "Bifrost bridge telemetry nominal",
        "Grafana throughput sparkline",
        "Flamegraph snapshot",
        "postmortem.pdf",
        "Open Runbook",
        "Promote release v2.4 to production?",
        "Ship immediately",
        "Hold for QA",
        "metrics_dump.csv",
        "Hourly shard latency histogram",
        "Forwarded alert from Heimdall",
        "Incident #404",
        "Snapshot V2 note",
    ):
        assert expected_phrase in stored.extra_search_text


def test_partial_message_update_kwargs_preserves_undefined_fields() -> None:
    pin_only = _make_partial_message(MSG_BASE_ID + 2, is_pinned=True)
    kwargs = partial_message_update_kwargs(pin_only)
    assert kwargs == {"is_pinned": True}
    assert "content" not in kwargs
    assert "embeds" not in kwargs
    assert "edited_at_ms" not in kwargs

    embed_unfurl = _make_partial_message(
        MSG_BASE_ID + 2, embeds=[Embed(title="Link Preview", description="Unfurled summary")]
    )
    unfurl_kwargs = partial_message_update_kwargs(embed_unfurl)
    assert "content" not in unfurl_kwargs
    assert len(unfurl_kwargs["embeds"]) == 1
    assert "Unfurled summary" in unfurl_kwargs["extra_search_text"]

    ch_meta = channel_to_meta(_make_text_channel(CH_GENERAL_ID, "general", parent_id=CAT_GENERAL_ID, topic="Chat"))
    assert ch_meta.channel_id == CH_GENERAL_ID
    assert ch_meta.parent_id == CAT_GENERAL_ID
    assert ch_meta.topic == "Chat"

    g_meta = guild_to_meta(_make_gateway_guild(GUILD_ID, "Asgard", member_count=99))
    assert g_meta.guild_id == GUILD_ID
    assert g_meta.member_count == 99


def test_outbound_builders_embed_poll_attachment_components_and_safe_mentions() -> None:
    embed = build_embed(
        {
            "title": "Status Alert",
            "description": "All shards healthy",
            "url": "https://example.com",
            "color": "#5865F2",
            "timestamp": "2025-06-01T12:30:00Z",
            "footer": {"text": "Cord MCP MCP", "icon_url": "https://example.com/icon.png"},
            "image": "attachment://chart.png",
            "thumbnail": {"url": "https://example.com/thumb.png"},
            "author": {"name": "Monitor", "url": "https://example.com/m"},
            "fields": [{"name": "Shards", "value": "4/4", "inline": True}],
        }
    )
    assert embed.title == "Status Alert"
    assert embed.color == Color(0x5865F2)
    assert embed.timestamp == datetime.datetime(2025, 6, 1, 12, 30, tzinfo=datetime.UTC)
    assert embed.image is not None and embed.image.url == "attachment://chart.png"
    assert len(embed.fields) == 1 and embed.fields[0].is_inline is True

    poll = build_poll(
        {
            "question": "Which database engine?",
            "answers": [
                {"text": "SQLite FTS5", "emoji": "⚡"},
                {"text": "Postgres", "emoji": "<:pg:123456>"},
                "DuckDB",
            ],
            "duration_hours": 48,
            "allow_multiselect": True,
        }
    )
    poll_payload = poll.build()
    assert poll_payload["question"] == {"text": "Which database engine?"}
    assert poll_payload["duration"] == 48
    assert poll_payload["allow_multiselect"] is True
    assert len(poll_payload["answers"]) == 3
    assert poll_payload["answers"][0]["poll_media"]["emoji"] == {"name": "⚡"}
    assert poll_payload["answers"][1]["poll_media"]["emoji"] == {"id": "123456"}

    att_text = build_attachment({"content_text": "hello raven", "filename": "note.txt", "spoiler": True})
    assert isinstance(att_text, Bytes)
    assert att_text.filename == "SPOILER_note.txt"

    raw_bytes = b"\x89PNG\r\n"
    att_b64 = build_attachment({"content_base64": base64.b64encode(raw_bytes).decode("ascii"), "filename": "tiny.png"})
    assert isinstance(att_b64, Bytes)
    assert att_b64.filename == "tiny.png"

    att_url = build_attachment({"url": "https://example.com/report.pdf"})
    assert isinstance(att_url, URL)
    att_path = build_attachment("/tmp/local_test.txt")
    assert isinstance(att_path, File)

    built_components = build_components(
        [
            {
                "type": "container",
                "accent_color": "#57F287",
                "components": [
                    {
                        "type": "section",
                        "components": [{"type": "text_display", "content": "## Release v1.0"}],
                        "accessory": {
                            "type": "thumbnail",
                            "media": "https://example.com/logo.png",
                            "description": "Release crest",
                        },
                    },
                    {"type": "separator", "divider": True, "spacing": "large"},
                    {"type": "text_display", "content": "Detailed changelog attached below."},
                    {
                        "type": "media_gallery",
                        "items": [{"media": "https://example.com/shot1.png", "description": "Dashboard"}],
                    },
                    {"type": "file", "file": "attachment://report.pdf", "spoiler": False},
                    {
                        "type": "action_row",
                        "components": [
                            {"type": "link_button", "url": "https://example.com/docs", "label": "Docs"},
                            {
                                "type": "interactive_button",
                                "style": "success",
                                "custom_id": "ack_release",
                                "label": "Acknowledge",
                                "emoji": "👍",
                            },
                        ],
                    },
                    {
                        "type": "action_row",
                        "components": [
                            {
                                "type": "text_select",
                                "custom_id": "env_pick",
                                "placeholder": "Select target environment",
                                "options": [{"label": "Staging", "value": "stg", "default": True}],
                            }
                        ],
                    },
                ],
            }
        ]
    )
    assert len(built_components) == 1
    container_payload, component_resources = built_components[0].build()
    assert int(container_payload["type"]) == int(ComponentType.CONTAINER)
    assert int(container_payload["accent_color"]) == 0x57F287
    assert len(container_payload["components"]) == 7
    # Ensure attachment:// reference was wrapped as a WebResource (URL) so Hikari won't open disk path
    assert all(isinstance(res, URL) for res in component_resources)

    # Safe mentions MUST block @everyone and @role by default!
    default_mentions = build_safe_mentions()
    assert default_mentions == {
        "mentions_everyone": False,
        "user_mentions": True,
        "role_mentions": False,
        "mentions_reply": True,
    }

    explicit_mentions = build_safe_mentions(
        allow_everyone=False, allow_users=[f"<@!{USER_ID}>"], allow_roles=[str(ROLE_MOD_ID)], reply_mention=False
    )
    assert explicit_mentions == {
        "mentions_everyone": False,
        "user_mentions": [Snowflake(USER_ID)],
        "role_mentions": [Snowflake(ROLE_MOD_ID)],
        "mentions_reply": False,
    }


# ---------------------------------------------------------------------------
# 2. Serializers Tests (64-bit Snowflake Stringification & Channel Tree)
# ---------------------------------------------------------------------------


def _assert_no_unsafe_ints(obj: Any) -> None:
    """Assert no 64-bit Snowflake integer (> 2**53 - 1) leaked un-stringified into JSON."""
    if isinstance(obj, Mapping):
        for v in obj.values():
            _assert_no_unsafe_ints(v)
    elif isinstance(obj, Sequence) and not isinstance(obj, (str, bytes)):
        for item in obj:
            _assert_no_unsafe_ints(item)
    elif isinstance(obj, int) and not isinstance(obj, bool):
        assert abs(obj) <= (1 << 53) - 1, f"Unserialized 64-bit Snowflake integer leaked: {obj}"


def test_serialize_channel_tree_and_permissions() -> None:
    cat_dev = _make_category(CAT_DEV_ID, "Development", position=2)
    cat_gen = _make_category(CAT_GENERAL_ID, "General", position=1)
    ch_uncat = _make_text_channel(CH_WELCOME_ID, "welcome", parent_id=None, position=0, topic="Rules")
    ch_dev = _make_text_channel(CH_DEV_ID, "backend", parent_id=CAT_DEV_ID, position=1)
    ch_voice = _make_voice_channel(CH_SECRET_ID, "Voice Hall", parent_id=CAT_GENERAL_ID, position=2)
    ch_gen = _make_text_channel(CH_GENERAL_ID, "chat", parent_id=CAT_GENERAL_ID, position=0)
    th_bug = _make_thread(THREAD_BUG_ID, "Race condition in shard", parent_id=CH_DEV_ID)

    tree = serialize_channel_tree([ch_dev, cat_dev, ch_voice, ch_uncat, cat_gen, ch_gen], active_threads=[th_bug])
    _assert_no_unsafe_ints(tree)

    assert len(tree["uncategorized"]) == 1
    assert tree["uncategorized"][0]["id"] == str(CH_WELCOME_ID)
    assert [c["name"] for c in tree["categories"]] == ["General", "Development"]
    assert [c["name"] for c in tree["categories"][0]["channels"]] == ["chat", "Voice Hall"]
    dev_channels = tree["categories"][1]["channels"]
    assert len(dev_channels) == 1
    assert dev_channels[0]["id"] == str(CH_DEV_ID)
    assert dev_channels[0]["threads"][0]["id"] == str(THREAD_BUG_ID)

    perms_dict = serialize_permissions(Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES)
    assert perms_dict["is_administrator"] is False
    assert perms_dict["value"] == str(int(Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES))
    assert "VIEW_CHANNEL" in perms_dict["allowed"]
    assert "SEND_MESSAGES" in perms_dict["allowed"]


def test_all_entity_serializers_stringify_snowflakes() -> None:
    user = _make_user()
    member = _make_member(user, role_ids=[ROLE_MOD_ID])
    presence = MemberPresence(
        user_id=user.id,
        guild_id=Snowflake(GUILD_ID),
        visible_status=Status.ONLINE,
        activities=[
            RichActivity(
                name="Monitoring Gateway",
                state="All shards green",
                url=None,
                type=ActivityType.WATCHING,
                created_at=datetime.datetime(2025, 6, 1, tzinfo=datetime.UTC),
                timestamps=None,
                application_id=Snowflake(BOT_ID),
                details=None,
                emoji=None,
                party=None,
                assets=None,
                secrets=None,
                is_instance=None,
                flags=None,
                buttons=[],
            )
        ],
        client_status=ClientStatus(desktop=Status.ONLINE, mobile=Status.OFFLINE, web=Status.OFFLINE, vr=Status.OFFLINE),
    )
    guild = _make_gateway_guild()
    role = _make_role(ROLE_MOD_ID, "Moderator", Permissions.MANAGE_MESSAGES)
    msg = _make_message(
        MSG_BASE_ID + 99,
        user_mentions={user.id: user},
        role_mention_ids=[Snowflake(ROLE_MOD_ID)],
        message_reference=MessageReference(
            type=MessageReferenceType.DEFAULT,
            id=Snowflake(MSG_BASE_ID + 10),
            channel_id=Snowflake(CH_GENERAL_ID),
            guild_id=Snowflake(GUILD_ID),
        ),
    )
    stored = message_to_stored(msg)

    s_stored = serialize_stored_message(stored, channel_name="general", guild_name="Asgard")
    s_discord = serialize_discord_message(msg)
    assert s_stored["id"] == str(MSG_BASE_ID + 99)
    assert s_stored["channel_id"] == str(CH_GENERAL_ID)
    assert s_stored["guild_id"] == str(GUILD_ID)
    assert s_stored["author"]["id"] == str(USER_ID)
    assert s_stored["reply_to_id"] == str(MSG_BASE_ID + 10)
    assert s_stored["mention_user_ids"] == [str(USER_ID)]
    assert s_stored["mention_role_ids"] == [str(ROLE_MOD_ID)]
    assert s_discord["id"] == s_stored["id"]
    assert s_discord["author"] == s_stored["author"]

    vs = VoiceState(
        channel_id=Snowflake(CH_SECRET_ID),
        guild_id=Snowflake(GUILD_ID),
        is_guild_deafened=False,
        is_guild_muted=False,
        is_self_deafened=False,
        is_self_muted=True,
        is_streaming=False,
        is_suppressed=False,
        is_video_enabled=False,
        user_id=user.id,
        member=member,
        session_id="sess-1",
        requested_to_speak_at=None,
    )
    emoji = KnownCustomEmoji(
        id=Snowflake(MSG_BASE_ID + 201),
        name="cord-mcp",
        is_animated=False,
        guild_id=Snowflake(GUILD_ID),
        role_ids=[Snowflake(ROLE_MOD_ID)],
        user=user,
        is_colons_required=True,
        is_managed=False,
        is_available=True,
    )
    sticker = GuildSticker(
        id=Snowflake(MSG_BASE_ID + 202),
        name="munin",
        format_type=StickerFormatType.PNG,
        description="Memory",
        guild_id=Snowflake(GUILD_ID),
        is_available=True,
        tag="raven",
        user=user,
    )
    partial_sticker = PartialSticker(id=Snowflake(MSG_BASE_ID + 203), name="wave", format_type=StickerFormatType.PNG)
    sound = SoundboardSound(
        id=Snowflake(MSG_BASE_ID + 204),
        name="horn",
        volume=0.8,
        emoji=UnicodeEmoji("📯"),
        guild_id=Snowflake(GUILD_ID),
        is_available=True,
        user=user,
    )
    invite = InviteWithMetadata(
        code="bifrost",
        type=InviteType.GUILD,
        guild=None,
        guild_id=Snowflake(GUILD_ID),
        channel=_make_text_channel(CH_WELCOME_ID, "welcome"),
        channel_id=Snowflake(CH_WELCOME_ID),
        inviter=user,
        target_type=None,
        target_user=None,
        target_application=None,
        guild_scheduled_event=None,
        flags=0,  # type: ignore[arg-type]
        roles=[],
        role_ids=[Snowflake(ROLE_MOD_ID)],
        approximate_active_member_count=5,
        approximate_member_count=42,
        uses=3,
        max_uses=10,
        max_age=datetime.timedelta(hours=24),
        is_temporary=False,
        created_at=datetime.datetime(2025, 6, 1, tzinfo=datetime.UTC),
        expires_at=None,
    )
    webhook = IncomingWebhook(
        id=Snowflake(MSG_BASE_ID + 205),
        name="DeployHook",
        avatar_hash=None,
        application_id=None,
        channel_id=Snowflake(CH_DEV_ID),
        guild_id=Snowflake(GUILD_ID),
        author=user,
        token="secret-token-should-not-leak",
    )
    sched_event = ScheduledExternalEvent(
        id=Snowflake(MSG_BASE_ID + 206),
        guild_id=Snowflake(GUILD_ID),
        name="Thing Assembly",
        description="Annual council",
        start_time=datetime.datetime(2025, 7, 1, 18, 0, tzinfo=datetime.UTC),
        end_time=datetime.datetime(2025, 7, 1, 20, 0, tzinfo=datetime.UTC),
        privacy_level=EventPrivacyLevel.GUILD_ONLY,
        status=ScheduledEventStatus.SCHEDULED,
        creator=user,
        user_count=19,
        image_hash=None,
        recurrence_rule=None,
        location="Idavoll",
    )
    stage = StageInstance(
        id=Snowflake(MSG_BASE_ID + 207),
        channel_id=Snowflake(CH_SECRET_ID),
        guild_id=Snowflake(GUILD_ID),
        topic="Architecture Review",
        privacy_level=StageInstancePrivacyLevel.GUILD_ONLY,
        discoverable_disabled=True,
        scheduled_event_id=Snowflake(MSG_BASE_ID + 206),
    )
    audit_entry = AuditLogEntry(
        id=Snowflake(MSG_BASE_ID + 208),
        guild_id=Snowflake(GUILD_ID),
        target_id=user.id,
        changes=[AuditLogChange(key="owner_id", old_value=Snowflake(OWNER_ID), new_value=user.id)],
        user_id=Snowflake(OWNER_ID),
        action_type=AuditLogEventType.MESSAGE_DELETE,
        options=MessageDeleteEntryInfo(channel_id=Snowflake(CH_GENERAL_ID), count=2),
        reason="Cleanup spam",
    )
    automod_rule = AutoModRule(
        id=Snowflake(MSG_BASE_ID + 209),
        guild_id=Snowflake(GUILD_ID),
        name="Block invite links",
        creator_id=Snowflake(OWNER_ID),
        event_type=AutoModEventType.MESSAGE_SEND,
        trigger=KeywordTrigger(
            type=AutoModTriggerType.KEYWORD,
            keyword_filter=["*discord.gg/*"],
            regex_patterns=[],
            allow_list=["discord.gg/asgard"],
        ),
        actions=[
            AutoModBlockMessage(custom_message="No external invites"),
            AutoModSendAlertMessage(channel_id=Snowflake(CH_SECRET_ID)),
            AutoModTimeout(duration=datetime.timedelta(seconds=60)),
        ],
        is_enabled=True,
        exempt_role_ids=[Snowflake(ROLE_MOD_ID)],
        exempt_channel_ids=[Snowflake(CH_DEV_ID)],
    )
    onboarding = GuildOnboarding(
        guild_id=Snowflake(GUILD_ID),
        default_channel_ids=[Snowflake(CH_WELCOME_ID), Snowflake(CH_GENERAL_ID)],
        enabled=True,
        mode=GuildOnboardingMode.ONBOARDING_ADVANCED,
        prompts=[
            GuildOnboardingPrompt(
                id=Snowflake(MSG_BASE_ID + 210),
                type=GuildOnboardingPromptType.MULTIPLE_CHOICE,
                title="Pick your role",
                single_select=False,
                required=True,
                in_onboarding=True,
                options=[
                    GuildOnboardingPromptOption(
                        id=Snowflake(MSG_BASE_ID + 211),
                        channel_ids=[Snowflake(CH_DEV_ID)],
                        role_ids=[Snowflake(ROLE_MOD_ID)],
                        title="Developer",
                        description="Backend & MCP",
                        emoji=UnicodeEmoji("🦀"),
                    )
                ],
            )
        ],
    )

    payloads = [
        serialize_guild(guild, channels_count=4, roles_count=2, cached_members_count=10),
        serialize_channel(_make_text_channel(CH_GENERAL_ID, "general")),
        serialize_role(role),
        serialize_user(user),
        serialize_member(member, presence=presence),
        serialize_presence(presence),
        serialize_voice_state(vs),
        s_stored,
        s_discord,
        serialize_emoji(emoji),
        serialize_sticker(sticker),
        serialize_sticker(partial_sticker),
        serialize_soundboard_sound(sound),
        serialize_invite(invite),
        serialize_webhook(webhook),
        serialize_scheduled_event(sched_event),
        serialize_stage_instance(stage),
        serialize_audit_log_entry(audit_entry, users={user.id: user}),
        serialize_auto_mod_rule(automod_rule),
        serialize_onboarding(onboarding),
    ]
    for serialized in payloads:
        _assert_no_unsafe_ints(serialized)

    # Webhook serializer should never expose secret token string
    assert "token" not in serialize_webhook(webhook)
    assert serialize_webhook(webhook)["has_token"] is True


# ---------------------------------------------------------------------------
# 3. CordMCPEngine Tests (Intent Negotiation, Cache/REST, Live FTS5, Backfill)
# ---------------------------------------------------------------------------


async def test_intent_negotiation_auto_degrades_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    assert parse_intent_candidates("auto") == [
        Intents.ALL,
        Intents.ALL_UNPRIVILEGED | Intents.MESSAGE_CONTENT,
        Intents.ALL_UNPRIVILEGED,
    ]
    assert parse_intent_candidates("GUILDS, GUILD_MESSAGES") == [Intents.GUILDS | Intents.GUILD_MESSAGES]

    attempted_intents: list[Intents] = []
    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())

    def _fake_bot_factory(self: CordMCPEngine, intents: Intents) -> Any:
        attempted_intents.append(intents)
        if intents == Intents.ALL:
            err = GatewayServerClosedConnectionError(
                reason="Disallowed intent(s).", code=ShardCloseCode.DISALLOWED_INTENT, can_reconnect=False
            )
            return FakeGatewayBot(rest=rest_mock, intents=intents, start_error=err)
        return FakeGatewayBot(rest=rest_mock, cache=FakeCache(), intents=intents, me=_make_own_user())

    monkeypatch.setattr(CordMCPEngine, "_create_gateway_bot", _fake_bot_factory)

    cfg = CordMCPConfig(token="test-bot-token", mode="gateway", intents="auto", db_path=":memory:")
    async with CordMCPEngine(cfg) as engine:
        assert attempted_intents == [Intents.ALL, Intents.ALL_UNPRIVILEGED | Intents.MESSAGE_CONTENT]
        assert engine.active_intents == (Intents.ALL_UNPRIVILEGED | Intents.MESSAGE_CONTENT)
        assert engine.degraded_intents_warning is not None
        assert "GUILD_MEMBERS" in engine.degraded_intents_warning
        status = await engine.get_status()
        assert status["gateway_ready"] is True
        assert status["degraded_intents_warning"] == engine.degraded_intents_warning
        assert status["bot_user"]["id"] == str(BOT_ID)


async def test_user_token_sets_all_intents_and_user_transport() -> None:
    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())
    bot = FakeGatewayBot(rest=rest_mock, cache=FakeCache(), intents=Intents.ALL, me=_make_own_user())

    cfg = CordMCPConfig(token="test-user-token", token_type="user", mode="gateway", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=rest_mock, gateway_bot=bot) as engine:  # type: ignore[arg-type]
        assert engine.token_type == "user"
        assert engine.active_intents == Intents.ALL
        assert bot._token_type is TokenType.USER
        assert bot._is_user is True
        assert bot._event_manager._auto_chunk_members is False
        assert bot._capabilities & GatewayCapabilities.AUTH_TOKEN_REFRESH
        status = await engine.get_status()
        assert status["token_type"] == "user"

        safe_bot = engine._create_gateway_bot(Intents.ALL)
        assert safe_bot.token_type is TokenType.USER
        assert safe_bot._event_manager._auto_chunk_members is False
        assert safe_bot._rest._request_semaphore is None  # created on start
        assert safe_bot._rest._min_request_interval == 0.1

    bot_engine = CordMCPEngine(
        CordMCPConfig(token="MA.TTTT.ttttttttttttttttt", db_path=":memory:", rate_limit_mode="safe")
    )
    bot_engine._token_type = "bot"
    bot_transport = bot_engine._create_gateway_bot(Intents.ALL)
    assert bot_transport.token_type is TokenType.BOT
    assert bot_transport._event_manager._auto_chunk_members is True
    assert bot_transport._rest._min_request_interval == 0.1
    await bot_engine.close()


async def test_engine_start_user_gateway_uses_all_intents(monkeypatch: pytest.MonkeyPatch) -> None:
    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())
    created: list[FakeGatewayBot] = []

    def _fake_bot_factory(self: CordMCPEngine, intents: Intents) -> Any:
        bot = FakeGatewayBot(rest=rest_mock, cache=FakeCache(), intents=intents, me=_make_own_user())
        created.append(bot)
        return bot

    monkeypatch.setattr(CordMCPEngine, "_create_gateway_bot", _fake_bot_factory)

    cfg = CordMCPConfig(token="test-user-token", token_type="user", mode="gateway", db_path=":memory:")
    async with CordMCPEngine(cfg) as engine:
        assert len(created) == 1
        assert created[0].is_alive is True
        assert engine.active_intents == Intents.ALL
        assert engine.token_type == "user"


async def test_injected_rest_client_is_retagged_for_user_token() -> None:
    rest_mock = MagicMock(spec=RESTClientImpl)
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())

    cfg = CordMCPConfig(token="test-user-token", token_type="user", mode="rest", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=rest_mock) as engine:  # type: ignore[arg-type]
        assert engine.token_type == "user"

    rest_mock.set_token.assert_called_once_with("test-user-token")
    rest_mock.apply_safe_defaults.assert_called_once_with()


async def test_bearer_token_falls_back_to_rest_mode() -> None:
    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())

    cfg = CordMCPConfig(token="bearer-token", token_type="bearer", mode="gateway", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=rest_mock) as engine:
        assert engine.token_type == "bearer"
        assert engine.config.mode == "gateway"
        assert engine.mode == "rest"
        assert engine.active_intents is None


async def test_engine_sets_client_data_dir_from_database(tmp_path, monkeypatch) -> None:
    from cord_mcp.discord.impl import client_properties

    monkeypatch.setattr(client_properties, "_data_dir", None)
    db = tmp_path / "db" / "messages.db"
    engine = CordMCPEngine(CordMCPConfig(token="test-bot-token", db_path=db))

    assert client_properties._data_dir == db.parent
    await engine.close()


async def test_auto_probe_failure_falls_back_to_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())
    monkeypatch.setattr(
        "cord_mcp.runtime.engine.resolve_token_type",
        AsyncMock(side_effect=TokenResolutionError("offline")),
    )

    cfg = CordMCPConfig(token="a.b.c", mode="rest", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=rest_mock) as engine:
        assert engine.token_type == "bot"


async def test_user_shard_ready_resyncs_store(monkeypatch) -> None:
    rest_mock = MagicMock()
    engine = CordMCPEngine(
        CordMCPConfig(token="test-user-token", token_type="user", mode="gateway", db_path=":memory:"),
        rest_client=rest_mock,
    )
    engine._token_type = "user"
    sync = AsyncMock()
    monkeypatch.setattr(CordMCPEngine, "_sync_existing_cache_to_store", sync)

    await engine._on_shard_ready(
        ShardReadyEvent(
            shard_id=0,
            actual_gateway_version=10,
            resume_gateway_url="wss://gateway.discord.gg",
            session_id="sess",
            my_user=_make_own_user(),
            unavailable_guilds=[],
        )
    )

    sync.assert_awaited_once_with()


async def test_engine_cache_first_reads_rest_fallback_and_permissions() -> None:
    cache = FakeCache()
    cached_guild = _make_gateway_guild(GUILD_ID, "Asgard")
    cache.guilds[cached_guild.id] = cached_guild

    ch_general = _make_text_channel(CH_GENERAL_ID, "general", position=0)
    everyone_deny_send = PermissionOverwrite(
        id=Snowflake(GUILD_ID),
        type=PermissionOverwriteType.ROLE,
        allow=Permissions.NONE,
        deny=Permissions.SEND_MESSAGES,
    )
    ch_readonly = _make_text_channel(
        CH_WELCOME_ID, "announcements", position=1, overwrites={Snowflake(GUILD_ID): everyone_deny_send}
    )
    cache.channels[ch_general.id] = ch_general
    cache.channels[ch_readonly.id] = ch_readonly

    locked_thread = _make_thread(THREAD_BUG_ID, "locked-thread", parent_id=CH_GENERAL_ID, is_locked=True)
    cache.threads[locked_thread.id] = locked_thread

    everyone_role = _make_role(
        GUILD_ID,
        "@everyone",
        Permissions.VIEW_CHANNEL
        | Permissions.SEND_MESSAGES
        | Permissions.SEND_MESSAGES_IN_THREADS
        | Permissions.READ_MESSAGE_HISTORY,
        position=0,
    )
    mod_role = _make_role(ROLE_MOD_ID, "Mod", Permissions.MANAGE_MESSAGES, position=2)
    cache.roles[cached_guild.id] = {everyone_role.id: everyone_role, mod_role.id: mod_role}

    bot_user = _make_own_user(BOT_ID)
    bot_member = _make_member(_make_user(BOT_ID, "cord-mcp-bot", is_bot=True), role_ids=[ROLE_MOD_ID])
    cache.members[cached_guild.id] = {Snowflake(BOT_ID): bot_member}

    rest_mock = MagicMock()
    uncached_channel = _make_text_channel(CH_DEV_ID, "dev-ops", position=3)
    rest_mock.fetch_channel = AsyncMock(return_value=uncached_channel)
    uncached_member = _make_member(_make_user(USER_ID, "loki", "Loki"))
    rest_mock.fetch_member = AsyncMock(return_value=uncached_member)
    rest_mock.search_members = AsyncMock(return_value=[uncached_member])
    rest_mock.fetch_guild = AsyncMock()
    rest_mock.fetch_roles = AsyncMock()

    bot = FakeGatewayBot(rest=rest_mock, cache=cache, me=bot_user)
    cfg = CordMCPConfig(token="test-token", mode="gateway", db_path=":memory:")

    async with CordMCPEngine(cfg, rest_client=rest_mock, gateway_bot=bot) as engine:  # type: ignore[arg-type]
        # Cached reads should NOT hit REST
        g = await engine.get_guild(GUILD_ID)
        assert g.name == "Asgard"
        rest_mock.fetch_guild.assert_not_called()

        roles = await engine.get_guild_roles(GUILD_ID)
        assert Snowflake(ROLE_MOD_ID) in roles
        rest_mock.fetch_roles.assert_not_called()

        ch_hit = await engine.get_channel(CH_GENERAL_ID)
        assert ch_hit.name == "general"
        rest_mock.fetch_channel.assert_not_called()

        # Uncached channel falls back to REST and indexes ChannelMeta
        ch_miss = await engine.get_channel(CH_DEV_ID)
        assert ch_miss.name == "dev-ops"
        rest_mock.fetch_channel.assert_awaited_once_with(Snowflake(CH_DEV_ID))

        # Member cache hit vs fallback + search_members
        m_hit = await engine.get_member(GUILD_ID, BOT_ID)
        assert int(m_hit.id) == BOT_ID
        m_miss = await engine.get_member(GUILD_ID, USER_ID)
        assert m_miss.user.username == "loki"
        queried = await engine.list_members(GUILD_ID, query="lok")
        assert len(queried) == 1 and queried[0].user.username == "loki"

        # Effective permissions: base vs channel overwrite vs locked thread
        base_perms = await engine.get_effective_permissions(GUILD_ID)
        assert bool(base_perms & Permissions.SEND_MESSAGES)
        assert bool(base_perms & Permissions.MANAGE_MESSAGES)

        ro_perms = await engine.get_effective_permissions(GUILD_ID, channel_id=CH_WELCOME_ID)
        assert bool(ro_perms & Permissions.VIEW_CHANNEL)
        assert not bool(ro_perms & Permissions.SEND_MESSAGES)

        thread_perms = await engine.get_effective_permissions(GUILD_ID, channel_id=THREAD_BUG_ID)
        assert not bool(thread_perms & Permissions.SEND_MESSAGES_IN_THREADS)

        owner_perms = await engine.get_effective_permissions(GUILD_ID, OWNER_ID, channel_id=CH_WELCOME_ID)
        assert bool(owner_perms & Permissions.ADMINISTRATOR)


async def test_gateway_live_event_ingestion_fts5_lifecycle() -> None:
    rest_mock = MagicMock()
    bot_user = _make_own_user(BOT_ID)
    bot = FakeGatewayBot(rest=rest_mock, cache=FakeCache(), me=bot_user)
    cfg = CordMCPConfig(token="test-token", mode="gateway", db_path=":memory:")

    async with CordMCPEngine(cfg, rest_client=rest_mock, gateway_bot=bot) as engine:  # type: ignore[arg-type]
        shard_mock = MagicMock()
        await bot.dispatch(
            ShardReadyEvent(
                shard_id=shard_mock.id,
                actual_gateway_version=10,
                resume_gateway_url="wss://gateway.discord.gg",
                session_id="sess",
                my_user=bot_user,
                unavailable_guilds=[],
                application_id=Snowflake(BOT_ID),
                application_flags=0,  # type: ignore[arg-type]
            )
        )
        assert engine.is_gateway_ready is True

        guild = _make_gateway_guild(GUILD_ID, "Valhalla")
        ch = _make_text_channel(CH_GENERAL_ID, "mead-hall")
        await bot.dispatch(
            GuildAvailableEvent(
                shard_id=shard_mock.id,
                guild=guild,
                emojis={},
                stickers={},
                soundboard_sounds={},
                roles={},
                channels={ch.id: ch},
                threads={},
                members={},
                presences={},
                voice_states={},
                chunk_nonce=None,
            )
        )

        # 1. Live MessageCreateEvent -> searchable in SQLite FTS5
        msg1 = _make_message(
            MSG_BASE_ID + 1,
            channel_id=CH_GENERAL_ID,
            guild_id=GUILD_ID,
            content="Fenrir broke the Gleipnir fetter!",
            author=_make_user(USER_ID, "tyr", "Tyr"),
        )
        msg2 = _make_message(MSG_BASE_ID + 2, channel_id=CH_GENERAL_ID, guild_id=GUILD_ID, content="Routine patrol log")
        await bot.dispatch(GuildMessageCreateEvent(message=msg1, shard_id=shard_mock.id))
        await bot.dispatch(GuildMessageCreateEvent(message=msg2, shard_id=shard_mock.id))

        hits = await engine.store.search(SearchQuery(query="Gleipnir"))
        assert hits.total_Estimate_or_count if hasattr(hits, "total_Estimate_or_count") else len(hits.hits) == 1
        assert hits.hits[0].message.message_id == MSG_BASE_ID + 1
        assert hits.hits[0].channel_name == "mead-hall"
        assert hits.hits[0].guild_name == "Valhalla"

        # 2. Pin-only MessageUpdateEvent preserves original content & author_name
        pin_partial = _make_partial_message(MSG_BASE_ID + 1, is_pinned=True)
        await bot.dispatch(GuildMessageUpdateEvent(old_message=None, message=pin_partial, shard_id=shard_mock.id))
        after_pin = await engine.store.get_message(MSG_BASE_ID + 1)
        assert after_pin is not None
        assert after_pin.is_pinned is True
        assert after_pin.author_name == "tyr"
        assert after_pin.content == "Fenrir broke the Gleipnir fetter!"

        # 3. Content edit updates FTS5 index immediately
        edit_partial = _make_partial_message(
            MSG_BASE_ID + 1,
            content="Fenrir forged a new titanium chain!",
            edited_timestamp=datetime.datetime(2025, 6, 1, 10, 5, tzinfo=datetime.UTC),
        )
        await bot.dispatch(GuildMessageUpdateEvent(old_message=None, message=edit_partial, shard_id=shard_mock.id))
        assert len((await engine.store.search(SearchQuery(query="Gleipnir"))).hits) == 0
        edited_hits = await engine.store.search(SearchQuery(query="titanium", is_pinned=True))
        assert len(edited_hits.hits) == 1

        # 4. Reaction add / delete / clear events update stored message reactions
        reactor = _make_member(_make_user(USER_ID, "tyr"))
        await bot.dispatch(
            GuildReactionAddEvent(
                shard_id=shard_mock.id,
                member=reactor,
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                emoji_name="🔥",
                emoji_id=None,
                is_animated=False,
                is_burst=False,
                burst_colors=[],
            )
        )
        await bot.dispatch(
            GuildReactionAddEvent(
                shard_id=shard_mock.id,
                member=reactor,
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                emoji_name="wolf",
                emoji_id=Snowflake(777),
                is_animated=False,
                is_burst=False,
                burst_colors=[],
            )
        )
        with_reactions = await engine.store.get_message(MSG_BASE_ID + 1)
        assert with_reactions is not None
        assert {"emoji": "🔥", "count": 1} in with_reactions.reactions
        assert {"emoji": "wolf:777", "count": 1} in with_reactions.reactions

        await bot.dispatch(
            GuildReactionDeleteEvent(
                shard_id=shard_mock.id,
                user_id=Snowflake(USER_ID),
                guild_id=Snowflake(GUILD_ID),
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                emoji_name="🔥",
                emoji_id=None,
                is_burst=False,
            )
        )
        await bot.dispatch(
            GuildReactionDeleteEmojiEvent(
                shard_id=shard_mock.id,
                guild_id=Snowflake(GUILD_ID),
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                emoji_name="wolf",
                emoji_id=Snowflake(777),
            )
        )
        cleared = await engine.store.get_message(MSG_BASE_ID + 1)
        assert cleared is not None and cleared.reactions == []

        await bot.dispatch(
            GuildReactionAddEvent(
                shard_id=shard_mock.id,
                member=reactor,
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                emoji_name="⚡",
                emoji_id=None,
                is_animated=False,
                is_burst=False,
                burst_colors=[],
            )
        )
        await bot.dispatch(
            GuildReactionDeleteAllEvent(
                shard_id=shard_mock.id,
                guild_id=Snowflake(GUILD_ID),
                channel_id=Snowflake(CH_GENERAL_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
            )
        )
        assert (await engine.store.get_message(MSG_BASE_ID + 1)).reactions == []  # type: ignore[union-attr]

        # 5. MessageDeleteEvent & GuildBulkMessageDeleteEvent remove from SQLite + FTS5
        await bot.dispatch(
            GuildMessageDeleteEvent(
                channel_id=Snowflake(CH_GENERAL_ID),
                guild_id=Snowflake(GUILD_ID),
                message_id=Snowflake(MSG_BASE_ID + 1),
                old_message=None,
                shard_id=shard_mock.id,
            )
        )
        assert await engine.store.get_message(MSG_BASE_ID + 1) is None
        assert len((await engine.store.search(SearchQuery(query="titanium"))).hits) == 0

        await bot.dispatch(
            GuildBulkMessageDeleteEvent(
                channel_id=Snowflake(CH_GENERAL_ID),
                guild_id=Snowflake(GUILD_ID),
                message_ids={Snowflake(MSG_BASE_ID + 2)},
                old_messages={},
                shard_id=shard_mock.id,
            )
        )
        assert await engine.store.get_message(MSG_BASE_ID + 2) is None


async def test_guardrails_read_only_and_allowed_guild_ids() -> None:
    rest_mock = MagicMock()
    other_ch = _make_text_channel(CH_SECRET_ID, "forbidden-guild-ch", guild_id=OTHER_GUILD_ID)
    allowed_ch = _make_text_channel(CH_GENERAL_ID, "allowed-ch", guild_id=GUILD_ID)

    async def _fetch_channel(cid: Snowflake) -> Any:
        return allowed_ch if int(cid) == CH_GENERAL_ID else other_ch

    rest_mock.fetch_channel = AsyncMock(side_effect=_fetch_channel)
    rest_mock.fetch_my_guilds = MagicMock(
        return_value=[
            _make_gateway_guild(GUILD_ID, "AllowedGuild"),
            _make_gateway_guild(OTHER_GUILD_ID, "BlockedGuild"),
        ]
    )
    rest_mock.fetch_my_user = AsyncMock(return_value=_make_own_user())

    cfg = CordMCPConfig(
        token="test-token", mode="rest", db_path=":memory:", read_only=True, allowed_guild_ids=frozenset({GUILD_ID})
    )

    async with CordMCPEngine(cfg, rest_client=rest_mock) as engine:
        with pytest.raises(PermissionError, match="read-only"):
            engine.require_write()

        engine.require_guild_allowed(GUILD_ID)
        with pytest.raises(PermissionError, match="CORD_MCP_ALLOWED_GUILDS"):
            engine.require_guild_allowed(OTHER_GUILD_ID)
        with pytest.raises(PermissionError, match="CORD_MCP_ALLOWED_GUILDS"):
            engine.require_guild_allowed(None)

        assert await engine.ensure_channel_access(CH_GENERAL_ID) == GUILD_ID
        with pytest.raises(PermissionError):
            await engine.ensure_channel_access(CH_SECRET_ID)

        guilds = await engine.list_guilds()
        assert [int(g.id) for g in guilds] == [GUILD_ID]


async def test_backfill_channel_modes_and_backfill_guild_permission_skipping() -> None:
    # Build 260 synthetic messages in CH_GENERAL_ID (IDs MSG_BASE_ID + 1 .. MSG_BASE_ID + 260)
    channel_history: dict[int, list[Message]] = {
        CH_GENERAL_ID: [
            _make_message(MSG_BASE_ID + i, channel_id=CH_GENERAL_ID, guild_id=None, content=f"Chronicle entry #{i}")
            for i in range(1, 261)
        ],
        CH_DEV_ID: [
            _make_message(MSG_BASE_ID + 1000 + i, channel_id=CH_DEV_ID, guild_id=None, content=f"Dev log #{i}")
            for i in range(1, 16)
        ],
    }

    def _simulate_fetch_messages(
        channel: Snowflake,
        *,
        before: Any = serde.UNSET,
        after: Any = serde.UNSET,
        around: Any = serde.UNSET,
    ) -> Any:
        cid = int(channel)
        if cid == CH_WELCOME_ID:
            raise ForbiddenError(
                url="https://discord.com/api/v10/channels/x/messages",
                headers={},  # type: ignore[arg-type]
                raw_body=b"",
                message="Missing Access",
                code=50001,
            )
        msgs = list(channel_history.get(cid, []))
        if after is not serde.UNSET:
            after_id = int(after)
            filtered = [m for m in msgs if int(m.id) > after_id]
            filtered.sort(key=lambda m: int(m.id))
        elif before is not serde.UNSET:
            before_id = int(before)
            filtered = [m for m in msgs if int(m.id) < before_id]
            filtered.sort(key=lambda m: int(m.id), reverse=True)
        else:
            filtered = sorted(msgs, key=lambda m: int(m.id), reverse=True)

        class _FakeLazyIterator:
            def __init__(self, items: list[Message]) -> None:
                self._items = items

            def limit(self, n: int) -> _FakeLazyIterator:
                return _FakeLazyIterator(self._items[:n])

            def __await__(self):  # type: ignore[no-untyped-def]
                async def _coro() -> list[Message]:
                    return list(self._items)

                return _coro().__await__()

        return _FakeLazyIterator(filtered)

    everyone_role = _make_role(
        GUILD_ID,
        "@everyone",
        Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY | Permissions.SEND_MESSAGES,
        position=0,
    )
    deny_history_ow = PermissionOverwrite(
        id=Snowflake(GUILD_ID),
        type=PermissionOverwriteType.ROLE,
        allow=Permissions.NONE,
        deny=Permissions.READ_MESSAGE_HISTORY,
    )
    ch_general = _make_text_channel(CH_GENERAL_ID, "general", position=0)
    ch_dev = _make_text_channel(CH_DEV_ID, "dev", position=1)
    ch_no_history = _make_text_channel(
        CH_SECRET_ID, "audit-vault", position=2, overwrites={Snowflake(GUILD_ID): deny_history_ow}
    )
    # Channel where overwrites look fine locally, but REST throws 403 ForbiddenError
    ch_race_forbidden = _make_text_channel(CH_WELCOME_ID, "race-403", position=3)

    rest_guild = _make_rest_guild(GUILD_ID, "Asgard", roles={everyone_role.id: everyone_role})
    bot_own = _make_own_user(BOT_ID)
    bot_member = _make_member(_make_user(BOT_ID, "cord-mcp-bot", is_bot=True), role_ids=[])

    rest_mock = MagicMock()
    rest_mock.fetch_my_user = AsyncMock(return_value=bot_own)
    rest_mock.fetch_guild = AsyncMock(return_value=rest_guild)
    rest_mock.fetch_guild_channels = AsyncMock(return_value=[ch_general, ch_dev, ch_no_history, ch_race_forbidden])
    rest_mock.fetch_active_threads = AsyncMock(return_value=[])
    rest_mock.fetch_member = AsyncMock(return_value=bot_member)
    rest_mock.fetch_messages = MagicMock(side_effect=_simulate_fetch_messages)

    async def _fetch_ch(cid: Snowflake) -> Any:
        mapping = {
            CH_GENERAL_ID: ch_general,
            CH_DEV_ID: ch_dev,
            CH_SECRET_ID: ch_no_history,
            CH_WELCOME_ID: ch_race_forbidden,
        }
        return mapping[int(cid)]

    rest_mock.fetch_channel = AsyncMock(side_effect=_fetch_ch)

    cfg = CordMCPConfig(token="test-token", mode="rest", db_path=":memory:", max_backfill_per_call=1000)

    async with CordMCPEngine(cfg, rest_client=rest_mock) as engine:
        # 1. Small channel initial incremental sync hits history end -> fully_backfilled=True
        dev_report = await engine.backfill_channel(CH_DEV_ID, max_messages=100, mode="incremental")
        assert dev_report["fetched_count"] == 15
        assert dev_report["fully_backfilled"] is True
        assert dev_report["oldest_message_id"] == str(MSG_BASE_ID + 1001)
        assert dev_report["newest_message_id"] == str(MSG_BASE_ID + 1015)

        # 2. read_channel_messages returns oldest->newest and auto-indexes into FTS5
        recent_5 = await engine.read_channel_messages(CH_DEV_ID, limit=5)
        assert [m.message_id for m in recent_5] == [MSG_BASE_ID + 1000 + i for i in range(11, 16)]

        # 3. Large channel (260 msgs): initial incremental(120) -> pulls 260..141, NOT fully backfilled
        r1 = await engine.backfill_channel(CH_GENERAL_ID, max_messages=120, mode="incremental")
        assert r1["fetched_count"] == 120
        assert r1["fully_backfilled"] is False
        assert r1["oldest_message_id"] == str(MSG_BASE_ID + 141)
        assert r1["newest_message_id"] == str(MSG_BASE_ID + 260)

        # Append 3 new messages (261..263) -> incremental pulls ONLY those 3 new messages!
        for extra_i in range(261, 264):
            channel_history[CH_GENERAL_ID].append(
                _make_message(
                    MSG_BASE_ID + extra_i, channel_id=CH_GENERAL_ID, guild_id=None, content=f"New chronicle #{extra_i}"
                )
            )
        r2 = await engine.backfill_channel(CH_GENERAL_ID, max_messages=100, mode="incremental")
        assert r2["fetched_count"] == 3
        assert r2["newest_message_id"] == str(MSG_BASE_ID + 263)
        assert r2["oldest_message_id"] == str(MSG_BASE_ID + 141)

        # Backward backfill(100) -> pulls 140..41, still 40 older messages left
        r3 = await engine.backfill_channel(CH_GENERAL_ID, max_messages=100, mode="backward")
        assert r3["fetched_count"] == 100
        assert r3["fully_backfilled"] is False
        assert r3["oldest_message_id"] == str(MSG_BASE_ID + 41)

        # Full backfill(100) -> 0 new messages, then backward pulls remaining 40..1 -> fully_backfilled=True!
        r4 = await engine.backfill_channel(CH_GENERAL_ID, max_messages=100, mode="full")
        assert r4["fetched_count"] == 40
        assert r4["fully_backfilled"] is True
        assert r4["oldest_message_id"] == str(MSG_BASE_ID + 1)
        assert r4["total_indexed_in_channel"] == 263

        # 4. backfill_guild skips CH_SECRET_ID ("missing_permissions") and CH_WELCOME_ID ("forbidden")
        guild_report = await engine.backfill_guild(GUILD_ID, max_messages_per_channel=50, mode="incremental")
        assert guild_report["backfilled_channels_count"] == 2
        assert guild_report["skipped_channels_count"] == 2
        skip_by_id = {s["channel_id"]: s["reason"] for s in guild_report["skipped_channels"]}
        assert skip_by_id[str(CH_SECRET_ID)] == "missing_permissions"
        assert skip_by_id[str(CH_WELCOME_ID)] == "forbidden"


def test_disallowed_intents_error_subclass() -> None:
    err = DisallowedIntentsError()
    assert err.code == ShardCloseCode.DISALLOWED_INTENT
    assert int(err.code) == 4014
