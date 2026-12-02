"""Entities that are used to describe both DMs and guild channels on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ChannelFlag",
    "ChannelFollow",
    "ChannelType",
    "ConcreteChannel",
    "ConcreteDMChannel",
    "ConcreteGuildChannel",
    "ConcretePermissibleGuildChannel",
    "ConcreteThreadChannel",
    "DMChannel",
    "ForumLayoutType",
    "ForumSortOrderType",
    "ForumTag",
    "GroupDMChannel",
    "GuildCategory",
    "GuildChannel",
    "GuildForumChannel",
    "GuildMediaChannel",
    "GuildNewsChannel",
    "GuildNewsThread",
    "GuildPrivateThread",
    "GuildPublicThread",
    "GuildStageChannel",
    "GuildTextChannel",
    "GuildThreadChannel",
    "GuildVoiceChannel",
    "PartialChannel",
    "PermissibleGuildChannel",
    "PermissionOverwrite",
    "PermissionOverwriteType",
    "PrivateChannel",
    "RawPartialChannel",
    "TextableChannel",
    "TextableGuildChannel",
    "ThreadMember",
    "ThreadMetadata",
    "VideoQualityMode",
    "WebhookChannelT",
    "WebhookChannelTypes",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import emojis, guilds, permissions, serde, snowflakes, urls, users
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import files


@typing.final
class ChannelType(int, enums.Enum):
    """The known channel types that are exposed to us by the API."""

    GUILD_TEXT = 0
    DM = 1
    GUILD_VOICE = 2
    GROUP_DM = 3
    GUILD_CATEGORY = 4
    GUILD_NEWS = 5
    GUILD_NEWS_THREAD = 10
    GUILD_PUBLIC_THREAD = 11
    GUILD_PRIVATE_THREAD = 12
    GUILD_STAGE = 13
    GUILD_FORUM = 15
    GUILD_MEDIA = 16


@typing.final
class ChannelFlag(enums.Flag):
    """The flags for a channel."""

    NONE = 0
    PINNED = 1 << 1
    REQUIRE_TAG = 1 << 4
    HIDE_MEDIA_DOWNLOAD_OPTIONS = 1 << 15
    CHANNEL_OBFUSCATED = 1 << 17
    IS_SPOILER_CHANNEL = 1 << 21


@typing.final
class VideoQualityMode(int, enums.Enum):
    """The camera quality of the voice chat."""

    AUTO = 1
    FULL = 2


class ChannelFollow(msgspec.Struct, frozen=True, kw_only=True):
    """Relationship between a news channel and a subscriber channel."""

    channel_id: snowflakes.Snowflake
    """The channel ID of the channel being followed."""

    webhook_id: snowflakes.Snowflake
    """The ID of the webhook for this follow."""


@typing.final
class PermissionOverwriteType(int, enums.Enum):
    """The type of entity a Permission Overwrite targets."""

    ROLE = 0
    MEMBER = 1


class PermissionOverwrite(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents permission overwrites for a channel or role in a channel."""

    type: PermissionOverwriteType
    """The type of entity this overwrite targets."""

    allow: permissions.Permissions = permissions.Permissions.NONE
    """The permissions this overwrite allows."""

    deny: permissions.Permissions = permissions.Permissions.NONE
    """The permissions this overwrite denies."""

    def __post_init__(self) -> None:
        if not isinstance(self.id, snowflakes.Snowflake):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "id", snowflakes.Snowflake(self.id))
        if not isinstance(self.type, PermissionOverwriteType):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "type", PermissionOverwriteType(int(self.type)))
        if not isinstance(self.allow, permissions.Permissions):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "allow", permissions.Permissions(int(self.allow)))
        if not isinstance(self.deny, permissions.Permissions):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "deny", permissions.Permissions(int(self.deny)))

    @property
    def unset(self) -> permissions.Permissions:
        """Bitfield of all permissions not explicitly allowed or denied by this overwrite."""
        return ~(self.allow | self.deny)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, PermissionOverwrite):
            return (
                self.id == other.id
                and self.type == other.type
                and self.allow == other.allow
                and self.deny == other.deny
            )
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)

    @typing.override
    def __hash__(self) -> int:
        return hash((self.id, self.type, self.allow, self.deny))


