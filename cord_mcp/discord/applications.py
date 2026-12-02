"""Application and entities related to Discord's OAuth2 flow."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ActivityInstance",
    "ActivityLocation",
    "ActivityLocationKind",
    "Application",
    "ApplicationContextType",
    "ApplicationEventWebhookStatus",
    "ApplicationEventWebhookType",
    "ApplicationFlags",
    "ApplicationInstallParameters",
    "ApplicationIntegrationConfiguration",
    "ApplicationIntegrationType",
    "ApplicationRoleConnectionMetadataRecord",
    "ApplicationRoleConnectionMetadataRecordType",
    "InviteApplication",
    "OAuth2InstallParameters",
    "OAuth2Scope",
    "OwnGuild",
    "Team",
    "TeamMember",
    "TeamMembershipState",
    "TokenType",
    "get_token_id",
)

import base64
import typing

import msgspec

from cord_mcp.discord import guilds, locales, serde, snowflakes, urls, users
from cord_mcp.discord import permissions as permissions_
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    import datetime

    from cord_mcp.discord import colors, files


@typing.final
class ApplicationFlags(enums.Flag):
    """The known application flag bits."""

    VERIFIED_FOR_GUILD_PRESENCES = 1 << 12
    GUILD_PRESENCES_INTENT = 1 << 13
    VERIFIED_FOR_GUILD_MEMBERS_INTENT = 1 << 14
    GUILD_MEMBERS_INTENT = 1 << 15
    VERIFICATION_PENDING_GUILD_LIMIT = 1 << 16
    EMBEDDED = 1 << 17
    MESSAGE_CONTENT_INTENT = 1 << 18
    MESSAGE_CONTENT_INTENT_LIMITED = 1 << 19
    APPLICATION_COMMAND_BADGE = 1 << 23


@typing.final
class ApplicationEventWebhookStatus(int, enums.Enum):
    """The status of an application's event webhooks."""

    DISABLED = 1
    ENABLED = 2
    DISABLED_BY_DISCORD = 3


@typing.final
class ApplicationEventWebhookType(str, enums.Enum):
    """The type of an application event webhook."""

    APPLICATION_AUTHORIZED = "APPLICATION_AUTHORIZED"
    APPLICATION_DEAUTHORIZED = "APPLICATION_DEAUTHORIZED"
    ENTITLEMENT_CREATE = "ENTITLEMENT_CREATE"
    ENTITLEMENT_UPDATE = "ENTITLEMENT_UPDATE"
    ENTITLEMENT_DELETE = "ENTITLEMENT_DELETE"
    QUEST_USER_ENROLLMENT = "QUEST_USER_ENROLLMENT"
    LOBBY_MESSAGE_CREATE = "LOBBY_MESSAGE_CREATE"
    LOBBY_MESSAGE_UPDATE = "LOBBY_MESSAGE_UPDATE"
    LOBBY_MESSAGE_DELETE = "LOBBY_MESSAGE_DELETE"
    GAME_DIRECT_MESSAGE_CREATE = "GAME_DIRECT_MESSAGE_CREATE"
    GAME_DIRECT_MESSAGE_UPDATE = "GAME_DIRECT_MESSAGE_UPDATE"
    GAME_DIRECT_MESSAGE_DELETE = "GAME_DIRECT_MESSAGE_DELETE"


