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
"""Events that fire when channels are modified.

This does not include message events, nor reaction events.
"""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ChannelEvent",
    "DMChannelEvent",
    "DMPinsUpdateEvent",
    "GuildChannelCreateEvent",
    "GuildChannelDeleteEvent",
    "GuildChannelEvent",
    "GuildChannelUpdateEvent",
    "GuildPinsUpdateEvent",
    "GuildThreadAccessEvent",
    "GuildThreadCreateEvent",
    "GuildThreadDeleteEvent",
    "GuildThreadEvent",
    "GuildThreadUpdateEvent",
    "InviteCreateEvent",
    "InviteDeleteEvent",
    "InviteEvent",
    "PinsUpdateEvent",
    "ThreadListSyncEvent",
    "ThreadMembersUpdateEvent",
    "WebhookUpdateEvent",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import channels, guilds, intents, invites, presences, serde, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILDS, intents.Intents.DM_MESSAGES)
class ChannelEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any channel-bound event in guilds or private messages."""

    @property
    def channel_id(self) -> snowflakes.Snowflake:
        """ID of the channel the event relates to."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildChannelEvent(ChannelEvent, frozen=True, kw_only=True):
    """Event base for any channel-bound event in guilds."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event relates to."""
        raise NotImplementedError


class DMChannelEvent(ChannelEvent, frozen=True, kw_only=True):
    """Event base for any channel-bound event in private messages."""


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildChannelCreateEvent(GuildChannelEvent, frozen=True, kw_only=True):
    """Event fired when a guild channel is created."""

    channel: channels.PermissibleGuildChannel
    """Guild channel that this event represents."""

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self.channel.id

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.channel.guild_id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildChannelUpdateEvent(GuildChannelEvent, frozen=True, kw_only=True):
    """Event fired when a guild channel is edited."""

    channel: channels.PermissibleGuildChannel
    """Guild channel that this event represents."""

    old_channel: channels.PermissibleGuildChannel | None = None
    """The old guild channel object, if previously cached."""

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self.channel.id

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.channel.guild_id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildChannelDeleteEvent(GuildChannelEvent, frozen=True, kw_only=True):
    """Event fired when a guild channel is deleted."""

    channel: channels.PermissibleGuildChannel
    """Guild channel that this event represents."""

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self.channel.id

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.channel.guild_id


@base_events.requires_intents(intents.Intents.DM_MESSAGES, intents.Intents.GUILDS)
class PinsUpdateEvent(ChannelEvent, frozen=True, kw_only=True):
    """Base event fired when a message is pinned/unpinned in a channel."""

    channel_id: snowflakes.Snowflake
    """ID of the channel the event relates to."""

    last_pin_timestamp: datetime.datetime | None = None
    """Datetime of when the most recent message was pinned in the channel.

    Will be [`None`][] if nothing is pinned or the information is
    unavailable.
    """


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildPinsUpdateEvent(PinsUpdateEvent, frozen=True, kw_only=True):
    """Event fired when a message is pinned/unpinned in a guild channel."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""


@base_events.requires_intents(intents.Intents.DM_MESSAGES)
class DMPinsUpdateEvent(PinsUpdateEvent, frozen=True, kw_only=True):
    """Event fired when a message is pinned/unpinned in a private channel."""


@base_events.requires_intents(intents.Intents.GUILD_INVITES)
class InviteEvent(GuildChannelEvent, frozen=True, kw_only=True):
    """Base event type for guild invite updates."""

    @property
    def code(self) -> str:
        """Code that is used in the URL for the invite."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILD_INVITES)
class InviteCreateEvent(InviteEvent, frozen=True, kw_only=True):
    """Event fired when an invite is created in a channel."""

    invite: invites.InviteWithMetadata
    """Invite that was created."""

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        assert self.invite.channel_id is not None
        return self.invite.channel_id

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        assert self.invite.guild_id is not None
        return self.invite.guild_id

    @property
    @typing.override
    def code(self) -> str:
        return self.invite.code


