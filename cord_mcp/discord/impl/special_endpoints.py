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
"""Special endpoint and builder implementations."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AuditLogIterator",
    "AutoModBlockMemberInteractionActionBuilder",
    "AutoModBlockMessageActionBuilder",
    "AutoModKeywordPresetTriggerBuilder",
    "AutoModKeywordTriggerBuilder",
    "AutoModMemberProfileTriggerBuilder",
    "AutoModMentionSpamTriggerBuilder",
    "AutoModSendAlertMessageActionBuilder",
    "AutoModSpamTriggerBuilder",
    "AutoModTimeoutActionBuilder",
    "AutoPopulatedSelectMenuBuilder",
    "ChannelRepositioner",
    "ChannelSelectMenuBuilder",
    "ContainerComponentBuilder",
    "FileComponentBuilder",
    "GuildBanIterator",
    "GuildOnboardingPromptBuilder",
    "GuildOnboardingPromptOptionBuilder",
    "GuildThreadIterator",
    "InteractiveButtonBuilder",
    "LinkButtonBuilder",
    "MediaGalleryComponentBuilder",
    "MediaGalleryItemBuilder",
    "MemberIterator",
    "MentionableSelectMenuBuilder",
    "MessageActionRowBuilder",
    "MessageIterator",
    "ModalActionRowBuilder",
    "OwnGuildIterator",
    "PinnedMessageIterator",
    "PollAnswerBuilder",
    "PollBuilder",
    "PremiumButtonBuilder",
    "ReactorIterator",
    "RepositionedChannel",
    "RoleSelectMenuBuilder",
    "ScheduledEventUserIterator",
    "SectionComponentBuilder",
    "SelectMenuBuilder",
    "SelectOptionBuilder",
    "SeparatorComponentBuilder",
    "TextDisplayComponentBuilder",
    "TextInputBuilder",
    "TextSelectMenuBuilder",
    "ThreadMembersIterator",
    "ThumbnailComponentBuilder",
    "TypingIndicator",
    "UserSelectMenuBuilder",
)

import abc
import asyncio
import typing

import msgspec

from cord_mcp.discord import (
    applications,
    audit_logs,
    auto_mod,
    channels,
    emojis,
    errors,
    files,
    guilds,
    iterators,
    messages,
    polls,
    scheduled_events,
    serde,
    snowflakes,
    users,
)
from cord_mcp.discord import components as component_models
from cord_mcp.discord.api import special_endpoints
from cord_mcp.discord.internal import data_binding, deprecation, routes, time

if typing.TYPE_CHECKING:
    import types
    from typing import Self

    from cord_mcp.discord import colors

    class _RequestCallSig(typing.Protocol):
        async def __call__(
            self,
            compiled_route: routes.CompiledRoute,
            *,
            query: data_binding.StringMapBuilder | None = None,
            form_builder: data_binding.URLEncodedFormBuilder | None = None,
            json: data_binding.JSONObjectBuilder | data_binding.JSONArray | None = None,
            reason: serde.UnsetOr[str] = msgspec.UNSET,
            auth: serde.UnsetNoneOr[str] = msgspec.UNSET,
        ) -> data_binding.JSONObject | data_binding.JSONArray | None: ...


_ParentT_co = typing.TypeVar("_ParentT_co", covariant=True)
_GuildThreadChannelT = typing.TypeVar("_GuildThreadChannelT", bound=channels.GuildThreadChannel)


@typing.final
class TypingIndicator(special_endpoints.TypingIndicator):
    """Result type of [`cord_mcp.discord.api.rest.RESTClient.trigger_typing`][]."""

    __slots__: typing.Sequence[str] = ("_request_call", "_rest_close_event", "_route", "_task", "_task_name")

    def __init__(
        self,
        request_call: _RequestCallSig,
        channel: snowflakes.SnowflakeishOr[channels.TextableChannel],
        rest_close_event: asyncio.Event,
    ) -> None:
        self._route = routes.POST_CHANNEL_TYPING.compile(channel=channel)
        self._request_call = request_call
        self._task_name = f"repeatedly trigger typing in {channel}"
        self._task: asyncio.Task[None] | None = None
        self._rest_close_event = rest_close_event

    @typing.override
    def __await__(self) -> typing.Generator[typing.Any, typing.Any, typing.Any]:
        return self._request_call(self._route).__await__()

    @typing.override
    async def __aenter__(self) -> None:
        if self._task is not None:
            msg = "Cannot enter a typing indicator context more than once"
            raise TypeError(msg)
        self._task = asyncio.create_task(self._keep_typing(), name=self._task_name)

    @typing.override
    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        exception_traceback: types.TracebackType | None,
    ) -> None:
        if self._task is not None:
            self._task.cancel()

    if not typing.TYPE_CHECKING:

        def __enter__(self) -> typing.NoReturn:
            cls = type(self)
            msg = f"{cls.__module__}.{cls.__qualname__} is async-only, did you mean 'async with'?"
            raise TypeError(msg) from None

        def __exit__(
            self, exc_type: type[Exception] | None, exc_val: Exception | None, exc_tb: types.TracebackType | None
        ) -> None:
            return None

    async def _keep_typing(self) -> None:
        try:
            while not self._rest_close_event.is_set():
                try:
                    await asyncio.gather(self, asyncio.wait_for(self._rest_close_event.wait(), timeout=9.0))
                except TimeoutError:
                    pass
        except asyncio.CancelledError, errors.ComponentStateConflictError:
            pass


class ChannelRepositioner(special_endpoints.ChannelRepositioner):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.ChannelRepositioner`][]."""

    __slots__: typing.Sequence[str] = ("_guild", "_positions", "_reason", "_request_call")

    def __init__(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        request_call: _RequestCallSig,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        self._guild = guild
        self._request_call = request_call
        self._positions: list[special_endpoints.RepositionedChannel] = []
        self._reason = reason

    @property
    @typing.override
    def reason(self) -> serde.UnsetOr[str]:
        return self._reason

    @typing.override
    def set_reason(self, reason: serde.UnsetOr[str]) -> Self:
        self._reason = reason
        return self

    @property
    @typing.override
    def guild(self) -> snowflakes.SnowflakeishOr[guilds.PartialGuild]:
        return self._guild

    @typing.override
    def set_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> Self:
        self._guild = guild
        return self

    @property
    @typing.override
    def positions(self) -> typing.Sequence[special_endpoints.RepositionedChannel]:
        return self._positions

    @typing.override
    def set_positions(self, positions: typing.Sequence[special_endpoints.RepositionedChannel]) -> Self:
        self._positions = list(positions)
        return self

    @typing.override
    def add_reposition_channel(
        self,
        channel: snowflakes.SnowflakeishOr[channels.GuildChannel],
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        lock_permissions: serde.UnsetOr[bool] = msgspec.UNSET,
        parent: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]] = msgspec.UNSET,
    ) -> Self:
        self._positions.append(
            RepositionedChannel(channel=channel, position=position, lock_permissions=lock_permissions, parent=parent)
        )
        return self

    @typing.override
    def __await__(self) -> typing.Generator[typing.Any, typing.Any, typing.Any]:
        route = routes.PATCH_GUILD_CHANNELS.compile(guild=self._guild)

        body: list[data_binding.JSONObject] = []
        for channel in self._positions:
            channel_payload = data_binding.JSONObjectBuilder()
            channel_payload.put_snowflake("id", channel.channel)
            channel_payload.put("position", channel.position)
            channel_payload.put("lock_permissions", channel.lock_permissions)
            channel_payload.put_snowflake("parent_id", channel.parent)
            body.append(channel_payload)

        return self._request_call(route, json=body, reason=self._reason).__await__()


