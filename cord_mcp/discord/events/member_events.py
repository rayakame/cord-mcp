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
"""Events concerning manipulation of members within guilds."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("MemberCreateEvent", "MemberDeleteEvent", "MemberEvent", "MemberUpdateEvent")

import typing

from cord_mcp.discord import guilds, intents, snowflakes, users
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILD_MEMBERS)
class MemberEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any events that concern guild members."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event relates to."""
        raise NotImplementedError

    @property
    def user(self) -> users.User:
        """User object for the member this event concerns."""
        raise NotImplementedError

    @property
    def user_id(self) -> snowflakes.Snowflake:
        """ID of the user that this event concerns."""
        return self.user.id


@base_events.requires_intents(intents.Intents.GUILD_MEMBERS)
class MemberCreateEvent(MemberEvent, frozen=True, kw_only=True):
    """Event that is fired when a member joins a guild."""

    member: guilds.Member
    """Member object for the member that joined the guild."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.member.guild_id

    @property
    @typing.override
    def user(self) -> users.User:
        return self.member.user


@base_events.requires_intents(intents.Intents.GUILD_MEMBERS)
class MemberUpdateEvent(MemberEvent, frozen=True, kw_only=True):
    """Event that is fired when a member is updated in a guild.

    This may occur if roles are amended, or if the nickname is changed.
    """

    member: guilds.Member
    """Member object for the member that was updated."""

    old_member: guilds.Member | None = None
    """The old member object, if previously cached."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.member.guild_id

    @property
    @typing.override
    def user(self) -> users.User:
        return self.member.user


@base_events.requires_intents(intents.Intents.GUILD_MEMBERS)
class MemberDeleteEvent(MemberEvent, frozen=True, kw_only=True):
    """Event fired when a member is kicked from or leaves a guild."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    user: users.User
    """User object for the member this event concerns."""

    old_member: guilds.Member | None = None
    """The old member object, if previously cached."""
