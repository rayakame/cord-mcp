"""Entities that are used to describe invites on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Invite",
    "InviteCode",
    "InviteFlags",
    "InviteGuild",
    "InviteRole",
    "InviteType",
    "InviteWithMetadata",
    "TargetType",
    "TargetUsersJob",
    "TargetUsersJobStatus",
    "VanityURL",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import (
    applications,
    channels,
    emojis,
    guilds,
    scheduled_events,
    serde,
    snowflakes,
    urls,
    users,
)
from cord_mcp.discord import colors as colors_
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import colours as colours_
    from cord_mcp.discord import files


@typing.final
class TargetType(int, enums.Enum):
    """The target of the invite."""

    STREAM = 1
    """This invite is targeting a "Go Live" stream."""

    EMBEDDED_APPLICATION = 2
    """This invite is targeting an embedded application."""


@typing.final
class InviteType(int, enums.Enum):
    """The type of an invite."""

    GUILD = 0
    """This invite is inviting to a guild."""

    GROUP_DM = 1
    """This invite is inviting to a group DM."""

    FRIEND = 2
    """This invite is a friend invite, inviting directly to a user."""


@typing.final
class InviteFlags(enums.Flag):
    """The flags of a guild invite."""

    NONE = 0
    """No flags set."""

    IS_GUEST_INVITE = 1 << 0
    """This invite is a guest invite for a voice channel."""


@typing.final
class TargetUsersJobStatus(int, enums.Enum):
    """The status of an invite's target users processing job."""

    UNSPECIFIED = 0
    PROCESSING = 1
    COMPLETED = 2
    FAILED = 3


class InviteCode:
    """A representation of a guild/channel invite."""

    __slots__: typing.Sequence[str] = ()

    @property
    def code(self) -> str:
        """Code for this invite."""
        raise NotImplementedError

    @typing.override
    def __str__(self) -> str:
        return f"https://discord.gg/{self.code}"


class VanityURL(msgspec.Struct, InviteCode, frozen=True, kw_only=True):
    """A special case invite object that represents a guild's vanity URL."""

    code: str
    """The code for this invite."""

    uses: int = 0
    """The amount of times this invite has been used."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.code)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, VanityURL):
            return self.code == other.code
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class InviteGuild(guilds.PartialGuild, frozen=True, kw_only=True):
    """Represents the partial data of a guild that is attached to invites."""

    features: typing.Sequence[guilds.GuildFeature] = ()
    """A list of the features in this guild."""

    splash_hash: str | None = msgspec.field(name="splash", default=None)
    """The hash of the splash for the guild, if there is one."""

    banner_hash: str | None = msgspec.field(name="banner", default=None)
    """The hash for the guild's banner, if set."""

    description: str | None = None
    """The guild's description."""

    verification_level: guilds.GuildVerificationLevel = guilds.GuildVerificationLevel.NONE
    """The verification level required for a user to participate in this guild."""

    vanity_url_code: str | None = None
    """The vanity URL code for the guild's vanity URL."""

    welcome_screen: guilds.WelcomeScreen | None = None
    """The welcome screen of a community guild shown to new members, if set."""

    nsfw_level: guilds.GuildNSFWLevel = guilds.GuildNSFWLevel.DEFAULT
    """The NSFW level of the guild."""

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


def _default_gradient() -> colors_.ColorGradient:
    return colors_.ColorGradient(primary_color=colors_.Color(0), secondary_color=None, tertiary_color=None)


class InviteRole(guilds.PartialRole, frozen=True, kw_only=True):
    """Represents the partial role objects attached to an invite."""

    color: colors_.Color = colors_.Color(0)
    """The colour of this role."""

    colors: colors_.ColorGradient = msgspec.field(default_factory=_default_gradient)
    """The colors of this role."""

    position: int = 0
    """The position of this role in the role hierarchy."""

    icon_hash: str | None = msgspec.field(name="icon", default=None)
    """Hash of the role's icon if set, else `None`."""

    unicode_emoji: emojis.UnicodeEmoji | None = None
    """Unicode emoji that makes up the role's icon, if set."""

    def __post_init__(self) -> None:
        if (
            self.color != 0
            and self.colors.primary_color == 0
            and self.colors.secondary_color is None
            and self.colors.tertiary_color is None
        ):
            msgspec.structs.force_setattr(self, "colors", colors_.ColorGradient.of(self.color))

    @property
    def colour(self) -> colours_.Colour:
        """Alias for the `color` field."""
        return self.color

    @property
    def colours(self) -> colours_.ColourGradient:
        """Alias for the `colors` field."""
        return self.colors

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


