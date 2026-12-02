"""Entities that are used to describe polls on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("Poll", "PollAnswer", "PollAnswerCount", "PollLayoutType", "PollMedia", "PollResult")

import datetime
import typing

import msgspec

from cord_mcp.discord import emojis
from cord_mcp.discord.internal import enums


class PollMedia(msgspec.Struct, frozen=True, kw_only=True):
    """Common object backing a poll's questions and answers."""

    text: str | None = None
    """The text of the element, or [`None`][] if not present."""

    emoji: emojis.Emoji | None = None
    """The emoji of the element, or [`None`][] if not present."""


class PollAnswer(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an answer to a poll."""

    answer_id: int
    """The ID that labels this answer."""

    poll_media: PollMedia
    """The media associated with this answer."""


class PollAnswerCount(msgspec.Struct, frozen=True, kw_only=True):
    """Represents the count of a poll answer."""

    id: int
    """The ID of the answer."""

    count: int
    """The number of votes for this answer."""

    me_voted: bool = False
    """Whether the current user voted for this answer."""


class PollResult(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a poll result."""

    is_finalized: bool = False
    """Whether the poll is finalized and the votes are precisely counted."""

    answer_counts: typing.Sequence[PollAnswerCount] = ()
    """The counts for each answer."""


class PollLayoutType(int, enums.Enum):
    """Layout of a poll."""

    DEFAULT = 1
    """The default layout of a poll."""


class Poll(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an existing poll."""

    question: PollMedia
    """The question of the poll."""

    answers: typing.Sequence[PollAnswer] = ()
    """The answers attached to the poll."""

    expiry: datetime.datetime | None = None
    """The expiry time for the poll."""

    allow_multiselect: bool = False
    """Whether a user can select multiple answers."""

    layout_type: PollLayoutType = PollLayoutType.DEFAULT
    """The type of layout the poll uses."""

    results: PollResult | None = None
    """The results of the poll."""
