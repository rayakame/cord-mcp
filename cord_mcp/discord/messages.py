"""Entities that are used to describe messages on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Attachment",
    "AttachmentFlag",
    "BaseThemeType",
    "CommandInteractionMetadata",
    "ComponentInteractionMetadata",
    "ConcreteInteractionMetadata",
    "InteractionType",
    "Message",
    "MessageActivity",
    "MessageActivityType",
    "MessageApplication",
    "MessageFlag",
    "MessageReference",
    "MessageReferenceType",
    "MessageSearchAuthorType",
    "MessageSearchEmbedType",
    "MessageSearchHasType",
    "MessageSearchResult",
    "MessageSearchSortMode",
    "MessageSearchSortOrder",
    "MessageSnapshot",
    "MessageType",
    "ModalInteractionMetadata",
    "PartialInteractionMetadata",
    "PartialMessage",
    "PinnedMessage",
    "Reaction",
    "ReactionCountDetails",
    "ReactionType",
    "SharedClientTheme",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import (
    applications,
    channels,
    colors,
    emojis,
    files,
    guilds,
    polls,
    serde,
    snowflakes,
    urls,
    users,
)
from cord_mcp.discord import components as components_
from cord_mcp.discord import embeds as embeds_
from cord_mcp.discord import stickers as stickers_
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import colours


@typing.final
class MessageType(int, enums.Enum):
    """The type of a message."""

    DEFAULT = 0
    RECIPIENT_ADD = 1
    RECIPIENT_REMOVE = 2
    CALL = 3
    CHANNEL_NAME_CHANGE = 4
    CHANNEL_ICON_CHANGE = 5
    CHANNEL_PINNED_MESSAGE = 6
    GUILD_MEMBER_JOIN = 7
    USER_PREMIUM_GUILD_SUBSCRIPTION = 8
    USER_PREMIUM_GUILD_SUBSCRIPTION_TIER_1 = 9
    USER_PREMIUM_GUILD_SUBSCRIPTION_TIER_2 = 10
    USER_PREMIUM_GUILD_SUBSCRIPTION_TIER_3 = 11
    CHANNEL_FOLLOW_ADD = 12
    GUILD_DISCOVERY_DISQUALIFIED = 14
    GUILD_DISCOVERY_REQUALIFIED = 15
    GUILD_DISCOVERY_GRACE_PERIOD_INITIAL_WARNING = 16
    GUILD_DISCOVERY_GRACE_PERIOD_FINAL_WARNING = 17
    THREAD_CREATED = 18
    REPLY = 19
    CHAT_INPUT = 20
    THREAD_STARTER_MESSAGE = 21
    GUILD_INVITE_REMINDER = 22
    CONTEXT_MENU_COMMAND = 23
    AUTO_MODERATION_ACTION = 24
    ROLE_SUBSCRIPTION_PURCHASE = 25
    INTERACTION_PREMIUM_UPSELL = 26
    STAGE_START = 27
    STAGE_END = 28
    STAGE_SPEAKER = 29
    STAGE_TOPIC = 31
    GUILD_APPLICATION_PREMIUM_SUBSCRIPTION = 32
    GUILD_INCIDENT_ALERT_MODE_ENABLED = 36
    GUILD_INCIDENT_ALERT_MODE_DISABLED = 37
    GUILD_INCIDENT_REPORT_RAID = 38
    GUILD_INCIDENT_REPORT_FALSE_ALARM = 39
    PURCHASE_NOTIFICATION = 44
    POLL_RESULT = 46


@typing.final
class MessageReferenceType(int, enums.Enum):
    """The type of a `MessageReference`."""

    DEFAULT = 0
    FORWARD = 1


@typing.final
class MessageFlag(enums.Flag):
    """Additional flags for message options."""

    NONE = 0
    CROSSPOSTED = 1 << 0
    IS_CROSSPOST = 1 << 1
    SUPPRESS_EMBEDS = 1 << 2
    SOURCE_MESSAGE_DELETED = 1 << 3
    URGENT = 1 << 4
    HAS_THREAD = 1 << 5
    EPHEMERAL = 1 << 6
    LOADING = 1 << 7
    FAILED_TO_MENTION_SOME_ROLES_IN_THREAD = 1 << 8
    SUPPRESS_NOTIFICATIONS = 1 << 12
    IS_VOICE_MESSAGE = 1 << 13
    HAS_SNAPSHOT = 1 << 14
    IS_COMPONENTS_V2 = 1 << 15


@typing.final
class MessageActivityType(int, enums.Enum):
    """The type of a rich presence message activity."""

    NONE = 0
    JOIN = 1
    SPECTATE = 2
    LISTEN = 3
    JOIN_REQUEST = 5
    STREAM_REQUEST = 6


@typing.final
class AttachmentFlag(enums.Flag):
    """Additional flags for attachments."""

    NONE = 0
    IS_CLIP = 1 << 0
    IS_THUMBNAIL = 1 << 1
    IS_REMIX = 1 << 2
    IS_SPOILER = 1 << 3
    CONTAINS_EXPLICIT_CONTENT = 1 << 4
    IS_ANIMATED = 1 << 5
    CONTAINS_GORE_CONTENT = 1 << 6
    CONTAINS_SELF_HARM_CONTENT = 1 << 7


class Attachment(snowflakes.Unique, files.WebResource, frozen=True, kw_only=True):
    """Represents a file attached to a message."""

    url: str
    """The source URL of file."""

    filename: str
    """The filename of the file."""

    title: str | None = None
    """The title of the file."""

    description: str | None = None
    """The description of the file."""

    media_type: str | None = msgspec.field(name="content_type", default=None)
    """The media type of the file."""

    size: int = 0
    """The size of the file in bytes."""

    proxy_url: str = ""
    """The proxied URL of file."""

    height: int | None = None
    """The height of the image (if the file is an image)."""

    width: int | None = None
    """The width of the image (if the file is an image)."""

    is_ephemeral: bool = msgspec.field(name="ephemeral", default=False)
    """Whether this attachment is ephemeral."""

    duration: float | None = msgspec.field(name="duration_secs", default=None)
    """The duration (in seconds) of the voice message."""

    waveform: str | None = None
    """A base64 encoded representation of the sampled waveform for the voice message."""

    placeholder: str | None = None
    """A thumbhash placeholder of the attachment, if it is an image or video."""

    placeholder_version: int | None = None
    """The version of the placeholder, if present."""

    flags: AttachmentFlag = AttachmentFlag.NONE
    """The flags of this attachment."""

    @typing.override
    def __str__(self) -> str:
        return self.filename


@typing.final
class ReactionType(int, enums.Enum):
    """The type of a reaction."""

    NORMAL = 0
    BURST = 1


class ReactionCountDetails(msgspec.Struct, frozen=True, kw_only=True):
    """A breakdown of a reaction's count per reaction type."""

    burst: int = 0
    """The number of super reactions."""

    normal: int = 0
    """The number of normal reactions."""


