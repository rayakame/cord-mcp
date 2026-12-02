"""Entities that are used to describe guilds on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "BulkBanResponse",
    "GatewayGuild",
    "GatewayGuildPayload",
    "Guild",
    "GuildBan",
    "GuildExplicitContentFilterLevel",
    "GuildFeature",
    "GuildIncidents",
    "GuildMFALevel",
    "GuildMemberFlags",
    "GuildMessageNotificationsLevel",
    "GuildNSFWLevel",
    "GuildOnboarding",
    "GuildOnboardingMode",
    "GuildOnboardingPrompt",
    "GuildOnboardingPromptOption",
    "GuildOnboardingPromptType",
    "GuildPremiumTier",
    "GuildPreview",
    "GuildSystemChannelFlag",
    "GuildVerificationLevel",
    "GuildWidget",
    "GuildWidgetChannel",
    "GuildWidgetMember",
    "GuildWidgetSettings",
    "GuildWidgetStyle",
    "Integration",
    "IntegrationAccount",
    "IntegrationApplication",
    "IntegrationExpireBehaviour",
    "IntegrationType",
    "Member",
    "PartialApplication",
    "PartialGuild",
    "PartialIntegration",
    "PartialRole",
    "RESTGuild",
    "Role",
    "RoleTags",
    "WelcomeChannel",
    "WelcomeScreen",
    "deserialize_gateway_guild",
)

import datetime
import typing
import urllib.parse

import msgspec

from cord_mcp.discord import colors as colors_
from cord_mcp.discord import emojis as emojis_
from cord_mcp.discord import (
    files,
    locales,
    serde,
    snowflakes,
    urls,
    users,
)
from cord_mcp.discord import permissions as permissions_
from cord_mcp.discord import presences as presences_
from cord_mcp.discord import soundboard as soundboard_
from cord_mcp.discord import stickers as stickers_
from cord_mcp.discord.internal import enums, routes, time

if typing.TYPE_CHECKING:
    from cord_mcp.discord import colours as colours_
    from cord_mcp.discord.internal import data_binding


@typing.final
class GuildExplicitContentFilterLevel(int, enums.Enum):
    """Represents the explicit content filter setting for a guild."""

    DISABLED = 0
    MEMBERS_WITHOUT_ROLES = 1
    ALL_MEMBERS = 2


@typing.final
class GuildOnboardingMode(int, enums.Enum):
    """Defines the criteria used to satisfy Onboarding constraints that are required for enabling."""

    ONBOARDING_DEFAULT = 0
    ONBOARDING_ADVANCED = 1


@typing.final
class GuildOnboardingPromptType(int, enums.Enum):
    """Guild Onboarding Prompt Type."""

    MULTIPLE_CHOICE = 0
    DROPDOWN = 1


@typing.final
class GuildFeature(str, enums.Enum):
    """Features that a guild can provide."""

    ANIMATED_ICON = "ANIMATED_ICON"
    BANNER = "BANNER"
    COMMERCE = "COMMERCE"
    COMMUNITY = "COMMUNITY"
    DISCOVERABLE = "DISCOVERABLE"
    FEATURABLE = "FEATURABLE"
    INVITE_SPLASH = "INVITE_SPLASH"
    MORE_EMOJI = "MORE_EMOJI"
    MORE_SOUNDBOARD = "MORE_SOUNDBOARD"
    NEWS = "NEWS"
    PARTNERED = "PARTNERED"
    RELAY_ENABLED = "RELAY_ENABLED"
    SOUNDBOARD = "SOUNDBOARD"
    VANITY_URL = "VANITY_URL"
    VERIFIED = "VERIFIED"
    VIP_REGIONS = "VIP_REGIONS"
    WELCOME_SCREEN_ENABLED = "WELCOME_SCREEN_ENABLED"
    MEMBER_VERIFICATION_GATE_ENABLED = "MEMBER_VERIFICATION_GATE_ENABLED"
    PREVIEW_ENABLED = "PREVIEW_ENABLED"
    TICKETED_EVENTS_ENABLED = "TICKETED_EVENTS_ENABLED"
    MONETIZATION_ENABLED = "MONETIZATION_ENABLED"
    MORE_STICKERS = "MORE_STICKERS"
    CREATOR_MONETIZABLE = "CREATOR_MONETIZABLE_PROVISIONAL"
    CREATOR_STORE_PAGE = "CREATOR_STORE_PAGE"
    ROLE_SUBSCRIPTIONS_ENABLED = "ROLE_SUBSCRIPTIONS_ENABLED"
    ROLE_SUBSCRIPTIONS_AVAILABLE_FOR_PURCHASE = "ROLE_SUBSCRIPTIONS_AVAILABLE_FOR_PURCHASE"
    INVITES_DISABLED = "INVITES_DISABLED"
    RAID_ALERTS_DISABLED = "RAID_ALERTS_DISABLED"
    ENHANCED_ROLE_COLORS = "ENHANCED_ROLE_COLORS"
    PRUNE_REQUIRES_ADMIN = "PRUNE_REQUIRES_ADMIN"
    ANIMATED_BANNER = "ANIMATED_BANNER"
    AUTO_MODERATION = "AUTO_MODERATION"
    DEVELOPER_SUPPORT_SERVER = "DEVELOPER_SUPPORT_SERVER"
    GUESTS_ENABLED = "GUESTS_ENABLED"
    GUILD_TAGS = "GUILD_TAGS"
    ROLE_ICONS = "ROLE_ICONS"


@typing.final
class GuildMessageNotificationsLevel(int, enums.Enum):
    """Represents the default notification level for new messages in a guild."""

    ALL_MESSAGES = 0
    ONLY_MENTIONS = 1


@typing.final
class GuildMFALevel(int, enums.Enum):
    """Represents the multi-factor authorization requirement for a guild."""

    NONE = 0
    ELEVATED = 1


@typing.final
class GuildPremiumTier(int, enums.Enum):
    """Tier for Discord Nitro boosting in a guild."""

    NONE = 0
    TIER_1 = 1
    TIER_2 = 2
    TIER_3 = 3


@typing.final
class GuildSystemChannelFlag(enums.Flag):
    """Defines which features are suppressed in the system channel."""

    NONE = 0
    SUPPRESS_USER_JOIN = 1 << 0
    SUPPRESS_PREMIUM_SUBSCRIPTION = 1 << 1
    SUPPRESS_GUILD_REMINDER = 1 << 2
    SUPPRESS_USER_JOIN_REPLIES = 1 << 3


@typing.final
class GuildVerificationLevel(int, enums.Enum):
    """Represents the level of verification of a guild."""

    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    VERY_HIGH = 4


@typing.final
class GuildNSFWLevel(int, enums.Enum):
    """Represents the NSFW level of a guild."""

    DEFAULT = 0
    EXPLICIT = 1
    SAFE = 2
    AGE_RESTRICTED = 3


@typing.final
class GuildWidgetStyle(str, enums.Enum):
    """The style of a guild widget image."""

    SHIELD = "shield"
    BANNER_1 = "banner1"
    BANNER_2 = "banner2"
    BANNER_3 = "banner3"
    BANNER_4 = "banner4"


class GuildWidgetChannel(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a channel shown on a guild widget."""

    name: str
    """The name of the channel."""

    position: int = 0
    """The sorting position of the channel."""


