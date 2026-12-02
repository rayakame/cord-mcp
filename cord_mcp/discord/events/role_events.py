"""Events pertaining to manipulation of roles within guilds."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("RoleCreateEvent", "RoleDeleteEvent", "RoleEvent", "RoleUpdateEvent")

import typing

from cord_mcp.discord import guilds, intents, snowflakes
from cord_mcp.discord.events import base_events, shard_events


@base_events.requires_intents(intents.Intents.GUILDS)
class RoleEvent(shard_events.ShardEvent, frozen=True, kw_only=True):
    """Event base for any event that involves guild roles."""

    @property
    def guild_id(self) -> snowflakes.Snowflake:
        """ID of the guild that this event relates to."""
        raise NotImplementedError

    @property
    def role_id(self) -> snowflakes.Snowflake:
        """ID of the role that this event relates to."""
        raise NotImplementedError


@base_events.requires_intents(intents.Intents.GUILDS)
class RoleCreateEvent(RoleEvent, frozen=True, kw_only=True):
    """Event fired when a role is created."""

    role: guilds.Role
    """Role that was created."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.role.guild_id

    @property
    @typing.override
    def role_id(self) -> snowflakes.Snowflake:
        return self.role.id


@base_events.requires_intents(intents.Intents.GUILDS)
class RoleUpdateEvent(RoleEvent, frozen=True, kw_only=True):
    """Event fired when a role is updated."""

    old_role: guilds.Role | None = None
    """The old role object, or `None` if missing from cache."""

    role: guilds.Role
    """Role that was updated."""

    @property
    @typing.override
    def guild_id(self) -> snowflakes.Snowflake:
        return self.role.guild_id

    @property
    @typing.override
    def role_id(self) -> snowflakes.Snowflake:
        return self.role.id


@base_events.requires_intents(intents.Intents.GUILDS)
class RoleDeleteEvent(RoleEvent, frozen=True, kw_only=True):
    """Event fired when a role is deleted."""

    guild_id: snowflakes.Snowflake
    """ID of the guild that this event relates to."""

    role_id: snowflakes.Snowflake
    """ID of the role that this event relates to."""

    old_role: guilds.Role | None = None
    """The old role object, or `None` if missing from cache."""
