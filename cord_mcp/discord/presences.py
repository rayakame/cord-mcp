"""Entities that are used to describe member presences and activities on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Activity",
    "ActivityAssets",
    "ActivityFlag",
    "ActivityParty",
    "ActivitySecret",
    "ActivityTimestamps",
    "ActivityType",
    "ClientStatus",
    "MemberPresence",
    "RichActivity",
    "Status",
)

import typing

import msgspec

from cord_mcp.discord import emojis as emojis_
from cord_mcp.discord import files, serde, snowflakes, urls, users
from cord_mcp.discord.internal import enums, routes


@typing.final
class ActivityType(int, enums.Enum):
    """The activity type."""

    PLAYING = 0
    """Shows up as `Playing <name>`."""

    STREAMING = 1
    """Shows up as `Streaming` and links to a Twitch or YouTube stream/video."""

    LISTENING = 2
    """Shows up as `Listening to <name>`."""

    WATCHING = 3
    """Shows up as `Watching <name>`."""

    CUSTOM = 4
    """Shows up as `<emoji> <name>`."""

    COMPETING = 5
    """Shows up as `Competing in <name>`."""


class ActivityTimestamps(msgspec.Struct, frozen=True, kw_only=True):
    """The datetimes for the start and/or end of an activity session."""

    start: serde.UnixMillisDatetime | None = None
    """When this activity's session was started, if applicable."""

    end: serde.UnixMillisDatetime | None = None
    """When this activity's session will end, if applicable."""


