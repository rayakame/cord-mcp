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
"""Events that fire if messages are reacted to."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "DMReactionAddEvent",
    "DMReactionDeleteAllEvent",
    "DMReactionDeleteEmojiEvent",
    "DMReactionDeleteEvent",
    "DMReactionEvent",
    "GuildReactionAddEvent",
    "GuildReactionDeleteAllEvent",
    "GuildReactionDeleteEmojiEvent",
    "GuildReactionDeleteEvent",
    "GuildReactionEvent",
    "ReactionAddEvent",
    "ReactionDeleteAllEvent",
    "ReactionDeleteEmojiEvent",
    "ReactionDeleteEvent",
    "ReactionEvent",
)

import typing

from cord_mcp.discord import colors, colours, emojis, guilds, intents, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS, intents.Intents.DM_MESSAGE_REACTIONS)
class ReactionEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any message reaction event."""

    channel_id: snowflakes.Snowflake
    """ID of the channel that this event concerns."""

    message_id: snowflakes.Snowflake
    """ID of the message that this event concerns."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS, intents.Intents.DM_MESSAGE_REACTIONS)
class ReactionAddEvent(ReactionEvent, frozen=True, kw_only=True):
    """Event base for any reaction that is added to a message."""

    emoji_name: emojis.UnicodeEmoji | str | None = None
    """Name of the emoji which was added if known."""

    emoji_id: snowflakes.Snowflake | None = None
    """ID of the emoji which was added if it is custom, else [`None`][]."""

    is_animated: bool = False
    """Whether the emoji which was added is animated."""

    is_burst: bool = False
    """Whether the reaction which was added is a super reaction."""

    burst_colors: typing.Sequence[colors.Color] = ()
    """The colors used for the super reaction animation, empty if this is not a super reaction."""

    @property
    def user_id(self) -> snowflakes.Snowflake:
        """ID of the user that added this reaction."""
        raise NotImplementedError

    @property
    def burst_colours(self) -> typing.Sequence[colours.Colour]:
        """Alias for the `burst_colors` property."""
        return self.burst_colors

    def is_for_emoji(self, emoji: emojis.Emoji | str, /) -> bool:
        """Get whether the reaction event is for a specific emoji."""
        return emoji.id == self.emoji_id if isinstance(emoji, emojis.CustomEmoji) else emoji == self.emoji_name


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS)
class GuildReactionAddEvent(ReactionAddEvent, frozen=True, kw_only=True):
    """Event fired when a reaction is added to a guild message."""

    member: guilds.Member
    """Member that added the reaction."""

    message_author_id: snowflakes.Snowflake | None = None
    """ID of the author of the message that was reacted to, if provided."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event concerns."""
        return self.member.guild_id

    @property
    @typing.override
    def user_id(self) -> snowflakes.Snowflake:
        """ID of the user that added this reaction."""
        return self.member.user.id


@base_events.requires_intents(intents.Intents.DM_MESSAGE_REACTIONS)
class DMReactionAddEvent(ReactionAddEvent, frozen=True, kw_only=True):
    """Event fired when a reaction is added to a private message."""

    user_id: snowflakes.Snowflake
    """ID of the user that added this reaction."""

    message_author_id: snowflakes.Snowflake | None = None
    """ID of the author of the message that was reacted to, if provided."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS, intents.Intents.DM_MESSAGE_REACTIONS)
class ReactionDeleteEvent(ReactionEvent, frozen=True, kw_only=True):
    """Event base for any single reaction that is removed from a message."""

    user_id: snowflakes.Snowflake
    """User ID for the user that added this reaction initially."""

    emoji_name: emojis.UnicodeEmoji | str | None = None
    """Name of the emoji which was removed."""

    emoji_id: snowflakes.Snowflake | None = None
    """ID of the emoji which was removed if it is custom, else [`None`][]."""

    is_burst: bool = False
    """Whether the reaction which was removed was a super reaction."""

    def is_for_emoji(self, emoji: emojis.Emoji | str, /) -> bool:
        """Get whether the reaction event is for a specific emoji."""
        return emoji.id == self.emoji_id if isinstance(emoji, emojis.CustomEmoji) else emoji == self.emoji_name


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS)
class GuildReactionDeleteEvent(ReactionDeleteEvent, frozen=True, kw_only=True):
    """Event fired when a reaction is removed from a guild message."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event concerns."""


@base_events.requires_intents(intents.Intents.DM_MESSAGE_REACTIONS)
class DMReactionDeleteEvent(ReactionDeleteEvent, frozen=True, kw_only=True):
    """Event fired when a reaction is removed from a private message."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS, intents.Intents.DM_MESSAGE_REACTIONS)
class ReactionDeleteAllEvent(ReactionEvent, frozen=True, kw_only=True):
    """Event base fired when all reactions are removed from a message."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS)
class GuildReactionDeleteAllEvent(ReactionDeleteAllEvent, frozen=True, kw_only=True):
    """Event fired when all of a guild message's reactions are removed."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event concerns."""


@base_events.requires_intents(intents.Intents.DM_MESSAGE_REACTIONS)
class DMReactionDeleteAllEvent(ReactionDeleteAllEvent, frozen=True, kw_only=True):
    """Event fired when all of a private message's reactions are removed."""


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS, intents.Intents.DM_MESSAGE_REACTIONS)
class ReactionDeleteEmojiEvent(ReactionEvent, frozen=True, kw_only=True):
    """Event base fired when all reactions are removed for one emoji."""

    emoji_name: emojis.UnicodeEmoji | str | None = None
    """Name of the emoji which was removed."""

    emoji_id: snowflakes.Snowflake | None = None
    """ID of the emoji which was removed if it is custom, else [`None`][]."""

    def is_for_emoji(self, emoji: emojis.Emoji | str, /) -> bool:
        """Get whether the reaction event is for a specific emoji."""
        return emoji.id == self.emoji_id if isinstance(emoji, emojis.CustomEmoji) else emoji == self.emoji_name


@base_events.requires_intents(intents.Intents.GUILD_MESSAGE_REACTIONS)
class GuildReactionDeleteEmojiEvent(ReactionDeleteEmojiEvent, frozen=True, kw_only=True):
    """Event fired when all reactions of a certain emoji are removed from a guild message."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event concerns."""


@base_events.requires_intents(intents.Intents.DM_MESSAGE_REACTIONS)
class DMReactionDeleteEmojiEvent(ReactionDeleteEmojiEvent, frozen=True, kw_only=True):
    """Event fired when all reactions of a certain emoji are removed from a private message."""


GuildReactionEvent: typing.TypeAlias = (  # noqa: UP040
    GuildReactionAddEvent | GuildReactionDeleteEvent | GuildReactionDeleteAllEvent | GuildReactionDeleteEmojiEvent
)
"""Union of all reaction events fired in guild channels."""

DMReactionEvent: typing.TypeAlias = (  # noqa: UP040
    DMReactionAddEvent | DMReactionDeleteEvent | DMReactionDeleteAllEvent | DMReactionDeleteEmojiEvent
)
"""Union of all reaction events fired in private channels."""
