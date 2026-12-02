"""MCP tools for Discord guild channels, permission overwrites, threads, and forum/media posts."""

import datetime
import inspect
from collections.abc import AsyncIterable, Mapping, Sequence
from typing import Any, Literal, cast

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.channels import (
    ChannelFlag,
    ChannelType,
    ForumLayoutType,
    ForumSortOrderType,
    ForumTag,
    GuildChannel,
    GuildForumChannel,
    GuildMediaChannel,
    GuildPublicThread,
    GuildThreadChannel,
    PartialChannel,
    PermissionOverwrite,
    PermissionOverwriteType,
    ThreadMember,
    VideoQualityMode,
)
from cord_mcp.discord.components import COMPONENT_V2_TYPES
from cord_mcp.discord.emojis import Emoji
from cord_mcp.discord.messages import MessageFlag
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.mcp.common import EngineGetter, parse_permissions_list, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import (
    build_attachment,
    build_components,
    build_embed,
    build_poll,
    build_safe_mentions,
    channel_to_meta,
    parse_emoji_input,
    parse_optional_snowflake,
    parse_snowflake,
)
from cord_mcp.runtime.serializers import serialize_channel, serialize_member, serialize_permissions

__all__ = ["register_channels_threads_tools"]

_VALID_ARCHIVE_MINUTES = frozenset({60, 1440, 4320, 10080})


async def _collect_items(source: Any, *, limit: int | None = None) -> list[Any]:
    if limit is not None and hasattr(source, "limit") and callable(source.limit):
        limited = source.limit(limit)
        if inspect.isawaitable(limited):
            return list(await limited)
        if isinstance(limited, AsyncIterable):
            typed_limited = cast("AsyncIterable[Any]", limited)
            return [item async for item in typed_limited]

    if isinstance(source, AsyncIterable):
        typed_source = cast("AsyncIterable[Any]", source)
        out: list[Any] = []
        async for item in typed_source:
            out.append(item)
            if limit is not None and len(out) >= limit:
                break
        return out

    if inspect.isawaitable(source):
        resolved = await source
        if isinstance(resolved, AsyncIterable):
            return await _collect_items(resolved, limit=limit)
        seq = list(resolved)
        return seq[:limit] if limit is not None else seq

    seq = list(source)
    return seq[:limit] if limit is not None else seq


def _parse_overwrite_target_type(raw: Any) -> PermissionOverwriteType:
    if isinstance(raw, PermissionOverwriteType):
        return raw
    if isinstance(raw, int) and not isinstance(raw, bool):
        if raw in (0, 1):
            return PermissionOverwriteType(raw)
        msg = f"Invalid permission overwrite target_type {raw!r}; expected 'role' (0) or 'member' (1)."
        raise ValueError(msg)
    if isinstance(raw, str):
        cleaned = raw.strip().lower()
        if cleaned in ("role", "0"):
            return PermissionOverwriteType.ROLE
        if cleaned in ("member", "user", "1"):
            return PermissionOverwriteType.MEMBER
    msg = f"Invalid permission overwrite target_type {raw!r}; expected 'role' or 'member'."
    raise ValueError(msg)


def _parse_overwrites_specs(
    specs: Sequence[Mapping[str, Any]] | None,
) -> serde.UnsetOr[list[PermissionOverwrite]]:
    if specs is None:
        return msgspec.UNSET
    overwrites: list[PermissionOverwrite] = []
    for spec in specs:
        if "id" not in spec or spec["id"] is None:
            msg = "Each permission_overwrite entry must specify an 'id'."
            raise ValueError(msg)
        raw_type = spec.get("target_type", spec.get("type", "role"))
        ow_type = _parse_overwrite_target_type(raw_type)
        allow_raw = spec.get("allow")
        deny_raw = spec.get("deny")
        allow_perms = parse_permissions_list(cast("list[str] | int | str | None", allow_raw))
        deny_perms = parse_permissions_list(cast("list[str] | int | str | None", deny_raw))
        overwrites.append(
            PermissionOverwrite(id=parse_snowflake(spec["id"]), type=ow_type, allow=allow_perms, deny=deny_perms)
        )
    return overwrites


def _parse_archive_duration(minutes: int | None) -> serde.UnsetOr[datetime.timedelta]:
    if minutes is None:
        return msgspec.UNSET
    if minutes not in _VALID_ARCHIVE_MINUTES:
        msg = (
            f"Invalid auto_archive_duration {minutes!r}; Discord requires one of "
            "60 (1h), 1440 (24h), 4320 (3d), or 10080 (7d) minutes."
        )
        raise ValueError(msg)
    return datetime.timedelta(minutes=minutes)