class PartialChannel(snowflakes.Unique, frozen=True, kw_only=True):
    """Channel representation for cases where further detail is not provided."""

    name: str | None = None
    """The channel's name. This will be missing for DM channels."""

    @property
    def type(self) -> ChannelType:
        """The channel's type."""
        raise NotImplementedError

    @property
    def mention(self) -> str:
        """Return a raw mention string for the channel."""
        return f"<#{self.id}>"

    @typing.override
    def __str__(self) -> str:
        return self.name if self.name is not None else f"Unnamed {self.__class__.__name__} ID {self.id}"


class RawPartialChannel(PartialChannel, frozen=True, kw_only=True):
    """Untagged partial channel payload returned inside invites, webhooks, and crosspost mentions."""

    raw_type: ChannelType = msgspec.field(name="type", default=ChannelType.GUILD_TEXT)
    """The channel's type."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return self.raw_type


class PrivateChannel(PartialChannel, frozen=True, kw_only=True):
    """The base for anything that is a private (non-guild bound) channel."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""


class DMChannel(PrivateChannel, frozen=True, kw_only=True, tag_field="type", tag=1):
    """Represents a direct message text channel that is between you and another user."""

    if typing.TYPE_CHECKING:
        recipient: users.User
    else:
        recipient: users.User = None  # type: ignore[assignment]
        recipients: tuple[users.User, ...] = ()

    def __post_init__(self) -> None:
        raw_recipients: tuple[users.User, ...] = getattr(self, "recipients", ())
        if getattr(self, "recipient", None) is None and raw_recipients:
            msgspec.structs.force_setattr(self, "recipient", raw_recipients[0])

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.DM

    @property
    def shard_id(self) -> typing.Literal[0]:
        """Return the shard ID for the shard."""
        return 0

    @typing.override
    def __str__(self) -> str:
        return f"{self.__class__.__name__} with: {self.recipient}"


class _GroupDMNick(msgspec.Struct, frozen=True, kw_only=True):
    id: snowflakes.Snowflake
    nick: str


class GroupDMChannel(PrivateChannel, frozen=True, kw_only=True, tag_field="type", tag=3):
    """Represents a group direct message channel."""

    owner_id: snowflakes.Snowflake
    """The ID of the owner of the group."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """The CDN hash of the icon of the group, if an icon is set."""

    nicknames: typing.Mapping[snowflakes.Snowflake, str] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of set nicknames within this group DM to user IDs."""

    nicks: typing.Sequence[_GroupDMNick] = ()
    """Wire `nicks` list coerced into `nicknames`."""

    recipients: serde.IdMap[users.User] = msgspec.field(default_factory=serde.empty_dict)
    """The recipients of the group DM."""

    application_id: snowflakes.Snowflake | None = None
    """The ID of the application that created the group DM, if any."""

    is_managed: bool = msgspec.field(name="managed", default=False)
    """Whether the group DM is managed by an application via the `gdm.join` OAuth2 scope."""

    def __post_init__(self) -> None:
        if not self.nicknames and self.nicks:
            msgspec.structs.force_setattr(self, "nicknames", {entry.id: entry.nick for entry in self.nicks})

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GROUP_DM

    @typing.override
    def __str__(self) -> str:
        if self.name is None:
            return f"{self.__class__.__name__} with: {', '.join(str(user) for user in self.recipients.values())}"
        return self.name

    def make_icon_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the icon URL for this group, if set."""
        if self.icon_hash is None:
            return None

        return routes.CDN_CHANNEL_ICON.compile_to_file(
            urls.CDN_URL, channel_id=self.id, hash=self.icon_hash, size=size, file_format=file_format, lossless=lossless
        )


class GuildChannel(PartialChannel, frozen=True, kw_only=True):
    """The base for anything that is a guild channel."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild the channel belongs to."""

    application_id: snowflakes.Snowflake | None = None
    """The ID of the application associated with this channel, if any."""

    parent_id: snowflakes.Snowflake | None = None
    """The ID of the parent channel or category the channel belongs to."""


