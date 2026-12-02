"""MCP tools for Discord guild moderation, bans, timeouts, pruning, audit logs, and AutoMod rules."""

import datetime
import inspect
from collections.abc import AsyncIterable, Mapping, Sequence
from typing import Any, Literal, cast

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.api import special_endpoints as special_endpoints_api
from cord_mcp.discord.audit_logs import AuditLog, AuditLogEventType
from cord_mcp.discord.auto_mod import (
    AutoModEventType,
    AutoModKeywordPresetType,
    AutoModTriggerType,
    KeywordPresetTrigger,
    KeywordTrigger,
    MemberProfileTrigger,
    MentionSpamTrigger,
)
from cord_mcp.discord.guilds import GuildBan
from cord_mcp.discord.impl import special_endpoints as special_endpoints_impl
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.mcp.common import EngineGetter, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import parse_optional_snowflake, parse_snowflake
from cord_mcp.runtime.serializers import (
    serialize_audit_log_entry,
    serialize_auto_mod_rule,
    serialize_member,
    serialize_user,
)

__all__ = ["register_moderation_tools"]

_MAX_DELETE_MESSAGE_SECONDS = 604_800  # 7 days
_MAX_TIMEOUT_MINUTES = 40_320  # 28 days

_AUTOMOD_EVENT_MAP: dict[str, AutoModEventType] = {
    "message_send": AutoModEventType.MESSAGE_SEND,
    "member_update": AutoModEventType.MEMBER_UPDATE,
}

_TRIGGER_ENUM_TO_NAME: dict[AutoModTriggerType, str] = {
    AutoModTriggerType.KEYWORD: "keyword",
    AutoModTriggerType.SPAM: "spam",
    AutoModTriggerType.KEYWORD_PRESET: "keyword_preset",
    AutoModTriggerType.MENTION_SPAM: "mention_spam",
    AutoModTriggerType.MEMBER_PROFILE: "member_profile",
}


def _parse_iso_utc(raw: str) -> datetime.datetime:
    cleaned = raw.strip()
    if not cleaned:
        msg = "'until_iso' cannot be empty."
        raise ValueError(msg)
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.UTC)
    return dt


def _parse_audit_action_type(action_type: str | int | None) -> serde.UnsetOr[AuditLogEventType | int]:
    if action_type is None:
        return msgspec.UNSET
    if isinstance(action_type, bool):
        msg = f"Invalid action_type {action_type!r}."
        raise ValueError(msg)
    if isinstance(action_type, int):
        try:
            return AuditLogEventType(action_type)
        except ValueError:
            return action_type
    cleaned = action_type.strip()
    if not cleaned:
        return msgspec.UNSET
    if cleaned.isdigit():
        numeric = int(cleaned)
        try:
            return AuditLogEventType(numeric)
        except ValueError:
            return numeric
    key = cleaned.upper()
    try:
        return AuditLogEventType[key]
    except KeyError as err:
        valid = ", ".join(sorted(m.name for m in AuditLogEventType))
        msg = f"Unknown audit log action_type {action_type!r}. Valid event types: {valid}"
        raise ValueError(msg) from err


def _parse_keyword_presets(presets: Sequence[str]) -> list[AutoModKeywordPresetType]:
    resolved: list[AutoModKeywordPresetType] = []
    for raw in presets:
        key = raw.strip().upper()
        if not key:
            continue
        try:
            resolved.append(AutoModKeywordPresetType[key])
        except KeyError as err:
            valid = ", ".join(sorted(p.name.lower() for p in AutoModKeywordPresetType))
            msg = f"Unknown AutoMod keyword preset {raw!r}; valid presets: {valid}."
            raise ValueError(msg) from err
    return resolved