def _parse_video_quality(mode: str | int | None) -> serde.UnsetOr[VideoQualityMode]:
    if mode is None:
        return msgspec.UNSET
    if isinstance(mode, int) and not isinstance(mode, bool):
        if mode in (1, 2):
            return VideoQualityMode(mode)
        msg = f"Invalid video_quality_mode {mode!r}; expected 1 ('auto') or 2 ('full')."
        raise ValueError(msg)
    if isinstance(mode, str):
        cleaned = mode.strip().lower()
        if cleaned in ("auto", "1"):
            return VideoQualityMode.AUTO
        if cleaned in ("full", "720p", "2"):
            return VideoQualityMode.FULL
    msg = f"Invalid video_quality_mode {mode!r}; expected 'auto' or 'full'."
    raise ValueError(msg)


def _parse_forum_sort_order(value: str | int | None) -> serde.UnsetOr[ForumSortOrderType]:
    if value is None:
        return msgspec.UNSET
    if isinstance(value, int) and not isinstance(value, bool):
        if value in (0, 1):
            return ForumSortOrderType(value)
        msg = f"Invalid default_sort_order {value!r}; expected 0 ('latest_activity') or 1 ('creation_date')."
        raise ValueError(msg)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in ("latest_activity", "latest", "0"):
            return ForumSortOrderType.LATEST_ACTIVITY
        if cleaned in ("creation_date", "creation", "1"):
            return ForumSortOrderType.CREATION_DATE
    msg = f"Invalid default_sort_order {value!r}; expected 'latest_activity' or 'creation_date'."
    raise ValueError(msg)


def _parse_forum_layout(value: str | int | None) -> serde.UnsetOr[ForumLayoutType]:
    if value is None:
        return msgspec.UNSET
    if isinstance(value, int) and not isinstance(value, bool):
        if value in (0, 1, 2):
            return ForumLayoutType(value)
        msg = f"Invalid default_forum_layout {value!r}; expected 0, 1, or 2."
        raise ValueError(msg)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in ("not_set", "none", "0"):
            return ForumLayoutType.NOT_SET
        if cleaned in ("list_view", "list", "1"):
            return ForumLayoutType.LIST_VIEW
        if cleaned in ("gallery_view", "gallery", "2"):
            return ForumLayoutType.GALLERY_VIEW
    msg = f"Invalid default_forum_layout {value!r}; expected 'not_set', 'list_view', or 'gallery_view'."
    raise ValueError(msg)


def _parse_forum_tags(specs: Sequence[Mapping[str, Any]] | None) -> serde.UnsetOr[list[ForumTag]]:
    if specs is None:
        return msgspec.UNSET
    tags: list[ForumTag] = []
    for spec in specs:
        name_raw = spec.get("name")
        if name_raw is None or not str(name_raw).strip():
            msg = "Each forum tag specification requires a non-empty 'name'."
            raise ValueError(msg)
        moderated = bool(spec.get("moderated", False))
        emoji_raw = spec.get("emoji")
        emoji_val: str | int | Emoji | None = (
            parse_emoji_input(str(emoji_raw)) if emoji_raw is not None and str(emoji_raw).strip() else None
        )
        raw_id = spec.get("id")
        if raw_id is not None and str(raw_id).strip() and str(raw_id).strip() != "0":
            tags.append(
                ForumTag(id=parse_snowflake(raw_id), name=str(name_raw).strip(), moderated=moderated, emoji=emoji_val)
            )
        else:
            tags.append(ForumTag(name=str(name_raw).strip(), moderated=moderated, emoji=emoji_val))
    return tags


def _serialize_channel_or_thread(channel: PartialChannel) -> dict[str, Any]:
    out = serialize_channel(channel)
    if isinstance(channel, GuildPublicThread):
        out["applied_tag_ids"] = [str(int(tid)) for tid in channel.applied_tag_ids]
        out["pinned"] = bool(channel.flags & ChannelFlag.PINNED)
    return out


def _serialize_thread_member(member: ThreadMember) -> dict[str, Any]:
    out: dict[str, Any] = {
        "thread_id": str(int(member.thread_id)),
        "user_id": str(int(member.user_id)),
        "joined_at": member.joined_at.isoformat(),
        "flags": member.flags,
    }
    if member.member is not None:
        out["member"] = serialize_member(member.member)
    return out