class PermissibleGuildChannel(GuildChannel, frozen=True, kw_only=True):
    """Base class for all guild channels which have permission overwrites."""

    position: int = 0
    """The sorting position of the channel."""

    is_nsfw: bool = msgspec.field(name="nsfw", default=False)
    """Whether the channel is marked as NSFW."""

    permission_overwrites: serde.IdMap[PermissionOverwrite] = msgspec.field(default_factory=serde.empty_dict)
    """The permission overwrites for the channel."""

    flags: ChannelFlag = ChannelFlag.NONE
    """The channel flags for this channel."""


class GuildCategory(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=4):
    """Represents a guild category channel."""

    parent_id: None = None
    """Always `None` for categories."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_CATEGORY


class GuildTextChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=0):
    """Represents a guild text channel."""

    topic: str | None = None
    """The topic of the channel."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""

    rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The slowmode delay between messages in this channel."""

    last_pin_timestamp: datetime.datetime | None = None
    """The timestamp of the last-pinned message."""

    default_auto_archive_duration: serde.MinutesDelta = datetime.timedelta(minutes=1440)
    """The auto archive duration Discord's client defaults to for threads in this channel."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_TEXT


class GuildNewsChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=5):
    """Represents an announcement/news channel."""

    topic: str | None = None
    """The topic of the channel."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""

    last_pin_timestamp: datetime.datetime | None = None
    """The timestamp of the last-pinned message."""

    default_auto_archive_duration: serde.MinutesDelta = datetime.timedelta(minutes=1440)
    """The auto archive duration Discord's client defaults to for threads in this channel."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_NEWS


class GuildVoiceChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=2):
    """Represents a voice channel."""

    bitrate: int = 64_000
    """The bitrate for the voice channel (in bits per second)."""

    region: str | None = msgspec.field(name="rtc_region", default=None)
    """ID of the voice region for this voice channel, or `None` for auto."""

    user_limit: int = 0
    """The user limit for the voice channel (`0` means unlimited)."""

    video_quality_mode: VideoQualityMode = VideoQualityMode.AUTO
    """The video quality mode for this channel."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_VOICE


class GuildStageChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=13):
    """Represents a stage channel."""

    bitrate: int = 64_000
    """The bitrate for the stage channel (in bits per second)."""

    region: str | None = msgspec.field(name="rtc_region", default=None)
    """ID of the voice region for this stage channel, or `None` for auto."""

    user_limit: int = 0
    """The user limit for the stage channel (`0` means unlimited)."""

    video_quality_mode: VideoQualityMode = VideoQualityMode.AUTO
    """The video quality mode for this channel."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_STAGE


@typing.final
class ForumSortOrderType(int, enums.Enum):
    """The sort order for forum channels."""

    LATEST_ACTIVITY = 0
    CREATION_DATE = 1


@typing.final
class ForumLayoutType(int, enums.Enum):
    """The layout type for forum channels."""

    NOT_SET = 0
    LIST_VIEW = 1
    GALLERY_VIEW = 2