class Invite(msgspec.Struct, InviteCode, frozen=True, kw_only=True):
    """Represents an invite that's used to add users to a guild or group DM."""

    code: str
    """The code for this invite."""

    type: InviteType = InviteType.GUILD
    """The type of this invite."""

    guild: InviteGuild | None = None
    """The partial object of the guild this invite belongs to, if provided."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild this invite belongs to."""

    if typing.TYPE_CHECKING:
        channel: channels.PartialChannel | None = None
    else:
        channel: channels.RawPartialChannel | None = None
    """The partial object of the channel this invite targets, if provided."""

    channel_id: snowflakes.Snowflake | None = None
    """The ID of the channel this invite targets."""

    inviter: users.User | None = None
    """The object of the user who created this invite."""

    target_type: TargetType | None = None
    """The type of the target of this invite, if applicable."""

    target_user: users.User | None = None
    """The object of the user who this invite targets, if set."""

    target_application: applications.InviteApplication | None = None
    """The embedded application this invite targets, if applicable."""

    if typing.TYPE_CHECKING:
        guild_scheduled_event: scheduled_events.ScheduledEvent | None = None
    else:
        guild_scheduled_event: scheduled_events.ConcreteScheduledEvent | None = None
    """The scheduled event data attached to this invite, if any."""

    flags: InviteFlags = InviteFlags.NONE
    """The flags of this guild invite."""

    roles: typing.Sequence[InviteRole] = ()
    """The partial objects of the roles assigned to the user upon accepting this invite."""

    role_ids: typing.Sequence[snowflakes.Snowflake] = ()
    """The IDs of the roles assigned to the user upon accepting this invite."""

    approximate_active_member_count: int | None = msgspec.field(name="approximate_presence_count", default=None)
    """The approximate amount of presences in this invite's guild."""

    approximate_member_count: int | None = None
    """The approximate amount of members in this invite's guild."""

    expires_at: datetime.datetime | None = None
    """When this invite will expire, if set."""

    def __post_init__(self) -> None:
        if self.guild_id is None and self.guild is not None:
            msgspec.structs.force_setattr(self, "guild_id", self.guild.id)
        if self.channel_id is None and self.channel is not None:
            msgspec.structs.force_setattr(self, "channel_id", self.channel.id)
        if not self.role_ids and self.roles:
            msgspec.structs.force_setattr(self, "role_ids", tuple(role.id for role in self.roles))

    @typing.override
    def __hash__(self) -> int:
        return hash(self.code)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Invite):
            return self.code == other.code
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class InviteWithMetadata(Invite, frozen=True, kw_only=True):
    """Extends the base `Invite` object with usage and expiry metadata."""

    uses: int = 0
    """The amount of times this invite has been used."""

    max_uses: int | None = None
    """The limit for how many times this invite can be used before it expires, or `None` if unlimited."""

    max_age: serde.SecondsDelta | None = None
    """The timedelta of how long this invite will be valid for, or `None` if unlimited."""

    is_temporary: bool = msgspec.field(name="temporary", default=False)
    """Whether this invite grants temporary membership."""

    created_at: datetime.datetime
    """When this invite was created."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.max_uses is not None and self.max_uses <= 0:
            msgspec.structs.force_setattr(self, "max_uses", None)
        if self.max_age is not None:
            if self.max_age.total_seconds() <= 0:
                msgspec.structs.force_setattr(self, "max_age", None)
                msgspec.structs.force_setattr(self, "expires_at", None)
            elif self.expires_at is None:
                msgspec.structs.force_setattr(self, "expires_at", self.created_at + self.max_age)

    @property
    def uses_left(self) -> int | None:
        """Return the number of uses left for this invite, or `None` if unlimited."""
        if self.max_uses:
            return self.max_uses - self.uses
        return None


class TargetUsersJob(msgspec.Struct, frozen=True, kw_only=True):
    """The status of the job which processes an invite's target users file."""

    status: TargetUsersJobStatus
    """The status of this job."""

    total_users: int
    """The total amount of users this job has to process."""

    processed_users: int
    """The amount of users this job has processed so far."""

    created_at: datetime.datetime
    """When this job was created."""

    completed_at: datetime.datetime | None = None
    """When this job was completed, if it has been."""

    error_message: str | None = None
    """The message describing why this job failed, if it did."""
