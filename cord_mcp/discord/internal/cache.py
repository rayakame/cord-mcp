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
"""Utilities for zero-copy in-memory caching of frozen `msgspec.Struct` entities."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Cache3DMappingView",
    "CacheMappingView",
    "EmptyCacheView",
    "GuildRecord",
    "KeyT",
    "ValueT",
)

import typing

import msgspec

from cord_mcp.discord import guilds, snowflakes, voices
from cord_mcp.discord import presences as presences_
from cord_mcp.discord.api import cache
from cord_mcp.discord.internal import collections

KeyT = typing.TypeVar("KeyT", bound=typing.Hashable)
"""Type-hint for mapping keys."""
ValueT = typing.TypeVar("ValueT")
"""Type-hint for mapping values."""
_RawT = typing.TypeVar("_RawT")


class CacheMappingView(cache.CacheView[KeyT, ValueT]):
    """A zero-copy cache mapping view over immutable cached entities."""

    __slots__: typing.Sequence[str] = ("_builder", "_data")

    @typing.overload
    def __init__(self, items: typing.Mapping[KeyT, ValueT]) -> None: ...

    @typing.overload
    def __init__(self, items: typing.Mapping[KeyT, _RawT], *, builder: typing.Callable[[_RawT], ValueT]) -> None: ...

    def __init__(
        self,
        items: typing.Mapping[KeyT, typing.Any],
        *,
        builder: typing.Callable[[typing.Any], ValueT] | None = None,
    ) -> None:
        self._builder = builder
        self._data = items

    @typing.override
    def __contains__(self, key: object) -> bool:
        return key in self._data

    @typing.override
    def __getitem__(self, key: KeyT) -> ValueT:
        entry = self._data[key]
        if self._builder is not None:
            return self._builder(entry)
        return entry

    @typing.override
    def __iter__(self) -> typing.Iterator[KeyT]:
        return iter(self._data)

    @typing.override
    def __len__(self) -> int:
        return len(self._data)

    @typing.overload
    def get_item_at(self, index: int, /) -> ValueT: ...

    @typing.overload
    def get_item_at(self, index: slice, /) -> typing.Sequence[ValueT]: ...

    @typing.override
    def get_item_at(self, index: slice | int, /) -> ValueT | typing.Sequence[ValueT]:
        return collections.get_index_or_slice(self, index)


class EmptyCacheView(cache.CacheView[typing.Any, typing.Any]):
    """An empty cache view implementation."""

    __slots__: typing.Sequence[str] = ()

    @typing.override
    def __contains__(self, _: object) -> typing.Literal[False]:
        return False

    @typing.override
    def __getitem__(self, key: object) -> typing.NoReturn:
        raise KeyError(key)

    @typing.override
    def __iter__(self) -> typing.Iterator[typing.Any]:
        yield from ()

    @typing.override
    def __len__(self) -> typing.Literal[0]:
        return 0

    @typing.override
    def get_item_at(self, index: slice | int) -> typing.NoReturn:
        raise IndexError(index)


class Cache3DMappingView(CacheMappingView[snowflakes.Snowflake, cache.CacheView[KeyT, ValueT]]):
    """A two-level mapping view over guild-scoped cache views."""

    __slots__: typing.Sequence[str] = ()


class GuildRecord(msgspec.Struct, kw_only=True):
    """Mutable record storing guild-scoped cached entity references in memory."""

    is_available: bool | None = None
    """Whether the cached guild is available, or `None` if no guild object is cached."""

    guild: guilds.GatewayGuild | None = None
    """Cached guild object, or `None` if not cached."""

    channels: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of guild channel IDs cached for this guild."""

    threads: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of guild thread IDs cached for this guild."""

    emojis: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of emoji IDs cached for this guild."""

    stickers: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of sticker IDs cached for this guild."""

    soundboard_sounds: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of soundboard sound IDs cached for this guild."""

    invites: typing.MutableSequence[str] | None = None
    """Sequence of invite codes cached for this guild."""

    members: collections.ExtendedMutableMapping[snowflakes.Snowflake, guilds.Member] | None = None
    """Mapping of user IDs to cached members for this guild."""

    presences: collections.ExtendedMutableMapping[snowflakes.Snowflake, presences_.MemberPresence] | None = None
    """Mapping of user IDs to cached presences for this guild."""

    roles: typing.MutableSet[snowflakes.Snowflake] | None = None
    """Set of role IDs cached for this guild."""

    voice_states: collections.ExtendedMutableMapping[snowflakes.Snowflake, voices.VoiceState] | None = None
    """Mapping of user IDs to cached voice states for this guild."""

    def empty(self) -> bool:
        """Check whether this guild record has any resources attached to it."""
        return not any(
            (
                self.channels,
                self.emojis,
                self.guild,
                self.invites,
                self.members,
                self.presences,
                self.roles,
                self.soundboard_sounds,
                self.stickers,
                self.threads,
                self.voice_states,
            )
        )
