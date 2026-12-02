"""Entities directly related to creating and managing gateway shard sessions."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("GatewayBotInfo", "SessionStartLimit")

import datetime
import typing

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.internal import time


class SessionStartLimit(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent information about the current session start limits."""

    total: int
    """The total number of session starts the current bot is allowed."""

    remaining: int
    """The remaining number of session starts this bot has."""

    reset_after: serde.MillisecondsDelta
    """When `remaining` will reset for the current bot."""

    max_concurrency: int = 1
    """Maximum connection concurrency."""

    created_at: datetime.datetime = msgspec.field(default_factory=time.local_datetime)
    """Local timestamp when this limit snapshot was created."""

    def __post_init__(self) -> None:
        if self.max_concurrency < 1:
            msgspec.structs.force_setattr(self, "max_concurrency", 1)

    @property
    def used(self) -> int:
        """Return how many times you have sent an IDENTIFY in the window."""
        return self.total - self.remaining

    @property
    def reset_at(self) -> datetime.datetime:
        """Return the approximate time that the IDENTIFY limit resets at."""
        return self.created_at + self.reset_after


class GatewayBotInfo(msgspec.Struct, frozen=True, kw_only=True):
    """Used to represent gateway information for the connected bot."""

    url: str
    """The WSS URL that can be used for connecting to the gateway."""

    shard_count: int = msgspec.field(name="shards")
    """The recommended number of shards to use when connecting to the gateway."""

    session_start_limit: SessionStartLimit
    """Information about the bot's current session start limit."""