class Reaction(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a reaction in a message."""

    count: int
    """The total number of times the emoji has been used to react."""

    if typing.TYPE_CHECKING:
        count_details: ReactionCountDetails = msgspec.field(default_factory=ReactionCountDetails)
    else:
        count_details: ReactionCountDetails | None = None
    """A breakdown of the reaction count per reaction type."""

    if typing.TYPE_CHECKING:
        emoji: emojis.UnicodeEmoji | emojis.CustomEmoji
    else:
        emoji: emojis.Emoji
    """The emoji used to react."""

    is_me: bool = msgspec.field(name="me", default=False)
    """Whether the current user reacted using this emoji."""

    is_me_burst: bool = msgspec.field(name="me_burst", default=False)
    """Whether the current user super-reacted using this emoji."""

    burst_colors: typing.Sequence[colors.Color] = ()
    """The colours used for the super reaction animation."""

    def __post_init__(self) -> None:
        if getattr(self, "count_details", None) is None:
            msgspec.structs.force_setattr(self, "count_details", ReactionCountDetails(burst=0, normal=self.count))

    @property
    def burst_colours(self) -> typing.Sequence[colours.Colour]:
        """Alias for the `burst_colors` field."""
        return self.burst_colors

    @typing.override
    def __str__(self) -> str:
        return str(self.emoji)

    @typing.override
    def __hash__(self) -> int:
        return hash(self.emoji)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Reaction):
            return self.emoji == other.emoji
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class MessageActivity(msgspec.Struct, frozen=True, kw_only=True):
    """Represents the activity of a rich presence-enabled message."""

    type: MessageActivityType
    """The type of message activity."""

    party_id: str | None = None
    """The party ID of the message activity."""


@typing.final
class BaseThemeType(int, enums.Enum):
    """The mode of a shared client theme."""

    UNSET = 0
    DARK = 1
    LIGHT = 2
    DARKER = 3
    MIDNIGHT = 4


class SharedClientTheme(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a custom client theme shared through a message."""

    colors: typing.Sequence[colors.Color]
    """The colors of the theme, up to 5."""

    gradient_angle: int
    """The direction of the theme's colors in degrees, up to 360."""

    base_mix: int
    """The intensity of the theme's colors, up to 100."""

    base_theme: BaseThemeType | None = None
    """The mode of the theme, if set."""


class MessageReference(msgspec.Struct, frozen=True, kw_only=True):
    """Represents information about a referenced message."""

    type: MessageReferenceType = MessageReferenceType.DEFAULT
    """The type of the reference."""

    id: snowflakes.Snowflake | None = msgspec.field(name="message_id", default=None)
    """The ID of the original message, if applicable."""

    channel_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the channel that the original message originated from."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild that the message originated from, if any."""

    @property
    def message_link(self) -> str | None:
        """Generate a jump link to the referenced message."""
        if self.id is None:
            return None

        guild_id_str = "@me" if self.guild_id is None else self.guild_id
        return f"{urls.BASE_URL}/channels/{guild_id_str}/{self.channel_id}/{self.id}"

    @property
    def channel_link(self) -> str:
        """Generate a jump link to the channel the referenced message was sent in."""
        guild_id_str = "@me" if self.guild_id is None else self.guild_id
        return f"{urls.BASE_URL}/channels/{guild_id_str}/{self.channel_id}"


class MessageApplication(guilds.PartialApplication, frozen=True, kw_only=True):
    """The representation of an application used in messages."""

    cover_image_hash: str | None = msgspec.field(name="cover_image", default=None)
    """The CDN's hash of this application's default rich presence invite cover image."""

    def make_cover_image_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the rich presence cover image URL for this application, if set."""
        if self.cover_image_hash is None:
            return None

        return routes.CDN_APPLICATION_COVER.compile_to_file(
            urls.CDN_URL,
            application_id=self.id,
            hash=self.cover_image_hash,
            size=size,
            file_format=file_format,
            lossless=lossless,
        )


class MessageSnapshot(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a forwarded message snapshot."""

    type: MessageType = MessageType.DEFAULT
    """The message type."""

    content: str | None = None
    """The content of the message."""

    embeds: typing.Sequence[embeds_.Embed] = ()
    """The message embeds."""

    attachments: typing.Sequence[Attachment] = ()
    """The message attachments."""

    timestamp: serde.UnsetOr[datetime.datetime] = msgspec.UNSET
    """The timestamp that the message was sent at."""

    edited_timestamp: datetime.datetime | None = None
    """The timestamp that the message was last edited at."""

    flags: serde.UnsetOr[MessageFlag] = msgspec.UNSET
    """The message flags."""

    stickers: typing.Sequence[stickers_.PartialSticker] = msgspec.field(name="sticker_items", default=())
    """The stickers sent with this message."""

    legacy_stickers: typing.Sequence[stickers_.PartialSticker] = msgspec.field(name="stickers", default=())
    """Legacy `stickers` wire field fallback."""

    user_mentions: serde.IdMap[users.User] = msgspec.field(name="mentions", default_factory=serde.empty_dict)
    """Users who were notified by their mention in the message."""

    role_mention_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="mention_roles", default=())
    """IDs of roles that were notified by their mention in the message."""

    components: typing.Sequence[components_.TopLevelComponentTypesT] = ()
    """Sequence of the components attached to this message."""

    def __post_init__(self) -> None:
        if self.content == "":
            msgspec.structs.force_setattr(self, "content", None)
        if not self.stickers and self.legacy_stickers:
            msgspec.structs.force_setattr(self, "stickers", self.legacy_stickers)

    @property
    def user_mentions_ids(self) -> typing.Sequence[snowflakes.Snowflake]:
        """IDs of the users who were notified by their mention in the message."""
        return list(self.user_mentions.keys())