@typing.final
class OAuth2Scope(str, enums.Enum):
    """OAuth2 Scopes that Discord allows."""

    ACTIVITIES_READ = "activities.read"
    ACTIVITIES_WRITE = "activities.write"
    APPLICATIONS_BUILDS_READ = "applications.builds.read"
    APPLICATIONS_BUILDS_UPLOAD = "applications.builds.upload"
    APPLICATIONS_COMMANDS = "applications.commands"
    APPLICATIONS_COMMANDS_UPDATE = "applications.commands.update"
    APPLICATIONS_COMMANDS_PERMISSION_UPDATE = "applications.commands.permissions.update"
    APPLICATIONS_ENTITLEMENTS = "applications.entitlements"
    APPLICATIONS_STORE_UPDATE = "applications.store.update"
    BOT = "bot"
    CONNECTIONS = "connections"
    DM_CHANNELS_READ = "dm_channels.read"
    EMAIL = "email"
    GROUP_DM_JOIN = "gdm.join"
    GUILDS = "guilds"
    GUILDS_JOIN = "guilds.join"
    IDENTIFY = "identify"
    IDENTIFY_PREMIUM = "identify.premium"
    RELATIONSHIPS_READ = "relationships.read"
    RPC = "rpc"
    RPC_ACTIVITIES_WRITE = "rpc.activities.write"
    RPC_MESSAGES_READ = "messages.read"
    RPC_NOTIFICATIONS_READ = "rpc.notifications.read"
    RPC_VOICE_READ = "rpc.voice.read"
    RPC_VOICE_WRITE = "rpc.voice.write"
    VOICE = "voice"
    WEBHOOK_INCOMING = "webhook.incoming"
    GUILDS_MEMBERS_READ = "guilds.members.read"
    ROLE_CONNECTIONS_WRITE = "role_connections.write"


class OwnGuild(guilds.PartialGuild, frozen=True, kw_only=True):
    """Represents a user-bound partial guild object."""

    features: typing.Sequence[guilds.GuildFeature] = ()
    """A list of the features in this guild."""

    is_owner: bool = msgspec.field(name="owner", default=False)
    """`True` when the current user owns this guild."""

    my_permissions: permissions_.Permissions = msgspec.field(name="permissions", default=permissions_.Permissions.NONE)
    """The guild-level permissions that apply to the current user or bot."""

    approximate_member_count: int = 0
    """The approximate amount of members in this guild."""

    approximate_active_member_count: int = msgspec.field(name="approximate_presence_count", default=0)
    """The approximate amount of presences in this guild."""


@typing.final
class TeamMembershipState(int, enums.Enum):
    """Represents the state of a user's team membership."""

    INVITED = 1
    ACCEPTED = 2


class TeamMember(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a member of a Team."""

    membership_state: TeamMembershipState
    """The state of this user's membership."""

    permissions: typing.Sequence[str] = ()
    """This member's permissions within a team."""

    team_id: snowflakes.Snowflake
    """The ID of the team this member belongs to."""

    user: users.User
    """The user representation of this team member."""

    @property
    def id(self) -> snowflakes.Snowflake:
        return self.user.id

    @property
    def created_at(self) -> datetime.datetime:
        return self.user.created_at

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
    def display_avatar_url(self) -> files.URL:
        return self.user.display_avatar_url

    @property
    def banner_hash(self) -> str | None:
        return self.user.banner_hash

    @property
    def display_banner_url(self) -> files.URL | None:
        return self.user.display_banner_url

    @property
    def accent_color(self) -> colors.Color | None:
        return self.user.accent_color

    @property
    def accent_colour(self) -> colors.Color | None:
        return self.user.accent_colour

    @property
    def discriminator(self) -> str:
        return self.user.discriminator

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

    @property
    def display_name(self) -> str:
        return self.user.display_name

    @property
    def primary_guild(self) -> users.PrimaryGuild | None:
        return self.user.primary_guild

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
        if isinstance(other, (users.PartialUser, guilds.Member, TeamMember)):
            return self.user.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)

    def make_avatar_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        return self.user.make_avatar_url(file_format=file_format, size=size, lossless=lossless)

    def make_banner_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        return self.user.make_banner_url(file_format=file_format, size=size, lossless=lossless)