class RepositionedChannel(special_endpoints.RepositionedChannel):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.RepositionedChannel`][]."""

    __slots__: typing.Sequence[str] = ("_channel", "_lock_permissions", "_parent", "_position")

    def __init__(
        self,
        channel: snowflakes.SnowflakeishOr[channels.GuildChannel],
        position: serde.UnsetOr[int] = msgspec.UNSET,
        lock_permissions: serde.UnsetOr[bool] = msgspec.UNSET,
        parent: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]] = msgspec.UNSET,
    ) -> None:
        self._channel = channel
        self._position = position
        self._lock_permissions = lock_permissions
        self._parent = parent

    @property
    @typing.override
    def channel(self) -> snowflakes.SnowflakeishOr[channels.GuildChannel]:
        return self._channel

    @typing.override
    def set_channel(self, channel: snowflakes.SnowflakeishOr[channels.GuildChannel]) -> Self:
        self._channel = channel
        return self

    @property
    @typing.override
    def position(self) -> serde.UnsetOr[int]:
        return self._position

    @typing.override
    def set_position(self, position: serde.UnsetOr[int]) -> Self:
        self._position = position
        return self

    @property
    @typing.override
    def lock_permissions(self) -> serde.UnsetOr[bool]:
        return self._lock_permissions

    @typing.override
    def set_lock_permissions(self, lock: serde.UnsetOr[bool]) -> Self:
        self._lock_permissions = lock
        return self

    @property
    @typing.override
    def parent(self) -> serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]]:
        return self._parent

    @typing.override
    def set_parent(self, parent: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]]) -> Self:
        self._parent = parent
        return self


class MessageIterator(iterators.BufferedLazyIterator[messages.Message]):
    """Implementation of an iterator for message history."""

    __slots__: typing.Sequence[str] = ("_direction", "_first_id", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        channel: snowflakes.SnowflakeishOr[channels.TextableChannel],
        direction: str,
        first_id: serde.UnsetOr[str],
    ) -> None:
        super().__init__()
        self._request_call = request_call
        self._direction = direction
        self._first_id = first_id
        self._route = routes.GET_CHANNEL_MESSAGES.compile(channel=channel)

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[messages.Message] | None:
        if self._direction == "around" and self._first_id is msgspec.UNSET:
            return None

        query = data_binding.StringMapBuilder()
        query.put(self._direction, self._first_id)
        query.put("limit", 100)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None
        if self._direction == "after":
            chunk.reverse()

        if self._direction == "around":
            self._first_id = msgspec.UNSET
        else:
            self._first_id = chunk[-1]["id"]
        return iter(serde.convert(chunk, list[messages.Message]))


class PinnedMessageIterator(iterators.BufferedLazyIterator[messages.PinnedMessage]):
    """Implementation of an iterator for pinned messages."""

    __slots__: typing.Sequence[str] = ("_first_id", "_has_more", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        channel: snowflakes.SnowflakeishOr[channels.TextableChannel],
        first_id: serde.UnsetOr[str],
    ) -> None:
        super().__init__()
        self._request_call = request_call
        self._first_id = first_id
        self._route = routes.GET_CHANNEL_PINS.compile(channel=channel)
        self._has_more = True

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[messages.PinnedMessage] | None:
        if not self._has_more:
            return None

        query = data_binding.StringMapBuilder()
        query.put("before", self._first_id)
        query.put("limit", 50)

        response = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(response, dict)

        chunk = response["items"]
        if not chunk:
            self._has_more = False
            return None

        self._has_more = response["has_more"]
        self._first_id = chunk[-1]["pinned_at"]
        return iter(serde.convert(chunk, list[messages.PinnedMessage]))


class ThreadMembersIterator(iterators.BufferedLazyIterator[channels.ThreadMember]):
    """Implementation of an iterator for thread members."""

    __slots__: typing.Sequence[str] = (
        "_channel_id",
        "_guild_id",
        "_has_more",
        "_last_id",
        "_request_call",
        "_route",
        "_with_member",
    )

    def __init__(
        self,
        request_call: _RequestCallSig,
        channel: snowflakes.SnowflakeishOr[channels.TextableChannel | channels.GuildThreadChannel],
        last_id: serde.UnsetOr[snowflakes.Snowflakeish],
        *,
        with_member: serde.UnsetOr[bool] = msgspec.UNSET,
        guild_id: snowflakes.Snowflake | None = None,
    ) -> None:
        super().__init__()
        self._channel_id = snowflakes.Snowflake(channel)
        self._guild_id = channel.guild_id if isinstance(channel, channels.GuildThreadChannel) else guild_id
        self._request_call = request_call
        self._last_id = last_id
        self._with_member = with_member
        self._route = routes.GET_THREAD_MEMBERS.compile(channel=channel)
        self._has_more = True

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[channels.ThreadMember] | None:
        if not self._has_more:
            return None

        query = data_binding.StringMapBuilder()
        query.put("after", self._last_id)
        query.put("limit", 100)
        query.put("with_member", self._with_member)

        response = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(response, list)

        if not response:
            self._has_more = False
            return None

        if self._with_member is not True or len(response) < 100:
            self._has_more = False

        self._last_id = response[-1]["user_id"]

        def _hydrate_tm(m: data_binding.JSONObject) -> channels.ThreadMember:
            tm = serde.convert({**m, "id": m.get("id", self._channel_id)}, channels.ThreadMember)
            if tm.member is not None and self._guild_id is not None and tm.member.guild_id == 0:
                role_ids = (
                    (*tm.member.role_ids, self._guild_id)
                    if self._guild_id not in tm.member.role_ids
                    else tm.member.role_ids
                )
                tm = msgspec.structs.replace(
                    tm, member=msgspec.structs.replace(tm.member, guild_id=self._guild_id, role_ids=role_ids)
                )
            return tm

        return (_hydrate_tm(m) for m in response)


class ReactorIterator(iterators.BufferedLazyIterator[users.User]):
    """Implementation of an iterator for the users who reacted to a message."""

    __slots__: typing.Sequence[str] = ("_first_id", "_reaction_type", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        channel: snowflakes.SnowflakeishOr[channels.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages.PartialMessage],
        emoji: str,
        reaction_type: serde.UnsetOr[messages.ReactionType] = msgspec.UNSET,
    ) -> None:
        super().__init__()
        self._request_call = request_call
        self._first_id: serde.UnsetOr[str] = msgspec.UNSET
        self._reaction_type = reaction_type
        self._route = routes.GET_REACTIONS.compile(channel=channel, message=message, emoji=emoji)

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[users.User] | None:
        query = data_binding.StringMapBuilder()
        query.put("after", self._first_id)
        query.put("limit", 100)
        query.put("type", self._reaction_type, conversion=int)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None

        self._first_id = chunk[-1]["id"]
        return iter(serde.convert(chunk, list[users.User]))


class OwnGuildIterator(iterators.BufferedLazyIterator[applications.OwnGuild]):
    """Implementation of an iterator for retrieving guilds you are in."""

    __slots__: typing.Sequence[str] = ("_first_id", "_newest_first", "_request_call", "_route", "_shard")

    def __init__(
        self,
        request_call: _RequestCallSig,
        *,
        newest_first: bool,
        first_id: str,
        shard: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> None:
        super().__init__()
        self._newest_first = newest_first
        self._request_call = request_call
        self._first_id = first_id
        self._shard = shard
        self._route = routes.GET_MY_GUILDS.compile()

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[applications.OwnGuild] | None:
        query = data_binding.StringMapBuilder()
        query.put("with_counts", True)
        query.put("before" if self._newest_first else "after", self._first_id)
        query.put("shard", self._shard)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None

        if self._newest_first:
            chunk.reverse()

        self._first_id = chunk[-1]["id"]
        return iter(serde.convert(chunk, list[applications.OwnGuild]))


class GuildBanIterator(iterators.BufferedLazyIterator[guilds.GuildBan]):
    """Iterator implementation for retrieving guild bans."""

    __slots__: typing.Sequence[str] = ("_first_id", "_guild_id", "_newest_first", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        newest_first: bool,
        first_id: str,
    ) -> None:
        super().__init__()
        self._guild_id = snowflakes.Snowflake(str(int(guild)))
        self._route = routes.GET_GUILD_BANS.compile(guild=guild)
        self._request_call = request_call
        self._first_id = first_id
        self._newest_first = newest_first

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[guilds.GuildBan] | None:
        query = data_binding.StringMapBuilder()
        query.put("before" if self._newest_first else "after", self._first_id)
        query.put("limit", 1000)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None

        if self._newest_first:
            chunk.reverse()

        self._first_id = chunk[-1]["user"]["id"]
        return iter(serde.convert(chunk, list[guilds.GuildBan]))


class MemberIterator(iterators.BufferedLazyIterator[guilds.Member]):
    """Implementation of an iterator for retrieving members in a guild."""

    __slots__: typing.Sequence[str] = ("_first_id", "_guild_id", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        first_id: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        super().__init__()
        self._guild_id = snowflakes.Snowflake(str(int(guild)))
        self._route = routes.GET_GUILD_MEMBERS.compile(guild=guild)
        self._request_call = request_call
        self._first_id = first_id

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[guilds.Member] | None:
        query = data_binding.StringMapBuilder()
        query.put("after", self._first_id)
        query.put("limit", 1000)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None

        self._first_id = chunk[-1]["user"]["id"]
        return (serde.convert({**m, "guild_id": self._guild_id}, guilds.Member) for m in chunk)


class ScheduledEventUserIterator(iterators.BufferedLazyIterator[scheduled_events.ScheduledEventUser]):
    """Implementation of an iterator for retrieving the users subscribed to a scheduled event."""

    __slots__: typing.Sequence[str] = ("_first_id", "_guild_id", "_newest_first", "_request_call", "_route")

    def __init__(
        self,
        request_call: _RequestCallSig,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        *,
        first_id: str,
        newest_first: bool,
    ) -> None:
        super().__init__()
        self._first_id = first_id
        self._guild_id = snowflakes.Snowflake(guild)
        self._newest_first = newest_first
        self._request_call = request_call
        self._route = routes.GET_GUILD_SCHEDULED_EVENT_USERS.compile(guild=guild, scheduled_event=event)

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[scheduled_events.ScheduledEventUser] | None:
        query = data_binding.StringMapBuilder()
        query.put("before" if self._newest_first else "after", self._first_id)
        query.put("limit", 100)
        query.put("with_member", True)

        chunk = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(chunk, list)

        if not chunk:
            return None

        if self._newest_first:
            chunk.reverse()

        self._first_id = chunk[-1]["user"]["id"]
        guild_id = self._guild_id
        return (
            serde.convert(
                {**u, "member": {**u["member"], "guild_id": guild_id, "user": u["user"]}} if u.get("member") else u,
                scheduled_events.ScheduledEventUser,
            )
            for u in chunk
        )


class AuditLogIterator(iterators.LazyIterator[audit_logs.AuditLog]):
    """Iterator implementation for an audit log."""

    __slots__: typing.Sequence[str] = (
        "_action_type",
        "_direction",
        "_first_id",
        "_guild_id",
        "_request_call",
        "_route",
        "_user",
    )

    def __init__(
        self,
        request_call: _RequestCallSig,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        before: serde.UnsetOr[str] = msgspec.UNSET,
        after: serde.UnsetOr[str] = msgspec.UNSET,
        user: serde.UnsetOr[snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member]] = msgspec.UNSET,
        action_type: serde.UnsetOr[audit_logs.AuditLogEventType | int] = msgspec.UNSET,
    ) -> None:
        self._action_type = action_type
        self._first_id: serde.UnsetOr[str]
        if after is not msgspec.UNSET:
            self._direction = "after"
            self._first_id = after
        else:
            self._direction = "before"
            self._first_id = before
        self._guild_id = snowflakes.Snowflake(guild)
        self._request_call = request_call
        self._route = routes.GET_GUILD_AUDIT_LOGS.compile(guild=guild)
        self._user = user

    @typing.override
    async def __anext__(self) -> audit_logs.AuditLog:
        query = data_binding.StringMapBuilder()
        query.put("limit", 100)
        query.put("user_id", self._user)
        query.put("action_type", self._action_type, conversion=int)
        query.put(self._direction, self._first_id)

        response = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(response, dict)

        audit_log_entries = response["audit_log_entries"]
        if not audit_log_entries:
            raise StopAsyncIteration

        log = audit_logs.deserialize_audit_log(response, guild_id=self._guild_id)
        aggregate = min if self._direction == "before" else max
        self._first_id = str(aggregate(int(entry["id"]) for entry in audit_log_entries))
        return log


class GuildThreadIterator(iterators.BufferedLazyIterator[_GuildThreadChannelT]):
    """Iterator implemented for guild thread endpoints."""

    __slots__: typing.Sequence[str] = (
        "_before_is_timestamp",
        "_deserialize",
        "_has_more",
        "_next_before",
        "_request_call",
        "_route",
    )

    def __init__(
        self,
        deserialize: typing.Callable[[data_binding.JSONObject], _GuildThreadChannelT],
        request_call: _RequestCallSig,
        route: routes.CompiledRoute,
        before: serde.UnsetOr[str],
        *,
        before_is_timestamp: bool,
    ) -> None:
        super().__init__()
        self._before_is_timestamp = before_is_timestamp
        self._deserialize = deserialize
        self._has_more = True
        self._next_before = before
        self._request_call = request_call
        self._route = route

    @typing.override
    async def _next_chunk(self) -> typing.Iterator[_GuildThreadChannelT] | None:
        if not self._has_more:
            return None

        query = data_binding.StringMapBuilder()
        query.put("limit", 100)
        query.put("before", self._next_before)

        response = await self._request_call(compiled_route=self._route, query=query)
        assert isinstance(response, dict)

        if not (threads := response["threads"]):
            self._has_more = False
            return None

        self._has_more = response["has_more"]
        members = {int(member["id"]): member for member in response["members"]}
        if self._before_is_timestamp:
            self._next_before = (
                time.iso8601_datetime_string_to_datetime(threads[-1]["thread_metadata"]["archive_timestamp"])
            ).isoformat()
        else:
            self._next_before = str(int(threads[-1]["id"]))

        def _hydrate(payload: data_binding.JSONObject) -> _GuildThreadChannelT:
            thread = self._deserialize(payload)
            if thread.member is None and (raw_member := members.get(int(thread.id))) is not None:
                thread = msgspec.structs.replace(thread, member=serde.convert(raw_member, channels.ThreadMember))
            return thread

        return (_hydrate(payload) for payload in threads)


def _build_emoji(
    emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
) -> tuple[serde.UnsetOr[str], serde.UnsetOr[str]]:
    if emoji is not msgspec.UNSET:
        if isinstance(emoji, (int, emojis.CustomEmoji)):
            return str(int(emoji)), msgspec.UNSET
        return msgspec.UNSET, str(emoji)
    return msgspec.UNSET, msgspec.UNSET


class GuildOnboardingPromptOptionBuilder(special_endpoints.GuildOnboardingPromptOptionBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.GuildOnboardingPromptOptionBuilder`][]."""

    __slots__: typing.Sequence[str] = (
        "_channel_ids",
        "_description",
        "_emoji",
        "_emoji_id",
        "_emoji_name",
        "_role_ids",
        "_title",
    )

    def __init__(
        self,
        title: str,
        *,
        role_ids: snowflakes.SnowflakeishSequence[guilds.Role] = (),
        channel_ids: snowflakes.SnowflakeishSequence[channels.GuildChannel] = (),
        description: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str] = msgspec.UNSET,
    ) -> None:
        self._title = title
        self._role_ids = role_ids
        self._channel_ids = channel_ids
        self._description = description
        self._emoji = emoji
        self._emoji_id, self._emoji_name = _build_emoji(emoji)

    @property
    @typing.override
    def title(self) -> str:
        return self._title

    @typing.override
    def set_title(self, title: str, /) -> Self:
        self._title = title
        return self

    @property
    @typing.override
    def role_ids(self) -> snowflakes.SnowflakeishSequence[guilds.Role]:
        return self._role_ids

    @typing.override
    def set_role_ids(self, role_ids: snowflakes.SnowflakeishSequence[guilds.Role], /) -> Self:
        self._role_ids = role_ids
        return self

    @typing.override
    def set_channel_ids(self, channel_ids: snowflakes.SnowflakeishSequence[channels.GuildChannel], /) -> Self:
        self._channel_ids = channel_ids
        return self

    @property
    @typing.override
    def channel_ids(self) -> snowflakes.SnowflakeishSequence[channels.GuildChannel]:
        return self._channel_ids

    @property
    @typing.override
    def description(self) -> serde.UnsetOr[str]:
        return self._description

    @typing.override
    def set_description(self, description: serde.UnsetOr[str], /) -> Self:
        self._description = description
        return self

    @property
    @typing.override
    def emoji(self) -> serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str]:
        return self._emoji

    @typing.override
    def set_emoji(self, emoji: serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str], /) -> Self:
        self._emoji_id, self._emoji_name = _build_emoji(emoji)
        self._emoji = emoji
        return self

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        body = data_binding.JSONObjectBuilder()
        body.put("title", self._title)
        body.put("description", self._description)
        body.put_snowflake_array("channel_ids", self._channel_ids)
        body.put_snowflake_array("role_ids", self._role_ids)
        body.put("emoji_name", self._emoji_name)
        body.put("emoji_id", self._emoji_id)
        return body

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, GuildOnboardingPromptOptionBuilder):
            return (
                self._title,
                self._role_ids,
                self._channel_ids,
                self._description,
                self._emoji,
            ) == (
                other._title,
                other._role_ids,
                other._channel_ids,
                other._description,
                other._emoji,
            )
        return NotImplemented


class GuildOnboardingPromptBuilder(special_endpoints.GuildOnboardingPromptBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.GuildOnboardingPromptBuilder`][]."""

    __slots__: typing.Sequence[str] = (
        "_id",
        "_in_onboarding",
        "_options",
        "_required",
        "_single_select",
        "_title",
    )

    def __init__(
        self,
        title: str,
        single_select: bool,
        required: bool,
        in_onboarding: bool,
        options: typing.Sequence[special_endpoints.GuildOnboardingPromptOptionBuilder] = (),
    ) -> None:
        self._title = title
        self._single_select = single_select
        self._required = required
        self._in_onboarding = in_onboarding
        self._options: list[special_endpoints.GuildOnboardingPromptOptionBuilder] = list(options)
        self._id: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.GuildOnboardingPrompt]] = msgspec.UNSET

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.GuildOnboardingPrompt]]:
        return self._id

    @typing.override
    def set_id(self, id: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.GuildOnboardingPrompt]], /) -> Self:
        self._id = id
        return self

    @property
    @typing.override
    def title(self) -> str:
        return self._title

    @typing.override
    def set_title(self, title: str, /) -> Self:
        self._title = title
        return self

    @property
    @typing.override
    def single_select(self) -> bool:
        return self._single_select

    @typing.override
    def set_single_select(self, single_select: bool, /) -> Self:
        self._single_select = single_select
        return self

    @property
    @typing.override
    def required(self) -> bool:
        return self._required

    @typing.override
    def set_required(self, required: bool, /) -> Self:
        self._required = required
        return self

    @property
    @typing.override
    def in_onboarding(self) -> bool:
        return self._in_onboarding

    @typing.override
    def set_in_onboarding(self, in_onboarding: bool, /) -> Self:
        self._in_onboarding = in_onboarding
        return self

    @property
    @typing.override
    def options(self) -> typing.Sequence[special_endpoints.GuildOnboardingPromptOptionBuilder]:
        return self._options

    @typing.override
    def set_options(self, options: typing.Sequence[special_endpoints.GuildOnboardingPromptOptionBuilder], /) -> Self:
        self._options = list(options)
        return self

    @typing.override
    def add_option(
        self,
        title: str,
        role_ids: serde.UnsetNoneOr[snowflakes.SnowflakeishSequence[guilds.Role]] = msgspec.UNSET,
        channel_ids: serde.UnsetNoneOr[snowflakes.SnowflakeishSequence[channels.GuildChannel]] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        emoji: serde.UnsetNoneOr[snowflakes.Snowflakeish | emojis.Emoji | str] = msgspec.UNSET,
    ) -> Self:
        self._options.append(
            GuildOnboardingPromptOptionBuilder(
                title=title,
                role_ids=role_ids or [],
                channel_ids=channel_ids or [],
                description=description or msgspec.UNSET,
                emoji=emoji or msgspec.UNSET,
            )
        )
        return self

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        body = data_binding.JSONObjectBuilder()
        body.put_array("options", self._options, conversion=lambda option: option.build())
        body.put("title", self._title)
        body.put("single_select", self._single_select)
        body.put("required", self._required)
        body.put("in_onboarding", self._in_onboarding)
        body.put_snowflake("id", self._id)
        return body


