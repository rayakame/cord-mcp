"""Events related to polls."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("BasePollVoteEvent", "PollVoteCreateEvent", "PollVoteDeleteEvent")

import typing

from cord_mcp.discord import snowflakes
from cord_mcp.discord.events import shard_events


class BasePollVoteEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any event that involves a user voting on a poll."""

    user_id: snowflakes.Snowflake
    """ID of the user that added or removed their vote."""

    channel_id: snowflakes.Snowflake
    """ID of the channel that the poll is in."""

    message_id: snowflakes.Snowflake
    """ID of the message that the poll is in."""

    guild_id: snowflakes.Snowflake | None = None
    """ID of the guild that the poll is in."""

    answer_id: int
    """ID of the answer that the user voted for."""


class PollVoteCreateEvent(BasePollVoteEvent, frozen=True, kw_only=True):
    """Event that is fired when a user adds their vote to a poll."""


class PollVoteDeleteEvent(BasePollVoteEvent, frozen=True, kw_only=True):
    """Event that is fired when a user removes their vote from a poll."""