class Team(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a development team, along with all its members."""

    name: str
    """The name of this team."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """The CDN hash of this team's icon, if set."""

    members: serde.IdMap[TeamMember] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping containing each member in this team keyed by user ID."""

    owner_id: snowflakes.Snowflake = msgspec.field(name="owner_user_id")
    """The ID of this team's owner."""

    @typing.override
    def __str__(self) -> str:
        return f"Team {self.name} ({self.id})"

    def make_icon_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the icon URL for this team, if set."""
        if self.icon_hash is None:
            return None

        return routes.CDN_TEAM_ICON.compile_to_file(
            urls.CDN_URL, team_id=self.id, hash=self.icon_hash, size=size, file_format=file_format, lossless=lossless
        )


class InviteApplication(guilds.PartialApplication, frozen=True, kw_only=True):
    """Represents the information of an Invite Application."""

    cover_image_hash: str | None = msgspec.field(name="cover_image", default=None)
    """The CDN's hash of this application's default rich presence invite cover image."""

    public_key: serde.HexBytes = msgspec.field(name="verify_key", default=b"")
    """The key used for verifying interaction and GameSDK payload signatures."""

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


@typing.final
class ActivityLocationKind(str, enums.Enum):
    """The kind of location an activity instance is running in."""

    GUILD_CHANNEL = "gc"
    PRIVATE_CHANNEL = "pc"


class ActivityLocation(msgspec.Struct, frozen=True, kw_only=True):
    """The location an activity instance is running in."""

    id: str
    """The unique identifier for the location."""

    kind: ActivityLocationKind
    """The kind of location the activity instance is running in."""

    channel_id: snowflakes.Snowflake
    """The ID of the channel the activity instance is running in."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild the activity instance is running in, if any."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ActivityLocation):
            return self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class ActivityInstance(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a live application activity instance."""

    application_id: snowflakes.Snowflake
    """The ID of the application this activity instance belongs to."""

    instance_id: str
    """The unique identifier for the activity instance."""

    launch_id: snowflakes.Snowflake
    """The unique identifier for the launch."""

    location: ActivityLocation
    """The location this activity instance is running in."""

    users: typing.Sequence[snowflakes.Snowflake] = ()
    """The IDs of the users currently connected to this activity instance."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.instance_id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ActivityInstance):
            return self.instance_id == other.instance_id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class ApplicationInstallParameters(msgspec.Struct, frozen=True, kw_only=True):
    """Represents the application install parameters."""

    scopes: typing.Sequence[OAuth2Scope] = ()
    """The scopes to authorize the bot for."""

    permissions: permissions_.Permissions = permissions_.Permissions.NONE
    """The permissions to add the bot to guild with."""


@typing.final
class ApplicationIntegrationType(int, enums.Enum):
    """Where an application can be installed."""

    GUILD_INSTALL = 0
    USER_INSTALL = 1


@typing.final
class ApplicationContextType(int, enums.Enum):
    """The context in which to install the application."""

    GUILD = 0
    BOT_DM = 1
    PRIVATE_CHANNEL = 2


class OAuth2InstallParameters(msgspec.Struct, frozen=True, kw_only=True):
    """OAuth2 Install Parameters."""

    scopes: typing.Sequence[OAuth2Scope] = ()
    """The scopes the application will be added to the server with."""

    permissions: permissions_.Permissions = permissions_.Permissions.NONE
    """The permissions that will be requested for the bot role."""


class ApplicationIntegrationConfiguration(msgspec.Struct, frozen=True, kw_only=True):
    """The Application Integration Configuration for the related `ApplicationIntegrationType`."""

    oauth2_install_parameters: OAuth2InstallParameters | None = msgspec.field(
        name="oauth2_install_params", default=None
    )
    """The OAuth2 Install parameters for the Application Integration."""


class Application(guilds.PartialApplication, frozen=True, kw_only=True):
    """Represents the information of an OAuth2 Application."""

    is_bot_public: bool = msgspec.field(name="bot_public", default=True)
    """`True` if the bot associated with this application is public."""

    is_bot_code_grant_required: bool = msgspec.field(name="bot_require_code_grant", default=False)
    """`True` if this application's bot is requiring code grant for invites."""

    owner: users.User | None = None
    """The application's owner, if included."""

    rpc_origins: typing.Sequence[str] | None = None
    """A collection of this application's RPC origin URLs, if RPC is enabled."""

    flags: ApplicationFlags = ApplicationFlags(0)
    """The flags for this application."""

    flags_new: ApplicationFlags | None = None
    """Wire `flags_new` field used by Discord's `/applications/@me` endpoint when present."""

    public_key: serde.HexBytes = msgspec.field(name="verify_key", default=b"")
    """The key used for verifying interaction and GameSDK payload signatures."""

    team: Team | None = None
    """The team this application belongs to, if any."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild associated with this application."""

    guild: guilds.PartialGuild | None = None
    """The guild associated with this application."""

    cover_image_hash: str | None = msgspec.field(name="cover_image", default=None)
    """The CDN's hash of this application's default rich presence invite cover image."""

    terms_of_service_url: str | None = None
    """The URL of this application's terms of service."""

    privacy_policy_url: str | None = None
    """The URL of this application's privacy policy."""

    role_connections_verification_url: str | None = None
    """The URL of this application's role connection verification entry point."""

    custom_install_url: str | None = None
    """The URL of this application's custom authorization link."""

    tags: typing.Sequence[str] = ()
    """A sequence of tags describing the content and functionality of the application."""

    install_parameters: ApplicationInstallParameters | None = msgspec.field(name="install_params", default=None)
    """Settings for the application's default in-app authorization link, if enabled."""

    approximate_guild_count: int = 0
    """The approximate number of guilds this application is part of."""

    approximate_user_install_count: int = 0
    """The approximate number of users that have installed this application."""

    integration_types_config: typing.Mapping[ApplicationIntegrationType, ApplicationIntegrationConfiguration] = (
        msgspec.field(default_factory=serde.empty_dict)
    )
    """The default scopes and permissions for each integration type."""

    event_webhooks_url: str | None = None
    """The URL this application receives webhook events on, if set."""

    event_webhooks_status: ApplicationEventWebhookStatus = ApplicationEventWebhookStatus.DISABLED
    """The status of this application's event webhooks."""

    event_webhooks_types: typing.Sequence[ApplicationEventWebhookType] = ()
    """The webhook event types this application subscribes to."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.flags_new is not None and not self.flags:
            msgspec.structs.force_setattr(self, "flags", self.flags_new)
        if self.guild_id is None and self.guild is not None:
            msgspec.structs.force_setattr(self, "guild_id", self.guild.id)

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


@typing.final
class TokenType(str, enums.Enum):
    """Token types used within Discord clients."""

    BOT = "Bot"
    BASIC = "Basic"
    BEARER = "Bearer"
    USER = "User"


@typing.final
class ApplicationRoleConnectionMetadataRecordType(int, enums.Enum):
    """Represents possible application role connection metadata record types."""

    INTEGER_LESS_THAN_OR_EQUAL = 1
    INTEGER_GREATER_THAN_OR_EQUAL = 2
    INTEGER_EQUAL = 3
    INTEGER_NOT_EQUAL = 4
    DATETIME_LESS_THAN_OR_EQUAL = 5
    DATETIME_GREATER_THAN_OR_EQUAL = 6
    BOOLEAN_EQUAL = 7
    BOOLEAN_NOT_EQUAL = 8


class ApplicationRoleConnectionMetadataRecord(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a role connection metadata record."""

    type: ApplicationRoleConnectionMetadataRecordType
    """The type of metadata value record."""

    key: str
    """Dictionary key for the metadata field."""

    name: str
    """The metadata's field name."""

    description: str
    """The metadata's field description."""

    name_localizations: typing.Mapping[locales.Locale, str] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of name localizations for this metadata field."""

    description_localizations: typing.Mapping[locales.Locale, str] = msgspec.field(default_factory=serde.empty_dict)
    """A mapping of description localizations for this metadata field."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.key)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ApplicationRoleConnectionMetadataRecord):
            return self.key == other.key
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


def get_token_id(token: str) -> snowflakes.Snowflake:
    """Try to get the account ID stored in a user or bot token."""
    try:
        segment = token.split(".", 1)[0]
        segment += "=" * (len(segment) % 4)
        return snowflakes.Snowflake(base64.b64decode(segment))
    except TypeError, ValueError, IndexError:
        msg = "Unexpected token format"
        raise ValueError(msg) from None