class _WireMessageSnapshot(msgspec.Struct, frozen=True, kw_only=True):
    message: MessageSnapshot


@typing.final
class InteractionType(int, enums.Enum):
    """The type of an interaction."""

    APPLICATION_COMMAND = 2
    MESSAGE_COMPONENT = 3
    AUTOCOMPLETE = 4
    MODAL_SUBMIT = 5


class PartialInteractionMetadata(msgspec.Struct, frozen=True, kw_only=True):
    """Metadata about the interaction that produced a message."""

    interaction_id: snowflakes.Snowflake = msgspec.field(name="id")
    """The ID for this message interaction."""

    user: users.User
    """The user who triggered the interaction."""

    authorizing_integration_owners: typing.Mapping[applications.ApplicationIntegrationType, snowflakes.Snowflake] = (
        msgspec.field(default_factory=serde.empty_dict)
    )
    """Mapping of `ApplicationIntegrationType` to the related guild or user ID."""

    original_response_message_id: snowflakes.Snowflake | None = None
    """The ID of the original response message, if applicable."""

    @property
    def type(self) -> InteractionType:
        """The type of this message interaction."""
        raise NotImplementedError

    @typing.override
    def __hash__(self) -> int:
        return hash((self.interaction_id, self.original_response_message_id))


class CommandInteractionMetadata(PartialInteractionMetadata, frozen=True, kw_only=True, tag_field="type", tag=2):
    """The interaction metadata for a command-initiated message."""

    target_user: users.User | None = None
    """The user the command was run on, present only on user command interactions."""

    target_message_id: snowflakes.Snowflake | None = None
    """The ID of the message the command was run on, present only on message command interactions."""

    @property
    @typing.override
    def type(self) -> InteractionType:
        return InteractionType.APPLICATION_COMMAND