@base_events.requires_intents(intents.Intents.GUILD_INVITES)
class InviteDeleteEvent(InviteEvent, frozen=True, kw_only=True):
    """Event fired when an invite is deleted from a channel."""

    channel_id: snowflakes.Snowflake
    """ID of the channel the event relates to."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    code: str
    """Code that is used in the URL for the invite."""

    old_invite: invites.InviteWithMetadata | None = None
    """Object of the old cached invite, if previously cached."""


@base_events.requires_intents(intents.Intents.GUILD_WEBHOOKS)
class WebhookUpdateEvent(GuildChannelEvent, frozen=True, kw_only=True):
    """Event fired when a webhook is created/updated/deleted in a channel."""

    channel_id: snowflakes.Snowflake
    """ID of the channel the event relates to."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""


@base_events.requires_intents(intents.Intents.GUILDS, intents.Intents.GUILDS | intents.Intents.GUILD_MEMBERS)
class GuildThreadEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any event that is related to a guild thread."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild this event is for."""
        raise NotImplementedError

    @property
    def thread_id(self) -> snowflakes.Snowflake:
        """ID of the thread this event is for."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildThreadAccessEvent(GuildThreadEvent, frozen=True, kw_only=True):
    """Event fired when you're given access to an existing private thread."""

    thread: channels.GuildThreadChannel
    """The thread that you've been given access to."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.thread.guild_id

    @property
    @typing.override
    def thread_id(self) -> snowflakes.Snowflake:
        return self.thread.id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildThreadCreateEvent(GuildThreadEvent, frozen=True, kw_only=True):
    """Event fired when a new thread is created.

    This event is fired when you create a private thread or anybody creates
    a public thread in a channel you can access.
    """

    thread: channels.GuildThreadChannel
    """The thread that was created."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.thread.guild_id

    @property
    @typing.override
    def thread_id(self) -> snowflakes.Snowflake:
        return self.thread.id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildThreadUpdateEvent(GuildThreadEvent, frozen=True, kw_only=True):
    """Event fired when a thread is updated."""

    thread: channels.GuildThreadChannel
    """The thread that was updated."""

    old_thread: channels.GuildThreadChannel | None = None
    """The old thread object, if previously cached."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.thread.guild_id

    @property
    @typing.override
    def thread_id(self) -> snowflakes.Snowflake:
        return self.thread.id


@base_events.requires_intents(intents.Intents.GUILDS)
class GuildThreadDeleteEvent(GuildThreadEvent, frozen=True, kw_only=True):
    """Event fired when a thread is deleted."""

    thread_id: snowflakes.Snowflake
    """ID of the thread this event is for."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    parent_id: snowflakes.Snowflake
    """The ID of the channel that the thread was deleted from."""

    type: channels.ChannelType
    """The type of thread that was deleted."""


@base_events.requires_intents(intents.Intents.GUILDS)
class ThreadMembersUpdateEvent(GuildThreadEvent, frozen=True, kw_only=True):
    """Event fired when a thread's members are updated."""

    thread_id: snowflakes.Snowflake
    """ID of the thread this event is for."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    approximate_member_count: int
    """Approximate count of members in the thread channel."""

    added_members: typing.Mapping[snowflakes.Snowflake, channels.ThreadMember] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of IDs to objects of the members which were added to the thread."""

    removed_member_ids: typing.Sequence[snowflakes.Snowflake] = ()
    """Sequence of IDs of users which were removed from the thread."""

    guild_members: typing.Mapping[snowflakes.Snowflake, guilds.Member] = msgspec.field(default_factory=serde.empty_dict)
    """Mapping of IDs to guild member objects of the added thread members."""

    guild_presences: typing.Mapping[snowflakes.Snowflake, presences.MemberPresence] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of IDs to guild presence objects of the added members."""


@base_events.requires_intents(intents.Intents.GUILDS)
class ThreadListSyncEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event fired to sync threads when the bot gains access to one or more channels."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this event is for."""

    channel_ids: typing.Sequence[snowflakes.Snowflake] | None = None
    """IDs of the text channels threads are being synced for."""

    threads: typing.Mapping[snowflakes.Snowflake, channels.GuildThreadChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of IDs to objects of the active threads in the given channels."""