class _ButtonBuilder(special_endpoints.ButtonBuilder, abc.ABC):
    __slots__: typing.Sequence[str] = ("_emoji", "_emoji_id", "_emoji_name", "_id", "_is_disabled", "_label")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
    ) -> None:
        self._id = id
        self._emoji = emoji
        self._emoji_id, self._emoji_name = _build_emoji(emoji)
        self._label = label
        self._is_disabled = is_disabled

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.BUTTON]:
        return component_models.ComponentType.BUTTON

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def emoji(self) -> snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType:
        return self._emoji

    @property
    @typing.override
    def label(self) -> serde.UnsetOr[str]:
        return self._label

    @property
    @typing.override
    def is_disabled(self) -> bool:
        return self._is_disabled

    @typing.override
    def set_emoji(self, emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType, /) -> Self:
        self._emoji_id, self._emoji_name = _build_emoji(emoji)
        self._emoji = emoji
        return self

    @typing.override
    def set_label(self, label: serde.UnsetOr[str], /) -> Self:
        self._label = label
        return self

    @typing.override
    def set_is_disabled(self, state: bool, /) -> Self:
        self._is_disabled = state
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data = data_binding.JSONObjectBuilder()
        data["type"] = component_models.ComponentType.BUTTON
        data["style"] = self.style
        data["disabled"] = self._is_disabled
        data.put("id", self._id)
        data.put("label", self._label)

        if self._emoji_id is not msgspec.UNSET:
            data["emoji"] = {"id": self._emoji_id}
        elif self._emoji_name is not msgspec.UNSET:
            data["emoji"] = {"name": self._emoji_name}

        return data, []