class ComponentInteractionMetadata(PartialInteractionMetadata, frozen=True, kw_only=True, tag_field="type", tag=3):
    """The interaction metadata for a component-initiated message."""

    interacted_message_id: snowflakes.Snowflake
    """The ID of the message that contained the interactive component."""

    @property
    @typing.override
    def type(self) -> InteractionType:
        return InteractionType.MESSAGE_COMPONENT

    @typing.override
    def __hash__(self) -> int:
        return hash(self.interaction_id)


class ModalInteractionMetadata(PartialInteractionMetadata, frozen=True, kw_only=True, tag_field="type", tag=5):
    """The interaction metadata for a modal-initiated message."""

    if typing.TYPE_CHECKING:
        triggering_interaction_metadata: PartialInteractionMetadata
    else:
        triggering_interaction_metadata: CommandInteractionMetadata | ComponentInteractionMetadata
    """The metadata for the interaction that was used to open the modal."""

    @property
    @typing.override
    def type(self) -> InteractionType:
        return InteractionType.MODAL_SUBMIT

    @typing.override
    def __hash__(self) -> int:
        return hash(self.interaction_id)


ConcreteInteractionMetadata = CommandInteractionMetadata | ComponentInteractionMetadata | ModalInteractionMetadata


class PartialMessage(snowflakes.Unique, frozen=True, kw_only=True):
    """A message representation containing partially populated information (e.g. `MESSAGE_UPDATE`)."""

    channel_id: snowflakes.Snowflake
    """The ID of the channel that the message was sent in."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild that the message was sent in, or `None` for DMs / REST."""

    author: serde.UnsetOr[users.User] = msgspec.UNSET
    """The author of this message."""

    member: serde.UnsetNoneOr[guilds.Member] = msgspec.UNSET
    """The guild member for the author who created the message."""

    content: serde.UnsetNoneOr[str] = msgspec.UNSET
    """The content of the message."""

    timestamp: serde.UnsetOr[datetime.datetime] = msgspec.UNSET
    """The timestamp that the message was sent at."""

    edited_timestamp: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET
    """The timestamp that the message was last edited at."""

    is_tts: serde.UnsetOr[bool] = msgspec.field(name="tts", default=msgspec.UNSET)
    """Whether the message is a TTS message."""

    user_mentions: serde.UnsetOr[serde.IdMap[users.User]] = msgspec.field(name="mentions", default=msgspec.UNSET)
    """Users who were notified by their mention in the message."""

    role_mention_ids: serde.UnsetOr[typing.Sequence[snowflakes.Snowflake]] = msgspec.field(
        name="mention_roles", default=msgspec.UNSET
    )
    """IDs of roles that were notified by their mention in the message."""

    if typing.TYPE_CHECKING:
        channel_mentions: serde.UnsetOr[typing.Mapping[snowflakes.Snowflake, channels.PartialChannel]] = msgspec.field(
            name="mention_channels", default=msgspec.UNSET
        )
    else:
        channel_mentions: serde.UnsetOr[serde.IdMap[channels.RawPartialChannel]] = msgspec.field(
            name="mention_channels", default=msgspec.UNSET
        )
    """Channel mentions that reference channels in the target crosspost's guild."""

    mentions_everyone: serde.UnsetOr[bool] = msgspec.field(name="mention_everyone", default=msgspec.UNSET)
    """Whether the message notifies using `@everyone` or `@here`."""

    attachments: serde.UnsetOr[typing.Sequence[Attachment]] = msgspec.UNSET
    """The message attachments."""

    embeds: serde.UnsetOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET
    """The message embeds."""

    poll: serde.UnsetNoneOr[polls.Poll] = msgspec.UNSET
    """The message poll."""

    shared_client_theme: serde.UnsetNoneOr[SharedClientTheme] = msgspec.UNSET
    """The custom client theme shared through the message."""

    reactions: serde.UnsetOr[typing.Sequence[Reaction]] = msgspec.UNSET
    """The message reactions."""

    is_pinned: serde.UnsetOr[bool] = msgspec.field(name="pinned", default=msgspec.UNSET)
    """Whether the message is pinned."""

    webhook_id: serde.UnsetNoneOr[snowflakes.Snowflake] = msgspec.UNSET
    """If the message was generated by a webhook, the webhook's ID."""

    type: serde.UnsetOr[MessageType] = msgspec.UNSET
    """The message type."""

    activity: serde.UnsetNoneOr[MessageActivity] = msgspec.UNSET
    """The message activity, if any."""

    application: serde.UnsetNoneOr[MessageApplication] = msgspec.UNSET
    """The message application, if any."""

    message_reference: serde.UnsetNoneOr[MessageReference] = msgspec.UNSET
    """The message reference data."""

    flags: serde.UnsetOr[MessageFlag] = msgspec.UNSET
    """The message flags."""

    stickers: serde.UnsetOr[typing.Sequence[stickers_.PartialSticker]] = msgspec.field(
        name="sticker_items", default=msgspec.UNSET
    )
    """The stickers sent with this message."""

    legacy_stickers: serde.UnsetOr[typing.Sequence[stickers_.PartialSticker]] = msgspec.field(
        name="stickers", default=msgspec.UNSET
    )
    """Legacy `stickers` wire field fallback."""

    if typing.TYPE_CHECKING:
        nonce: serde.UnsetNoneOr[str] = msgspec.UNSET
    else:
        nonce: serde.UnsetNoneOr[str | int] = msgspec.UNSET
    """The message nonce."""

    referenced_message: serde.UnsetNoneOr[PartialMessage] = msgspec.UNSET
    """The message that was replied to."""

    if typing.TYPE_CHECKING:
        message_snapshots: serde.UnsetOr[typing.Sequence[MessageSnapshot]] = msgspec.UNSET
    else:
        message_snapshots: serde.UnsetOr[tuple[_WireMessageSnapshot, ...]] = msgspec.UNSET
    """The partial message snapshots associated with a forwarded `message_reference`."""

    application_id: serde.UnsetNoneOr[snowflakes.Snowflake] = msgspec.UNSET
    """ID of the application this message was sent by."""

    components: serde.UnsetOr[typing.Sequence[components_.TopLevelComponentTypesT]] = msgspec.UNSET
    """Sequence of the components attached to this message."""

    if typing.TYPE_CHECKING:
        interaction_metadata: serde.UnsetNoneOr[PartialInteractionMetadata] = msgspec.UNSET
    else:
        interaction_metadata: serde.UnsetNoneOr[ConcreteInteractionMetadata] = msgspec.UNSET
    """Sent if the message is sent as a result of an interaction."""

    def __post_init__(self) -> None:
        if self.content == "":
            msgspec.structs.force_setattr(self, "content", None)
        if self.stickers is msgspec.UNSET and self.legacy_stickers is not msgspec.UNSET:
            msgspec.structs.force_setattr(self, "stickers", self.legacy_stickers)
        if isinstance(self.nonce, int):
            msgspec.structs.force_setattr(self, "nonce", str(self.nonce))
        if self.message_snapshots is not msgspec.UNSET and self.message_snapshots:
            raw_snaps: typing.Sequence[typing.Any] = self.message_snapshots
            if isinstance(raw_snaps[0], _WireMessageSnapshot):
                msgspec.structs.force_setattr(
                    self,
                    "message_snapshots",
                    tuple(s.message for s in typing.cast("typing.Sequence[_WireMessageSnapshot]", raw_snaps)),
                )
        if self.guild_id is None and self.member is msgspec.UNSET:
            msgspec.structs.force_setattr(self, "member", None)
        elif type(self.member) is guilds.Member:
            hydrated = self.member
            target_guild_id = self.guild_id or hydrated.guild_id
            hydrated_user: users.User | None = getattr(hydrated, "user", None)
            target_user = (
                hydrated_user
                if hydrated_user is not None
                else (self.author if type(self.author) is users.User or type(self.author) is users.UserImpl else None)
            )
            if target_user is not None and (hydrated_user is None or hydrated.guild_id != target_guild_id):
                role_ids = (
                    (*hydrated.role_ids, target_guild_id)
                    if target_guild_id and target_guild_id not in hydrated.role_ids
                    else hydrated.role_ids
                )
                msgspec.structs.force_setattr(
                    self,
                    "member",
                    msgspec.structs.replace(hydrated, user=target_user, guild_id=target_guild_id, role_ids=role_ids),
                )

    @property
    def channel_mention_ids(self) -> serde.UnsetOr[typing.Sequence[snowflakes.Snowflake]]:
        """IDs of channels that reference channels in the target crosspost's guild."""
        if self.channel_mentions is msgspec.UNSET:
            return msgspec.UNSET
        return list(self.channel_mentions.keys())

    @property
    def user_mentions_ids(self) -> serde.UnsetOr[typing.Sequence[snowflakes.Snowflake]]:
        """IDs of the users who were notified by their mention in the message."""
        if self.user_mentions is msgspec.UNSET:
            return msgspec.UNSET
        return list(self.user_mentions.keys())

    def make_link(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild] | None) -> str:
        """Generate a jump link to this message."""
        guild_id_str = "@me" if guild is None else str(int(guild))
        return f"{urls.BASE_URL}/channels/{guild_id_str}/{self.channel_id}/{self.id}"