class ForumTag(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a forum tag."""

    id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the tag (`0` when creating a new tag)."""

    name: str
    """The name of the tag."""

    moderated: bool = False
    """Whether this tag can only be applied by moderators."""

    if typing.TYPE_CHECKING:
        emoji: str | int | emojis.Emoji | None = None
    else:
        emoji: typing.Any = None

    raw_emoji_id: snowflakes.Snowflake | None = msgspec.field(name="emoji_id", default=None)
    """Wire `emoji_id` field from Discord."""

    raw_emoji_name: str | None = msgspec.field(name="emoji_name", default=None)
    """Wire `emoji_name` field from Discord."""

    def __post_init__(self) -> None:
        if not isinstance(self.id, snowflakes.Snowflake):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "id", snowflakes.Snowflake(self.id))
        if self.emoji is None:
            if self.raw_emoji_id is not None:
                msgspec.structs.force_setattr(self, "emoji", self.raw_emoji_id)
            elif self.raw_emoji_name is not None:
                msgspec.structs.force_setattr(self, "emoji", emojis.UnicodeEmoji(self.raw_emoji_name))

    @property
    def unicode_emoji(self) -> emojis.UnicodeEmoji | None:
        """Unicode emoji of this tag, if set."""
        if isinstance(self.emoji, str):
            return emojis.UnicodeEmoji(self.emoji)
        return None

    @property
    def emoji_id(self) -> snowflakes.Snowflake | None:
        """ID of the custom emoji of this tag, if set."""
        if isinstance(self.emoji, (int, emojis.CustomEmoji)):
            return snowflakes.Snowflake(self.emoji)
        return None


class _DefaultReactionEmoji(msgspec.Struct, frozen=True, kw_only=True):
    emoji_id: snowflakes.Snowflake | None = None
    emoji_name: str | None = None


class GuildForumChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=15):
    """Represents a guild forum channel."""

    topic: str | None = None
    """The guidelines for the channel."""

    last_thread_id: snowflakes.Snowflake | None = msgspec.field(name="last_message_id", default=None)
    """The ID of the last thread created in this channel."""

    rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The delay between creating threads in this channel."""

    default_thread_rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The default slowmode delay in created threads."""

    default_auto_archive_duration: serde.MinutesDelta = datetime.timedelta(minutes=1440)
    """The auto archive duration Discord's client defaults to for threads in this channel."""

    available_tags: typing.Sequence[ForumTag] = ()
    """The available tags to select from when creating a thread."""

    if typing.TYPE_CHECKING:
        default_sort_order: ForumSortOrderType = ForumSortOrderType.LATEST_ACTIVITY
        default_layout: ForumLayoutType = ForumLayoutType.NOT_SET
    else:
        default_sort_order: ForumSortOrderType | None = ForumSortOrderType.LATEST_ACTIVITY
        default_layout: ForumLayoutType | None = msgspec.field(
            name="default_forum_layout", default=ForumLayoutType.NOT_SET
        )

    default_reaction_emoji_id: snowflakes.Snowflake | None = None
    """The ID of the default reaction emoji."""

    default_reaction_emoji_name: emojis.UnicodeEmoji | None = None
    """Unicode emoji of the default reaction, if set."""

    default_reaction_emoji: _DefaultReactionEmoji | None = None
    """Wire `default_reaction_emoji` object coerced into `default_reaction_emoji_id`/`_name`."""

    def __post_init__(self) -> None:
        if getattr(self, "default_sort_order", None) is None:
            msgspec.structs.force_setattr(self, "default_sort_order", ForumSortOrderType.LATEST_ACTIVITY)
        if getattr(self, "default_layout", None) is None:
            msgspec.structs.force_setattr(self, "default_layout", ForumLayoutType.NOT_SET)
        if self.default_reaction_emoji is not None:
            if self.default_reaction_emoji_id is None and self.default_reaction_emoji.emoji_id is not None:
                msgspec.structs.force_setattr(self, "default_reaction_emoji_id", self.default_reaction_emoji.emoji_id)
            if self.default_reaction_emoji_name is None and self.default_reaction_emoji.emoji_name is not None:
                msgspec.structs.force_setattr(
                    self, "default_reaction_emoji_name", emojis.UnicodeEmoji(self.default_reaction_emoji.emoji_name)
                )

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_FORUM


