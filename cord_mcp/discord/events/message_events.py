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
"""Events that fire if messages are sent/updated/deleted."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "DMMessageCreateEvent",
    "DMMessageDeleteEvent",
    "DMMessageUpdateEvent",
    "GuildBulkMessageDeleteEvent",
    "GuildMessageCreateEvent",
    "GuildMessageDeleteEvent",
    "GuildMessageUpdateEvent",
    "MessageCreateEvent",
    "MessageDeleteEvent",
    "MessageEvent",
    "MessageUpdateEvent",
)

import typing

import msgspec

from cord_mcp.discord import embeds as embeds_
from cord_mcp.discord import guilds, intents, messages, serde, snowflakes, users
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.DM_MESSAGES, intents.Intents.GUILD_MESSAGES)
class MessageEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Any event that concerns manipulation of messages."""

    @property
    def channel_id(self) -> snowflakes.Snowflake:
        """ID of the channel that this event concerns."""
        raise NotImplementedError

    @property
    def message_id(self) -> snowflakes.Snowflake:
        """ID of the message that this event concerns."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.DM_MESSAGES, intents.Intents.GUILD_MESSAGES)
class MessageCreateEvent(MessageEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is created."""

    message: messages.Message
    """Message that was sent in the event."""

    @property
    def author(self) -> users.User:
        """User that sent the message."""
        return self.message.author

    @property
    def author_id(self) -> snowflakes.Snowflake:
        """ID of the author of the message this event concerns."""
        return self.author.id

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self.message.channel_id

    @property
    def content(self) -> str | None:
        """Content of the message, if present."""
        return self.message.content

    @property
    def embeds(self) -> typing.Sequence[embeds_.Embed]:
        """Sequence of embeds in the message."""
        return self.message.embeds

    @property
    def is_bot(self) -> bool:
        """Return [`True`][] if the message is from a bot."""
        return self.message.author.is_bot

    @property
    def is_human(self) -> bool:
        """Return [`True`][] if the message was created by a human."""
        return not self.message.author.is_bot and self.message.webhook_id is None

    @property
    def is_webhook(self) -> bool:
        """Return [`True`][] if the message was created by a webhook."""
        return self.message.webhook_id is not None

    @property
    @typing.override
    def message_id(self) -> snowflakes.Snowflake:
        return self.message.id


@base_events.requires_intents(intents.Intents.GUILD_MESSAGES)
class GuildMessageCreateEvent(MessageCreateEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is created within a guild."""

    @property
    def member(self) -> guilds.Member | None:
        """Member object of the user that sent the message."""
        return self.message.member

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event occurred in."""
        guild_id = self.message.guild_id
        assert isinstance(guild_id, snowflakes.Snowflake), "no guild_id attribute set"
        return guild_id


@base_events.requires_intents(intents.Intents.DM_MESSAGES)
class DMMessageCreateEvent(MessageCreateEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is created within a DM."""


@base_events.requires_intents(intents.Intents.DM_MESSAGES, intents.Intents.GUILD_MESSAGES)
class MessageUpdateEvent(MessageEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is updated."""

    message: messages.PartialMessage
    """Partial message that was sent in the event."""

    old_message: messages.PartialMessage | None = None
    """The old message object, if previously cached."""

    @property
    def author(self) -> serde.UnsetOr[users.User]:
        """User that sent the message, or [`serde.UNSET`][] if omitted."""
        return self.message.author

    @property
    def author_id(self) -> serde.UnsetOr[snowflakes.Snowflake]:
        """ID of the author that triggered this event, or [`serde.UNSET`][] if omitted."""
        author = self.message.author
        return author.id if author is not serde.UNSET else serde.UNSET

    @property
    @typing.override
    def channel_id(self) -> snowflakes.Snowflake:
        return self.message.channel_id

    @property
    def content(self) -> serde.UnsetNoneOr[str]:
        """Content of the message, [`None`][], or [`serde.UNSET`][] if omitted."""
        return self.message.content

    @property
    def embeds(self) -> serde.UnsetOr[typing.Sequence[embeds_.Embed]]:
        """Sequence of embeds in the message, or [`serde.UNSET`][] if omitted."""
        return self.message.embeds

    @property
    def is_bot(self) -> serde.UnsetOr[bool]:
        """Whether the message is from a bot, or [`serde.UNSET`][] if unknown."""
        if (author := self.message.author) is not serde.UNSET:
            return author.is_bot

        return serde.UNSET

    @property
    def is_human(self) -> serde.UnsetOr[bool]:
        """Whether the message was created by a human, or [`serde.UNSET`][] if unknown."""
        if (webhook_id := self.message.webhook_id) is not serde.UNSET:
            return webhook_id is None

        if (author := self.message.author) is not serde.UNSET:
            return not author.is_bot

        return serde.UNSET

    @property
    def is_webhook(self) -> serde.UnsetOr[bool]:
        """Whether the message was created by a webhook, or [`serde.UNSET`][] if unknown."""
        if (webhook_id := self.message.webhook_id) is not serde.UNSET:
            return webhook_id is not None

        return serde.UNSET

    @property
    @typing.override
    def message_id(self) -> snowflakes.Snowflake:
        return self.message.id


@base_events.requires_intents(intents.Intents.GUILD_MESSAGES)
class GuildMessageUpdateEvent(MessageUpdateEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is updated in a guild."""

    @property
    def member(self) -> serde.UnsetNoneOr[guilds.Member]:
        """Member that sent the message if provided by the event."""
        return self.message.member

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event occurred in."""
        guild_id = self.message.guild_id
        assert isinstance(guild_id, snowflakes.Snowflake), f"expected guild_id, got {guild_id}"
        return guild_id


@base_events.requires_intents(intents.Intents.DM_MESSAGES)
class DMMessageUpdateEvent(MessageUpdateEvent, frozen=True, kw_only=True):
    """Event that is fired when a message is updated in a DM."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGES, intents.Intents.DM_MESSAGES)
class MessageDeleteEvent(MessageEvent, frozen=True, kw_only=True):
    """Special event that is triggered when a message gets deleted."""

    channel_id: snowflakes.Snowflake
    """ID of the channel that this event concerns."""

    message_id: snowflakes.Snowflake
    """ID of the message that was deleted."""

    old_message: messages.Message | None = None
    """Object of the message that was deleted, if previously cached."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGES)
class GuildMessageDeleteEvent(MessageDeleteEvent, frozen=True, kw_only=True):
    """Event that is triggered if a message is deleted in a guild."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event occurred in."""


@base_events.requires_intents(intents.Intents.DM_MESSAGES)
class DMMessageDeleteEvent(MessageDeleteEvent, frozen=True, kw_only=True):
    """Event that is triggered if a message is deleted in a DM."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGES)
class GuildBulkMessageDeleteEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event that is triggered when a bulk deletion is triggered in a guild."""

    channel_id: snowflakes.Snowflake
    """ID of the channel that this event concerns."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event occurred in."""

    message_ids: typing.AbstractSet[snowflakes.Snowflake]
    """Set of message IDs that were bulk deleted."""

    old_messages: typing.Mapping[snowflakes.Snowflake, messages.Message] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """Mapping of message IDs to previously cached deleted message objects."""