def _build_automod_trigger(
    *,
    trigger_type: str,
    keyword_filter: Sequence[str] | None,
    regex_patterns: Sequence[str] | None,
    allow_list: Sequence[str] | None,
    presets: Sequence[str] | None,
    mention_total_limit: int | None,
    mention_raid_protection_enabled: bool | None,
) -> special_endpoints_api.AutoModTriggerBuilder:
    tt = trigger_type.strip().lower()
    if tt == "keyword":
        kw = list(keyword_filter or [])
        rx = list(regex_patterns or [])
        if not kw and not rx:
            msg = "AutoMod 'keyword' trigger requires non-empty 'keyword_filter' or 'regex_patterns'."
            raise ValueError(msg)
        return special_endpoints_impl.AutoModKeywordTriggerBuilder(
            keyword_filter=kw, regex_patterns=rx, allow_list=list(allow_list or [])
        )
    if tt == "spam":
        return special_endpoints_impl.AutoModSpamTriggerBuilder()
    if tt == "keyword_preset":
        parsed_presets = _parse_keyword_presets(presets or [])
        if not parsed_presets:
            msg = "AutoMod 'keyword_preset' trigger requires at least one preset ('profanity', 'sexual_content', 'slurs')."
            raise ValueError(msg)
        return special_endpoints_impl.AutoModKeywordPresetTriggerBuilder(
            presets=parsed_presets, allow_list=list(allow_list or [])
        )
    if tt == "mention_spam":
        limit_val = int(mention_total_limit) if mention_total_limit is not None else 5
        if not (1 <= limit_val <= 50):
            msg = f"'mention_total_limit' must be between 1 and 50, got {limit_val}."
            raise ValueError(msg)
        return special_endpoints_impl.AutoModMentionSpamTriggerBuilder(
            mention_total_limit=limit_val,
            mention_raid_protection_enabled=bool(mention_raid_protection_enabled)
            if mention_raid_protection_enabled is not None
            else False,
        )
    if tt == "member_profile":
        kw = list(keyword_filter or [])
        rx = list(regex_patterns or [])
        if not kw and not rx:
            msg = "AutoMod 'member_profile' trigger requires non-empty 'keyword_filter' or 'regex_patterns'."
            raise ValueError(msg)
        return special_endpoints_impl.AutoModMemberProfileTriggerBuilder(
            keyword_filter=kw, regex_patterns=rx, allow_list=list(allow_list or [])
        )

    msg = (
        f"Unsupported AutoMod trigger_type {trigger_type!r}; expected "
        "'keyword', 'spam', 'keyword_preset', 'mention_spam', or 'member_profile'."
    )
    raise ValueError(msg)


def _build_automod_actions(specs: Sequence[Mapping[str, Any]]) -> list[special_endpoints_api.AutoModActionBuilder]:
    if not specs:
        msg = "AutoMod 'actions' list cannot be empty."
        raise ValueError(msg)

    builders: list[special_endpoints_api.AutoModActionBuilder] = []
    for spec in specs:
        raw_type = spec.get("type")
        if raw_type is None or not str(raw_type).strip():
            msg = f"AutoMod action entry missing 'type': {spec!r}."
            raise ValueError(msg)
        act_type = str(raw_type).strip().lower()

        if act_type in ("block_message", "block"):
            custom_msg_raw = spec.get("custom_message")
            custom_msg = str(custom_msg_raw) if custom_msg_raw is not None else None
            builders.append(special_endpoints_impl.AutoModBlockMessageActionBuilder(custom_message=custom_msg))
        elif act_type in ("send_alert_message", "alert", "send_alert"):
            ch_raw = spec.get("channel_id")
            if ch_raw is None:
                msg = "AutoMod 'send_alert_message' action requires 'channel_id'."
                raise ValueError(msg)
            builders.append(
                special_endpoints_impl.AutoModSendAlertMessageActionBuilder(channel_id=parse_snowflake(ch_raw))
            )
        elif act_type == "timeout":
            dur_secs_raw = spec.get("duration_seconds")
            dur_mins_raw = spec.get("duration_minutes")
            if dur_secs_raw is not None:
                duration_seconds = int(dur_secs_raw)
            elif dur_mins_raw is not None:
                duration_seconds = int(dur_mins_raw) * 60
            else:
                duration_seconds = 60
            if duration_seconds <= 0 or duration_seconds > 2_419_200:
                msg = f"AutoMod timeout 'duration_seconds' must be between 1 and 2419200 (28 days), got {duration_seconds}."
                raise ValueError(msg)
            builders.append(special_endpoints_impl.AutoModTimeoutActionBuilder(duration_seconds=duration_seconds))
        elif act_type in ("block_member_interaction", "block_interaction"):
            builders.append(special_endpoints_impl.AutoModBlockMemberInteractionActionBuilder())
        else:
            msg = (
                f"Unsupported AutoMod action type {act_type!r}; expected "
                "'block_message', 'send_alert_message', 'timeout', or 'block_member_interaction'."
            )
            raise ValueError(msg)

    return builders