class GuildMediaChannel(PermissibleGuildChannel, frozen=True, kw_only=True, tag_field="type", tag=16):
    """Represents a guild media channel."""

    topic: str | None = None
    """The guidelines for the channel."""

    last_thread_id: snowflakes.Snowflake | None = msgspec.field(name="last_message_id", default=None)
    """The ID of the last thread created in this channel."""

    rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The delay between creating threads in this channel."""

    default_thread_rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The default slowmode delay in created threads."""

    default_auto_archive_duration: serde.MinutesDelta = datetime.timedelta(minutes=1440)
    """The auto archive duration Discord's client defaults to for threads in this channel."""

    available_tags: typing.Sequence[ForumTag] = ()
    """The available tags to select from when creating a thread."""

    if typing.TYPE_CHECKING:
        default_sort_order: ForumSortOrderType = ForumSortOrderType.LATEST_ACTIVITY
        default_layout: ForumLayoutType = ForumLayoutType.NOT_SET
    else:
        default_sort_order: ForumSortOrderType | None = ForumSortOrderType.LATEST_ACTIVITY
        default_layout: ForumLayoutType | None = msgspec.field(
            name="default_forum_layout", default=ForumLayoutType.NOT_SET
        )

    default_reaction_emoji_id: snowflakes.Snowflake | None = None
    """The ID of the default reaction emoji."""

    default_reaction_emoji_name: emojis.UnicodeEmoji | None = None
    """Unicode emoji of the default reaction, if set."""

    default_reaction_emoji: _DefaultReactionEmoji | None = None
    """Wire `default_reaction_emoji` object coerced into `default_reaction_emoji_id`/`_name`."""

    def __post_init__(self) -> None:
        if getattr(self, "default_sort_order", None) is None:
            msgspec.structs.force_setattr(self, "default_sort_order", ForumSortOrderType.LATEST_ACTIVITY)
        if getattr(self, "default_layout", None) is None:
            msgspec.structs.force_setattr(self, "default_layout", ForumLayoutType.NOT_SET)
        if self.default_reaction_emoji is not None:
            if self.default_reaction_emoji_id is None and self.default_reaction_emoji.emoji_id is not None:
                msgspec.structs.force_setattr(self, "default_reaction_emoji_id", self.default_reaction_emoji.emoji_id)
            if self.default_reaction_emoji_name is None and self.default_reaction_emoji.emoji_name is not None:
                msgspec.structs.force_setattr(
                    self, "default_reaction_emoji_name", emojis.UnicodeEmoji(self.default_reaction_emoji.emoji_name)
                )

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_MEDIA


WebhookChannelT = GuildTextChannel | GuildNewsChannel
WebhookChannelTypes: tuple[type[GuildTextChannel], type[GuildNewsChannel]] = (GuildTextChannel, GuildNewsChannel)