class Message(PartialMessage, frozen=True, kw_only=True):
    """Represents a message with all known details."""

    author: users.User  # pyright: ignore[reportGeneralTypeIssues]
    """The author of this message."""

    member: guilds.Member | None = None
    """The member properties for the message's author."""

    channel_type: channels.ChannelType | None = None
    """The type of the channel the message was sent in, if provided."""

    content: str | None = None
    """The content of the message."""

    timestamp: datetime.datetime  # pyright: ignore[reportGeneralTypeIssues]
    """The timestamp that the message was sent at."""

    edited_timestamp: datetime.datetime | None = None
    """The timestamp that the message was last edited at."""

    is_tts: bool = msgspec.field(name="tts", default=False)
    """Whether the message is a TTS message."""

    user_mentions: serde.IdMap[users.User] = msgspec.field(name="mentions", default_factory=serde.empty_dict)
    """Users who were notified by their mention in the message."""

    role_mention_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="mention_roles", default=())
    """IDs of roles that were notified by their mention in the message."""

    if typing.TYPE_CHECKING:
        channel_mentions: typing.Mapping[snowflakes.Snowflake, channels.PartialChannel] = msgspec.field(
            name="mention_channels", default_factory=serde.empty_dict
        )
    else:
        channel_mentions: serde.IdMap[channels.RawPartialChannel] = msgspec.field(
            name="mention_channels", default_factory=serde.empty_dict
        )
    """Channel mentions that reference channels in the target crosspost's guild."""

    mentions_everyone: bool = msgspec.field(name="mention_everyone", default=False)
    """Whether the message notifies using `@everyone` or `@here`."""

    attachments: typing.Sequence[Attachment] = ()
    """The message attachments."""

    embeds: typing.Sequence[embeds_.Embed] = ()
    """The message embeds."""

    poll: polls.Poll | None = None
    """The message poll."""

    shared_client_theme: SharedClientTheme | None = None
    """The custom client theme shared through the message."""

    reactions: typing.Sequence[Reaction] = ()
    """The message reactions."""

    is_pinned: bool = msgspec.field(name="pinned", default=False)
    """Whether the message is pinned."""

    webhook_id: snowflakes.Snowflake | None = None
    """If the message was generated by a webhook, the webhook's ID."""

    type: MessageType = MessageType.DEFAULT
    """The message type."""

    activity: MessageActivity | None = None
    """The message activity, if any."""

    application: MessageApplication | None = None
    """The message application, if any."""

    message_reference: MessageReference | None = None
    """The message reference data."""

    flags: MessageFlag = MessageFlag.NONE
    """The message flags."""

    stickers: typing.Sequence[stickers_.PartialSticker] = msgspec.field(name="sticker_items", default=())
    """The stickers sent with this message."""

    if typing.TYPE_CHECKING:
        nonce: str | None = None
    else:
        nonce: str | int | None = None
    """The message nonce."""

    referenced_message: PartialMessage | None = None
    """The message that was replied to."""

    if typing.TYPE_CHECKING:
        message_snapshots: typing.Sequence[MessageSnapshot] = ()
    else:
        message_snapshots: tuple[_WireMessageSnapshot, ...] = ()
    """The partial message snapshots associated with a forwarded `message_reference`."""

    application_id: snowflakes.Snowflake | None = None
    """ID of the application this message was sent by."""

    components: typing.Sequence[components_.TopLevelComponentTypesT] = ()
    """Sequence of the components attached to this message."""

    if typing.TYPE_CHECKING:
        interaction_metadata: PartialInteractionMetadata | None = None
    else:
        interaction_metadata: ConcreteInteractionMetadata | None = None
    """Sent if the message is sent as a result of an interaction."""

    if typing.TYPE_CHECKING:
        thread: channels.GuildThreadChannel | None = None
    else:
        thread: channels.ConcreteThreadChannel | None = None
    """The thread that was started from this message, if any."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.stickers and self.legacy_stickers is not msgspec.UNSET and self.legacy_stickers:
            msgspec.structs.force_setattr(self, "stickers", self.legacy_stickers)


class PinnedMessage(msgspec.Struct, frozen=True, kw_only=True):
    """The representation of a pinned message object."""

    pinned_at: datetime.datetime
    """The time at which the message was pinned."""

    message: Message
    """The pinned message."""


@typing.final
class MessageSearchAuthorType(str, enums.Enum):
    """The type of message author to filter a message search by."""

    USER = "user"
    BOT = "bot"
    WEBHOOK = "webhook"
    NOT_USER = "-user"
    NOT_BOT = "-bot"
    NOT_WEBHOOK = "-webhook"


@typing.final
class MessageSearchHasType(str, enums.Enum):
    """The type of content to filter a message search by."""

    IMAGE = "image"
    SOUND = "sound"
    VIDEO = "video"
    FILE = "file"
    STICKER = "sticker"
    EMBED = "embed"
    LINK = "link"
    POLL = "poll"
    SNAPSHOT = "snapshot"
    NOT_IMAGE = "-image"
    NOT_SOUND = "-sound"
    NOT_VIDEO = "-video"
    NOT_FILE = "-file"
    NOT_STICKER = "-sticker"
    NOT_EMBED = "-embed"
    NOT_LINK = "-link"
    NOT_POLL = "-poll"
    NOT_SNAPSHOT = "-snapshot"


@typing.final
class MessageSearchEmbedType(str, enums.Enum):
    """The type of embed to filter a message search by."""

    IMAGE = "image"
    VIDEO = "video"
    GIF = "gif"
    SOUND = "sound"
    ARTICLE = "article"


@typing.final
class MessageSearchSortMode(str, enums.Enum):
    """The sorting algorithm to use for a message search."""

    TIMESTAMP = "timestamp"
    RELEVANCE = "relevance"


@typing.final
class MessageSearchSortOrder(str, enums.Enum):
    """The direction to sort the messages of a message search in."""

    ASCENDING = "asc"
    DESCENDING = "desc"


class MessageSearchResult(msgspec.Struct, frozen=True, kw_only=True):
    """The result of a guild message search."""

    doing_deep_historical_index: bool = False
    """Whether the guild is undergoing a deep historical indexing operation."""

    documents_indexed: int | None = None
    """The number of documents indexed during the current index operation."""

    total_results: int = 0
    """The total number of results that match the query."""

    if typing.TYPE_CHECKING:
        messages: typing.Sequence[Message] = ()
        threads: typing.Sequence[channels.GuildThreadChannel] = ()
    else:
        messages: typing.Sequence[typing.Sequence[Message]] = ()
        threads: typing.Sequence[channels.ConcreteThreadChannel] = ()

    members: typing.Sequence[channels.ThreadMember] = ()
    """A thread member object for each returned thread the current user has joined."""

    def __post_init__(self) -> None:
        raw_groups: typing.Sequence[typing.Any] = self.messages
        if raw_groups and isinstance(raw_groups[0], (list, tuple)):
            msgspec.structs.force_setattr(
                self,
                "messages",
                tuple(
                    msg
                    for group in typing.cast("typing.Sequence[typing.Sequence[Message]]", raw_groups)
                    for msg in group
                ),
            )