class LinkButtonBuilder(_ButtonBuilder, special_endpoints.LinkButtonBuilder):
    """Builder class for link buttons."""

    __slots__: typing.Sequence[str] = ("_custom_id", "_url")

    def __init__(
        self,
        *,
        url: str,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
    ) -> None:
        super().__init__(id=id, emoji=emoji, label=label, is_disabled=is_disabled)
        self._custom_id = msgspec.UNSET
        self._url = url

    @property
    @typing.override
    def url(self) -> str:
        return self._url

    @property
    @typing.override
    def style(self) -> typing.Literal[component_models.ButtonStyle.LINK]:
        return component_models.ButtonStyle.LINK

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data, attachments = super().build()
        data["url"] = self._url
        return data, attachments


class PremiumButtonBuilder(_ButtonBuilder, special_endpoints.PremiumButtonBuilder):
    """Builder class for premium buttons."""

    __slots__: typing.Sequence[str] = ("_custom_id", "_sku_id")

    def __init__(
        self,
        *,
        sku_id: int,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
    ) -> None:
        super().__init__(id=id, emoji=emoji, label=label, is_disabled=is_disabled)
        self._custom_id = msgspec.UNSET
        self._sku_id = sku_id

    @property
    @typing.override
    def sku_id(self) -> int:
        return self._sku_id

    @property
    @typing.override
    def style(self) -> typing.Literal[component_models.ButtonStyle.PREMIUM]:
        return component_models.ButtonStyle.PREMIUM

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data, attachments = super().build()
        data["sku_id"] = self._sku_id
        return data, attachments


class InteractiveButtonBuilder(_ButtonBuilder, special_endpoints.InteractiveButtonBuilder):
    """Builder class for interactive buttons."""

    __slots__: typing.Sequence[str] = ("_custom_id", "_style")

    def __init__(
        self,
        *,
        style: int | component_models.ButtonStyle,
        custom_id: str,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
    ) -> None:
        super().__init__(id=id, emoji=emoji, label=label, is_disabled=is_disabled)
        self._style = style
        self._custom_id = custom_id

    @property
    @typing.override
    def style(self) -> int | component_models.ButtonStyle:
        return self._style

    @property
    @typing.override
    def custom_id(self) -> str:
        return self._custom_id

    @typing.override
    def set_custom_id(self, custom_id: str, /) -> Self:
        self._custom_id = custom_id
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data, attachments = super().build()
        data["custom_id"] = self._custom_id
        return data, attachments


class SelectOptionBuilder(special_endpoints.SelectOptionBuilder):
    """Builder class for select menu options."""

    __slots__: typing.Sequence[str] = (
        "_description",
        "_emoji",
        "_emoji_id",
        "_emoji_name",
        "_is_default",
        "_label",
        "_value",
    )

    def __init__(
        self,
        label: str,
        value: str,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        is_default: bool = False,
    ) -> None:
        self._label = label
        self._value = value
        self._description = description
        self._emoji = emoji
        self._emoji_id, self._emoji_name = _build_emoji(emoji)
        self._is_default = is_default

    @property
    @typing.override
    def label(self) -> str:
        return self._label

    @property
    @typing.override
    def value(self) -> str:
        return self._value

    @property
    @typing.override
    def description(self) -> serde.UnsetOr[str]:
        return self._description

    @property
    @typing.override
    def emoji(self) -> snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType:
        return self._emoji

    @property
    @typing.override
    def is_default(self) -> bool:
        return self._is_default

    @typing.override
    def set_label(self, label: str, /) -> Self:
        self._label = label
        return self

    @typing.override
    def set_value(self, value: str, /) -> Self:
        self._value = value
        return self

    @typing.override
    def set_description(self, value: serde.UnsetOr[str], /) -> Self:
        self._description = value
        return self

    @typing.override
    def set_emoji(self, emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType, /) -> Self:
        self._emoji_id, self._emoji_name = _build_emoji(emoji)
        self._emoji = emoji
        return self

    @typing.override
    def set_is_default(self, state: bool, /) -> Self:
        self._is_default = state
        return self

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        data = data_binding.JSONObjectBuilder()
        data["label"] = self._label
        data["value"] = self._value
        data["default"] = self._is_default
        data.put("description", self._description)

        if self._emoji_id is not msgspec.UNSET:
            data["emoji"] = {"id": self._emoji_id}
        elif self._emoji_name is not msgspec.UNSET:
            data["emoji"] = {"name": self._emoji_name}

        return data


class SelectMenuBuilder(special_endpoints.SelectMenuBuilder):
    """Builder class for select menus."""

    __slots__: typing.Sequence[str] = (
        "_custom_id",
        "_id",
        "_is_disabled",
        "_is_required",
        "_max_values",
        "_min_values",
        "_placeholder",
        "_type",
    )

    def __init__(
        self,
        *,
        type: component_models.ComponentType | int,
        custom_id: str,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        self._id = id
        self._type = type
        self._custom_id = custom_id
        self._placeholder = placeholder
        self._min_values = min_values
        self._max_values = max_values
        self._is_disabled = is_disabled
        self._is_required = is_required

    @property
    @typing.override
    def type(self) -> int | component_models.ComponentType:
        return self._type

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def custom_id(self) -> str:
        return self._custom_id

    @property
    @typing.override
    def is_disabled(self) -> serde.UnsetOr[bool]:
        return self._is_disabled

    @property
    @typing.override
    def is_required(self) -> serde.UnsetOr[bool]:
        return self._is_required

    @property
    @typing.override
    def placeholder(self) -> serde.UnsetOr[str]:
        return self._placeholder

    @property
    @typing.override
    def min_values(self) -> serde.UnsetOr[int]:
        return self._min_values

    @property
    @typing.override
    def max_values(self) -> serde.UnsetOr[int]:
        return self._max_values

    @typing.override
    def set_custom_id(self, custom_id: str, /) -> Self:
        self._custom_id = custom_id
        return self

    @typing.override
    def set_is_disabled(self, state: serde.UnsetOr[bool], /) -> Self:
        self._is_disabled = state
        return self

    @typing.override
    def set_is_required(self, state: serde.UnsetOr[bool], /) -> Self:
        self._is_required = state
        return self

    @typing.override
    def set_placeholder(self, value: serde.UnsetOr[str], /) -> Self:
        self._placeholder = value
        return self

    @typing.override
    def set_min_values(self, value: serde.UnsetOr[int], /) -> Self:
        self._min_values = value
        return self

    @typing.override
    def set_max_values(self, value: serde.UnsetOr[int], /) -> Self:
        self._max_values = value
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data = data_binding.JSONObjectBuilder()
        data["type"] = self._type
        data["custom_id"] = self._custom_id
        data.put("id", self._id)
        data.put("placeholder", self._placeholder)
        data.put("min_values", self._min_values)
        data.put("max_values", self._max_values)
        data.put("disabled", self._is_disabled)
        data.put("required", self._is_required)
        return data, []


class TextSelectMenuBuilder(SelectMenuBuilder, special_endpoints.TextSelectMenuBuilder[_ParentT_co]):
    """Builder class for text select menus."""

    __slots__: typing.Sequence[str] = ("_options", "_parent")

    @typing.overload
    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co,
        options: typing.Sequence[special_endpoints.SelectOptionBuilder] = (),
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: TextSelectMenuBuilder[typing.NoReturn],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        options: typing.Sequence[special_endpoints.SelectOptionBuilder] = (),
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co | None = None,
        options: typing.Sequence[special_endpoints.SelectOptionBuilder] = (),
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=component_models.ComponentType.TEXT_SELECT_MENU,
            id=id,
            custom_id=custom_id,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._options = list(options)
        self._parent = parent

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.TEXT_SELECT_MENU]:
        return component_models.ComponentType.TEXT_SELECT_MENU

    @property
    @typing.override
    def parent(self) -> _ParentT_co:
        if self._parent is None:
            msg = "This menu has no parent"
            raise RuntimeError(msg)
        return self._parent

    @property
    @typing.override
    def options(self) -> typing.Sequence[special_endpoints.SelectOptionBuilder]:
        return self._options.copy()

    @typing.override
    def add_option(
        self,
        label: str,
        value: str,
        /,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        is_default: bool = False,
    ) -> Self:
        return self.add_raw_option(
            SelectOptionBuilder(label=label, value=value, description=description, emoji=emoji, is_default=is_default)
        )

    def add_raw_option(self, option: special_endpoints.SelectOptionBuilder, /) -> Self:
        self._options.append(option)
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload, attachments = super().build()
        payload["options"] = [option.build() for option in self._options]
        return payload, attachments


