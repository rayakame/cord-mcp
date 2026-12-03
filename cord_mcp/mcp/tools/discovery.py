"""Read-only Discord server, channel, permission, member, presence, voice, and asset discovery MCP tools."""

import contextlib
from typing import Any, cast

from cord_mcp.discord.channels import GuildChannel, GuildNewsChannel, GuildThreadChannel
from cord_mcp.discord.emojis import KnownCustomEmoji
from cord_mcp.discord.errors import ForbiddenError, NotFoundError
from cord_mcp.discord.guilds import GuildWidget, GuildWidgetSettings, RESTGuild, Role
from cord_mcp.discord.intents import Intents
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.soundboard import SoundboardSound
from cord_mcp.discord.stickers import GuildSticker
from cord_mcp.mcp.common import EngineGetter, format_discord_exception, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import channel_to_meta, parse_optional_snowflake, parse_snowflake
from cord_mcp.runtime.engine import CordMCPEngine
from cord_mcp.runtime.serializers import (
    serialize_channel,
    serialize_channel_tree,
    serialize_emoji,
    serialize_guild,
    serialize_member,
    serialize_permissions,
    serialize_presence,
    serialize_role,
    serialize_soundboard_sound,
    serialize_sticker,
    serialize_user,
    serialize_voice_state,
)

__all__ = ["register_discovery_tools"]

_VALID_PRESENCE_STATUSES: frozenset[str] = frozenset({"online", "idle", "dnd", "offline", "invisible"})


def _opt_sf_str(value: int | Snowflake | None) -> str | None:
    if value is None:
        return None
    return str(int(value))


async def _attach_bot_permissions_to_node(engine: CordMCPEngine, guild_id: Snowflake, node: dict[str, Any]) -> None:
    """Attach computed `bot_permissions` to a serialized channel/category/thread node and its children."""
    node_id = node.get("id")
    if isinstance(node_id, str):
        with contextlib.suppress(ForbiddenError, NotFoundError):
            perms = await engine.get_effective_permissions(guild_id, channel_id=node_id)
            node["bot_permissions"] = serialize_permissions(perms)

    threads = node.get("threads")
    if isinstance(threads, list):
        for thread_entry in cast("list[Any]", threads):
            if isinstance(thread_entry, dict):
                await _attach_bot_permissions_to_node(engine, guild_id, cast("dict[str, Any]", thread_entry))

    children = node.get("channels")
    if isinstance(children, list):
        for child_entry in cast("list[Any]", children):
            if isinstance(child_entry, dict):
                await _attach_bot_permissions_to_node(engine, guild_id, cast("dict[str, Any]", child_entry))


def _serialize_widget_settings(settings: GuildWidgetSettings) -> dict[str, Any]:
    return {"enabled": settings.is_enabled, "channel_id": _opt_sf_str(settings.channel_id)}


def _serialize_widget(widget: GuildWidget) -> dict[str, Any]:
    return {
        "id": str(int(widget.id)),
        "name": widget.name,
        "instant_invite": widget.instant_invite,
        "presence_count": widget.presence_count,
        "channels": [{"id": str(int(ch.id)), "name": ch.name, "position": ch.position} for ch in widget.channels],
        "members": [
            {
                "username": m.username,
                "status": m.status.value,
                "avatar_url": str(m.avatar_url),
            }
            for m in widget.members
        ],
    }


