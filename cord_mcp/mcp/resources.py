"""MCP static and URI-template resources exposing live Discord state and cached SQLite snapshots."""

import contextlib
import dataclasses
import datetime
import inspect
from collections.abc import AsyncIterable
from typing import Any, cast

from cord_mcp.discord.channels import GuildThreadChannel
from cord_mcp.discord.errors import ForbiddenError, NotFoundError
from cord_mcp.discord.messages import Message, PartialMessage, PinnedMessage
from cord_mcp.mcp.common import EngineGetter, wrap_resource_errors
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import parse_snowflake
from cord_mcp.runtime.serializers import (
    serialize_channel_tree,
    serialize_discord_message,
    serialize_guild,
    serialize_role,
    serialize_stored_message,
)

__all__ = ["register_resources"]


async def _collect_pins(source: Any, *, limit: int = 250) -> list[Any]:
    if isinstance(source, AsyncIterable):
        typed_source = cast("AsyncIterable[Any]", source)
        items: list[Any] = []
        async for item in typed_source:
            items.append(item)
            if len(items) >= limit:
                break
        return items
    if inspect.isawaitable(source):
        resolved = await source
        return list(resolved)[:limit]
    return list(source)[:limit]


def register_resources(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register Cord MCP's 2 static resources and 4 URI-template resources on `server`."""

    @server.resource(
        "discord://status",
        name="discord_status",
        title="Cord MCP Discord Runtime Status",
        description="Live Gateway shard state, negotiated intents, cache counts, guardrails, and SQLite FTS5 store stats.",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_status() -> dict[str, Any]:
        return await get_engine().get_status()

    @server.resource(
        "discord://guilds",
        name="discord_guilds",
        title="Accessible Discord Guilds",
        description="List of all Discord servers accessible to the authenticated account and permitted by CORD_MCP_ALLOWED_GUILDS.",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_guilds() -> dict[str, Any]:
        guilds = await get_engine().list_guilds()
        return {"count": len(guilds), "guilds": [serialize_guild(g) for g in guilds]}

    @server.resource(
        "discord://guilds/{guild_id}/overview",
        name="discord_guild_overview",
        title="Discord Guild Overview",
        description="Comprehensive server metadata, sorted role hierarchy with permissions, and local index statistics.",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_guild_overview(guild_id: str) -> dict[str, Any]:
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        guild = await engine.get_guild(gid)
        channels = await engine.get_guild_channels(gid)
        roles_map = await engine.get_guild_roles(gid)
        roles_sorted = sorted(roles_map.values(), key=lambda r: (r.position, int(r.id)), reverse=True)

        cached_members_count: int | None = None
        if engine.cache is not None:
            cached_members_count = len(engine.cache.get_members_view_for_guild(gid))

        store_stats: dict[str, Any] | None = None
        if engine.store.is_open:
            stats_obj = await engine.store.get_stats(guild_id=int(gid))
            store_stats = dataclasses.asdict(stats_obj)

        return {
            "guild": serialize_guild(
                guild,
                channels_count=len(channels),
                roles_count=len(roles_sorted),
                cached_members_count=cached_members_count,
            ),
            "roles": [serialize_role(r) for r in roles_sorted],
            "stats": {
                "channels_count": len(channels),
                "roles_count": len(roles_sorted),
                "cached_members_count": cached_members_count,
                "store": store_stats,
            },
        }

    @server.resource(
        "discord://guilds/{guild_id}/channels",
        name="discord_guild_channels",
        title="Discord Guild Channel Hierarchy",
        description="Hierarchical tree of categories, text/voice/forum/stage channels, and active threads in a guild.",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_guild_channels(guild_id: str) -> dict[str, Any]:
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        channels = await engine.get_guild_channels(gid)
        active_threads: list[GuildThreadChannel] = []
        if engine.cache is not None:
            cached_threads = engine.cache.get_threads_view_for_guild(gid)
            if cached_threads:
                active_threads = list(cached_threads.values())

        if not active_threads:
            with contextlib.suppress(ForbiddenError, NotFoundError):
                fetched_threads = await engine.rest.fetch_active_threads(gid)
                active_threads = list(fetched_threads)

        tree = serialize_channel_tree(channels, active_threads)
        return {"guild_id": str(int(gid)), **tree}

    @server.resource(
        "discord://channels/{channel_id}/recent",
        name="discord_channel_recent_messages",
        title="Recent Channel Messages",
        description="Latest 30 messages in a channel (served from local SQLite cache if >=10 cached, else fetched via REST).",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_channel_recent(channel_id: str) -> dict[str, Any]:
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        guild_id = await engine.ensure_channel_access(cid)

        cached = await engine.store.get_channel_messages(int(cid), limit=30) if engine.store.is_open else []
        if len(cached) >= 10:
            messages = cached
            source = "store"
        else:
            messages = await engine.read_channel_messages(cid, limit=30)
            source = "rest"

        return {
            "channel_id": str(int(cid)),
            "guild_id": str(guild_id) if guild_id is not None else None,
            "source": source,
            "count": len(messages),
            "messages": [serialize_stored_message(m) for m in messages],
        }

    @server.resource(
        "discord://channels/{channel_id}/pins",
        name="discord_channel_pins",
        title="Pinned Channel Messages",
        description="All pinned messages in a Discord channel or thread.",
        mime_type="application/json",
    )
    @wrap_resource_errors
    async def resource_channel_pins(channel_id: str) -> dict[str, Any]:
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        guild_id = await engine.ensure_channel_access(cid)

        raw_pins = await _collect_pins(engine.rest.fetch_pins(cid))
        serialized_pins: list[dict[str, Any]] = []
        for item in raw_pins:
            if isinstance(item, PinnedMessage):
                entry = serialize_discord_message(item.message)
                entry["pinned_at"] = item.pinned_at.isoformat()
                serialized_pins.append(entry)
            elif isinstance(item, (Message, PartialMessage)):
                serialized_pins.append(serialize_discord_message(item))
            else:
                msg_attr = getattr(item, "message", None)
                if isinstance(msg_attr, (Message, PartialMessage)):
                    entry = serialize_discord_message(msg_attr)
                    pinned_at = getattr(item, "pinned_at", None)
                    if isinstance(pinned_at, datetime.datetime):
                        entry["pinned_at"] = pinned_at.isoformat()
                    serialized_pins.append(entry)

        return {
            "channel_id": str(int(cid)),
            "guild_id": str(guild_id) if guild_id is not None else None,
            "count": len(serialized_pins),
            "pins": serialized_pins,
        }