class AutoPopulatedSelectMenuBuilder(SelectMenuBuilder, special_endpoints.AutoPopulatedSelectMenuBuilder):
    """Base class for builders of select menus whose options are populated by Discord."""

    __slots__: typing.Sequence[str] = ("_default_values",)

    def __init__(
        self,
        *,
        type: component_models.ComponentType | int,
        custom_id: str,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=type,
            id=id,
            custom_id=custom_id,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._default_values = default_values

    @property
    @typing.override
    def default_values(self) -> serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]]:
        return self._default_values

    @typing.override
    def set_default_values(
        self, values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]], /
    ) -> Self:
        self._default_values = values
        return self

    def _add_default_value(
        self,
        type_: component_models.SelectDefaultValueType,
        entity: snowflakes.Snowflakeish | snowflakes.Unique | guilds.Member,
        /,
    ) -> Self:
        value = component_models.SelectDefaultValue(id=snowflakes.Snowflake(entity), type=type_)
        self._default_values = [value] if self._default_values is msgspec.UNSET else [*self._default_values, value]
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload, attachments = super().build()
        if self._default_values is not msgspec.UNSET:
            payload["default_values"] = [{"id": str(value.id), "type": value.type} for value in self._default_values]
        return payload, attachments


class UserSelectMenuBuilder(AutoPopulatedSelectMenuBuilder, special_endpoints.UserSelectMenuBuilder[_ParentT_co]):
    """Builder class for user select menus."""

    __slots__: typing.Sequence[str] = ("_parent",)

    @typing.overload
    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: UserSelectMenuBuilder[typing.NoReturn],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co | None = None,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=component_models.ComponentType.USER_SELECT_MENU,
            id=id,
            custom_id=custom_id,
            default_values=default_values,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._parent = parent

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.USER_SELECT_MENU]:
        return component_models.ComponentType.USER_SELECT_MENU

    @property
    @typing.override
    def parent(self) -> _ParentT_co:
        if self._parent is None:
            msg = "This menu has no parent"
            raise RuntimeError(msg)
        return self._parent

    @typing.override
    def add_default_user(self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /) -> Self:
        return self._add_default_value(component_models.SelectDefaultValueType.USER, user)


class RoleSelectMenuBuilder(AutoPopulatedSelectMenuBuilder, special_endpoints.RoleSelectMenuBuilder[_ParentT_co]):
    """Builder class for role select menus."""

    __slots__: typing.Sequence[str] = ("_parent",)

    @typing.overload
    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: RoleSelectMenuBuilder[typing.NoReturn],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co | None = None,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=component_models.ComponentType.ROLE_SELECT_MENU,
            id=id,
            custom_id=custom_id,
            default_values=default_values,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._parent = parent

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.ROLE_SELECT_MENU]:
        return component_models.ComponentType.ROLE_SELECT_MENU

    @property
    @typing.override
    def parent(self) -> _ParentT_co:
        if self._parent is None:
            msg = "This menu has no parent"
            raise RuntimeError(msg)
        return self._parent

    @typing.override
    def add_default_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> Self:
        return self._add_default_value(component_models.SelectDefaultValueType.ROLE, role)


class MentionableSelectMenuBuilder(
    AutoPopulatedSelectMenuBuilder, special_endpoints.MentionableSelectMenuBuilder[_ParentT_co]
):
    """Builder class for mentionable select menus."""

    __slots__: typing.Sequence[str] = ("_parent",)

    @typing.overload
    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: MentionableSelectMenuBuilder[typing.NoReturn],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co | None = None,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=component_models.ComponentType.MENTIONABLE_SELECT_MENU,
            id=id,
            custom_id=custom_id,
            default_values=default_values,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._parent = parent

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.MENTIONABLE_SELECT_MENU]:
        return component_models.ComponentType.MENTIONABLE_SELECT_MENU

    @property
    @typing.override
    def parent(self) -> _ParentT_co:
        if self._parent is None:
            msg = "This menu has no parent"
            raise RuntimeError(msg)
        return self._parent

    @typing.override
    def add_default_user(self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /) -> Self:
        return self._add_default_value(component_models.SelectDefaultValueType.USER, user)

    @typing.override
    def add_default_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> Self:
        return self._add_default_value(component_models.SelectDefaultValueType.ROLE, role)


