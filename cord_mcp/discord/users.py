"""Entities that are used to describe Users on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AvatarDecoration",
    "Collectibles",
    "Nameplate",
    "NameplatePalette",
    "OwnUser",
    "PartialUser",
    "PartialUserImpl",
    "PremiumType",
    "PrimaryGuild",
    "User",
    "UserFlag",
    "UserImpl",
)

import typing

import msgspec

from cord_mcp.discord import colors, locales, serde, snowflakes, urls
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import files


@typing.final
class UserFlag(enums.Flag):
    """The known user flags that represent account badges."""

    NONE = 0
    DISCORD_EMPLOYEE = 1 << 0
    PARTNERED_SERVER_OWNER = 1 << 1
    HYPESQUAD_EVENTS = 1 << 2
    BUG_HUNTER_LEVEL_1 = 1 << 3
    HYPESQUAD_BRAVERY = 1 << 6
    HYPESQUAD_BRILLIANCE = 1 << 7
    HYPESQUAD_BALANCE = 1 << 8
    EARLY_SUPPORTER = 1 << 9
    TEAM_USER = 1 << 10
    BUG_HUNTER_LEVEL_2 = 1 << 14
    VERIFIED_BOT = 1 << 16
    EARLY_VERIFIED_DEVELOPER = 1 << 17
    DISCORD_CERTIFIED_MODERATOR = 1 << 18
    BOT_HTTP_INTERACTIONS = 1 << 19
    SPAMMER = 1 << 20
    ACTIVE_DEVELOPER = 1 << 22
    PROVISIONAL_ACCOUNT = 1 << 23
    QUARANTINED = 1 << 44
    COLLABORATOR = 1 << 50
    RESTRICTED_COLLABORATOR = 1 << 51


@typing.final
class PremiumType(int, enums.Enum):
    """The types of Nitro."""

    NONE = 0
    NITRO_CLASSIC = 1
    NITRO = 2
    NITRO_BASIC = 3


class AvatarDecoration(msgspec.Struct, frozen=True, kw_only=True):
    """Data for an avatar decoration."""

    asset_hash: str = msgspec.field(name="asset")
    """The hash of the asset."""

    sku_id: snowflakes.Snowflake
    """The ID of the asset's SKU."""

    expires_at: serde.UnixSecondsDatetime | None = None
    """The datetime at which the user will no longer have access to the avatar decoration."""

    def make_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "APNG"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL:
        """Generate the image URL for this avatar decoration."""
        animated = self.asset_hash.startswith("a_")
        resolved_format = (
            ("APNG" if animated else "PNG") if file_format is msgspec.UNSET or not file_format else file_format
        )
        return routes.CDN_AVATAR_DECORATION.compile_to_file(
            urls.MEDIA_PROXY_URL, hash=self.asset_hash, size=size, file_format=resolved_format, lossless=lossless
        )


@typing.final
class NameplatePalette(str, enums.Enum):
    """The background color of a nameplate."""

    CRIMSON = "crimson"
    BERRY = "berry"
    SKY = "sky"
    TEAL = "teal"
    FOREST = "forest"
    BUBBLE_GUM = "bubble_gum"
    VIOLET = "violet"
    COBALT = "cobalt"
    CLOVER = "clover"
    LEMON = "lemon"
    WHITE = "white"


class Nameplate(msgspec.Struct, frozen=True, kw_only=True):
    """Data for a nameplate collectible."""

    sku_id: snowflakes.Snowflake
    """The ID of the nameplate's SKU."""

    asset: str
    """The path of the nameplate's asset."""

    label: str
    """The label of the nameplate."""

    palette: NameplatePalette
    """The background color of the nameplate."""


class Collectibles(msgspec.Struct, frozen=True, kw_only=True):
    """The collectibles of a user, excluding avatar decorations and profile effects."""

    nameplate: Nameplate | None = None
    """The nameplate of the user, if they have one."""


class PrimaryGuild(msgspec.Struct, frozen=True, kw_only=True):
    """Data for the user's primary guild."""

    identity_guild_id: snowflakes.Snowflake | None = None
    """The user's identity guild's ID."""

    identity_enabled: bool | None = None
    """Whether the identity is enabled."""

    tag: str | None = None
    """The text for the guild tag."""

    badge_hash: str | None = msgspec.field(name="badge", default=None)
    """The guild tag badge hash."""

    def make_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL:
        """Generate the image URL for this primary guild badge."""
        resolved_format = "PNG" if file_format is msgspec.UNSET or not file_format else file_format

        if self.identity_guild_id is None or self.badge_hash is None:
            error = "Missing identity guild ID and/or badge hash."
            raise ValueError(error)

        return routes.CDN_PRIMARY_GUILD_BADGE.compile_to_file(
            urls.CDN_URL,
            guild_id=self.identity_guild_id,
            hash=self.badge_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )


