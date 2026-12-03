# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
"""Events relating to specific shards events."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ChannelInfo",
    "ChannelInfoEvent",
    "MemberChunkEvent",
    "RequestGuildMembersRateLimitedEvent",
    "ShardConnectedEvent",
    "ShardDisconnectedEvent",
    "ShardEvent",
    "ShardPayloadEvent",
    "ShardRateLimitedEvent",
    "ShardReadyEvent",
    "ShardResumedEvent",
    "ShardStateEvent",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import applications, guilds, serde, snowflakes, users
from cord_mcp.discord import presences as presences_
from cord_mcp.discord.events import base_events
from cord_mcp.discord.internal import collections


class ShardEvent(base_events.Event, frozen=True, kw_only=True):
    """Base class for any event that was shard-specific."""

    shard_id: int = 0
    """ID of the shard that received this event."""


class ShardPayloadEvent(ShardEvent, frozen=True, kw_only=True):
    """Event fired for most shard events with their raw payload.

    !!! note
        This will only be dispatched for real dispatch events received from
        Discord and not artificial events like the [`cord_mcp.discord.events.shard_events.ShardStateEvent`][] events.
    """

    name: str
    """Name of the received event."""

    payload: typing.Mapping[str, typing.Any]
    """The raw payload for this event."""


class ShardStateEvent(ShardEvent, frozen=True, kw_only=True):
    """Base class for any event concerning the state/connectivity of a shard.

    This currently wraps connection/disconnection/ready/resumed events only.
    """


class ShardConnectedEvent(ShardStateEvent, frozen=True, kw_only=True):
    """Event fired when a shard successfully connects."""


class ShardDisconnectedEvent(ShardStateEvent, frozen=True, kw_only=True):
    """Event fired when a shard disconnects."""


class ShardReadyEvent(ShardStateEvent, frozen=True, kw_only=True):
    """Event fired when a shard declares it is ready."""

    actual_gateway_version: int
    """Actual gateway version being used."""

    resume_gateway_url: str
    """The URL to use to when reconnecting to the gateway."""

    session_id: str
    """ID for this session."""

    my_user: users.OwnUser
    """User for the authenticated account this connection is authenticated with."""

    unavailable_guilds: typing.Sequence[snowflakes.Snowflake]
    """Sequence of the IDs for all guilds the authenticated account is currently in.

    All guilds will start off "unavailable" and should become available after
    a few seconds of connecting one-by-one.
    """

    application_id: snowflakes.Snowflake | None = None
    """ID of the application this ready event is for, or `None` for user accounts."""

    application_flags: applications.ApplicationFlags = applications.ApplicationFlags(0)
    """Flags of the application this ready event is for, or zero for user accounts."""


class ShardResumedEvent(ShardStateEvent, frozen=True, kw_only=True):
    """Event fired when a shard resumes an existing session."""


class ShardRateLimitedEvent(ShardEvent, frozen=True, kw_only=True):
    """Event fired when a gateway operation is rate limited on a shard."""

    opcode: int
    """Opcode of the gateway operation that was rate limited."""

    retry_after: float
    """How many seconds to wait before the operation can be retried."""

    meta: typing.Mapping[str, typing.Any]
    """The raw metadata for the operation that was rate limited."""


class RequestGuildMembersRateLimitedEvent(ShardRateLimitedEvent, frozen=True, kw_only=True):
    """Event fired when requesting guild members is rate limited on a shard."""

    guild_id: snowflakes.Snowflake
    """ID of the guild members were requested for."""

    nonce: str | None = None
    """The nonce sent in the request that was rate limited, if any."""


class MemberChunkEvent(ShardEvent, frozen=True, kw_only=True):
    """Event fired when a member chunk payload is received on a gateway shard."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this member chunk belongs to."""

    members: typing.Mapping[snowflakes.Snowflake, guilds.Member]
    """Mapping of user IDs to the objects of the members in this chunk."""

    chunk_index: int
    """Zero-indexed position of this within the queued up chunks for this request."""

    chunk_count: int
    """Total number of expected chunks for the request this is associated with."""

    not_found: typing.Sequence[snowflakes.Snowflake] = ()
    """Sequence of the snowflakes that were not found while making this request.

    This is only applicable when user IDs are specified while making the
    member request the chunk is associated with.
    """

    presences: typing.Mapping[snowflakes.Snowflake, presences_.MemberPresence] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of user IDs to found member presence objects."""

    nonce: str | None = None
    """String nonce used to identify the request member chunks are associated with.

    This is the nonce value passed while requesting member chunks or [`None`][]
    if there was no nonce passed.
    """

    @typing.overload
    def __getitem__(self, index_or_slice: int, /) -> guilds.Member: ...

    @typing.overload
    def __getitem__(self, index_or_slice: slice, /) -> typing.Sequence[guilds.Member]: ...

    def __getitem__(self, index_or_slice: int | slice, /) -> guilds.Member | typing.Sequence[guilds.Member]:
        return collections.get_index_or_slice(self.members, index_or_slice)

    def __iter__(self) -> typing.Iterator[guilds.Member]:
        return iter(self.members.values())

    def __len__(self) -> int:
        return len(self.members)


class ChannelInfo(msgspec.Struct, frozen=True, kw_only=True):
    """Ephemeral information for a channel in a guild.

    This is sent as part of a [`cord_mcp.discord.events.shard_events.ChannelInfoEvent`][].
    """

    channel_id: snowflakes.Snowflake
    """ID of the channel this information is for."""

    status: str | None = None
    """The voice channel status.

    This will be [`None`][] if no status is set or the field was not
    requested.
    """

    voice_start_time: datetime.datetime | None = None
    """When the ongoing voice session started.

    This will be [`None`][] if there is no ongoing voice session or the
    field was not requested.
    """


class ChannelInfoEvent(ShardEvent, frozen=True, kw_only=True):
    """Event fired when a channel info payload is received on a gateway shard."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    channels: typing.Mapping[snowflakes.Snowflake, ChannelInfo]
    """Mapping of channel IDs to the ephemeral information of the guild's channels."""