class GuildWidgetMember(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an online member shown on a guild widget."""

    username: str
    """The username of the member."""

    status: presences_.Status
    """The current status of the member."""

    avatar_url: files.URL
    """The URL of the member's avatar."""


class GuildWidget(msgspec.Struct, frozen=True, kw_only=True):
    """Represents the public widget of a guild."""

    id: snowflakes.Snowflake
    """The ID of the guild."""

    name: str
    """The name of the guild."""

    instant_invite: str | None = None
    """The invite URL for the widget's invite channel, if one is set."""

    channels: typing.Sequence[GuildWidgetChannel] = ()
    """The voice and stage channels accessible by the `@everyone` role."""

    members: typing.Sequence[GuildWidgetMember] = ()
    """The online members of the guild, limited to 100."""

    presence_count: int = 0
    """The number of online members in the guild."""


class GuildWidgetSettings(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a guild widget settings object."""

    channel_id: snowflakes.Snowflake | None = None
    """The ID of the channel the invite for this embed targets, if enabled."""

    is_enabled: bool = msgspec.field(name="enabled", default=False)
    """Whether this embed is enabled."""


@typing.final
class GuildMemberFlags(enums.Flag):
    """Represents the flags that a member can have."""

    NONE = 0
    DID_REJOIN = 1 << 0
    COMPLETED_ONBOARDING = 1 << 1
    BYPASSES_VERIFICATION = 1 << 2
    STARTED_ONBOARDING = 1 << 3
    IS_GUEST = 1 << 4
    STARTED_HOME_ACTIONS = 1 << 5
    COMPLETED_HOME_ACTIONS = 1 << 6
    AUTOMOD_QUARANTINED_USERNAME = 1 << 7
    DM_SETTINGS_UPSELL_ACKNOWLEDGED = 1 << 9
    AUTOMOD_QUARANTINED_GUILD_TAG = 1 << 10


class GuildIncidents(msgspec.Struct, frozen=True, kw_only=True):
    """Represents the incidents of a guild."""

    invites_disabled_until: datetime.datetime | None = None
    """The datetime when invites will be enabled again, if temporarily disabled."""

    dms_disabled_until: datetime.datetime | None = None
    """The datetime when direct messages between non-friend guild members will be enabled again."""

    dm_spam_detected_at: datetime.datetime | None = None
    """The datetime when spam detection was triggered for the current incident session."""

    raid_detected_at: datetime.datetime | None = None
    """The datetime when a raid was detected for the current incident session."""


class Member(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a guild-bound member."""

    if typing.TYPE_CHECKING:
        user: users.User
    else:
        user: users.User = None  # type: ignore[assignment]
    """This member's corresponding user object."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild this member belongs to."""

    is_deaf: serde.UnsetOr[bool] = msgspec.field(name="deaf", default=msgspec.UNSET)
    """`True` if this member is deafened in the current voice channel."""

    is_mute: serde.UnsetOr[bool] = msgspec.field(name="mute", default=msgspec.UNSET)
    """`True` if this member is muted in the current voice channel."""

    is_pending: serde.UnsetOr[bool] = msgspec.field(name="pending", default=msgspec.UNSET)
    """Whether the user has passed the guild's membership screening requirements."""

    joined_at: datetime.datetime | None = None
    """The datetime of when this member joined the guild they belong to."""

    nickname: str | None = msgspec.field(name="nick", default=None)
    """This member's nickname, if set."""

    premium_since: datetime.datetime | None = None
    """The datetime of when this member started boosting this guild."""

    raw_communication_disabled_until: datetime.datetime | None = msgspec.field(
        name="communication_disabled_until", default=None
    )
    """The datetime when this member's timeout will expire, if set."""

    role_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="roles", default=())
    """A sequence of the IDs of the member's current roles."""

    guild_avatar_decoration: users.AvatarDecoration | None = msgspec.field(name="avatar_decoration_data", default=None)
    """Guild avatar decoration if set, else `None`."""

    guild_collectibles: users.Collectibles | None = msgspec.field(name="collectibles", default=None)
    """The member's guild collectibles if set, else `None`."""

    guild_avatar_hash: str | None = msgspec.field(name="avatar", default=None)
    """Hash of the member's guild avatar if set, else `None`."""

    guild_banner_hash: str | None = msgspec.field(name="banner", default=None)
    """Hash of the member's guild banner if set, else `None`."""

    if typing.TYPE_CHECKING:
        guild_flags: GuildMemberFlags = GuildMemberFlags.NONE
    else:
        guild_flags: GuildMemberFlags | None = msgspec.field(name="flags", default=GuildMemberFlags.NONE)
    """The flags this member has in the guild."""

    def __post_init__(self) -> None:
        if getattr(self, "guild_flags", None) is None:
            msgspec.structs.force_setattr(self, "guild_flags", GuildMemberFlags.NONE)
        if self.guild_id and self.guild_id not in self.role_ids:
            msgspec.structs.force_setattr(self, "role_ids", (*self.role_ids, self.guild_id))

    @property
    def id(self) -> snowflakes.Snowflake:
        return self.user.id

    @property
    def created_at(self) -> datetime.datetime:
        return self.user.created_at

    @property
    def primary_guild(self) -> users.PrimaryGuild | None:
        return self.user.primary_guild

    @property
    def avatar_decoration(self) -> users.AvatarDecoration | None:
        return self.user.avatar_decoration

    @property
    def collectibles(self) -> users.Collectibles | None:
        return self.user.collectibles

    @property
    def avatar_hash(self) -> str | None:
        return self.user.avatar_hash

    @property
    def default_avatar_url(self) -> files.URL:
        return self.user.default_avatar_url

    @property
    def display_avatar_decoration(self) -> users.AvatarDecoration | None:
        return self.guild_avatar_decoration or self.user.display_avatar_decoration

    @property
    def display_collectibles(self) -> users.Collectibles | None:
        return self.guild_collectibles or self.user.display_collectibles

    @property
    def display_avatar_url(self) -> files.URL:
        return self.make_guild_avatar_url() or self.user.display_avatar_url

    @property
    def banner_hash(self) -> str | None:
        return self.user.banner_hash

    @property
    def display_banner_url(self) -> files.URL | None:
        return self.make_guild_banner_url() or self.user.display_banner_url

    @property
    def accent_color(self) -> colors_.Color | None:
        return self.user.accent_color

    @property
    def accent_colour(self) -> colors_.Color | None:
        return self.user.accent_colour

    @property
    def discriminator(self) -> str:
        return self.user.discriminator

    @property
    def display_name(self) -> str:
        """Return the member's display name (`nickname or global_name or username`)."""
        return self.nickname or self.global_name or self.username

    @property
    def flags(self) -> users.UserFlag:
        return self.user.flags

    @property
    def is_bot(self) -> bool:
        return self.user.is_bot

    @property
    def is_system(self) -> bool:
        return self.user.is_system

    @property
    def mention(self) -> str:
        return self.user.mention

    @property
    def username(self) -> str:
        return self.user.username

    @property
    def global_name(self) -> str | None:
        return self.user.global_name

    def communication_disabled_until(self) -> datetime.datetime | None:
        """Return when the timeout for this member ends, or `None` if not currently timed out."""
        if (
            self.raw_communication_disabled_until is not None
            and self.raw_communication_disabled_until > time.utc_datetime()
        ):
            return self.raw_communication_disabled_until
        return None

    def make_avatar_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        return self.user.make_avatar_url(file_format=file_format, size=size, lossless=lossless)

    def make_guild_avatar_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the guild-specific avatar URL for this member, if set."""
        if self.guild_avatar_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.guild_avatar_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_MEMBER_AVATAR.compile_to_file(
            urls.CDN_URL,
            guild_id=self.guild_id,
            user_id=self.id,
            hash=self.guild_avatar_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )

    def make_banner_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        return self.user.make_banner_url(file_format=file_format, size=size, lossless=lossless)

    def make_guild_banner_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the guild-specific banner URL for this member, if set."""
        if self.guild_banner_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.guild_banner_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_MEMBER_BANNER.compile_to_file(
            urls.CDN_URL,
            guild_id=self.guild_id,
            user_id=self.id,
            hash=self.guild_banner_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )

    def __int__(self) -> int:
        return int(self.user.id)

    def __index__(self) -> int:
        return int(self.user.id)

    @typing.override
    def __str__(self) -> str:
        return str(self.user)

    @typing.override
    def __hash__(self) -> int:
        return hash(self.user.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, (users.PartialUser, Member)):
            return self.user.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class PartialRole(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a partial guild-bound role object."""

    name: str
    """The role's name."""

    @property
    def mention(self) -> str:
        """Return a raw mention string for the role."""
        return f"<@&{self.id}>"

    @typing.override
    def __str__(self) -> str:
        return self.name


class RoleTags(msgspec.Struct, frozen=True, kw_only=True):
    """Discord wire `tags` object on a guild `Role`."""

    bot_id: snowflakes.Snowflake | None = None
    integration_id: snowflakes.Snowflake | None = None
    subscription_listing_id: snowflakes.Snowflake | None = None
    premium_subscriber: serde.UnsetNoneOr[bool] = msgspec.UNSET
    available_for_purchase: serde.UnsetNoneOr[bool] = msgspec.UNSET
    guild_connections: serde.UnsetNoneOr[bool] = msgspec.UNSET


def _default_role_gradient() -> colors_.ColorGradient:
    return colors_.ColorGradient(primary_color=colors_.Color(0), secondary_color=None, tertiary_color=None)


class Role(PartialRole, frozen=True, kw_only=True):
    """Represents a guild-bound role object."""

    color: colors_.Color = colors_.Color(0)
    """The colour of this role."""

    colors: colors_.ColorGradient = msgspec.field(default_factory=_default_role_gradient)
    """The colors of this role, including gradient or holographic colors if set."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild this role belongs to."""

    is_hoisted: bool = msgspec.field(name="hoist", default=False)
    """Whether this role hoists its members in the member list."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """Hash of the role's icon if set, else `None`."""

    unicode_emoji: emojis_.UnicodeEmoji | None = None
    """Role's icon as a unicode emoji if set, else `None`."""

    is_managed: bool = msgspec.field(name="managed", default=False)
    """Whether this role is managed by an integration."""

    is_mentionable: bool = msgspec.field(name="mentionable", default=False)
    """Whether this role can be mentioned by all regardless of permissions."""

    permissions: permissions_.Permissions = permissions_.Permissions.NONE
    """The guild-wide permissions this role grants."""

    position: int = 0
    """The position of this role in the role hierarchy."""

    bot_id: snowflakes.Snowflake | None = None
    """The ID of the bot this role belongs to, if any."""

    integration_id: snowflakes.Snowflake | None = None
    """The ID of the integration this role belongs to, if any."""

    is_premium_subscriber_role: bool = False
    """Whether this role is the guild's Nitro subscriber role."""

    subscription_listing_id: snowflakes.Snowflake | None = None
    """The ID of this role's subscription SKU and listing, if any."""

    is_available_for_purchase: bool = False
    """Whether this role is available for purchase."""

    is_guild_linked_role: bool = False
    """Whether this role is a linked role in the guild."""

    tags: RoleTags | None = None
    """Wire `tags` object from Discord."""

    def __post_init__(self) -> None:
        if (
            self.color != 0
            and self.colors.primary_color == 0
            and self.colors.secondary_color is None
            and self.colors.tertiary_color is None
        ):
            msgspec.structs.force_setattr(self, "colors", colors_.ColorGradient.of(self.color))
        if self.tags is not None:
            if self.bot_id is None and self.tags.bot_id is not None:
                msgspec.structs.force_setattr(self, "bot_id", self.tags.bot_id)
            if self.integration_id is None and self.tags.integration_id is not None:
                msgspec.structs.force_setattr(self, "integration_id", self.tags.integration_id)
            if self.subscription_listing_id is None and self.tags.subscription_listing_id is not None:
                msgspec.structs.force_setattr(self, "subscription_listing_id", self.tags.subscription_listing_id)
            if not self.is_premium_subscriber_role and self.tags.premium_subscriber is not msgspec.UNSET:
                msgspec.structs.force_setattr(self, "is_premium_subscriber_role", True)
            if not self.is_available_for_purchase and self.tags.available_for_purchase is not msgspec.UNSET:
                msgspec.structs.force_setattr(self, "is_available_for_purchase", True)
            if not self.is_guild_linked_role and self.tags.guild_connections is not msgspec.UNSET:
                msgspec.structs.force_setattr(self, "is_guild_linked_role", True)

    @property
    def colour(self) -> colours_.Colour:
        """Alias for the `color` field."""
        return self.color

    @property
    def colours(self) -> colours_.ColourGradient:
        """Alias for the `colors` field."""
        return self.colors

    @property
    @typing.override
    def mention(self) -> str:
        """Return a raw mention string for the role."""
        if self.guild_id == self.id:
            return "@everyone"
        return super().mention

    def make_icon_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the icon URL for this role, if set."""
        if self.icon_hash is None:
            return None

        return routes.CDN_ROLE_ICON.compile_to_file(
            urls.CDN_URL, role_id=self.id, hash=self.icon_hash, size=size, file_format=file_format, lossless=lossless
        )


@typing.final
class IntegrationType(str, enums.Enum):
    """The integration type."""

    TWITCH = "twitch"
    YOUTUBE = "youtube"
    DISCORD_BOT = "discord"
    GUILD_SUBSCRIPTION = "guild_subscription"


@typing.final
class IntegrationExpireBehaviour(int, enums.Enum):
    """Behavior for expiring integration subscribers."""

    REMOVE_ROLE = 0
    KICK = 1


class IntegrationAccount(msgspec.Struct, frozen=True, kw_only=True):
    """An account that's linked to an integration."""

    id: str
    """The string ID of this third-party account."""

    name: str
    """The name of this account."""

    @typing.override
    def __str__(self) -> str:
        return self.name

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, IntegrationAccount):
            return self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class PartialApplication(snowflakes.Unique, frozen=True, kw_only=True):
    """A partial representation of a Discord application."""

    name: str
    """The name of this application."""

    description: str | None = None
    """The description of this application, if any."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """The CDN hash of this application's icon, if set."""

    def __post_init__(self) -> None:
        if self.description == "":
            msgspec.structs.force_setattr(self, "description", None)

    @typing.override
    def __str__(self) -> str:
        return self.name

    def make_icon_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the icon URL for this application, if set."""
        if self.icon_hash is None:
            return None

        return routes.CDN_APPLICATION_ICON.compile_to_file(
            urls.CDN_URL,
            application_id=self.id,
            hash=self.icon_hash,
            size=size,
            file_format=file_format,
            lossless=lossless,
        )


class IntegrationApplication(PartialApplication, frozen=True, kw_only=True):
    """An application that's linked to an integration."""

    bot: users.User | None = None
    """The bot associated with this application."""


class PartialIntegration(snowflakes.Unique, frozen=True, kw_only=True):
    """A partial representation of an integration, found in audit logs."""

    account: IntegrationAccount
    """The account connected to this integration."""

    name: str
    """The name of this integration."""

    type: IntegrationType
    """The type of this integration."""

    @typing.override
    def __str__(self) -> str:
        return self.name


class Integration(PartialIntegration, frozen=True, kw_only=True):
    """Represents a guild integration object."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild this integration belongs to."""

    expire_behavior: IntegrationExpireBehaviour | None = None
    """How members should be treated after their connected subscription expires."""

    expire_grace_period: serde.DaysDelta | None = None
    """How many days users with expired subscriptions are given."""

    is_enabled: bool = msgspec.field(name="enabled", default=True)
    """Whether this integration is enabled."""

    is_syncing: bool | None = msgspec.field(name="syncing", default=None)
    """Whether this integration is syncing subscribers/emojis."""

    is_emojis_enabled: bool | None = msgspec.field(name="enable_emoticons", default=None)
    """Whether users under this integration are allowed to use its custom emojis."""

    is_revoked: bool | None = msgspec.field(name="revoked", default=None)
    """Whether the integration has been revoked."""

    last_synced_at: datetime.datetime | None = msgspec.field(name="synced_at", default=None)
    """The datetime of when this integration's subscribers were last synced."""

    role_id: snowflakes.Snowflake | None = None
    """The ID of the managed role used for this integration's subscribers."""

    user: users.User | None = None
    """The user this integration belongs to."""

    subscriber_count: int | None = None
    """The number of subscribers this integration has."""

    application: IntegrationApplication | None = None
    """The bot/OAuth2 application associated with this integration."""


class WelcomeChannel(msgspec.Struct, frozen=True):
    """Used to represent channels on guild welcome screens."""

    channel_id: snowflakes.Snowflake
    """ID of the channel shown in the welcome screen."""

    description: str
    """The description shown for this channel."""

    if typing.TYPE_CHECKING:
        emoji_name: emojis_.UnicodeEmoji | str | None = None
    else:
        emoji_name: str | None = None
    """The emoji shown in the welcome screen channel if set to a unicode emoji."""

    emoji_id: snowflakes.Snowflake | None = None
    """ID of the emoji shown in the welcome screen channel if set to a custom emoji."""

    def __post_init__(self) -> None:
        if (
            self.emoji_name is not None
            and self.emoji_id is None
            and not isinstance(self.emoji_name, emojis_.UnicodeEmoji)
        ):
            msgspec.structs.force_setattr(self, "emoji_name", emojis_.UnicodeEmoji(self.emoji_name))


class WelcomeScreen(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent guild welcome screens on Discord."""

    description: str | None = None
    """The guild's description shown in the welcome screen."""

    channels: typing.Sequence[WelcomeChannel] = msgspec.field(name="welcome_channels", default=())
    """An array of up to 5 of the channels shown in the welcome screen."""


class GuildOnboardingPromptOption(snowflakes.Unique, frozen=True, kw_only=True):
    """Used to represent a Guild Onboarding Prompt Option."""

    channel_ids: typing.Sequence[snowflakes.Snowflake] = ()
    """The IDs of the channels a user is opted into when selecting this option."""

    role_ids: typing.Sequence[snowflakes.Snowflake] = ()
    """The IDs of the roles a user will get assigned when selecting this option."""

    title: str
    """The title of the option."""

    description: str | None = None
    """The description of the option."""

    if typing.TYPE_CHECKING:
        emoji: emojis_.Emoji | None = None
    else:
        emoji: typing.Any = None

    def __post_init__(self) -> None:
        raw = self.emoji
        if isinstance(raw, dict):
            raw_map = typing.cast("typing.Mapping[str, typing.Any]", raw)
            raw_id = raw_map.get("id")
            raw_name = raw_map.get("name")
            if raw_id is not None:
                msgspec.structs.force_setattr(
                    self,
                    "emoji",
                    emojis_.CustomEmoji(
                        id=snowflakes.Snowflake(raw_id),
                        name=raw_name,
                        is_animated=bool(raw_map.get("animated", False)),
                    ),
                )
            elif isinstance(raw_name, str):
                msgspec.structs.force_setattr(self, "emoji", emojis_.UnicodeEmoji(raw_name))
            else:
                msgspec.structs.force_setattr(self, "emoji", None)


class GuildOnboardingPrompt(snowflakes.Unique, frozen=True, kw_only=True):
    """Used to represent a Guild Onboarding Prompt."""

    type: GuildOnboardingPromptType = GuildOnboardingPromptType.MULTIPLE_CHOICE
    """The type of the prompt."""

    options: typing.Sequence[GuildOnboardingPromptOption] = ()
    """The options of the prompt."""

    title: str
    """The title of the prompt."""

    single_select: bool = False
    """Indicates whether users are limited to selecting one option for the prompt."""

    required: bool = False
    """Indicates whether the prompt is required before a user completes the onboarding flow."""

    in_onboarding: bool = True
    """Indicates whether the prompt is present in the onboarding flow."""


class GuildOnboarding(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent the Guild Onboarding Object."""

    guild_id: snowflakes.Snowflake
    """The ID of the Guild this Onboarding belongs to."""

    default_channel_ids: typing.Sequence[snowflakes.Snowflake] = ()
    """Channel IDs that members get opted into automatically."""

    enabled: bool = False
    """Whether onboarding is enabled in the guild."""

    mode: GuildOnboardingMode = GuildOnboardingMode.ONBOARDING_DEFAULT
    """Current mode of onboarding."""

    prompts: typing.Sequence[GuildOnboardingPrompt] = ()
    """Prompts shown during onboarding and in customize community."""


class GuildBan(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent guild bans."""

    reason: str | None = None
    """The reason for this ban, or `None` if no reason was given."""

    user: users.User
    """The object of the user this ban targets."""


class BulkBanResponse(msgspec.Struct, frozen=True, kw_only=True):
    """The result of a bulk ban."""

    banned_users: typing.Sequence[snowflakes.Snowflake] = ()
    """IDs of the users which were successfully banned."""

    failed_users: typing.Sequence[snowflakes.Snowflake] = ()
    """IDs of the users which could not be banned."""


class PartialGuild(snowflakes.Unique, frozen=True, kw_only=True):
    """Base object for any partial guild objects."""

    name: str
    """The name of the guild."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """The hash for the guild icon, if there is one."""

    @typing.override
    def __str__(self) -> str:
        return self.name

    def make_icon_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the guild's icon URL, if set."""
        if self.icon_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.icon_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_GUILD_ICON.compile_to_file(
            urls.CDN_URL,
            guild_id=self.id,
            hash=self.icon_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )

    def make_widget_image_url(self, *, style: GuildWidgetStyle | str = GuildWidgetStyle.SHIELD) -> files.URL:
        """Generate the URL of this guild's widget image."""
        style_val = style.value if isinstance(style, GuildWidgetStyle) else style
        url = routes.GET_GUILD_WIDGET_IMAGE.compile(guild=self.id).create_url(urls.REST_API_URL)
        return files.URL(f"{url}?{urllib.parse.urlencode({'style': style_val})}")


class GuildPreview(PartialGuild, frozen=True, kw_only=True):
    """A preview of a guild with the `GuildFeature.DISCOVERABLE` feature."""

    features: typing.Sequence[GuildFeature] = ()
    """A list of the features in this guild."""

    splash_hash: str | None = msgspec.field(name="splash", default=None)
    """The hash of the splash for the guild, if there is one."""

    discovery_splash_hash: str | None = msgspec.field(name="discovery_splash", default=None)
    """The hash of the discovery splash for the guild, if there is one."""

    emojis: serde.IdMap[emojis_.KnownCustomEmoji] = msgspec.field(default_factory=serde.empty_dict)
    """The mapping of IDs to the emojis this guild provides."""

    approximate_active_member_count: int = msgspec.field(name="approximate_presence_count", default=0)
    """The approximate amount of presences in this guild."""

    approximate_member_count: int = 0
    """The approximate amount of members in this guild."""

    description: str | None = None
    """The guild's description, if set."""

    def __post_init__(self) -> None:
        if self.emojis and any(e.guild_id is None for e in self.emojis.values()):
            msgspec.structs.force_setattr(
                self,
                "emojis",
                {
                    eid: (msgspec.structs.replace(e, guild_id=self.id) if e.guild_id is None else e)
                    for eid, e in self.emojis.items()
                },
            )

    def make_discovery_splash_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the discovery splash URL for this guild, if set."""
        if self.discovery_splash_hash is None:
            return None

        return routes.CDN_GUILD_DISCOVERY_SPLASH.compile_to_file(
            urls.CDN_URL,
            guild_id=self.id,
            hash=self.discovery_splash_hash,
            size=size,
            file_format=file_format,
            lossless=lossless,
        )

    def make_splash_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the splash URL for this guild, if set."""
        if self.splash_hash is None:
            return None

        return routes.CDN_GUILD_SPLASH.compile_to_file(
            urls.CDN_URL, guild_id=self.id, hash=self.splash_hash, size=size, file_format=file_format, lossless=lossless
        )


class Guild(PartialGuild, frozen=True, kw_only=True):
    """A representation of a guild on Discord."""

    features: typing.Sequence[GuildFeature] = ()
    """A list of the features in this guild."""

    if typing.TYPE_CHECKING:
        incidents: GuildIncidents = msgspec.field(default_factory=GuildIncidents)
    else:
        incidents: GuildIncidents | None = msgspec.field(name="incidents_data", default=None)
    """The state of the active incidents in this guild."""

    application_id: snowflakes.Snowflake | None = None
    """The ID of the application that created this guild, if any."""

    afk_channel_id: snowflakes.Snowflake | None = None
    """The ID for the channel that AFK voice users get sent to."""

    afk_timeout: serde.SecondsDelta = datetime.timedelta(seconds=300)
    """Timeout for activity before a member is classed as AFK."""

    banner_hash: str | None = msgspec.field(name="banner", default=None)
    """The hash for the guild's banner, if set."""

    default_message_notifications: GuildMessageNotificationsLevel = GuildMessageNotificationsLevel.ALL_MESSAGES
    """The default setting for message notifications in this guild."""

    description: str | None = None
    """The guild's description, if set."""

    discovery_splash_hash: str | None = msgspec.field(name="discovery_splash", default=None)
    """The hash of the discovery splash for the guild, if there is one."""

    explicit_content_filter: GuildExplicitContentFilterLevel = GuildExplicitContentFilterLevel.DISABLED
    """The setting for the explicit content filter in this guild."""

    is_widget_enabled: bool | None = msgspec.field(name="widget_enabled", default=None)
    """Describes whether the guild widget is enabled or not."""

    max_video_channel_users: int | None = None
    """The maximum number of users allowed in a video channel together."""

    mfa_level: GuildMFALevel = GuildMFALevel.NONE
    """The required MFA level for users wishing to participate in this guild."""

    owner_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the owner of this guild."""

    preferred_locale: locales.Locale = locales.Locale.EN_US
    """The preferred locale to use for this guild."""

    premium_subscription_count: int | None = None
    """The number of Nitro boosts that the server currently has."""

    premium_tier: GuildPremiumTier = GuildPremiumTier.NONE
    """The premium tier for this guild."""

    public_updates_channel_id: snowflakes.Snowflake | None = None
    """The channel ID of the channel where admins and moderators receive notices from Discord."""

    rules_channel_id: snowflakes.Snowflake | None = None
    """The ID of the channel where rules and guidelines will be displayed."""

    splash_hash: str | None = msgspec.field(name="splash", default=None)
    """The hash of the splash for the guild, if there is one."""

    system_channel_flags: GuildSystemChannelFlag = GuildSystemChannelFlag.NONE
    """Flags for the guild system channel."""

    system_channel_id: snowflakes.Snowflake | None = None
    """The ID of the system channel or `None` if it is not enabled."""

    vanity_url_code: str | None = None
    """The vanity URL code for the guild's vanity URL."""

    verification_level: GuildVerificationLevel = GuildVerificationLevel.NONE
    """The verification level needed for a user to participate in this guild."""

    widget_channel_id: snowflakes.Snowflake | None = None
    """The channel ID that the widget's generated invite will send the user to."""

    nsfw_level: GuildNSFWLevel = GuildNSFWLevel.DEFAULT
    """The NSFW level of the guild."""

    def __post_init__(self) -> None:
        if getattr(self, "incidents", None) is None:
            msgspec.structs.force_setattr(self, "incidents", GuildIncidents())

    @property
    def invites_disabled(self) -> bool:
        """Return whether the guild has invites disabled."""
        return self.incidents.invites_disabled_until is not None or GuildFeature.INVITES_DISABLED in self.features

    def make_banner_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the banner URL for this guild, if set."""
        if self.banner_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.banner_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_GUILD_BANNER.compile_to_file(
            urls.CDN_URL,
            guild_id=self.id,
            hash=self.banner_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )

    def make_discovery_splash_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the discovery splash URL for this guild, if set."""
        if self.discovery_splash_hash is None:
            return None

        return routes.CDN_GUILD_DISCOVERY_SPLASH.compile_to_file(
            urls.CDN_URL,
            guild_id=self.id,
            hash=self.discovery_splash_hash,
            size=size,
            file_format=file_format,
            lossless=lossless,
        )

    def make_splash_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the splash URL for this guild, if set."""
        if self.splash_hash is None:
            return None

        return routes.CDN_GUILD_SPLASH.compile_to_file(
            urls.CDN_URL, guild_id=self.id, hash=self.splash_hash, size=size, file_format=file_format, lossless=lossless
        )


class RESTGuild(Guild, frozen=True, kw_only=True):
    """Guild specialization that is sent via the REST API."""

    emojis: serde.IdMap[emojis_.KnownCustomEmoji] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of emoji IDs to the objects of the emojis this guild provides."""

    stickers: serde.IdMap[stickers_.GuildSticker] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of sticker IDs to the objects of the stickers this guild provides."""

    roles: serde.IdMap[Role] = msgspec.field(default_factory=serde.empty_dict)
    """The roles in this guild, represented as a mapping of role ID to role object."""

    approximate_active_member_count: int | None = msgspec.field(name="approximate_presence_count", default=None)
    """The approximate number of members in the guild that are not offline."""

    approximate_member_count: int | None = None
    """The approximate number of members in the guild."""

    max_presences: int | None = None
    """The maximum number of presences for the guild."""

    max_members: int = 0
    """The maximum number of members allowed in this guild."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.roles and any(r.guild_id == 0 for r in self.roles.values()):
            msgspec.structs.force_setattr(
                self,
                "roles",
                {
                    rid: (msgspec.structs.replace(r, guild_id=self.id) if r.guild_id == 0 else r)
                    for rid, r in self.roles.items()
                },
            )
        if self.emojis and any(e.guild_id is None for e in self.emojis.values()):
            msgspec.structs.force_setattr(
                self,
                "emojis",
                {
                    eid: (msgspec.structs.replace(e, guild_id=self.id) if e.guild_id is None else e)
                    for eid, e in self.emojis.items()
                },
            )
        if self.stickers and any(s.guild_id == 0 for s in self.stickers.values()):
            msgspec.structs.force_setattr(
                self,
                "stickers",
                {
                    sid: (msgspec.structs.replace(s, guild_id=self.id) if s.guild_id == 0 else s)
                    for sid, s in self.stickers.items()
                },
            )


class GatewayGuild(Guild, frozen=True, kw_only=True):
    """Guild specialization that is sent via the Gateway."""

    is_large: bool | None = msgspec.field(name="large", default=None)
    """Whether the guild is considered to be large or not."""

    joined_at: datetime.datetime | None = None
    """The date and time that the bot user joined this guild."""

    member_count: int | None = None
    """The number of members in this guild."""


from cord_mcp.discord import channels as channels_  # noqa: E402
from cord_mcp.discord import voices as voices_  # noqa: E402


class GatewayGuildPayload(msgspec.Struct, frozen=True, kw_only=True):
    """Hydrated `GUILD_CREATE` / `GUILD_UPDATE` bundle with `guild_id` injected into nested collections."""

    id: snowflakes.Snowflake
    guild: GatewayGuild
    roles: typing.Mapping[snowflakes.Snowflake, Role]
    emojis: typing.Mapping[snowflakes.Snowflake, emojis_.KnownCustomEmoji]
    stickers: typing.Mapping[snowflakes.Snowflake, stickers_.GuildSticker]
    soundboard_sounds: typing.Mapping[snowflakes.Snowflake, soundboard_.SoundboardSound]
    channels: typing.Mapping[snowflakes.Snowflake, channels_.PermissibleGuildChannel] | None = None
    threads: typing.Mapping[snowflakes.Snowflake, channels_.GuildThreadChannel] | None = None
    members: typing.Mapping[snowflakes.Snowflake, Member] | None = None
    presences: typing.Mapping[snowflakes.Snowflake, presences_.MemberPresence] | None = None
    voice_states: typing.Mapping[snowflakes.Snowflake, voices_.VoiceState] | None = None


def deserialize_gateway_guild(
    payload: data_binding.JSONObject, *, user_id: snowflakes.Snowflake
) -> GatewayGuildPayload:
    """Decode a Gateway `GUILD_CREATE` or `GUILD_UPDATE` payload and hydrate nested entity `guild_id`s."""
    from cord_mcp.discord import channels as channel_models
    from cord_mcp.discord import soundboard as soundboard_models
    from cord_mcp.discord import voices as voice_models

    guild = serde.convert(payload, GatewayGuild)
    guild_id = guild.id

    roles: dict[snowflakes.Snowflake, Role] = {}
    for raw_role in payload.get("roles", ()):
        role = msgspec.structs.replace(serde.convert(raw_role, Role), guild_id=guild_id)
        roles[role.id] = role

    guild_emojis: dict[snowflakes.Snowflake, emojis_.KnownCustomEmoji] = {}
    for raw_emoji in payload.get("emojis", ()):
        emoji = msgspec.structs.replace(serde.convert(raw_emoji, emojis_.KnownCustomEmoji), guild_id=guild_id)
        guild_emojis[emoji.id] = emoji

    guild_stickers: dict[snowflakes.Snowflake, stickers_.GuildSticker] = {}
    for raw_sticker in payload.get("stickers", ()):
        sticker = serde.convert(raw_sticker, stickers_.GuildSticker)
        if sticker.guild_id == 0:
            sticker = msgspec.structs.replace(sticker, guild_id=guild_id)
        guild_stickers[sticker.id] = sticker

    sounds: dict[snowflakes.Snowflake, soundboard_models.SoundboardSound] = {}
    for raw_sound in payload.get("soundboard_sounds", ()):
        sound = serde.convert(raw_sound, soundboard_models.SoundboardSound)
        if sound.guild_id is None:
            sound = msgspec.structs.replace(sound, guild_id=guild_id)
        sounds[sound.id] = sound

    guild_channels: dict[snowflakes.Snowflake, channel_models.PermissibleGuildChannel] | None = None
    if "channels" in payload:
        guild_channels = {}
        for raw_ch in payload["channels"]:
            try:
                ch = serde.convert(raw_ch, channel_models.ConcretePermissibleGuildChannel)
            except msgspec.ValidationError:
                continue
            ch = msgspec.structs.replace(ch, guild_id=guild_id)
            guild_channels[ch.id] = ch

    guild_threads: dict[snowflakes.Snowflake, channel_models.GuildThreadChannel] | None = None
    if "threads" in payload:
        guild_threads = {}
        for raw_th in payload["threads"]:
            try:
                th = serde.convert(raw_th, channel_models.ConcreteThreadChannel)
            except msgspec.ValidationError:
                continue
            member_obj = th.member
            if member_obj is not None and member_obj.user_id == 0:
                member_obj = msgspec.structs.replace(member_obj, thread_id=th.id, user_id=user_id)
            th = msgspec.structs.replace(th, guild_id=guild_id, member=member_obj)
            guild_threads[th.id] = th

    members: dict[snowflakes.Snowflake, Member] | None = None
    if "members" in payload:
        members = {}
        for raw_member in payload["members"]:
            member = serde.convert(raw_member, Member)
            role_ids = (*member.role_ids, guild_id) if guild_id not in member.role_ids else member.role_ids
            member = msgspec.structs.replace(member, guild_id=guild_id, role_ids=role_ids)
            members[member.id] = member

    guild_presences: dict[snowflakes.Snowflake, presences_.MemberPresence] | None = None
    if "presences" in payload:
        guild_presences = {}
        for raw_p in payload["presences"]:
            presence = msgspec.structs.replace(serde.convert(raw_p, presences_.MemberPresence), guild_id=guild_id)
            guild_presences[presence.user_id] = presence

    voice_states: dict[snowflakes.Snowflake, voice_models.VoiceState] | None = None
    if "voice_states" in payload:
        voice_states = {}
        members_lookup = members or {}
        for raw_vs in payload["voice_states"]:
            vs = serde.convert(raw_vs, voice_models.VoiceState)
            vs_member = vs.member or members_lookup.get(vs.user_id)
            if vs_member is not None and vs_member.guild_id == 0:
                vs_role_ids = (
                    (*vs_member.role_ids, guild_id) if guild_id not in vs_member.role_ids else vs_member.role_ids
                )
                vs_member = msgspec.structs.replace(vs_member, guild_id=guild_id, role_ids=vs_role_ids)
            vs = msgspec.structs.replace(vs, guild_id=guild_id, member=vs_member)
            voice_states[vs.user_id] = vs

    return GatewayGuildPayload(
        id=guild_id,
        guild=guild,
        roles=roles,
        emojis=guild_emojis,
        stickers=guild_stickers,
        soundboard_sounds=sounds,
        channels=guild_channels,
        threads=guild_threads,
        members=members,
        presences=guild_presences,
        voice_states=voice_states,
    )