class PartialUser(snowflakes.Unique, frozen=True, kw_only=True):
    """Partial user model where omitted fields remain `msgspec.UNSET`."""

    discriminator: serde.UnsetOr[str] = msgspec.UNSET
    """Four-digit discriminator for the user, or `"0"` if migrated."""

    username: serde.UnsetOr[str] = msgspec.UNSET
    """Username of the user."""

    global_name: serde.UnsetNoneOr[str] = msgspec.UNSET
    """Global name of the user."""

    avatar_decoration: serde.UnsetNoneOr[AvatarDecoration] = msgspec.field(
        name="avatar_decoration_data", default=msgspec.UNSET
    )
    """Avatar decoration of the user, if set."""

    collectibles: serde.UnsetNoneOr[Collectibles] = msgspec.UNSET
    """Collectibles of the user, if set."""

    avatar_hash: serde.UnsetNoneOr[str] = msgspec.field(name="avatar", default=msgspec.UNSET)
    """Avatar hash of the user, if set."""

    banner_hash: serde.UnsetNoneOr[str] = msgspec.field(name="banner", default=msgspec.UNSET)
    """Banner hash of the user, if set."""

    accent_color: serde.UnsetNoneOr[colors.Color] = msgspec.UNSET
    """Custom banner color for the user, if set."""

    is_bot: serde.UnsetOr[bool] = msgspec.field(name="bot", default=msgspec.UNSET)
    """Whether this user is a bot account."""

    is_system: serde.UnsetOr[bool] = msgspec.field(name="system", default=msgspec.UNSET)
    """Whether this user is a system account."""

    flags: serde.UnsetOr[UserFlag] = msgspec.field(name="public_flags", default=msgspec.UNSET)
    """Public flags for this user."""

    primary_guild: serde.UnsetNoneOr[PrimaryGuild] = msgspec.UNSET
    """The user's primary guild tag."""

    @property
    def accent_colour(self) -> serde.UnsetNoneOr[colors.Color]:
        """Alias for `accent_color`."""
        return self.accent_color

    @property
    def display_name(self) -> serde.UnsetNoneOr[str]:
        """Return the user's global name if set, otherwise username."""
        if self.global_name is not msgspec.UNSET and self.global_name:
            return self.global_name
        return self.username

    @property
    def mention(self) -> str:
        """Return a raw mention string for the given user."""
        return f"<@{self.id}>"

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, PartialUser):
            return self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)

    @typing.override
    def __str__(self) -> str:
        if self.username is msgspec.UNSET or self.discriminator is msgspec.UNSET:
            return f"Partial user ID {self.id}"
        if self.discriminator == "0":
            return self.username
        return f"{self.username}#{self.discriminator}"


class User(PartialUser, frozen=True, kw_only=True):
    """Concrete Discord user model."""

    username: str  # pyright: ignore[reportGeneralTypeIssues]
    """The user's username."""

    discriminator: str = "0"
    """The user's discriminator (`"0"` for migrated accounts)."""

    global_name: str | None = None
    """The user's global name."""

    avatar_decoration: AvatarDecoration | None = msgspec.field(name="avatar_decoration_data", default=None)
    """Avatar decoration of the user, if they have one."""

    collectibles: Collectibles | None = None
    """Collectibles of the user, if they have any."""

    avatar_hash: str | None = msgspec.field(name="avatar", default=None)
    """The user's avatar hash, if they have one."""

    banner_hash: str | None = msgspec.field(name="banner", default=None)
    """Banner hash of the user, if they have one."""

    accent_color: colors.Color | None = None
    """The custom banner color for the user, if set."""

    is_bot: bool = msgspec.field(name="bot", default=False)
    """Whether this user is a bot account."""

    is_system: bool = msgspec.field(name="system", default=False)
    """Whether this user is a system account."""

    flags: UserFlag = msgspec.field(name="public_flags", default=UserFlag.NONE)
    """The public flags for this user."""

    primary_guild: PrimaryGuild | None = None
    """The user's primary guild tag."""

    @property
    @typing.override
    def accent_colour(self) -> colors.Color | None:
        return self.accent_color

    @property
    @typing.override
    def display_name(self) -> str:
        return self.global_name or self.username

    @property
    def default_avatar_url(self) -> files.URL:
        """Default avatar URL for this user."""
        if self.discriminator == "0":
            return routes.CDN_DEFAULT_USER_AVATAR.compile_to_file(
                urls.CDN_URL, style=(self.id >> 22) % 6, file_format="PNG"
            )
        return routes.CDN_DEFAULT_USER_AVATAR.compile_to_file(
            urls.CDN_URL, style=int(self.discriminator) % 5, file_format="PNG"
        )

    @property
    def display_avatar_decoration(self) -> AvatarDecoration | None:
        """Display avatar decoration for the user, if set."""
        return self.avatar_decoration

    @property
    def display_collectibles(self) -> Collectibles | None:
        """Display collectibles for the user, if set."""
        return self.collectibles

    @property
    def display_avatar_url(self) -> files.URL:
        """Display avatar URL for this user."""
        return self.make_avatar_url() or self.default_avatar_url

    @property
    def display_banner_url(self) -> files.URL | None:
        """Display banner URL for this user, if set."""
        return self.make_banner_url()

    def make_avatar_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the avatar URL for this user, if set."""
        if self.avatar_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.avatar_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_USER_AVATAR.compile_to_file(
            urls.CDN_URL,
            user_id=self.id,
            hash=self.avatar_hash,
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
        """Generate the banner URL for this user, if set."""
        if self.banner_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.banner_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_USER_BANNER.compile_to_file(
            urls.CDN_URL,
            user_id=self.id,
            hash=self.banner_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )


class OwnUser(User, frozen=True, kw_only=True):
    """Represents the authenticated bot/account user."""

    is_mfa_enabled: bool = msgspec.field(name="mfa_enabled", default=False)
    """Whether the user's account has multi-factor authentication enabled."""

    locale: locales.Locale | None = None
    """The user's set locale."""

    is_verified: bool | None = msgspec.field(name="verified", default=None)
    """Whether the email for this user's account has been verified."""

    email: str | None = None
    """The user's set email."""

    flags: UserFlag = msgspec.field(name="flags", default=UserFlag.NONE)
    """Flags for the authenticated user."""

    premium_type: PremiumType | None = None
    """The type of Nitro subscription this user account has."""


PartialUserImpl = PartialUser
UserImpl = User