def register_discovery_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 15 read-only guild, channel, permission, member, presence, voice, and asset tools."""

    @register_tool(server, title="Get Bot & Runtime Status", read_only=True)
    async def get_bot_status() -> dict[str, Any]:
        """Get Cord MCP runtime status, authenticated identity, token type, Gateway intents, cache counts, and FTS5 store stats.

        Returns:
            JSON object with `mode`, `token_type`, `token_rotated`, `gateway_ready`, `user`
            (`bot_user` is a legacy alias), `active_intents`, `degraded_intents_warning`, `read_only`,
            `allowed_guilds`, `cache`, and `store`.
        """
        return await get_engine().get_status()

    @register_tool(server, title="List Accessible Guilds", read_only=True)
    async def list_guilds() -> dict[str, Any]:
        """List all Discord servers (guilds) accessible to the authenticated account, including cached counts when available.

        Returns:
            JSON object with `count` and `guilds` (each containing string `id`, `name`, `icon_url`,
            member counts, and cached channel/role/member counts if in Gateway mode).
        """
        engine = get_engine()
        guilds = await engine.list_guilds()
        cache = engine.cache

        serialized: list[dict[str, Any]] = []
        for g in guilds:
            channels_count: int | None = None
            roles_count: int | None = None
            cached_members_count: int | None = None

            if cache is not None and cache.get_guild(g.id) is not None:
                channels_count = len(cache.get_guild_channels_view_for_guild(g.id))
                roles_count = len(cache.get_roles_view_for_guild(g.id))
                cached_members_count = len(cache.get_members_view_for_guild(g.id))
            elif isinstance(g, RESTGuild):
                roles_count = len(g.roles)

            serialized.append(
                serialize_guild(
                    g, channels_count=channels_count, roles_count=roles_count, cached_members_count=cached_members_count
                )
            )

        return {"count": len(serialized), "guilds": serialized}

    @register_tool(server, title="Get Guild Overview", read_only=True)
    async def get_guild_overview(guild_id: str) -> dict[str, Any]:
        """Get a comprehensive overview of a Discord guild, including counts, features, boosts, and key channels.

        Args:
            guild_id: Discord guild (server) Snowflake ID as a string.

        Returns:
            JSON object with guild metadata, `owner_id`, `roles_count`, `channels_count`,
            `emojis_count`, `stickers_count`, `features`, `vanity_url_code`, `vanity_url`,
            `boost_tier`, `boost_count`, and `system_channel_id` / `rules_channel_id` /
            `public_updates_channel_id`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        guild = await engine.get_guild(gid)
        channels = await engine.get_guild_channels(gid)
        roles_map: dict[Snowflake, Role] = (
            dict(guild.roles) if isinstance(guild, RESTGuild) and guild.roles else await engine.get_guild_roles(gid)
        )

        cache = engine.cache
        cached_members_count = len(cache.get_members_view_for_guild(gid)) if cache is not None else None

        if isinstance(guild, RESTGuild):
            emojis_count = len(guild.emojis)
            stickers_count = len(guild.stickers)
        elif cache is not None:
            emojis_count = len(cache.get_emojis_view_for_guild(gid))
            stickers_count = len(cache.get_stickers_view_for_guild(gid))
        else:
            emojis_count = len(await engine.rest.fetch_guild_emojis(gid))
            stickers_count = len(await engine.rest.fetch_guild_stickers(gid))

        overview = serialize_guild(
            guild, channels_count=len(channels), roles_count=len(roles_map), cached_members_count=cached_members_count
        )

        banner_url = guild.make_banner_url()
        overview["banner_url"] = str(banner_url) if banner_url is not None else None
        overview["owner_id"] = str(int(guild.owner_id))
        overview["features"] = [str(f) for f in guild.features]
        overview["vanity_url_code"] = guild.vanity_url_code
        overview["vanity_url"] = f"https://discord.gg/{guild.vanity_url_code}" if guild.vanity_url_code else None
        overview["boost_tier"] = int(guild.premium_tier)
        overview["boost_count"] = guild.premium_subscription_count or 0
        overview["system_channel_id"] = _opt_sf_str(guild.system_channel_id)
        overview["rules_channel_id"] = _opt_sf_str(guild.rules_channel_id)
        overview["public_updates_channel_id"] = _opt_sf_str(guild.public_updates_channel_id)
        overview["afk_channel_id"] = _opt_sf_str(guild.afk_channel_id)

        overview["emojis_count"] = emojis_count
        overview["stickers_count"] = stickers_count
        return overview

    @register_tool(server, title="Get Guild Channel Tree", read_only=True)
    async def get_channel_tree(
        guild_id: str, include_active_threads: bool = True, include_bot_permissions: bool = False
    ) -> dict[str, Any]:
        """Get a hierarchical tree of categories, channels, and active threads in a guild.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            include_active_threads: Include active threads nested under their parent channels.
            include_bot_permissions: Compute and attach the bot's effective permissions on each channel.

        Returns:
            JSON object with `guild_id`, `uncategorized` channels, sorted `categories` (each with `channels`
            and nested `threads`), `total_channels`, and `total_active_threads`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        channels = await engine.get_guild_channels(gid)
        active_threads: list[GuildThreadChannel] = []

        if include_active_threads:
            if engine.cache is not None:
                cached_threads = [
                    th for th in engine.cache.get_threads_view_for_guild(gid).values() if not th.metadata.is_archived
                ]
                if cached_threads:
                    active_threads = cached_threads

            if not active_threads:
                with contextlib.suppress(ForbiddenError, NotFoundError):
                    fetched_threads = await engine.rest.fetch_active_threads(gid)
                    active_threads = list(fetched_threads)
                    if active_threads and engine.config.auto_index_rest and engine.store.is_open:
                        await engine.store.upsert_channels_meta([channel_to_meta(th) for th in active_threads])

        tree = serialize_channel_tree(channels, active_threads)

        if include_bot_permissions:
            for uncat in tree["uncategorized"]:
                await _attach_bot_permissions_to_node(engine, gid, uncat)
            for cat in tree["categories"]:
                await _attach_bot_permissions_to_node(engine, gid, cat)

        return {"guild_id": str(int(gid)), **tree}

    @register_tool(server, title="Get Channel Details", read_only=True)
    async def get_channel_details(channel_id: str) -> dict[str, Any]:
        """Get detailed metadata for a channel, thread, forum, media, voice, or stage channel.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.

        Returns:
            JSON object containing channel identity, `type`, `topic`, `rate_limit_per_user` (slowmode),
            `permission_overwrites`, forum `available_tags`, thread metadata, or voice `bitrate`/`user_limit`.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        await engine.ensure_channel_access(cid)

        channel = await engine.get_channel(cid)
        details = serialize_channel(channel)

        if isinstance(channel, GuildNewsChannel):
            details["topic"] = channel.topic
            details["last_message_id"] = _opt_sf_str(channel.last_message_id)

        default_archive = getattr(channel, "default_auto_archive_duration", None)
        if default_archive is not None:
            details["default_auto_archive_duration_minutes"] = int(default_archive.total_seconds() // 60)

        applied_tags = getattr(channel, "applied_tag_ids", None)
        if applied_tags is not None:
            details["applied_tag_ids"] = [str(int(tid)) for tid in applied_tags]

        return details

    @register_tool(server, title="Get Effective Permissions", read_only=True)
    async def get_effective_permissions(
        guild_id: str, user_id: str | None = None, channel_id: str | None = None
    ) -> dict[str, Any]:
        """Compute effective Discord permissions for a member (or the authenticated account) at guild or channel scope.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            user_id: Target user Snowflake ID as a string. Omit (`None`) to inspect the authenticated account's own permissions.
            channel_id: Optional channel or thread Snowflake ID to evaluate channel overwrites and thread locks.

        Returns:
            JSON object with `guild_id`, `user_id`, `is_self` (`is_bot_self` is a legacy alias), `channel_id`,
            `scope`, and `permissions` (`value`, `is_administrator`, `allowed` flag names).
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        uid = parse_optional_snowflake(user_id)
        cid = parse_optional_snowflake(channel_id)
        engine.require_guild_allowed(gid)

        if cid is not None:
            await engine.ensure_channel_access(cid)
            ch = await engine.get_channel(cid)
            if isinstance(ch, (GuildChannel, GuildThreadChannel)) and int(ch.guild_id) != int(gid):
                msg = f"Channel {int(cid)} belongs to guild {int(ch.guild_id)}, not guild {int(gid)}."
                raise ValueError(msg)

        perms = await engine.get_effective_permissions(gid, uid, channel_id=cid)
        me = engine.me
        if me is None and uid is not None:
            with contextlib.suppress(Exception):
                me = await engine.rest.fetch_my_user()
        resolved_uid: str | None
        if uid is not None:
            resolved_uid = str(int(uid))
        elif me is not None:
            resolved_uid = str(int(me.id))
        else:
            resolved_uid = None

        is_self = uid is None or (me is not None and uid == me.id)
        return {
            "guild_id": str(int(gid)),
            "user_id": resolved_uid,
            "is_self": is_self,
            "is_bot_self": is_self,
            "channel_id": str(int(cid)) if cid is not None else None,
            "scope": "channel" if cid is not None else "guild",
            "permissions": serialize_permissions(perms),
        }

    @register_tool(server, title="List Guild Roles", read_only=True)
    async def list_roles(guild_id: str) -> dict[str, Any]:
        """List all roles in a guild sorted from highest hierarchy position to lowest.

        Args:
            guild_id: Discord guild Snowflake ID as a string.

        Returns:
            JSON object with `guild_id`, `count`, and `roles` (each with `id`, `name`, `position`,
            `color`, `hoist`, `managed`, `mentionable`, and `permissions`).
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        roles_map = await engine.get_guild_roles(gid)
        sorted_roles = sorted(roles_map.values(), key=lambda r: (-r.position, int(r.id)))
        serialized = [serialize_role(role) for role in sorted_roles]

        return {"guild_id": str(int(gid)), "count": len(serialized), "roles": serialized}

    @register_tool(server, title="List or Search Guild Members", read_only=True)
    async def list_members(
        guild_id: str,
        limit: int = 100,
        query: str | None = None,
        role_id: str | None = None,
        include_presences: bool = False,
    ) -> dict[str, Any]:
        """List or prefix-search members in a guild, with optional role filter and cached presences.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            limit: Maximum number of members to return (1..1000, default 100).
            query: Optional username/nickname prefix to search via Discord's member search endpoint.
            role_id: Optional role Snowflake ID to filter members possessing that role.
            include_presences: Attach cached live presence data when available in Gateway cache.

        Returns:
            JSON object with `guild_id`, `count`, and `members`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        rid = parse_optional_snowflake(role_id)
        engine.require_guild_allowed(gid)

        clamped_limit = max(1, min(1000, int(limit)))
        fetch_limit = 1000 if (rid is not None and not (query and query.strip())) else clamped_limit

        members = await engine.list_members(gid, limit=fetch_limit, query=query)
        if rid is not None:
            is_everyone_role = int(rid) == int(gid)
            members = [m for m in members if is_everyone_role or rid in m.role_ids][:clamped_limit]
        else:
            members = members[:clamped_limit]

        cache = engine.cache
        serialized = [
            serialize_member(
                m, presence=(cache.get_presence(gid, m.id) if (include_presences and cache is not None) else None)
            )
            for m in members
        ]

        return {"guild_id": str(int(gid)), "count": len(serialized), "members": serialized}

    @register_tool(server, title="Get Guild Member Info", read_only=True)
    async def get_member_info(guild_id: str, user_id: str) -> dict[str, Any]:
        """Get rich guild member details including role names, base permissions, presence, and voice state.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            user_id: Discord user Snowflake ID as a string.

        Returns:
            JSON object with member profile, `created_at`, `roles`, `role_names`, effective guild
            `permissions`, cached `presence`, and cached `voice_state`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        member = await engine.get_member(gid, uid)
        roles_map = await engine.get_guild_roles(gid)

        member_roles = sorted(
            (roles_map[rid] for rid in member.role_ids if rid in roles_map and int(rid) != int(gid)),
            key=lambda r: (-r.position, int(r.id)),
        )
        base_perms = await engine.get_effective_permissions(gid, uid)

        cache = engine.cache
        presence = cache.get_presence(gid, uid) if cache is not None else None
        voice_state = cache.get_voice_state(gid, uid) if cache is not None else None

        info = serialize_member(member, presence=presence)
        info["created_at"] = member.user.created_at.isoformat()
        info["role_names"] = [r.name for r in member_roles]
        info["roles"] = [
            {
                "id": str(int(r.id)),
                "name": r.name,
                "position": r.position,
                "color": f"#{int(r.color):06x}" if int(r.color) else None,
            }
            for r in member_roles
        ]
        info["permissions"] = serialize_permissions(base_perms)
        info["presence"] = serialize_presence(presence) if presence is not None else None
        info["voice_state"] = serialize_voice_state(voice_state) if voice_state is not None else None
        return info

    @register_tool(server, title="Get Discord User Info", read_only=True)
    async def get_user_info(user_id: str) -> dict[str, Any]:
        """Get global Discord user profile information by user ID (cache-first, REST fallback).

        Args:
            user_id: Discord user Snowflake ID as a string.

        Returns:
            JSON object with `id`, `username`, `global_name`, `display_name`, `is_bot`,
            `created_at`, and `avatar_url`.
        """
        engine = get_engine()
        uid = parse_snowflake(user_id)

        user = engine.cache.get_user(uid) if engine.cache is not None else None
        if user is None:
            user = await engine.rest.fetch_user(uid)

        return serialize_user(user)

    @register_tool(server, title="List Guild Presences", read_only=True)
    async def list_presences(guild_id: str, status_filter: str | None = None, limit: int = 100) -> dict[str, Any]:
        """List cached member presences and rich activities in a guild from the Gateway cache.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            status_filter: Optional status filter (`"online"`, `"idle"`, `"dnd"`, `"offline"`).
            limit: Maximum number of presences to return (1..1000, default 100).

        Returns:
            JSON object with `guild_id`, `count`, `total_cached`, `presences_intent_active`,
            `presences`, and an explanatory `note` if the cache is empty or `GUILD_PRESENCES` is disabled.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        normalized_filter: str | None = None
        if status_filter is not None and status_filter.strip():
            candidate = status_filter.strip().lower()
            if candidate not in _VALID_PRESENCE_STATUSES:
                valid = ", ".join(sorted(_VALID_PRESENCE_STATUSES))
                msg = f"Invalid status_filter {status_filter!r}. Expected one of: {valid}"
                raise ValueError(msg)
            normalized_filter = "offline" if candidate == "invisible" else candidate

        clamped_limit = max(1, min(1000, int(limit)))
        cache = engine.cache
        presences_intent_active = (
            bool(engine.active_intents & Intents.GUILD_PRESENCES) if engine.active_intents is not None else False
        )

        if cache is None:
            return {
                "guild_id": str(int(gid)),
                "count": 0,
                "total_cached": 0,
                "presences_intent_active": False,
                "presences": [],
                "note": (
                    "Presence data requires Gateway mode (`CORD_MCP_MODE=gateway`) with the "
                    "privileged `GUILD_PRESENCES` intent enabled."
                ),
            }

        view = cache.get_presences_view_for_guild(gid)
        total_cached = len(view)
        items: list[dict[str, Any]] = []

        for presence in view.values():
            entry = serialize_presence(presence)
            if normalized_filter is not None and entry["status"] != normalized_filter:
                continue

            cached_member = cache.get_member(gid, presence.user_id)
            if cached_member is not None:
                entry["username"] = cached_member.user.username
                entry["display_name"] = cached_member.display_name
            else:
                cached_user = cache.get_user(presence.user_id)
                if cached_user is not None:
                    entry["username"] = cached_user.username
                    entry["display_name"] = cached_user.global_name or cached_user.username

            items.append(entry)
            if len(items) >= clamped_limit:
                break

        result: dict[str, Any] = {
            "guild_id": str(int(gid)),
            "count": len(items),
            "total_cached": total_cached,
            "presences_intent_active": presences_intent_active,
            "presences": items,
        }

        if not presences_intent_active:
            result["note"] = (
                "The privileged `GUILD_PRESENCES` Gateway intent is not active. Enable 'Presence Intent' "
                "in the Discord Developer Portal to receive live member statuses and activities."
            )
        elif total_cached == 0:
            result["note"] = (
                "No member presences are currently cached for this guild (Discord only dispatches "
                "non-offline presences over the Gateway)."
            )

        return result

    @register_tool(server, title="List Guild Voice States", read_only=True)
    async def list_voice_states(guild_id: str, channel_id: str | None = None) -> dict[str, Any]:
        """List active voice and stage channel participants in a guild or specific channel.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            channel_id: Optional voice or stage channel Snowflake ID to filter to one channel.

        Returns:
            JSON object with `guild_id`, `channel_id`, `count`, and `voice_states` enriched with
            cached channel names and member display names.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        cid = parse_optional_snowflake(channel_id)
        engine.require_guild_allowed(gid)

        cache = engine.cache
        if cache is None:
            return {
                "guild_id": str(int(gid)),
                "channel_id": str(int(cid)) if cid is not None else None,
                "count": 0,
                "voice_states": [],
                "note": (
                    "Voice states are tracked via Gateway events (`CORD_MCP_MODE=gateway` with "
                    "`GUILD_VOICE_STATES` intent) and are unavailable in REST-only mode."
                ),
            }

        view = (
            cache.get_voice_states_view_for_channel(gid, cid)
            if cid is not None
            else cache.get_voice_states_view_for_guild(gid)
        )

        items: list[dict[str, Any]] = []
        for vs in view.values():
            entry = serialize_voice_state(vs)
            if vs.channel_id is not None:
                ch = cache.get_guild_channel(vs.channel_id)
                if ch is not None:
                    entry["channel_name"] = ch.name

            if vs.member is not None:
                entry["username"] = vs.member.user.username
                entry["member_display_name"] = vs.member.display_name
            else:
                cached_member = cache.get_member(gid, vs.user_id)
                if cached_member is not None:
                    entry["username"] = cached_member.user.username
                    entry["member_display_name"] = cached_member.display_name
                else:
                    cached_user = cache.get_user(vs.user_id)
                    if cached_user is not None:
                        entry["username"] = cached_user.username
                        entry["member_display_name"] = cached_user.global_name or cached_user.username

            items.append(entry)

        return {
            "guild_id": str(int(gid)),
            "channel_id": str(int(cid)) if cid is not None else None,
            "count": len(items),
            "voice_states": items,
        }

    @register_tool(server, title="List Guild Emojis & Stickers", read_only=True)
    async def list_emojis_and_stickers(guild_id: str) -> dict[str, Any]:
        """List all custom emojis and custom stickers in a guild.

        Args:
            guild_id: Discord guild Snowflake ID as a string.

        Returns:
            JSON object with `guild_id`, `emojis_count`, `stickers_count`, `emojis`, and `stickers`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        cache = engine.cache
        emojis_list: list[KnownCustomEmoji] = []
        stickers_list: list[GuildSticker] = []
        guild_cached = cache.get_guild(gid) is not None if cache is not None else False

        if cache is not None and guild_cached:
            cached_emojis = cache.get_emojis_view_for_guild(gid)
            if cached_emojis:
                emojis_list = list(cached_emojis.values())
            cached_stickers = cache.get_stickers_view_for_guild(gid)
            if cached_stickers:
                stickers_list = list(cached_stickers.values())

        if not emojis_list:
            emojis_list = list(await engine.rest.fetch_guild_emojis(gid))
        if not stickers_list:
            stickers_list = list(await engine.rest.fetch_guild_stickers(gid))

        emojis_list.sort(key=lambda e: ((e.name or "").lower(), int(e.id)))
        stickers_list.sort(key=lambda s: (s.name.lower(), int(s.id)))

        emojis_out = [serialize_emoji(e) for e in emojis_list]
        stickers_out = [serialize_sticker(s) for s in stickers_list]

        return {
            "guild_id": str(int(gid)),
            "emojis_count": len(emojis_out),
            "stickers_count": len(stickers_out),
            "emojis": emojis_out,
            "stickers": stickers_out,
        }

    @register_tool(server, title="List Soundboard Sounds", read_only=True)
    async def list_soundboard_sounds(guild_id: str | None = None, include_defaults: bool = False) -> dict[str, Any]:
        """List custom guild soundboard sounds and/or Discord's built-in default soundboard sounds.

        Args:
            guild_id: Optional Discord guild Snowflake ID to list custom sounds for that guild.
            include_defaults: Include Discord's global default soundboard sounds.

        Returns:
            JSON object with `guild_id`, `guild_sounds_count`, `guild_sounds`, and (when requested)
            `default_sounds_count` and `default_sounds`.
        """
        engine = get_engine()
        gid = parse_optional_snowflake(guild_id)
        if gid is None and not include_defaults:
            msg = "Provide 'guild_id' and/or set 'include_defaults=True' to list soundboard sounds."
            raise ValueError(msg)

        guild_sounds_out: list[dict[str, Any]] = []
        if gid is not None:
            engine.require_guild_allowed(gid)
            sounds: list[SoundboardSound] = []
            if engine.cache is not None:
                cached_sounds = engine.cache.get_soundboard_sounds_view_for_guild(gid)
                if cached_sounds:
                    sounds = list(cached_sounds.values())
            if not sounds:
                sounds = list(await engine.rest.fetch_guild_soundboard_sounds(gid))
            sounds.sort(key=lambda s: (s.name.lower(), int(s.id)))
            guild_sounds_out = [serialize_soundboard_sound(s) for s in sounds]

        result: dict[str, Any] = {
            "guild_id": str(int(gid)) if gid is not None else None,
            "guild_sounds_count": len(guild_sounds_out),
            "guild_sounds": guild_sounds_out,
        }

        if include_defaults:
            default_sounds = list(await engine.rest.fetch_default_soundboard_sounds())
            default_sounds_out = [serialize_soundboard_sound(s) for s in default_sounds]
            result["default_sounds_count"] = len(default_sounds_out)
            result["default_sounds"] = default_sounds_out

        return result

    @register_tool(server, title="Get Guild Widget", read_only=True)
    async def get_guild_widget(guild_id: str) -> dict[str, Any]:
        """Fetch guild widget configuration and live public widget data (gracefully handling disabled widgets).

        Args:
            guild_id: Discord guild Snowflake ID as a string.

        Returns:
            JSON object with `guild_id`, `settings` (if bot has `MANAGE_GUILD`), and `widget`
            (live online count, invite URL, public voice channels, and anonymized online members,
            or `None` with `widget_note` if the widget is disabled).
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        settings_dict: dict[str, Any] | None = None
        settings_note: str | None = None
        try:
            settings = await engine.rest.fetch_widget_settings(gid)
            settings_dict = _serialize_widget_settings(settings)
        except ForbiddenError as exc:
            settings_note = (
                f"Widget settings unavailable without MANAGE_GUILD permission ({format_discord_exception(exc)})."
            )

        widget_dict: dict[str, Any] | None = None
        widget_note: str | None = None
        try:
            widget = await engine.rest.fetch_widget(gid)
            widget_dict = _serialize_widget(widget)
        except (ForbiddenError, NotFoundError) as exc:
            widget_note = f"Public guild widget is disabled or unavailable ({format_discord_exception(exc)})."

        result: dict[str, Any] = {"guild_id": str(int(gid)), "settings": settings_dict, "widget": widget_dict}
        if settings_note is not None:
            result["settings_note"] = settings_note
        if widget_note is not None:
            result["widget_note"] = widget_note
        return result