class ChannelSelectMenuBuilder(AutoPopulatedSelectMenuBuilder, special_endpoints.ChannelSelectMenuBuilder[_ParentT_co]):
    """Builder class for channel select menus."""

    __slots__: typing.Sequence[str] = ("_channel_types", "_parent")

    @typing.overload
    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co,
        channel_types: serde.UnsetOr[typing.Sequence[channels.ChannelType]] = msgspec.UNSET,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    @typing.overload
    def __init__(
        self: ChannelSelectMenuBuilder[typing.NoReturn],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        channel_types: serde.UnsetOr[typing.Sequence[channels.ChannelType]] = msgspec.UNSET,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None: ...

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        custom_id: str,
        parent: _ParentT_co | None = None,
        channel_types: serde.UnsetOr[typing.Sequence[channels.ChannelType]] = msgspec.UNSET,
        default_values: serde.UnsetOr[typing.Sequence[component_models.SelectDefaultValue]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        is_required: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        super().__init__(
            type=component_models.ComponentType.CHANNEL_SELECT_MENU,
            id=id,
            custom_id=custom_id,
            default_values=default_values,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
            is_required=is_required,
        )
        self._channel_types = channel_types
        self._parent = parent

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.CHANNEL_SELECT_MENU]:
        return component_models.ComponentType.CHANNEL_SELECT_MENU

    @property
    @typing.override
    def parent(self) -> _ParentT_co:
        if self._parent is None:
            msg = "This menu has no parent"
            raise RuntimeError(msg)
        return self._parent

    @typing.override
    def add_default_channel(self, channel: snowflakes.SnowflakeishOr[channels.PartialChannel], /) -> Self:
        return self._add_default_value(component_models.SelectDefaultValueType.CHANNEL, channel)

    @property
    @typing.override
    def channel_types(self) -> serde.UnsetOr[typing.Sequence[channels.ChannelType]]:
        return self._channel_types

    @typing.override
    def set_channel_types(self, value: serde.UnsetOr[typing.Sequence[channels.ChannelType]], /) -> Self:
        self._channel_types = value
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload, attachments = super().build()
        if self._channel_types is not msgspec.UNSET:
            payload["channel_types"] = self._channel_types
        return payload, attachments


class TextInputBuilder(special_endpoints.TextInputBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.TextInputBuilder`][]."""

    __slots__: typing.Sequence[str] = (
        "_custom_id",
        "_id",
        "_label",
        "_max_length",
        "_min_length",
        "_placeholder",
        "_required",
        "_style",
        "_value",
    )

    def __init__(
        self,
        *,
        custom_id: str,
        label: str,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        style: component_models.TextInputStyle = component_models.TextInputStyle.SHORT,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        value: serde.UnsetOr[str] = msgspec.UNSET,
        required: bool = True,
        min_length: int = 0,
        max_length: int = 4000,
    ) -> None:
        self._id = id
        self._custom_id = custom_id
        self._label = label
        self._style = style
        self._placeholder = placeholder
        self._value = value
        self._required = required
        self._min_length = min_length
        self._max_length = max_length

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.TEXT_INPUT]:
        return component_models.ComponentType.TEXT_INPUT

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def custom_id(self) -> str:
        return self._custom_id

    @property
    @typing.override
    def label(self) -> str:
        return self._label

    @property
    @typing.override
    def style(self) -> component_models.TextInputStyle:
        return self._style

    @property
    @typing.override
    def placeholder(self) -> serde.UnsetOr[str]:
        return self._placeholder

    @property
    @typing.override
    def value(self) -> serde.UnsetOr[str]:
        return self._value

    @property
    @typing.override
    def is_required(self) -> bool:
        return self._required

    @property
    @typing.override
    def min_length(self) -> int:
        return self._min_length

    @property
    @typing.override
    def max_length(self) -> int:
        return self._max_length

    @typing.override
    def set_style(self, style: component_models.TextInputStyle | int, /) -> Self:
        self._style = component_models.TextInputStyle(style)
        return self

    @typing.override
    def set_custom_id(self, custom_id: str, /) -> Self:
        self._custom_id = custom_id
        return self

    @typing.override
    def set_label(self, label: str, /) -> Self:
        self._label = label
        return self

    @typing.override
    def set_placeholder(self, placeholder: serde.UnsetOr[str], /) -> Self:
        self._placeholder = placeholder
        return self

    @typing.override
    def set_value(self, value: serde.UnsetOr[str], /) -> Self:
        self._value = value
        return self

    @typing.override
    def set_required(self, required: bool, /) -> Self:
        self._required = required
        return self

    @typing.override
    def set_min_length(self, min_length: int, /) -> Self:
        self._min_length = min_length
        return self

    @typing.override
    def set_max_length(self, max_length: int, /) -> Self:
        self._max_length = max_length
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        data = data_binding.JSONObjectBuilder()
        data["type"] = component_models.ComponentType.TEXT_INPUT
        data["style"] = self._style
        data["custom_id"] = self._custom_id
        data["label"] = self._label
        data.put("id", self._id)
        data.put("placeholder", self._placeholder)
        data.put("value", self._value)
        data.put("required", self._required)
        data.put("min_length", self._min_length)
        data.put("max_length", self._max_length)
        return data, []


class MessageActionRowBuilder(special_endpoints.MessageActionRowBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_components", "_id", "_stored_type")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        components: typing.Sequence[special_endpoints.MessageActionRowBuilderComponentsT] = (),
    ) -> None:
        self._id = id
        self._components: list[special_endpoints.MessageActionRowBuilderComponentsT] = list(components)
        self._stored_type: int | None = None

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.ACTION_ROW]:
        return component_models.ComponentType.ACTION_ROW

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def components(self) -> typing.Sequence[special_endpoints.MessageActionRowBuilderComponentsT]:
        return self._components.copy()

    def _assert_can_add_type(self, type_: component_models.ComponentType | int, /) -> None:
        if self._stored_type is not None and self._stored_type != type_:
            msg = f"{type_} component type cannot be added to a container which already holds {self._stored_type}"
            raise ValueError(msg)
        self._stored_type = type_

    @typing.override
    def add_component(self, component: special_endpoints.MessageActionRowBuilderComponentsT, /) -> Self:
        self._assert_can_add_type(component.type)
        self._components.append(component)
        return self

    @typing.override
    def add_interactive_button(
        self,
        style: component_models.InteractiveButtonTypesT,
        custom_id: str,
        /,
        *,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        return self.add_component(
            InteractiveButtonBuilder(
                id=id, style=style, custom_id=custom_id, emoji=emoji, label=label, is_disabled=is_disabled
            )
        )

    @typing.override
    def add_link_button(
        self,
        url: str,
        /,
        *,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        return self.add_component(LinkButtonBuilder(id=id, url=url, label=label, emoji=emoji, is_disabled=is_disabled))

    @typing.override
    def add_premium_button(self, sku_id: int, /, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        return self.add_component(PremiumButtonBuilder(id=id, sku_id=sku_id))

    @typing.override
    def add_select_menu(
        self,
        type_: component_models.ComponentType | int,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        deprecation.warn_deprecated(
            "MessageActionRowBuilder.add_select_menu",
            removal_version="2.9.0",
            additional_info="Use 'add_user_menu', 'add_role_menu' or 'add_mentionable_menu' instead.",
        )
        return self.add_component(
            SelectMenuBuilder(
                type=type_,
                id=id,
                custom_id=custom_id,
                placeholder=placeholder,
                min_values=min_values,
                max_values=max_values,
                is_disabled=is_disabled,
            )
        )

    @typing.override
    def add_channel_menu(
        self,
        custom_id: str,
        /,
        *,
        channel_types: serde.UnsetOr[typing.Sequence[channels.ChannelType]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> special_endpoints.ChannelSelectMenuBuilder[Self]:
        component = ChannelSelectMenuBuilder(
            id=id,
            custom_id=custom_id,
            parent=self,
            placeholder=placeholder,
            channel_types=channel_types,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
        )
        self.add_component(component)
        return component

    @typing.override
    def add_text_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> special_endpoints.TextSelectMenuBuilder[Self]:
        component = TextSelectMenuBuilder(
            id=id,
            custom_id=custom_id,
            parent=self,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
        )
        self.add_component(component)
        return component

    @typing.override
    def add_user_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> special_endpoints.UserSelectMenuBuilder[Self]:
        component = UserSelectMenuBuilder(
            id=id,
            custom_id=custom_id,
            parent=self,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
        )
        self.add_component(component)
        return component

    @typing.override
    def add_role_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> special_endpoints.RoleSelectMenuBuilder[Self]:
        component = RoleSelectMenuBuilder(
            id=id,
            custom_id=custom_id,
            parent=self,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
        )
        self.add_component(component)
        return component

    @typing.override
    def add_mentionable_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> special_endpoints.MentionableSelectMenuBuilder[Self]:
        component = MentionableSelectMenuBuilder(
            id=id,
            custom_id=custom_id,
            parent=self,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=is_disabled,
        )
        self.add_component(component)
        return component

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload = data_binding.JSONObjectBuilder()
        payload.put("id", self._id)
        payload.put("type", component_models.ComponentType.ACTION_ROW)

        components_payload: typing.MutableSequence[typing.Any] = []
        attachments: typing.MutableSequence[files.Resource[files.AsyncReader]] = []
        for component in self.components:
            component_payload, component_attachments = component.build()
            components_payload.append(component_payload)
            attachments.extend(component_attachments)

        payload.put_array("components", components_payload)
        return payload, attachments


class ModalActionRowBuilder(special_endpoints.ModalActionRowBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.ModalActionRowBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_components", "_id", "_stored_type")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        components: typing.Sequence[special_endpoints.ModalActionRowBuilderComponentsT] = (),
    ) -> None:
        self._id = id
        self._components: list[special_endpoints.ModalActionRowBuilderComponentsT] = list(components)
        self._stored_type: int | None = None

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.ACTION_ROW]:
        return component_models.ComponentType.ACTION_ROW

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def components(self) -> typing.Sequence[special_endpoints.ModalActionRowBuilderComponentsT]:
        return self._components.copy()

    def _assert_can_add_type(self, type_: component_models.ComponentType | int, /) -> None:
        if self._stored_type is not None and self._stored_type != type_:
            msg = f"{type_} component type cannot be added to a container which already holds {self._stored_type}"
            raise ValueError(msg)
        self._stored_type = type_

    @typing.override
    def add_component(self, component: special_endpoints.ModalActionRowBuilderComponentsT, /) -> Self:
        self._assert_can_add_type(component.type)
        self._components.append(component)
        return self

    @typing.override
    def add_text_input(
        self,
        custom_id: str,
        label: str,
        /,
        *,
        style: component_models.TextInputStyle = component_models.TextInputStyle.SHORT,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        value: serde.UnsetOr[str] = msgspec.UNSET,
        required: bool = True,
        min_length: int = 0,
        max_length: int = 4000,
    ) -> Self:
        return self.add_component(
            TextInputBuilder(
                custom_id=custom_id,
                label=label,
                style=style,
                placeholder=placeholder,
                value=value,
                required=required,
                min_length=min_length,
                max_length=max_length,
            )
        )

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        component_payloads: list[typing.MutableMapping[str, typing.Any]] = []
        attachments: list[files.Resource[files.AsyncReader]] = []

        for component in self.components:
            component_payload, component_attachments = component.build()
            component_payloads.append(component_payload)
            attachments.extend(component_attachments)

        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["components"] = component_payloads
        payload.put("id", self._id)
        return payload, attachments


def _build_media_resource(resource: files.Resource[files.AsyncReader]) -> dict[str, typing.Any]:
    return {"url": resource.url}


class SectionComponentBuilder(special_endpoints.SectionComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.SectionComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_accessory", "_components", "_id")

    def __init__(
        self,
        *,
        accessory: special_endpoints.SectionBuilderAccessoriesT,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        components: typing.Sequence[special_endpoints.SectionBuilderComponentsT] = (),
    ) -> None:
        self._id = id
        self._components: list[special_endpoints.SectionBuilderComponentsT] = list(components)
        self._accessory = accessory

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.SECTION]:
        return component_models.ComponentType.SECTION

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def components(self) -> typing.Sequence[special_endpoints.SectionBuilderComponentsT]:
        return self._components.copy()

    @property
    @typing.override
    def accessory(self) -> special_endpoints.SectionBuilderAccessoriesT:
        return self._accessory

    @typing.override
    def add_component(self, component: special_endpoints.SectionBuilderComponentsT) -> Self:
        self._components.append(component)
        return self

    @typing.override
    def add_text_display(self, content: str, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        self.add_component(TextDisplayComponentBuilder(id=id, content=content))
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload.put("id", self._id)

        accessory_payload, accessory_attachments = self.accessory.build()
        attachments: list[files.Resource[files.AsyncReader]] = list(accessory_attachments)
        components_payload: list[typing.Mapping[str, typing.Any]] = []
        for component in self.components:
            component_payload, component_attachments = component.build()
            components_payload.append(component_payload)
            attachments.extend(component_attachments)

        payload["components"] = components_payload
        payload["accessory"] = accessory_payload
        return payload, attachments


class TextDisplayComponentBuilder(special_endpoints.TextDisplayComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.TextDisplayComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_content", "_id")

    def __init__(self, *, content: str, id: serde.UnsetOr[int] = msgspec.UNSET) -> None:
        self._id = id
        self._content = content

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.TEXT_DISPLAY]:
        return component_models.ComponentType.TEXT_DISPLAY

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def content(self) -> str:
        return self._content

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["content"] = self._content
        payload.put("id", self._id)
        return payload, ()


class ThumbnailComponentBuilder(special_endpoints.ThumbnailComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.ThumbnailComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_description", "_id", "_media", "_spoiler")

    def __init__(
        self,
        *,
        media: files.Resourceish,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        spoiler: bool = False,
    ) -> None:
        self._id = id
        self._media = media
        self._description = description
        self._spoiler = spoiler

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.THUMBNAIL]:
        return component_models.ComponentType.THUMBNAIL

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def media(self) -> files.Resourceish:
        return self._media

    @property
    @typing.override
    def description(self) -> serde.UnsetOr[str]:
        return self._description

    @property
    @typing.override
    def is_spoiler(self) -> bool:
        return self._spoiler

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        media_resource = files.ensure_resource(self._media)
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["media"] = _build_media_resource(media_resource)
        payload["spoiler"] = self._spoiler
        payload.put("id", self._id)
        payload.put("description", self._description)
        return payload, (media_resource,)


class MediaGalleryComponentBuilder(special_endpoints.MediaGalleryComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.MediaGalleryComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_id", "_items")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        items: typing.Sequence[special_endpoints.MediaGalleryItemBuilder] = (),
    ) -> None:
        self._id = id
        self._items: list[special_endpoints.MediaGalleryItemBuilder] = list(items)

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.MEDIA_GALLERY]:
        return component_models.ComponentType.MEDIA_GALLERY

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def items(self) -> typing.Sequence[special_endpoints.MediaGalleryItemBuilder]:
        return self._items.copy()

    @typing.override
    def add_item(self, item: special_endpoints.MediaGalleryItemBuilder) -> Self:
        self._items.append(item)
        return self

    @typing.override
    def add_media_gallery_item(
        self,
        media: files.Resourceish,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        spoiler: bool = False,
    ) -> Self:
        self.add_item(MediaGalleryItemBuilder(media=media, description=description, spoiler=spoiler))
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        items_payload: list[typing.MutableMapping[str, typing.Any]] = []
        attachments: list[files.Resource[files.AsyncReader]] = []
        for item in self.items:
            item_payload, item_attachments = item.build()
            items_payload.append(item_payload)
            attachments.extend(item_attachments)

        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["items"] = items_payload
        payload.put("id", self._id)
        return payload, attachments


class MediaGalleryItemBuilder(special_endpoints.MediaGalleryItemBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.MediaGalleryItemBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_description", "_media", "_spoiler")

    def __init__(
        self,
        *,
        media: files.Resourceish,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        spoiler: bool = False,
    ) -> None:
        self._media = media
        self._description = description
        self._spoiler = spoiler

    @property
    @typing.override
    def media(self) -> files.Resourceish:
        return self._media

    @property
    @typing.override
    def description(self) -> serde.UnsetOr[str]:
        return self._description

    @property
    @typing.override
    def is_spoiler(self) -> bool:
        return self._spoiler

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        media_resource = files.ensure_resource(self._media)
        payload = data_binding.JSONObjectBuilder()
        payload["media"] = _build_media_resource(media_resource)
        payload["spoiler"] = self._spoiler
        payload.put("description", self._description)
        return payload, (media_resource,)


class SeparatorComponentBuilder(special_endpoints.SeparatorComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.SeparatorComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_divider", "_id", "_spacing")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        spacing: serde.UnsetOr[component_models.SpacingType] = msgspec.UNSET,
        divider: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        self._id = id
        self._spacing = spacing
        self._divider = divider

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.SEPARATOR]:
        return component_models.ComponentType.SEPARATOR

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def spacing(self) -> serde.UnsetOr[component_models.SpacingType]:
        return self._spacing

    @property
    @typing.override
    def divider(self) -> serde.UnsetOr[bool]:
        return self._divider

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload.put("id", self._id)
        payload.put("spacing", self._spacing)
        payload.put("divider", self._divider)
        return payload, ()


class FileComponentBuilder(special_endpoints.FileComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.FileComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_file", "_id", "_spoiler")

    def __init__(
        self,
        *,
        file: files.Resourceish,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        spoiler: bool = False,
    ) -> None:
        self._id = id
        self._file = file
        self._spoiler = spoiler

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.FILE]:
        return component_models.ComponentType.FILE

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def file(self) -> files.Resourceish:
        return self._file

    @property
    @typing.override
    def is_spoiler(self) -> bool:
        return self._spoiler

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        file_resource = files.ensure_resource(self._file)
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["spoiler"] = self._spoiler
        payload["file"] = _build_media_resource(file_resource)
        payload.put("id", self._id)
        return payload, (file_resource,)


class ContainerComponentBuilder(special_endpoints.ContainerComponentBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_accent_color", "_components", "_id", "_spoiler")

    def __init__(
        self,
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
        accent_color: serde.UnsetOr[colors.Color] = msgspec.UNSET,
        spoiler: bool = False,
        components: typing.Sequence[special_endpoints.ContainerBuilderComponentsT] = (),
    ) -> None:
        self._id = id
        self._accent_color = accent_color
        self._spoiler = spoiler
        self._components: list[special_endpoints.ContainerBuilderComponentsT] = list(components)

    @property
    @typing.override
    def type(self) -> typing.Literal[component_models.ComponentType.CONTAINER]:
        return component_models.ComponentType.CONTAINER

    @property
    @typing.override
    def id(self) -> serde.UnsetOr[int]:
        return self._id

    @property
    @typing.override
    def accent_color(self) -> serde.UnsetOr[colors.Color]:
        return self._accent_color

    @property
    @typing.override
    def is_spoiler(self) -> bool:
        return self._spoiler

    @property
    @typing.override
    def components(self) -> typing.Sequence[special_endpoints.ContainerBuilderComponentsT]:
        return self._components.copy()

    @typing.override
    def add_component(self, component: special_endpoints.ContainerBuilderComponentsT) -> Self:
        self._components.append(component)
        return self

    @typing.override
    def add_action_row(
        self,
        components: typing.Sequence[special_endpoints.MessageActionRowBuilderComponentsT],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        self.add_component(MessageActionRowBuilder(id=id, components=list(components)))
        return self

    @typing.override
    def add_text_display(self, content: str, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        self.add_component(TextDisplayComponentBuilder(id=id, content=content))
        return self

    @typing.override
    def add_section(
        self,
        components: typing.Sequence[special_endpoints.SectionBuilderComponentsT] = (),
        *,
        accessory: special_endpoints.SectionBuilderAccessoriesT,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        self.add_component(SectionComponentBuilder(id=id, components=list(components), accessory=accessory))
        return self

    @typing.override
    def add_media_gallery(
        self,
        items: typing.Sequence[special_endpoints.MediaGalleryItemBuilder],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        self.add_component(MediaGalleryComponentBuilder(id=id, items=list(items)))
        return self

    @typing.override
    def add_separator(
        self,
        *,
        spacing: serde.UnsetOr[component_models.SpacingType] = msgspec.UNSET,
        divider: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        self.add_component(SeparatorComponentBuilder(id=id, spacing=spacing, divider=divider))
        return self

    @typing.override
    def add_file(
        self, file: files.Resourceish, *, spoiler: bool = False, id: serde.UnsetOr[int] = msgspec.UNSET
    ) -> Self:
        self.add_component(FileComponentBuilder(id=id, file=file, spoiler=spoiler))
        return self

    @typing.override
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        payload = data_binding.JSONObjectBuilder()
        payload["type"] = self.type
        payload["spoiler"] = self._spoiler
        payload.put("id", self._id)
        payload.put("accent_color", self._accent_color)

        components_payload: typing.MutableSequence[typing.MutableMapping[str, typing.Any]] = []
        attachments: typing.MutableSequence[files.Resource[files.AsyncReader]] = []
        for component in self.components:
            component_payload, component_attachments = component.build()
            components_payload.append(component_payload)
            attachments.extend(component_attachments)

        payload.put_array("components", components_payload)
        return payload, attachments


class PollBuilder(special_endpoints.PollBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.PollBuilder`][]."""

    __slots__: typing.Sequence[str] = (
        "_allow_multiselect",
        "_answers",
        "_duration",
        "_layout_type",
        "_question_text",
    )

    def __init__(
        self,
        *,
        question_text: str,
        allow_multiselect: bool,
        answers: typing.Sequence[special_endpoints.PollAnswerBuilder] = (),
        duration: serde.UnsetOr[int] = msgspec.UNSET,
        layout_type: serde.UnsetOr[polls.PollLayoutType] = msgspec.UNSET,
    ) -> None:
        self._question_text = question_text
        self._answers: list[special_endpoints.PollAnswerBuilder] = list(answers)
        self._duration = duration
        self._allow_multiselect = allow_multiselect
        self._layout_type = layout_type

    @property
    @typing.override
    def question_text(self) -> str:
        return self._question_text

    @property
    @typing.override
    def answers(self) -> typing.Sequence[special_endpoints.PollAnswerBuilder]:
        return self._answers

    @property
    @typing.override
    def duration(self) -> serde.UnsetOr[int]:
        return self._duration

    @property
    @typing.override
    def allow_multiselect(self) -> bool:
        return self._allow_multiselect

    @property
    @typing.override
    def layout_type(self) -> serde.UnsetOr[polls.PollLayoutType]:
        return self._layout_type

    @typing.override
    def add_answer(
        self,
        *,
        text: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: serde.UnsetOr[emojis.Emoji] = msgspec.UNSET,
    ) -> Self:
        self._answers.append(PollAnswerBuilder(text=text, emoji=emoji))
        return self

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        payload = data_binding.JSONObjectBuilder()
        payload.put("question", {"text": self._question_text})
        payload.put("answers", [answer.build() for answer in self._answers])
        payload.put("duration", self._duration)
        payload.put("allow_multiselect", self._allow_multiselect)
        payload.put("layout_type", self._layout_type)
        return payload


class PollAnswerBuilder(special_endpoints.PollAnswerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.PollAnswerBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_emoji", "_text")

    def __init__(
        self,
        *,
        text: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: serde.UnsetOr[emojis.Emoji] = msgspec.UNSET,
    ) -> None:
        self._text = text
        self._emoji = emoji

    @property
    @typing.override
    def text(self) -> serde.UnsetOr[str]:
        return self._text

    @property
    @typing.override
    def emoji(self) -> serde.UnsetOr[emojis.Emoji]:
        return self._emoji

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        payload = data_binding.JSONObjectBuilder()
        payload.put("text", self._text)

        if self._emoji is not msgspec.UNSET:
            emoji_id, emoji_name = _build_emoji(self._emoji)
            if emoji_id is not msgspec.UNSET:
                payload["emoji"] = {"id": emoji_id}
            elif emoji_name is not msgspec.UNSET:
                payload["emoji"] = {"name": emoji_name}

        return {"poll_media": payload}


class AutoModBlockMessageActionBuilder(special_endpoints.AutoModBlockMessageActionBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModBlockMessageActionBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_custom_message",)

    def __init__(self, *, custom_message: str | None = None) -> None:
        self._custom_message = custom_message

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.BLOCK_MESSAGE]:
        return auto_mod.AutoModActionType.BLOCK_MESSAGE

    @property
    @typing.override
    def custom_message(self) -> str | None:
        return self._custom_message

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {"type": self.type, "metadata": {"custom_message": self.custom_message}}


class AutoModSendAlertMessageActionBuilder(special_endpoints.AutoModSendAlertMessageActionBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModSendAlertMessageActionBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_channel_id",)

    def __init__(self, *, channel_id: snowflakes.Snowflake) -> None:
        self._channel_id = channel_id

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.SEND_ALERT_MESSAGE]:
        return auto_mod.AutoModActionType.SEND_ALERT_MESSAGE

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self._channel_id

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {"type": self.type, "metadata": {"channel_id": self.channel_id}}


class AutoModTimeoutActionBuilder(special_endpoints.AutoModTimeoutActionBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModTimeoutActionBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_duration_seconds",)

    def __init__(self, *, duration_seconds: int) -> None:
        self._duration_seconds = duration_seconds

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.TIMEOUT]:
        return auto_mod.AutoModActionType.TIMEOUT

    @property
    @typing.override
    def duration_seconds(self) -> int:
        return self._duration_seconds

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {"type": self.type, "metadata": {"duration_seconds": self.duration_seconds}}


class AutoModBlockMemberInteractionActionBuilder(special_endpoints.AutoModBlockMemberInteractionActionBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModBlockMemberInteractionActionBuilder`][]."""

    __slots__: typing.Sequence[str] = ()

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.BLOCK_MEMBER_INTERACTION]:
        return auto_mod.AutoModActionType.BLOCK_MEMBER_INTERACTION

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {"type": self.type, "metadata": {}}


