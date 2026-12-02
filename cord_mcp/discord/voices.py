"""Entities that are used to describe voice state on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("VoiceRegion", "VoiceState")

import datetime
import typing

import msgspec

from cord_mcp.discord import guilds, snowflakes


class VoiceState(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a user's voice connection status."""

    channel_id: snowflakes.Snowflake | None = None
    """The ID of the channel this user is connected to, or `None` if leaving voice."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The ID of the guild this voice state is in."""

    is_guild_deafened: bool = msgspec.field(name="deaf", default=False)
    """Whether this user is deafened by the guild."""

    is_guild_muted: bool = msgspec.field(name="mute", default=False)
    """Whether this user is muted by the guild."""

    is_self_deafened: bool = msgspec.field(name="self_deaf", default=False)
    """Whether this user is deafened by their client."""

    is_self_muted: bool = msgspec.field(name="self_mute", default=False)
    """Whether this user is muted by their client."""

    is_streaming: bool = msgspec.field(name="self_stream", default=False)
    """Whether this user is streaming using 'Go Live'."""

    is_suppressed: bool = msgspec.field(name="suppress", default=False)
    """Whether this user is suppressed in a voice/stage context."""

    is_video_enabled: bool = msgspec.field(name="self_video", default=False)
    """Whether this user's camera is enabled."""

    user_id: snowflakes.Snowflake
    """The ID of the user this voice state is for."""

    member: guilds.Member | None = None
    """The guild member this voice state is for, if available."""

    session_id: str
    """The string ID of this voice state's session."""

    requested_to_speak_at: datetime.datetime | None = msgspec.field(name="request_to_speak_timestamp", default=None)
    """When the user requested to speak in a stage channel."""

    @typing.override
    def __hash__(self) -> int:
        return hash((self.guild_id, self.user_id, self.session_id))


class VoiceRegion(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a voice region server."""

    id: str
    """The string ID of this region."""

    name: str
    """The name of this region."""

    is_optimal_location: bool = msgspec.field(name="optimal", default=False)
    """Whether this region's server is closest to the current user's client."""

    is_deprecated: bool = msgspec.field(name="deprecated", default=False)
    """Whether this region is deprecated."""

    is_custom: bool = msgspec.field(name="custom", default=False)
    """Whether this region is custom (e.g. used for events)."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, VoiceRegion):
            return self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)

    @typing.override
    def __str__(self) -> str:
        return self.id