def register_channels_threads_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 12 Discord guild channel, permission overwrite, thread, and forum tools."""

    @register_tool(server, title="Create Guild Channel", read_only=False)
    async def create_channel(
        guild_id: str,
        name: str,
        channel_type: Literal["text", "news", "announcement", "voice", "stage", "category", "forum", "media"] = "text",
        category_id: str | None = None,
        topic: str | None = None,
        position: int | None = None,
        nsfw: bool | None = None,
        rate_limit_per_user: int | None = None,
        bitrate: int | None = None,
        user_limit: int | None = None,
        video_quality_mode: Literal["auto", "full"] | None = None,
        default_auto_archive_duration: int | None = None,
        permission_overwrites: list[dict[str, Any]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create a new guild channel (`text`, `news`/`announcement`, `voice`, `stage`, `category`, `forum`, or `media`).

        `permission_overwrites` accepts items shaped as
        `{"id": "<role_or_user_id>", "target_type": "role" | "member", "allow": ["VIEW_CHANNEL"], "deny": ["SEND_MESSAGES"]}`.
        """
        engine = get_engine()
        engine.require_write()

        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        cleaned_name = name.strip()
        if not cleaned_name:
            msg = "Channel 'name' cannot be empty."
            raise ValueError(msg)

        ctype = channel_type.strip().lower()
        cat_sf = parse_optional_snowflake(category_id)
        cat_arg: serde.UnsetOr[Snowflake] = cat_sf if cat_sf is not None else msgspec.UNSET
        pos_arg: serde.UnsetOr[int] = position if position is not None else msgspec.UNSET
        topic_arg: serde.UnsetOr[str] = topic if topic is not None else msgspec.UNSET
        nsfw_arg: serde.UnsetOr[bool] = nsfw if nsfw is not None else msgspec.UNSET
        rate_arg: serde.UnsetOr[int] = rate_limit_per_user if rate_limit_per_user is not None else msgspec.UNSET
        bitrate_arg: serde.UnsetOr[int] = bitrate if bitrate is not None else msgspec.UNSET
        user_limit_arg: serde.UnsetOr[int] = user_limit if user_limit is not None else msgspec.UNSET
        video_arg = _parse_video_quality(video_quality_mode)
        archive_arg = _parse_archive_duration(default_auto_archive_duration)
        overwrites_arg = _parse_overwrites_specs(permission_overwrites)
        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        created: GuildChannel
        if ctype == "text":
            created = await engine.rest.create_guild_text_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                topic=topic_arg,
                nsfw=nsfw_arg,
                rate_limit_per_user=rate_arg,
                permission_overwrites=overwrites_arg,
                category=cat_arg,
                default_auto_archive_duration=archive_arg,
                reason=reason_arg,
            )
        elif ctype in ("news", "announcement"):
            created = await engine.rest.create_guild_news_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                topic=topic_arg,
                nsfw=nsfw_arg,
                rate_limit_per_user=rate_arg,
                permission_overwrites=overwrites_arg,
                category=cat_arg,
                default_auto_archive_duration=archive_arg,
                reason=reason_arg,
            )
        elif ctype == "voice":
            created = await engine.rest.create_guild_voice_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                user_limit=user_limit_arg,
                bitrate=bitrate_arg,
                video_quality_mode=video_arg,
                permission_overwrites=overwrites_arg,
                category=cat_arg,
                reason=reason_arg,
            )
        elif ctype == "stage":
            created = await engine.rest.create_guild_stage_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                user_limit=user_limit_arg,
                bitrate=bitrate_arg,
                permission_overwrites=overwrites_arg,
                category=cat_arg,
                reason=reason_arg,
            )
        elif ctype == "category":
            created = await engine.rest.create_guild_category(
                gid, cleaned_name, position=pos_arg, permission_overwrites=overwrites_arg, reason=reason_arg
            )
        elif ctype == "forum":
            created = await engine.rest.create_guild_forum_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                category=cat_arg,
                permission_overwrites=overwrites_arg,
                topic=topic_arg,
                nsfw=nsfw_arg,
                rate_limit_per_user=rate_arg,
                default_auto_archive_duration=archive_arg,
                reason=reason_arg,
            )
        elif ctype == "media":
            created = await engine.rest.create_guild_media_channel(
                gid,
                cleaned_name,
                position=pos_arg,
                category=cat_arg,
                permission_overwrites=overwrites_arg,
                topic=topic_arg,
                nsfw=nsfw_arg,
                rate_limit_per_user=rate_arg,
                default_auto_archive_duration=archive_arg,
                reason=reason_arg,
            )
        else:
            msg = (
                f"Unsupported channel_type {channel_type!r}; expected one of "
                "'text', 'news', 'announcement', 'voice', 'stage', 'category', 'forum', or 'media'."
            )
            raise ValueError(msg)

        if engine.store.is_open:
            await engine.store.upsert_channel_meta(channel_to_meta(created))
        return serialize_channel(created)

    @register_tool(server, title="Edit Guild Channel", idempotent=True)
    async def edit_channel(
        channel_id: str,
        name: str | None = None,
        position: int | None = None,
        topic: str | None = None,
        nsfw: bool | None = None,
        bitrate: int | None = None,
        user_limit: int | None = None,
        rate_limit_per_user: int | None = None,
        category_id: str | None = None,
        clear_category: bool = False,
        default_auto_archive_duration: int | None = None,
        rtc_region: str | None = None,
        video_quality_mode: Literal["auto", "full"] | None = None,
        default_sort_order: Literal["latest_activity", "creation_date"] | None = None,
        default_forum_layout: Literal["not_set", "list_view", "gallery_view"] | None = None,
        default_reaction_emoji: str | None = None,
        clear_default_reaction_emoji: bool = False,
        available_tags: list[dict[str, Any]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Edit properties of an existing guild channel (text, voice, stage, category, forum, or media).

        Pass `clear_category=True` to move a channel out of its parent category,
        `rtc_region="auto"` to reset voice region to automatic selection, or
        `clear_default_reaction_emoji=True` to remove a forum's default reaction emoji.
        """
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        if clear_category and category_id is not None:
            msg = "Cannot specify both 'category_id' and 'clear_category=True'."
            raise ValueError(msg)
        if clear_default_reaction_emoji and default_reaction_emoji is not None:
            msg = "Cannot specify both 'default_reaction_emoji' and 'clear_default_reaction_emoji=True'."
            raise ValueError(msg)

        cat_sf = parse_optional_snowflake(category_id)
        if clear_category:
            parent_arg: Any = None
        elif cat_sf is not None:
            parent_arg = cat_sf
        else:
            parent_arg = msgspec.UNSET

        region_arg: serde.UnsetNoneOr[str]
        if rtc_region is None:
            region_arg = msgspec.UNSET
        elif rtc_region.strip().lower() in ("", "auto"):
            region_arg = None
        else:
            region_arg = rtc_region.strip()

        reaction_emoji_arg: str | Emoji | msgspec.UnsetType | Snowflake | None
        if clear_default_reaction_emoji or (default_reaction_emoji is not None and not default_reaction_emoji.strip()):
            reaction_emoji_arg = None
        elif default_reaction_emoji is not None:
            reaction_emoji_arg = parse_emoji_input(default_reaction_emoji)
        else:
            reaction_emoji_arg = msgspec.UNSET

        archive_arg = _parse_archive_duration(default_auto_archive_duration)
        video_arg = _parse_video_quality(video_quality_mode)
        sort_arg = _parse_forum_sort_order(default_sort_order)
        layout_arg = _parse_forum_layout(default_forum_layout)
        tags_arg = _parse_forum_tags(available_tags)

        await engine.ensure_channel_access(cid)

        updated = await engine.rest.edit_channel(
            cid,
            name=name if name is not None else msgspec.UNSET,
            position=position if position is not None else msgspec.UNSET,
            topic=topic if topic is not None else msgspec.UNSET,
            nsfw=nsfw if nsfw is not None else msgspec.UNSET,
            bitrate=bitrate if bitrate is not None else msgspec.UNSET,
            video_quality_mode=video_arg,
            user_limit=user_limit if user_limit is not None else msgspec.UNSET,
            rate_limit_per_user=(rate_limit_per_user if rate_limit_per_user is not None else msgspec.UNSET),
            region=region_arg,
            parent_category=parent_arg,
            default_auto_archive_duration=archive_arg,
            default_sort_order=sort_arg,
            default_forum_layout=layout_arg,
            default_reaction_emoji=reaction_emoji_arg,
            available_tags=tags_arg,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        if isinstance(updated, (GuildChannel, GuildThreadChannel)) and engine.store.is_open:
            await engine.store.upsert_channel_meta(channel_to_meta(updated))
        return _serialize_channel_or_thread(updated)

    @register_tool(server, title="Delete Channel", destructive=True)
    async def delete_channel(channel_id: str, reason: str | None = None) -> dict[str, Any]:
        """Delete a guild channel or thread and purge its indexed messages from the local store."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        guild_id = await engine.ensure_channel_access(cid)

        deleted = await engine.rest.delete_channel(cid, reason=reason if reason is not None else msgspec.UNSET)
        purged_messages = await engine.store.delete_channel_messages(int(cid)) if engine.store.is_open else 0
        return {
            "deleted": True,
            "guild_id": str(guild_id) if guild_id is not None else None,
            "channel": _serialize_channel_or_thread(deleted),
            "purged_stored_messages": purged_messages,
        }

    @register_tool(server, title="Reorder Guild Channels", idempotent=True)
    async def reorder_channels(
        guild_id: str, positions: list[dict[str, Any]], reason: str | None = None
    ) -> dict[str, Any]:
        """Batch-reposition channels (and optionally move categories) in a guild.

        Each entry in `positions` should be:
        `{"channel_id": "<id>", "position": 0, "category_id"?: "<id>" | None, "lock_permissions"?: bool}`.
        """
        engine = get_engine()
        engine.require_write()

        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        if not positions:
            msg = "'positions' must contain at least one channel position entry."
            raise ValueError(msg)

        repositioner = engine.rest.reposition_channels(gid, reason=reason if reason is not None else msgspec.UNSET)
        updated_entries: list[dict[str, Any]] = []
        for entry in positions:
            if "channel_id" not in entry or entry["channel_id"] is None:
                msg = "Each entry in 'positions' must include 'channel_id'."
                raise ValueError(msg)
            ch_sf = parse_snowflake(entry["channel_id"])
            pos_val: serde.UnsetOr[int] = int(entry["position"]) if entry.get("position") is not None else msgspec.UNSET
            lock_val: serde.UnsetOr[bool] = (
                bool(entry["lock_permissions"]) if entry.get("lock_permissions") is not None else msgspec.UNSET
            )
            parent_val: serde.UnsetNoneOr[Snowflake]
            if "category_id" in entry:
                raw_cat = entry["category_id"]
                if raw_cat is None or (isinstance(raw_cat, str) and not raw_cat.strip()):
                    parent_val = None
                else:
                    parent_val = parse_snowflake(raw_cat)
            else:
                parent_val = msgspec.UNSET

            repositioner.add_reposition_channel(ch_sf, position=pos_val, lock_permissions=lock_val, parent=parent_val)
            updated_entries.append(
                {
                    "channel_id": str(int(ch_sf)),
                    "position": pos_val if pos_val is not msgspec.UNSET else None,
                    "category_id": (str(int(parent_val)) if isinstance(parent_val, Snowflake) else None),
                }
            )

        await repositioner
        return {
            "reordered": True,
            "guild_id": str(int(gid)),
            "updated_count": len(updated_entries),
            "positions": updated_entries,
        }

    @register_tool(server, title="Set Channel Permission Overwrite", idempotent=True)
    async def set_channel_permission_overwrite(
        channel_id: str,
        target_id: str,
        target_type: Literal["role", "member"],
        allow: list[str] | None = None,
        deny: list[str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create or replace a role or member permission overwrite on a guild channel."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        tid = parse_snowflake(target_id)
        ow_type = _parse_overwrite_target_type(target_type)
        allow_perms = parse_permissions_list(allow)
        deny_perms = parse_permissions_list(deny)

        await engine.ensure_channel_access(cid)

        await engine.rest.edit_permission_overwrite(
            cid,
            tid,
            target_type=ow_type,
            allow=allow_perms,
            deny=deny_perms,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return {
            "updated": True,
            "channel_id": str(int(cid)),
            "target_id": str(int(tid)),
            "target_type": ow_type.name.lower(),
            "allow": serialize_permissions(allow_perms),
            "deny": serialize_permissions(deny_perms),
        }

    @register_tool(server, title="Delete Channel Permission Overwrite", destructive=True)
    async def delete_channel_permission_overwrite(
        channel_id: str, target_id: str, reason: str | None = None
    ) -> dict[str, Any]:
        """Delete a role or member permission overwrite from a guild channel."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        tid = parse_snowflake(target_id)
        await engine.ensure_channel_access(cid)

        await engine.rest.delete_permission_overwrite(cid, tid, reason=reason if reason is not None else msgspec.UNSET)
        return {"deleted": True, "channel_id": str(int(cid)), "target_id": str(int(tid))}

    @register_tool(server, title="List Threads", read_only=True)
    async def list_threads(
        guild_id: str | None = None,
        channel_id: str | None = None,
        include_active: bool = True,
        include_public_archived: bool = False,
        include_private_archived: bool = False,
        include_joined_private_archived: bool = False,
        limit: int = 50,
    ) -> dict[str, Any]:
        """List active guild threads and/or archived threads for a parent channel."""
        engine = get_engine()

        gid_sf = parse_optional_snowflake(guild_id)
        cid_sf = parse_optional_snowflake(channel_id)
        if gid_sf is None and cid_sf is None:
            msg = "Provide at least one of 'guild_id' or 'channel_id'."
            raise ValueError(msg)

        wants_archived = include_public_archived or include_private_archived or include_joined_private_archived
        if wants_archived and cid_sf is None:
            msg = (
                "'channel_id' is required when requesting archived threads "
                "('include_public_archived', 'include_private_archived', or 'include_joined_private_archived')."
            )
            raise ValueError(msg)

        resolved_gid: int | None = None
        if cid_sf is not None:
            resolved_gid = await engine.ensure_channel_access(cid_sf)
        if gid_sf is not None:
            engine.require_guild_allowed(gid_sf)
            if resolved_gid is not None and resolved_gid != int(gid_sf):
                msg = f"Channel {int(cid_sf or 0)} belongs to guild {resolved_gid}, not {int(gid_sf)}."
                raise ValueError(msg)
            resolved_gid = int(gid_sf)

        clamped_limit = max(1, min(500, int(limit)))
        collected_by_id: dict[int, GuildThreadChannel] = {}

        if include_active:
            if resolved_gid is None:
                msg = "Could not resolve 'guild_id' required to list active guild threads."
                raise ValueError(msg)
            active_threads = await engine.rest.fetch_active_threads(Snowflake(resolved_gid))
            for th in active_threads:
                if cid_sf is not None and int(th.parent_id) != int(cid_sf):
                    continue
                collected_by_id[int(th.id)] = th

        if cid_sf is not None:
            if include_public_archived and len(collected_by_id) < clamped_limit:
                pub_archived: list[GuildThreadChannel] = await _collect_items(
                    engine.rest.fetch_public_archived_threads(cid_sf), limit=clamped_limit
                )
                for th in pub_archived:
                    collected_by_id.setdefault(int(th.id), th)

            if include_private_archived and len(collected_by_id) < clamped_limit:
                priv_archived: list[GuildThreadChannel] = await _collect_items(
                    engine.rest.fetch_private_archived_threads(cid_sf), limit=clamped_limit
                )
                for th in priv_archived:
                    collected_by_id.setdefault(int(th.id), th)

            if include_joined_private_archived and len(collected_by_id) < clamped_limit:
                joined_archived: list[GuildThreadChannel] = await _collect_items(
                    engine.rest.fetch_joined_private_archived_threads(cid_sf), limit=clamped_limit
                )
                for th in joined_archived:
                    collected_by_id.setdefault(int(th.id), th)

        threads_list = list(collected_by_id.values())[:clamped_limit]
        if engine.config.auto_index_rest and engine.store.is_open and threads_list:
            await engine.store.upsert_channels_meta([channel_to_meta(t) for t in threads_list])

        return {
            "guild_id": str(resolved_gid) if resolved_gid is not None else None,
            "channel_id": str(int(cid_sf)) if cid_sf is not None else None,
            "count": len(threads_list),
            "threads": [_serialize_channel_or_thread(t) for t in threads_list],
        }

    @register_tool(server, title="Create Thread", read_only=False)
    async def create_thread(
        channel_id: str,
        name: str,
        from_message_id: str | None = None,
        thread_type: Literal["public", "private", "news"] = "public",
        auto_archive_duration_minutes: int | None = None,
        invitable: bool | None = None,
        rate_limit_per_user: int | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Start a thread from an existing message (`from_message_id`) or create a standalone public/private/news thread."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_optional_snowflake(from_message_id)
        cleaned_name = name.strip()
        if not cleaned_name:
            msg = "Thread 'name' cannot be empty."
            raise ValueError(msg)

        archive_arg = _parse_archive_duration(auto_archive_duration_minutes)
        rate_arg: serde.UnsetOr[int] = rate_limit_per_user if rate_limit_per_user is not None else msgspec.UNSET
        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        ttype_clean = thread_type.strip().lower()
        if ttype_clean == "public":
            resolved_type = ChannelType.GUILD_PUBLIC_THREAD
        elif ttype_clean == "private":
            resolved_type = ChannelType.GUILD_PRIVATE_THREAD
        elif ttype_clean == "news":
            resolved_type = ChannelType.GUILD_NEWS_THREAD
        else:
            msg = f"Unsupported thread_type {thread_type!r}; expected 'public', 'private', or 'news'."
            raise ValueError(msg)

        await engine.ensure_channel_access(cid)

        thread: GuildThreadChannel
        if mid is not None:
            thread = await engine.rest.create_message_thread(
                cid,
                mid,
                cleaned_name,
                auto_archive_duration=archive_arg,
                rate_limit_per_user=rate_arg,
                reason=reason_arg,
            )
        else:
            thread = await engine.rest.create_thread(
                cid,
                resolved_type,
                cleaned_name,
                auto_archive_duration=archive_arg,
                invitable=invitable if invitable is not None else msgspec.UNSET,
                rate_limit_per_user=rate_arg,
                reason=reason_arg,
            )

        if engine.store.is_open:
            await engine.store.upsert_channel_meta(channel_to_meta(thread))
        return _serialize_channel_or_thread(thread)

    @register_tool(server, title="Create Forum or Media Post", read_only=False)
    async def create_forum_post(
        channel_id: str,
        title: str,
        content: str | None = None,
        tag_ids_or_names: list[str] | None = None,
        embeds: list[dict[str, Any]] | None = None,
        components: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any] | str] | None = None,
        poll: dict[str, Any] | None = None,
        auto_archive_duration_minutes: int | None = None,
        rate_limit_per_user: int | None = None,
        silent: bool = False,
        suppress_embeds: bool = False,
        allow_everyone: bool = False,
        allow_user_mentions: bool | list[str] | None = None,
        allow_role_mentions: bool | list[str] = False,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create a post in a Discord Forum or Media channel with tag name/ID resolution and Components V2 support.

        `tag_ids_or_names` accepts either Snowflake tag IDs or human-readable `ForumTag` names
        (matched case-insensitively against the forum channel's `available_tags`).
        For Components V2 starter posts, pass `components` (e.g. `container`/`text_display`)
        without top-level `content` or `embeds`.
        """
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        cleaned_title = title.strip()
        if not cleaned_title:
            msg = "Forum post 'title' cannot be empty."
            raise ValueError(msg)

        if content is None and not embeds and not components and not attachments and poll is None:
            msg = (
                "Forum post starter message requires at least one of "
                "'content', 'embeds', 'components', 'attachments', or 'poll'."
            )
            raise ValueError(msg)

        built_embeds = [build_embed(spec) for spec in embeds] if embeds is not None else msgspec.UNSET
        built_components = build_components(components) if components is not None else msgspec.UNSET
        has_v2 = isinstance(built_components, list) and any(
            comp.type in COMPONENT_V2_TYPES for comp in built_components
        )
        if has_v2 and (content is not None or embeds):
            msg = (
                "Discord Components V2 forum posts cannot include top-level 'content' or 'embeds'. "
                "Place starter text inside a 'text_display' or 'container' component."
            )
            raise ValueError(msg)

        built_attachments = [build_attachment(att) for att in attachments] if attachments is not None else msgspec.UNSET
        built_poll = build_poll(poll) if poll is not None else msgspec.UNSET
        archive_arg = _parse_archive_duration(auto_archive_duration_minutes)

        await engine.ensure_channel_access(cid)

        tags_arg: serde.UnsetOr[list[Snowflake]] = msgspec.UNSET
        if tag_ids_or_names is not None:
            resolved_tags: list[Snowflake] = []
            cleaned_inputs = [raw.strip() for raw in tag_ids_or_names if raw.strip()]

            def _looks_like_snowflake_id(raw_val: str) -> bool:
                return raw_val.isascii() and raw_val.isdigit() and int(raw_val) >= (1 << 22)

            needs_name_lookup = any(not _looks_like_snowflake_id(item) for item in cleaned_inputs)
            tag_by_id: dict[str, Snowflake] = {}
            tag_by_name: dict[str, Snowflake] = {}
            available_label = ""
            cached_ch = engine.cache.get_guild_channel(cid) if engine.cache is not None else None
            if needs_name_lookup or isinstance(cached_ch, (GuildForumChannel, GuildMediaChannel)):
                ch = (
                    cached_ch
                    if isinstance(cached_ch, (GuildForumChannel, GuildMediaChannel))
                    else await engine.get_channel(cid)
                )
                if not isinstance(ch, (GuildForumChannel, GuildMediaChannel)):
                    msg = (
                        f"Channel {int(cid)} is not a forum or media channel "
                        f"(got {type(ch).__name__}); cannot resolve tag names."
                    )
                    raise ValueError(msg)
                tag_by_id = {str(int(t.id)): t.id for t in ch.available_tags}
                tag_by_name = {t.name.strip().casefold(): t.id for t in ch.available_tags}
                available_label = ", ".join(repr(t.name) for t in ch.available_tags) or "(none)"

            for item in cleaned_inputs:
                if item in tag_by_id:
                    resolved_tags.append(tag_by_id[item])
                elif item.casefold() in tag_by_name:
                    resolved_tags.append(tag_by_name[item.casefold()])
                elif _looks_like_snowflake_id(item):
                    resolved_tags.append(parse_snowflake(item))
                else:
                    msg = f"Unknown forum tag {item!r} on channel {int(cid)}. Available tags: {available_label}"
                    raise ValueError(msg)

            tags_arg = list(dict.fromkeys(resolved_tags))

        effective_users: bool | list[str] = (
            engine.config.default_allow_user_mentions if allow_user_mentions is None else allow_user_mentions
        )
        mentions_kw = build_safe_mentions(
            allow_everyone=allow_everyone,
            allow_users=effective_users,
            allow_roles=allow_role_mentions,
            reply_mention=False,
        )

        flags = MessageFlag.NONE
        if silent:
            flags |= MessageFlag.SUPPRESS_NOTIFICATIONS
        if suppress_embeds:
            flags |= MessageFlag.SUPPRESS_EMBEDS
        if has_v2:
            flags |= MessageFlag.IS_COMPONENTS_V2
        flags_arg: serde.UnsetOr[MessageFlag] = flags if flags != MessageFlag.NONE else msgspec.UNSET

        created_thread = await engine.rest.create_forum_post(
            cid,
            cleaned_title,
            content=content if content is not None else msgspec.UNSET,
            embeds=built_embeds,
            components=built_components,
            attachments=built_attachments,
            poll=built_poll,
            mentions_everyone=mentions_kw["mentions_everyone"],
            user_mentions=mentions_kw["user_mentions"],
            role_mentions=mentions_kw["role_mentions"],
            flags=flags_arg,
            auto_archive_duration=archive_arg,
            rate_limit_per_user=(rate_limit_per_user if rate_limit_per_user is not None else msgspec.UNSET),
            tags=tags_arg,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        if engine.store.is_open:
            await engine.store.upsert_channel_meta(channel_to_meta(created_thread))
        return _serialize_channel_or_thread(created_thread)

    @register_tool(server, title="Edit Thread", idempotent=True)
    async def edit_thread(
        thread_id: str,
        name: str | None = None,
        archived: bool | None = None,
        locked: bool | None = None,
        invitable: bool | None = None,
        pinned: bool | None = None,
        applied_tag_ids: list[str] | None = None,
        auto_archive_duration_minutes: int | None = None,
        rate_limit_per_user: int | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Edit thread metadata (name, archived, locked, invitable, forum pinned flag, applied tags, slowmode)."""
        engine = get_engine()
        engine.require_write()

        tid = parse_snowflake(thread_id)
        archive_arg = _parse_archive_duration(auto_archive_duration_minutes)
        tags_arg = (
            [parse_snowflake(tag_id) for tag_id in applied_tag_ids] if applied_tag_ids is not None else msgspec.UNSET
        )

        await engine.ensure_channel_access(tid)

        flags_arg: serde.UnsetOr[ChannelFlag] = msgspec.UNSET
        if pinned is not None:
            existing = await engine.get_channel(tid)
            base_flags = existing.flags if isinstance(existing, GuildPublicThread) else ChannelFlag.NONE
            flags_arg = (base_flags | ChannelFlag.PINNED) if pinned else (base_flags & ~ChannelFlag.PINNED)

        updated = await engine.rest.edit_channel(
            tid,
            name=name if name is not None else msgspec.UNSET,
            archived=archived if archived is not None else msgspec.UNSET,
            locked=locked if locked is not None else msgspec.UNSET,
            invitable=invitable if invitable is not None else msgspec.UNSET,
            flags=flags_arg,
            applied_tags=tags_arg,
            auto_archive_duration=archive_arg,
            rate_limit_per_user=(rate_limit_per_user if rate_limit_per_user is not None else msgspec.UNSET),
            reason=reason if reason is not None else msgspec.UNSET,
        )
        if isinstance(updated, (GuildChannel, GuildThreadChannel)) and engine.store.is_open:
            await engine.store.upsert_channel_meta(channel_to_meta(updated))
        return _serialize_channel_or_thread(updated)

    @register_tool(server, title="List Thread Members", read_only=True)
    async def list_thread_members(
        thread_id: str, with_member_details: bool = False, limit: int = 100
    ) -> dict[str, Any]:
        """List members currently in a thread, optionally including full guild `Member` details."""
        engine = get_engine()

        tid = parse_snowflake(thread_id)
        guild_id = await engine.ensure_channel_access(tid)
        clamped_limit = max(1, min(1000, int(limit)))

        iterator = engine.rest.fetch_thread_members(tid, with_member=True if with_member_details else msgspec.UNSET)
        members: list[ThreadMember] = await _collect_items(iterator, limit=clamped_limit)
        return {
            "thread_id": str(int(tid)),
            "guild_id": str(guild_id) if guild_id is not None else None,
            "count": len(members),
            "members": [_serialize_thread_member(m) for m in members],
        }

    @register_tool(server, title="Manage Thread Membership", idempotent=True)
    async def manage_thread_membership(
        thread_id: str, action: Literal["join", "leave", "add_user", "remove_user"], user_id: str | None = None
    ) -> dict[str, Any]:
        """Join or leave a thread as the bot (`join`/`leave`), or add/remove a user (`add_user`/`remove_user`)."""
        engine = get_engine()
        engine.require_write()

        tid = parse_snowflake(thread_id)
        act = action.strip().lower()
        uid: Snowflake | None = None

        if act in ("add_user", "remove_user"):
            uid = parse_optional_snowflake(user_id)
            if uid is None:
                msg = f"'user_id' is required when action={action!r}."
                raise ValueError(msg)
        elif act not in ("join", "leave"):
            msg = f"Unsupported action {action!r}; expected 'join', 'leave', 'add_user', or 'remove_user'."
            raise ValueError(msg)

        await engine.ensure_channel_access(tid)

        if act == "join":
            await engine.rest.join_thread(tid)
        elif act == "leave":
            await engine.rest.leave_thread(tid)
        elif act == "add_user":
            assert uid is not None
            await engine.rest.add_thread_member(tid, uid)
        else:
            assert uid is not None
            await engine.rest.remove_thread_member(tid, uid)

        return {
            "ok": True,
            "thread_id": str(int(tid)),
            "action": act,
            "user_id": str(int(uid)) if uid is not None else "@me",
        }