async def _collect_bans(source: Any, *, limit: int) -> list[GuildBan]:
    if hasattr(source, "limit") and callable(source.limit):
        limited = source.limit(limit)
        if inspect.isawaitable(limited):
            return list(await limited)
        if isinstance(limited, AsyncIterable):
            typed_limited = cast("AsyncIterable[GuildBan]", limited)
            return [b async for b in typed_limited]
    if isinstance(source, AsyncIterable):
        typed_source = cast("AsyncIterable[GuildBan]", source)
        out: list[GuildBan] = []
        async for b in typed_source:
            out.append(b)
            if len(out) >= limit:
                break
        return out
    if inspect.isawaitable(source):
        resolved = await source
        return list(resolved)[:limit]
    return list(source)[:limit]


def _serialize_ban(ban: GuildBan) -> dict[str, Any]:
    return {"user": serialize_user(ban.user), "reason": ban.reason}


def register_moderation_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 11 Discord moderation, timeout, ban, prune, audit log, and AutoMod tools."""

    @register_tool(server, destructive=True)
    async def kick_member(guild_id: str, user_id: str, reason: str | None = None) -> dict[str, Any]:
        """Kick a member from a Discord guild."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        await engine.rest.kick_user(gid, uid, reason=reason if reason is not None else msgspec.UNSET)
        return {"kicked": True, "guild_id": str(int(gid)), "user_id": str(int(uid)), "reason": reason}

    @register_tool(server, destructive=True)
    async def ban_member(
        guild_id: str, user_id: str, delete_message_seconds: int = 0, reason: str | None = None
    ) -> dict[str, Any]:
        """Ban a user from a Discord guild and optionally purge up to 7 days (604800s) of recent messages."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        del_secs = int(delete_message_seconds)
        if not (0 <= del_secs <= _MAX_DELETE_MESSAGE_SECONDS):
            msg = f"'delete_message_seconds' must be between 0 and {_MAX_DELETE_MESSAGE_SECONDS}, got {del_secs}."
            raise ValueError(msg)

        await engine.rest.ban_user(
            gid, uid, delete_message_seconds=del_secs, reason=reason if reason is not None else msgspec.UNSET
        )
        return {
            "banned": True,
            "guild_id": str(int(gid)),
            "user_id": str(int(uid)),
            "delete_message_seconds": del_secs,
            "reason": reason,
        }

    @register_tool(server, destructive=True)
    async def bulk_ban_members(
        guild_id: str, user_ids: list[str], delete_message_seconds: int = 0, reason: str | None = None
    ) -> dict[str, Any]:
        """Bulk-ban up to 200 users atomically via Discord's bulk ban endpoint, returning banned and failed IDs."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        if not user_ids:
            msg = "'user_ids' must contain at least 1 user ID."
            raise ValueError(msg)
        if len(user_ids) > 200:
            msg = f"'user_ids' supports at most 200 users per Discord bulk ban call, got {len(user_ids)}."
            raise ValueError(msg)

        del_secs = int(delete_message_seconds)
        if not (0 <= del_secs <= _MAX_DELETE_MESSAGE_SECONDS):
            msg = f"'delete_message_seconds' must be between 0 and {_MAX_DELETE_MESSAGE_SECONDS}, got {del_secs}."
            raise ValueError(msg)

        uids = list(dict.fromkeys(parse_snowflake(u) for u in user_ids))
        resp = await engine.rest.bulk_ban_users(
            gid, uids, delete_message_seconds=del_secs, reason=reason if reason is not None else msgspec.UNSET
        )
        banned_list = [str(int(u)) for u in resp.banned_users]
        failed_list = [str(int(u)) for u in resp.failed_users]
        return {
            "guild_id": str(int(gid)),
            "banned_count": len(banned_list),
            "failed_count": len(failed_list),
            "banned_users": banned_list,
            "failed_users": failed_list,
        }

    @register_tool(server, idempotent=True)
    async def unban_user(guild_id: str, user_id: str, reason: str | None = None) -> dict[str, Any]:
        """Lift an active ban on a user in a Discord guild."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        await engine.rest.unban_user(gid, uid, reason=reason if reason is not None else msgspec.UNSET)
        return {"unbanned": True, "guild_id": str(int(gid)), "user_id": str(int(uid)), "reason": reason}

    @register_tool(server, read_only=True)
    async def list_bans(
        guild_id: str,
        user_id: str | None = None,
        limit: int = 100,
        before_user_id: str | None = None,
        after_user_id: str | None = None,
    ) -> dict[str, Any]:
        """Inspect a specific user's ban record or paginate through active guild bans."""
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        uid = parse_optional_snowflake(user_id)
        if uid is not None:
            single_ban = await engine.rest.fetch_ban(gid, uid)
            serialized_single = _serialize_ban(single_ban)
            return {"guild_id": str(int(gid)), "count": 1, "ban": serialized_single, "bans": [serialized_single]}

        before_sf = parse_optional_snowflake(before_user_id)
        after_sf = parse_optional_snowflake(after_user_id)
        if before_sf is not None and after_sf is not None:
            msg = "Specify at most one of 'before_user_id' or 'after_user_id'."
            raise ValueError(msg)

        clamped_limit = max(1, min(1000, int(limit)))
        if before_sf is not None:
            iterator = engine.rest.fetch_bans(gid, newest_first=True, start_at=before_sf)
        elif after_sf is not None:
            iterator = engine.rest.fetch_bans(gid, newest_first=False, start_at=after_sf)
        else:
            iterator = engine.rest.fetch_bans(gid)

        bans = await _collect_bans(iterator, limit=clamped_limit)
        serialized_bans = [_serialize_ban(b) for b in bans]
        return {"guild_id": str(int(gid)), "count": len(serialized_bans), "bans": serialized_bans}

    @register_tool(server, idempotent=True)
    async def timeout_member(
        guild_id: str,
        user_id: str,
        duration_minutes: int | None = None,
        until_iso: str | None = None,
        clear: bool = False,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Apply or clear a Discord communication timeout on a guild member (up to 28 days)."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        until_dt: datetime.datetime | None
        if clear or (duration_minutes is not None and int(duration_minutes) == 0):
            until_dt = None
        elif until_iso is not None and until_iso.strip():
            until_dt = _parse_iso_utc(until_iso)
            max_allowed = datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=28)
            if until_dt > max_allowed:
                msg = "'until_iso' cannot exceed 28 days from the current UTC time."
                raise ValueError(msg)
        elif duration_minutes is not None:
            mins = int(duration_minutes)
            if not (1 <= mins <= _MAX_TIMEOUT_MINUTES):
                msg = f"'duration_minutes' must be between 1 and {_MAX_TIMEOUT_MINUTES} (28 days), or 0/clear=True."
                raise ValueError(msg)
            until_dt = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=mins)
        else:
            msg = "Provide 'duration_minutes', 'until_iso', or set 'clear=True' to remove a timeout."
            raise ValueError(msg)

        member = await engine.rest.edit_member(
            gid,
            uid,
            communication_disabled_until=until_dt,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return {
            "guild_id": str(int(gid)),
            "user_id": str(int(uid)),
            "timed_out": until_dt is not None,
            "communication_disabled_until": until_dt.isoformat() if until_dt is not None else None,
            "member": serialize_member(member),
        }

    @register_tool(server, idempotent=True)
    async def edit_member_moderation(
        guild_id: str,
        user_id: str,
        nickname: str | None = None,
        clear_nickname: bool = False,
        mute: bool | None = None,
        deaf: bool | None = None,
        voice_channel_id: str | None = None,
        disconnect_from_voice: bool = False,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Update a member's server nickname, server voice mute/deaf state, or move/disconnect them from voice."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        if clear_nickname and nickname is not None:
            msg = "Cannot specify both 'nickname' and 'clear_nickname=True'."
            raise ValueError(msg)
        if disconnect_from_voice and voice_channel_id is not None and voice_channel_id.strip():
            msg = "Cannot specify both 'voice_channel_id' and 'disconnect_from_voice=True'."
            raise ValueError(msg)

        nick_arg: serde.UnsetNoneOr[str]
        if clear_nickname:
            nick_arg = None
        elif nickname is not None:
            nick_arg = nickname
        else:
            nick_arg = msgspec.UNSET

        voice_arg: serde.UnsetNoneOr[Snowflake]
        if disconnect_from_voice:
            voice_arg = None
        else:
            parsed_vc = parse_optional_snowflake(voice_channel_id)
            voice_arg = parsed_vc if parsed_vc is not None else msgspec.UNSET

        member = await engine.rest.edit_member(
            gid,
            uid,
            nickname=nick_arg,
            mute=mute if mute is not None else msgspec.UNSET,
            deaf=deaf if deaf is not None else msgspec.UNSET,
            voice_channel=voice_arg,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return serialize_member(member)

    @register_tool(server)
    async def prune_inactive_members(
        guild_id: str,
        days: int = 7,
        include_role_ids: list[str] | None = None,
        dry_run: bool = True,
        compute_prune_count: bool = True,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Estimate (`dry_run=True`, read-safe) or execute (`dry_run=False`) an inactive member prune."""
        engine = get_engine()
        if not dry_run:
            engine.require_write()

        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        clamped_days = int(days)
        if not (1 <= clamped_days <= 30):
            msg = f"'days' must be between 1 and 30, got {clamped_days}."
            raise ValueError(msg)

        roles_arg: serde.UnsetOr[list[Snowflake]] = (
            [parse_snowflake(r) for r in include_role_ids] if include_role_ids is not None else msgspec.UNSET
        )

        if dry_run:
            estimated = await engine.rest.estimate_guild_prune_count(gid, days=clamped_days, include_roles=roles_arg)
            return {"guild_id": str(int(gid)), "dry_run": True, "days": clamped_days, "pruned_count": estimated}

        pruned = await engine.rest.begin_guild_prune(
            gid,
            days=clamped_days,
            compute_prune_count=compute_prune_count,
            include_roles=roles_arg,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return {"guild_id": str(int(gid)), "dry_run": False, "days": clamped_days, "pruned_count": pruned}

    @register_tool(server, read_only=True)
    async def read_audit_logs(
        guild_id: str,
        limit: int = 50,
        user_id: str | None = None,
        action_type: str | int | None = None,
        before_entry_id: str | None = None,
    ) -> dict[str, Any]:
        """Read guild audit log entries with optional actor, event type, and cursor filtering."""
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        clamped_limit = max(1, min(500, int(limit)))
        actor_sf = parse_optional_snowflake(user_id)
        before_sf = parse_optional_snowflake(before_entry_id)
        resolved_action = _parse_audit_action_type(action_type)

        iterator = engine.rest.fetch_audit_log(
            gid,
            before=before_sf if before_sf is not None else msgspec.UNSET,
            user=actor_sf if actor_sf is not None else msgspec.UNSET,
            event_type=resolved_action,
        )

        entries_out: list[dict[str, Any]] = []
        typed_pages = cast("AsyncIterable[AuditLog]", iterator)
        async for page in typed_pages:
            for entry in page.entries.values():
                entries_out.append(serialize_audit_log_entry(entry, users=page.users, webhooks=page.webhooks))
                if len(entries_out) >= clamped_limit:
                    break
            if len(entries_out) >= clamped_limit:
                break

        return {"guild_id": str(int(gid)), "count": len(entries_out), "entries": entries_out}

    @register_tool(server, read_only=True)
    async def list_automod_rules(guild_id: str, rule_id: str | None = None) -> dict[str, Any]:
        """List all AutoMod rules in a guild or inspect a specific AutoMod rule by ID."""
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        rid = parse_optional_snowflake(rule_id)
        if rid is not None:
            single = await engine.rest.fetch_auto_mod_rule(gid, rid)
            return {"guild_id": str(int(gid)), "rule": serialize_auto_mod_rule(single)}

        rules = await engine.rest.fetch_auto_mod_rules(gid)
        serialized = [serialize_auto_mod_rule(r) for r in rules]
        return {"guild_id": str(int(gid)), "count": len(serialized), "rules": serialized}

    @register_tool(server)
    async def manage_automod_rule(
        guild_id: str,
        action: Literal["create", "edit", "delete"],
        rule_id: str | None = None,
        name: str | None = None,
        event_type: Literal["message_send", "member_update"] | None = None,
        trigger_type: Literal["keyword", "spam", "keyword_preset", "mention_spam", "member_profile"] | None = None,
        keyword_filter: list[str] | None = None,
        regex_patterns: list[str] | None = None,
        allow_list: list[str] | None = None,
        presets: list[str] | None = None,
        mention_total_limit: int | None = None,
        mention_raid_protection_enabled: bool | None = None,
        actions: list[dict[str, Any]] | None = None,
        enabled: bool | None = None,
        exempt_role_ids: list[str] | None = None,
        exempt_channel_ids: list[str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create, edit, or delete a Discord AutoMod rule with keyword, regex, preset, mention-spam, or profile triggers."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET
        exempt_roles_arg: serde.UnsetOr[list[Snowflake]] = (
            [parse_snowflake(r) for r in exempt_role_ids] if exempt_role_ids is not None else msgspec.UNSET
        )
        exempt_channels_arg: serde.UnsetOr[list[Snowflake]] = (
            [parse_snowflake(c) for c in exempt_channel_ids] if exempt_channel_ids is not None else msgspec.UNSET
        )

        event_key: str | None = None
        if event_type is not None:
            event_key = event_type.strip().lower()
            if event_key not in _AUTOMOD_EVENT_MAP:
                msg = f"Invalid event_type {event_type!r}; expected 'message_send' or 'member_update'."
                raise ValueError(msg)

        if action == "create":
            if name is None or not name.strip():
                msg = "'name' is required when creating an AutoMod rule."
                raise ValueError(msg)
            if trigger_type is None:
                msg = "'trigger_type' is required when creating an AutoMod rule."
                raise ValueError(msg)
            if not actions:
                msg = "'actions' (non-empty list of action specs) is required when creating an AutoMod rule."
                raise ValueError(msg)

            resolved_create_event_key = event_key or "message_send"
            effective_event = (
                AutoModEventType.MEMBER_UPDATE
                if trigger_type == "member_profile" and event_key is None
                else _AUTOMOD_EVENT_MAP[resolved_create_event_key]
            )
            trigger_builder = _build_automod_trigger(
                trigger_type=trigger_type,
                keyword_filter=keyword_filter,
                regex_patterns=regex_patterns,
                allow_list=allow_list,
                presets=presets,
                mention_total_limit=mention_total_limit,
                mention_raid_protection_enabled=mention_raid_protection_enabled,
            )
            action_builders = _build_automod_actions(actions)

            created = await engine.rest.create_auto_mod_rule(
                gid,
                name=name.strip(),
                event_type=effective_event,
                trigger=trigger_builder,
                actions=action_builders,
                enabled=enabled if enabled is not None else True,
                exempt_roles=exempt_roles_arg,
                exempt_channels=exempt_channels_arg,
                reason=reason_arg,
            )
            return {"action": "create", "rule": serialize_auto_mod_rule(created)}

        rid = parse_optional_snowflake(rule_id)
        if rid is None:
            msg = f"'rule_id' is required when action={action!r}."
            raise ValueError(msg)

        if action == "edit":
            has_trigger_fields = any(
                val is not None
                for val in (
                    trigger_type,
                    keyword_filter,
                    regex_patterns,
                    allow_list,
                    presets,
                    mention_total_limit,
                    mention_raid_protection_enabled,
                )
            )
            trigger_edit_arg: serde.UnsetOr[special_endpoints_api.AutoModTriggerBuilder] = msgspec.UNSET
            if has_trigger_fields:
                existing_rule = await engine.rest.fetch_auto_mod_rule(gid, rid)
                existing_trig = existing_rule.trigger
                existing_type_name = _TRIGGER_ENUM_TO_NAME.get(existing_trig.type)

                resolved_type: str | None = trigger_type or existing_type_name
                if resolved_type is None:
                    if presets is not None:
                        resolved_type = "keyword_preset"
                    elif mention_total_limit is not None or mention_raid_protection_enabled is not None:
                        resolved_type = "mention_spam"
                    elif keyword_filter is not None or regex_patterns is not None:
                        resolved_type = "member_profile" if event_key == "member_update" else "keyword"
                    else:
                        msg = "Provide 'trigger_type' when updating 'allow_list' on an AutoMod rule."
                        raise ValueError(msg)

                merged_kw = keyword_filter
                merged_rx = regex_patterns
                merged_allow = allow_list
                merged_presets: Sequence[str] | None = presets
                merged_limit = mention_total_limit
                merged_raid = mention_raid_protection_enabled

                if (resolved_type == "keyword" and isinstance(existing_trig, KeywordTrigger)) or (
                    resolved_type == "member_profile" and isinstance(existing_trig, MemberProfileTrigger)
                ):
                    if merged_kw is None:
                        merged_kw = list(existing_trig.keyword_filter)
                    if merged_rx is None:
                        merged_rx = list(existing_trig.regex_patterns)
                    if merged_allow is None:
                        merged_allow = list(existing_trig.allow_list)
                elif resolved_type == "keyword_preset" and isinstance(existing_trig, KeywordPresetTrigger):
                    if merged_presets is None:
                        merged_presets = [AutoModKeywordPresetType(p).name.lower() for p in existing_trig.presets]
                    if merged_allow is None:
                        merged_allow = list(existing_trig.allow_list)
                elif resolved_type == "mention_spam" and isinstance(existing_trig, MentionSpamTrigger):
                    if merged_limit is None:
                        merged_limit = existing_trig.mention_total_limit
                    if merged_raid is None:
                        merged_raid = existing_trig.mention_raid_protection_enabled

                trigger_edit_arg = _build_automod_trigger(
                    trigger_type=resolved_type,
                    keyword_filter=merged_kw,
                    regex_patterns=merged_rx,
                    allow_list=merged_allow,
                    presets=merged_presets,
                    mention_total_limit=merged_limit,
                    mention_raid_protection_enabled=merged_raid,
                )

            actions_edit_arg: serde.UnsetOr[list[special_endpoints_api.AutoModActionBuilder]] = (
                _build_automod_actions(actions) if actions is not None else msgspec.UNSET
            )
            event_edit_arg: serde.UnsetOr[AutoModEventType] = (
                _AUTOMOD_EVENT_MAP[event_key] if event_key is not None else msgspec.UNSET
            )

            edited = await engine.rest.edit_auto_mod_rule(
                gid,
                rid,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                event_type=event_edit_arg,
                trigger=trigger_edit_arg,
                actions=actions_edit_arg,
                enabled=enabled if enabled is not None else msgspec.UNSET,
                exempt_roles=exempt_roles_arg,
                exempt_channels=exempt_channels_arg,
                reason=reason_arg,
            )
            return {"action": "edit", "rule": serialize_auto_mod_rule(edited)}

        if action == "delete":
            await engine.rest.delete_auto_mod_rule(gid, rid, reason=reason_arg)
            return {"action": "delete", "deleted": True, "guild_id": str(int(gid)), "rule_id": str(int(rid))}

        msg = f"Unsupported AutoMod action {action!r}; expected 'create', 'edit', or 'delete'."
        raise ValueError(msg)