class ActivityParty(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent activity groups of users."""

    id: str | None = None
    """The string id of this party instance, if set."""

    current_size: int | None = None
    """Current size of this party, if applicable."""

    max_size: int | None = None
    """Maximum size of this party, if applicable."""

    size: typing.Sequence[int] | None = None
    """Wire `[current_size, max_size]` array unpacked into `current_size` and `max_size`."""

    def __post_init__(self) -> None:
        if self.size is not None and len(self.size) >= 2:
            if self.current_size is None:
                msgspec.structs.force_setattr(self, "current_size", int(self.size[0]))
            if self.max_size is None:
                msgspec.structs.force_setattr(self, "max_size", int(self.size[1]))

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)


_DYNAMIC_URLS = {"mp": urls.MEDIA_PROXY_URL + "/{}"}


class ActivityAssets(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent possible assets for an activity."""

    application_id: snowflakes.Snowflake | None = None
    """Application ID owning this asset, if known."""

    large_image: str | None = None
    """The ID of the asset's large image, if set."""

    large_text: str | None = None
    """The text that'll appear when hovering over the large image, if set."""

    small_image: str | None = None
    """The ID of the asset's small image, if set."""

    small_text: str | None = None
    """The text that'll appear when hovering over the small image, if set."""

    def _make_asset_url(
        self,
        *,
        asset: str | None,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        if asset is None:
            return None

        try:
            resource, identifier = asset.split(":", 1)
            return files.URL(url=_DYNAMIC_URLS[resource].format(identifier))
        except KeyError:
            msg = "Unknown asset type"
            raise RuntimeError(msg) from None
        except ValueError:
            assert self.application_id is not None
            return routes.CDN_APPLICATION_ASSET.compile_to_file(
                urls.CDN_URL,
                application_id=self.application_id,
                hash=asset,
                size=size,
                file_format=file_format,
                lossless=lossless,
            )

    def make_large_image_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the large image asset URL for this application, if set."""
        return self._make_asset_url(asset=self.large_image, file_format=file_format, size=size, lossless=lossless)

    def make_small_image_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the small image asset URL for this application, if set."""
        return self._make_asset_url(asset=self.small_image, file_format=file_format, size=size, lossless=lossless)


class ActivitySecret(msgspec.Struct, frozen=True, kw_only=True):
    """The secrets used for interacting with an activity party."""

    join: str | None = None
    """The secret used for joining a party, if applicable."""

    spectate: str | None = None
    """The secret used for spectating a party, if applicable."""

    match: str | None = None
    """The secret used for matching a party, if applicable."""


@typing.final
class ActivityFlag(enums.Flag):
    """Flags that describe what an activity includes."""

    INSTANCE = 1 << 0
    JOIN = 1 << 1
    SPECTATE = 1 << 2
    JOIN_REQUEST = 1 << 3
    SYNC = 1 << 4
    PLAY = 1 << 5
    PARTY_PRIVACY_FRIENDS = 1 << 6
    PARTY_PRIVACY_VOICE_CHANNEL = 1 << 7
    EMBEDDED = 1 << 8


class Activity(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a regular activity that can be associated with a presence."""

    name: str
    """The activity name."""

    state: str | None = None
    """The activity's state, if set."""

    url: str | None = None
    """The activity URL, if set."""

    type: ActivityType = ActivityType.PLAYING
    """The activity type."""

    def __post_init__(self) -> None:
        if not isinstance(self.type, ActivityType):  # pyright: ignore[reportUnnecessaryIsInstance]
            msgspec.structs.force_setattr(self, "type", ActivityType(self.type))

    @typing.override
    def __str__(self) -> str:
        return self.name


class RichActivity(Activity, frozen=True, kw_only=True):
    """Represents a rich activity that can be associated with a presence."""

    created_at: serde.UnixMillisDatetime | None = None
    """When this activity was added to the user's session."""

    timestamps: ActivityTimestamps | None = None
    """The timestamps for when this activity's current state will start and end, if applicable."""

    application_id: snowflakes.Snowflake | None = None
    """The ID of the application this activity is for, if applicable."""

    details: str | None = None
    """The text that describes what the activity's target is doing, if set."""

    emoji: emojis_.Emoji | None = None
    """The emoji of this activity, if it is a custom status and set."""

    party: ActivityParty | None = None
    """Information about the party associated with this activity, if set."""

    assets: ActivityAssets | None = None
    """Images and their hover over text for the activity."""

    secrets: ActivitySecret | None = None
    """Secrets for Rich Presence joining and spectating."""

    is_instance: bool | None = msgspec.field(name="instance", default=None)
    """Whether this activity is an instanced game session."""

    flags: ActivityFlag | None = None
    """Flags that describe what the activity includes, if present."""

    buttons: typing.Sequence[str] = ()
    """A sequence of up to 2 of the button labels shown in this rich presence."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.assets is not None and self.assets.application_id is None and self.application_id is not None:
            msgspec.structs.force_setattr(
                self, "assets", msgspec.structs.replace(self.assets, application_id=self.application_id)
            )


@typing.final
class Status(str, enums.Enum):
    """The status of a member."""

    ONLINE = "online"
    IDLE = "idle"
    DO_NOT_DISTURB = "dnd"
    OFFLINE = "offline"
    UNKNOWN = "unknown"
    """Used for the initial user-token IDENTIFY to keep the account's current status."""


class ClientStatus(msgspec.Struct, frozen=True, kw_only=True):
    """The client statuses for this member."""

    desktop: Status = Status.OFFLINE
    """The status of the target user's desktop session."""

    mobile: Status = Status.OFFLINE
    """The status of the target user's mobile session."""

    web: Status = Status.OFFLINE
    """The status of the target user's web session."""

    vr: Status = Status.OFFLINE
    """The status of the target user's virtual reality session."""


class MemberPresence(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent a guild member's presence."""

    user_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the user this presence belongs to."""

    user: users.PartialUser | None = None
    """Wire partial user object from Gateway `PRESENCE_UPDATE`, if present."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild this presence belongs to."""

    visible_status: Status = msgspec.field(name="status", default=Status.OFFLINE)
    """This user's current status being displayed by the client."""

    activities: typing.Sequence[RichActivity] = ()
    """All active user activities."""

    client_status: ClientStatus = msgspec.field(default_factory=ClientStatus)
    """Platform-specific user statuses."""

    def __post_init__(self) -> None:
        if self.user_id == 0 and self.user is not None:
            msgspec.structs.force_setattr(self, "user_id", self.user.id)

    @typing.override
    def __hash__(self) -> int:
        return hash((self.guild_id, self.user_id))
