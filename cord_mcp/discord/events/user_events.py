"""Events fired when the account user is updated."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("OwnUserUpdateEvent",)

import typing

from cord_mcp.discord import users
from cord_mcp.discord.events import shard_events


class OwnUserUpdateEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event fired when the account user is updated."""

    old_user: users.OwnUser | None = None
    """The old application user, or `None` if missing from cache."""

    user: users.OwnUser
    """This application user."""