class ThreadMember(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a thread's member."""

    thread_id: snowflakes.Snowflake = msgspec.field(name="id", default=snowflakes.Snowflake(0))
    """ID of the thread this member is in."""

    user_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The member's user ID."""

    joined_at: datetime.datetime = msgspec.field(name="join_timestamp")
    """When the user joined the relevant thread."""

    flags: int = 0
    """Bitfield flag of the user's settings for the thread."""

    member: guilds.Member | None = None
    """The guild member object for this thread member, if included in the payload."""


class ThreadMetadata(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a thread's metadata."""

    is_archived: bool = msgspec.field(name="archived", default=False)
    """Whether the thread is archived."""

    is_invitable: bool = msgspec.field(name="invitable", default=True)
    """Whether the thread is invitable by non-moderators."""

    auto_archive_duration: serde.MinutesDelta = datetime.timedelta(minutes=1440)
    """How long the thread will be left inactive before being automatically archived."""

    archive_timestamp: datetime.datetime
    """When the thread's archived state was last changed."""

    is_locked: bool = msgspec.field(name="locked", default=False)
    """Whether the thread is locked."""

    created_at: datetime.datetime | None = msgspec.field(name="create_timestamp", default=None)
    """When the thread was created."""


class GuildThreadChannel(GuildChannel, frozen=True, kw_only=True):
    """Base class for all guild thread channels."""

    parent_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """ID of this thread's textable parent channel."""

    owner_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """ID of the user who created this thread."""

    last_message_id: snowflakes.Snowflake | None = None
    """The ID of the last message sent in this channel."""

    last_pin_timestamp: datetime.datetime | None = None
    """The timestamp of the last-pinned message."""

    rate_limit_per_user: serde.SecondsDelta = datetime.timedelta(seconds=0)
    """The slowmode delay between messages in this thread."""

    approximate_message_count: int = msgspec.field(name="message_count", default=0)
    """Approximate number of messages in the thread channel."""

    approximate_member_count: int = msgspec.field(name="member_count", default=0)
    """Approximate count of members in the thread channel."""

    member: ThreadMember | None = None
    """Thread member object for the current user, if they are in the thread."""

    metadata: ThreadMetadata = msgspec.field(name="thread_metadata")
    """This thread's metadata."""

    def __post_init__(self) -> None:
        if self.member is not None and self.member.thread_id == 0:
            msgspec.structs.force_setattr(self, "member", msgspec.structs.replace(self.member, thread_id=self.id))

    @property
    def is_archived(self) -> bool:
        """Whether the thread is archived."""
        return self.metadata.is_archived

    @property
    def auto_archive_duration(self) -> datetime.timedelta:
        """How long the thread will be left inactive before being automatically archived."""
        return self.metadata.auto_archive_duration

    @property
    def archive_timestamp(self) -> datetime.datetime:
        """When the thread's archived state was last changed."""
        return self.metadata.archive_timestamp

    @property
    def is_locked(self) -> bool:
        """Whether the thread is locked."""
        return self.metadata.is_locked

    @property
    def thread_created_at(self) -> datetime.datetime | None:
        """When the thread was created."""
        return self.metadata.created_at


class GuildNewsThread(GuildThreadChannel, frozen=True, kw_only=True, tag_field="type", tag=10):
    """Represents a guild news channel public thread."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_NEWS_THREAD


class GuildPublicThread(GuildThreadChannel, frozen=True, kw_only=True, tag_field="type", tag=11):
    """Represents a non-news guild channel public thread."""

    applied_tag_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="applied_tags", default=())
    """The IDs of the applied tags on this thread."""

    flags: ChannelFlag = ChannelFlag.NONE
    """The channel flags for this thread."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_PUBLIC_THREAD


class GuildPrivateThread(GuildThreadChannel, frozen=True, kw_only=True, tag_field="type", tag=12):
    """Represents a guild private thread."""

    @property
    @typing.override
    def type(self) -> ChannelType:
        return ChannelType.GUILD_PRIVATE_THREAD

    @property
    def is_invitable(self) -> bool:
        """Whether the thread is invitable by non-moderators."""
        return self.metadata.is_invitable


ConcreteThreadChannel = GuildNewsThread | GuildPublicThread | GuildPrivateThread
ConcretePermissibleGuildChannel = (
    GuildCategory
    | GuildTextChannel
    | GuildNewsChannel
    | GuildVoiceChannel
    | GuildStageChannel
    | GuildForumChannel
    | GuildMediaChannel
)
ConcreteGuildChannel = ConcretePermissibleGuildChannel | ConcreteThreadChannel
ConcreteDMChannel = DMChannel | GroupDMChannel
ConcreteChannel = ConcreteDMChannel | ConcreteGuildChannel

TextableChannel = (
    DMChannel
    | GuildTextChannel
    | GuildNewsChannel
    | GuildVoiceChannel
    | GuildStageChannel
    | GuildNewsThread
    | GuildPublicThread
    | GuildPrivateThread
)
TextableGuildChannel = (
    GuildTextChannel
    | GuildNewsChannel
    | GuildVoiceChannel
    | GuildStageChannel
    | GuildNewsThread
    | GuildPublicThread
    | GuildPrivateThread
)