class AutoModKeywordTriggerBuilder(special_endpoints.AutoModKeywordTriggerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModKeywordTriggerBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_allow_list", "_keyword_filter", "_regex_patterns")

    def __init__(
        self,
        *,
        keyword_filter: typing.Sequence[str] = (),
        regex_patterns: typing.Sequence[str] = (),
        allow_list: typing.Sequence[str] = (),
    ) -> None:
        self._keyword_filter = list(keyword_filter)
        self._regex_patterns = list(regex_patterns)
        self._allow_list = list(allow_list)

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.KEYWORD]:
        return auto_mod.AutoModTriggerType.KEYWORD

    @property
    @typing.override
    def keyword_filter(self) -> typing.Sequence[str]:
        return self._keyword_filter

    @property
    @typing.override
    def regex_patterns(self) -> typing.Sequence[str]:
        return self._regex_patterns

    @property
    @typing.override
    def allow_list(self) -> typing.Sequence[str]:
        return self._allow_list

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {
            "keyword_filter": self.keyword_filter,
            "regex_patterns": self.regex_patterns,
            "allow_list": self.allow_list,
        }


class AutoModSpamTriggerBuilder(special_endpoints.AutoModSpamTriggerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModSpamTriggerBuilder`][]."""

    __slots__: typing.Sequence[str] = ()

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.SPAM]:
        return auto_mod.AutoModTriggerType.SPAM

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {}


class AutoModKeywordPresetTriggerBuilder(special_endpoints.AutoModKeywordPresetTriggerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModKeywordPresetTriggerBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_allow_list", "_presets")

    def __init__(
        self,
        *,
        presets: typing.Sequence[auto_mod.AutoModKeywordPresetType] = (),
        allow_list: typing.Sequence[str] = (),
    ) -> None:
        self._presets = list(presets)
        self._allow_list = list(allow_list)

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.KEYWORD_PRESET]:
        return auto_mod.AutoModTriggerType.KEYWORD_PRESET

    @property
    @typing.override
    def presets(self) -> typing.Sequence[auto_mod.AutoModKeywordPresetType]:
        return self._presets

    @property
    @typing.override
    def allow_list(self) -> typing.Sequence[str]:
        return self._allow_list

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {"presets": self.presets, "allow_list": self.allow_list}


class AutoModMentionSpamTriggerBuilder(special_endpoints.AutoModMentionSpamTriggerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModMentionSpamTriggerBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_mention_raid_protection_enabled", "_mention_total_limit")

    def __init__(self, *, mention_total_limit: int, mention_raid_protection_enabled: bool) -> None:
        self._mention_total_limit = mention_total_limit
        self._mention_raid_protection_enabled = mention_raid_protection_enabled

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.MENTION_SPAM]:
        return auto_mod.AutoModTriggerType.MENTION_SPAM

    @property
    @typing.override
    def mention_total_limit(self) -> int:
        return self._mention_total_limit

    @property
    @typing.override
    def mention_raid_protection_enabled(self) -> bool:
        return self._mention_raid_protection_enabled

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {
            "mention_total_limit": self.mention_total_limit,
            "mention_raid_protection_enabled": self.mention_raid_protection_enabled,
        }


class AutoModMemberProfileTriggerBuilder(special_endpoints.AutoModMemberProfileTriggerBuilder):
    """Standard implementation of [`cord_mcp.discord.api.special_endpoints.AutoModMemberProfileTriggerBuilder`][]."""

    __slots__: typing.Sequence[str] = ("_allow_list", "_keyword_filter", "_regex_patterns")

    def __init__(
        self,
        *,
        keyword_filter: typing.Sequence[str] = (),
        regex_patterns: typing.Sequence[str] = (),
        allow_list: typing.Sequence[str] = (),
    ) -> None:
        self._keyword_filter = list(keyword_filter)
        self._regex_patterns = list(regex_patterns)
        self._allow_list = list(allow_list)

    @property
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.MEMBER_PROFILE]:
        return auto_mod.AutoModTriggerType.MEMBER_PROFILE

    @property
    @typing.override
    def keyword_filter(self) -> typing.Sequence[str]:
        return self._keyword_filter

    @property
    @typing.override
    def regex_patterns(self) -> typing.Sequence[str]:
        return self._regex_patterns

    @property
    @typing.override
    def allow_list(self) -> typing.Sequence[str]:
        return self._allow_list

    @typing.override
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        return {
            "keyword_filter": self.keyword_filter,
            "regex_patterns": self.regex_patterns,
            "allow_list": self.allow_list,
        }
