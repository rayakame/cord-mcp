"""MCP tools for Discord guild administration, roles, assets, webhooks, invites, events, stages, and onboarding."""

import datetime
import inspect
from collections.abc import AsyncIterable, Mapping, Sequence
from typing import Any, Literal, cast

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.api import special_endpoints as special_endpoints_api
from cord_mcp.discord.components import COMPONENT_V2_TYPES
from cord_mcp.discord.emojis import Emoji
from cord_mcp.discord.guilds import (
    GuildExplicitContentFilterLevel,
    GuildMessageNotificationsLevel,
    GuildOnboardingMode,
    GuildVerificationLevel,
)
from cord_mcp.discord.impl import special_endpoints as special_endpoints_impl
from cord_mcp.discord.invites import TargetType
from cord_mcp.discord.messages import MessageFlag
from cord_mcp.discord.scheduled_events import ScheduledEventStatus, ScheduledEventType
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.stage_instances import StageInstancePrivacyLevel
from cord_mcp.mcp.common import EngineGetter, parse_permissions_list, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import (
    build_attachment,
    build_components,
    build_embed,
    build_poll,
    build_safe_mentions,
    message_to_stored,
    parse_color,
    parse_emoji_input,
    parse_optional_snowflake,
    parse_snowflake,
)
from cord_mcp.runtime.serializers import (
    serialize_discord_message,
    serialize_emoji,
    serialize_guild,
    serialize_invite,
    serialize_member,
    serialize_onboarding,
    serialize_role,
    serialize_scheduled_event,
    serialize_soundboard_sound,
    serialize_stage_instance,
    serialize_sticker,
    serialize_user,
    serialize_webhook,
)

__all__ = ["register_guild_admin_tools"]

_VERIFICATION_LEVEL_ALIASES: dict[str, GuildVerificationLevel] = {
    "NONE": GuildVerificationLevel.NONE,
    "LOW": GuildVerificationLevel.LOW,
    "MEDIUM": GuildVerificationLevel.MEDIUM,
    "HIGH": GuildVerificationLevel.HIGH,
    "VERY_HIGH": GuildVerificationLevel.VERY_HIGH,
}

_NOTIFICATIONS_ALIASES: dict[str, GuildMessageNotificationsLevel] = {
    "ALL_MESSAGES": GuildMessageNotificationsLevel.ALL_MESSAGES,
    "ALL": GuildMessageNotificationsLevel.ALL_MESSAGES,
    "ONLY_MENTIONS": GuildMessageNotificationsLevel.ONLY_MENTIONS,
    "MENTIONS": GuildMessageNotificationsLevel.ONLY_MENTIONS,
}

_EXPLICIT_FILTER_ALIASES: dict[str, GuildExplicitContentFilterLevel] = {
    "DISABLED": GuildExplicitContentFilterLevel.DISABLED,
    "NONE": GuildExplicitContentFilterLevel.DISABLED,
    "MEMBERS_WITHOUT_ROLES": GuildExplicitContentFilterLevel.MEMBERS_WITHOUT_ROLES,
    "ALL_MEMBERS": GuildExplicitContentFilterLevel.ALL_MEMBERS,
    "ALL": GuildExplicitContentFilterLevel.ALL_MEMBERS,
}

_EVENT_TYPE_MAP: dict[str, ScheduledEventType] = {
    "stage": ScheduledEventType.STAGE_INSTANCE,
    "stage_instance": ScheduledEventType.STAGE_INSTANCE,
    "voice": ScheduledEventType.VOICE,
    "external": ScheduledEventType.EXTERNAL,
}

_EVENT_STATUS_MAP: dict[str, ScheduledEventStatus] = {
    "scheduled": ScheduledEventStatus.SCHEDULED,
    "active": ScheduledEventStatus.ACTIVE,
    "completed": ScheduledEventStatus.COMPLETED,
    "cancelled": ScheduledEventStatus.CANCELED,
    "canceled": ScheduledEventStatus.CANCELED,
}


def _parse_verification_level(value: str | int | None) -> serde.UnsetOr[GuildVerificationLevel]:
    if value is None:
        return msgspec.UNSET
    if isinstance(value, bool):
        msg = f"Invalid verification_level {value!r}."
        raise ValueError(msg)
    if isinstance(value, int):
        return GuildVerificationLevel(value)
    cleaned = value.strip().upper()
    if not cleaned:
        return msgspec.UNSET
    if cleaned.isdigit():
        return GuildVerificationLevel(int(cleaned))
    if cleaned in _VERIFICATION_LEVEL_ALIASES:
        return _VERIFICATION_LEVEL_ALIASES[cleaned]
    valid = ", ".join(sorted(_VERIFICATION_LEVEL_ALIASES))
    msg = f"Invalid verification_level {value!r}; expected one of: {valid}."
    raise ValueError(msg)


def _parse_notifications_level(value: str | int | None) -> serde.UnsetOr[GuildMessageNotificationsLevel]:
    if value is None:
        return msgspec.UNSET
    if isinstance(value, bool):
        msg = f"Invalid default_message_notifications {value!r}."
        raise ValueError(msg)
    if isinstance(value, int):
        return GuildMessageNotificationsLevel(value)
    cleaned = value.strip().upper()
    if not cleaned:
        return msgspec.UNSET
    if cleaned.isdigit():
        return GuildMessageNotificationsLevel(int(cleaned))
    if cleaned in _NOTIFICATIONS_ALIASES:
        return _NOTIFICATIONS_ALIASES[cleaned]
    msg = f"Invalid default_message_notifications {value!r}; expected 'all_messages' or 'only_mentions'."
    raise ValueError(msg)


def _parse_explicit_content_filter(value: str | int | None) -> serde.UnsetOr[GuildExplicitContentFilterLevel]:
    if value is None:
        return msgspec.UNSET
    if isinstance(value, bool):
        msg = f"Invalid explicit_content_filter {value!r}."
        raise ValueError(msg)
    if isinstance(value, int):
        return GuildExplicitContentFilterLevel(value)
    cleaned = value.strip().upper()
    if not cleaned:
        return msgspec.UNSET
    if cleaned.isdigit():
        return GuildExplicitContentFilterLevel(int(cleaned))
    if cleaned in _EXPLICIT_FILTER_ALIASES:
        return _EXPLICIT_FILTER_ALIASES[cleaned]
    msg = f"Invalid explicit_content_filter {value!r}; expected 'disabled', 'members_without_roles', or 'all_members'."
    raise ValueError(msg)


def _parse_nullable_channel_snowflake(value: str | None) -> serde.UnsetNoneOr[Snowflake]:
    if value is None:
        return msgspec.UNSET
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in ("none", "null"):
        return None
    return parse_snowflake(cleaned)


def _parse_iso_datetime(value: str, *, field_name: str) -> datetime.datetime:
    cleaned = value.strip()
    if not cleaned:
        msg = f"'{field_name}' cannot be empty."
        raise ValueError(msg)
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.UTC)
    return dt


def _clean_invite_code(raw: str) -> str:
    cleaned = raw.strip()
    for prefix in ("https://discord.gg/", "http://discord.gg/", "discord.gg/", "https://discord.com/invite/"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    cleaned = cleaned.strip("/")
    if not cleaned:
        msg = "Invite code cannot be empty."
        raise ValueError(msg)
    return cleaned


async def _collect_async_items(source: Any, *, limit: int) -> list[Any]:
    if hasattr(source, "limit") and callable(source.limit):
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
            if len(out) >= limit:
                break
        return out
    if inspect.isawaitable(source):
        resolved = await source
        return list(resolved)[:limit]
    return list(source)[:limit]


def _build_onboarding_prompts(
    specs: Sequence[Mapping[str, Any]],
) -> list[special_endpoints_api.GuildOnboardingPromptBuilder]:
    builders: list[special_endpoints_api.GuildOnboardingPromptBuilder] = []
    for raw_prompt in specs:
        title_raw = raw_prompt.get("title")
        if title_raw is None or not str(title_raw).strip():
            msg = "Each onboarding prompt requires a non-empty 'title'."
            raise ValueError(msg)
        title = str(title_raw).strip()
        single_select = bool(raw_prompt.get("single_select", False))
        required = bool(raw_prompt.get("required", False))
        in_onboarding = bool(raw_prompt.get("in_onboarding", True))

        raw_options = raw_prompt.get("options")
        if not isinstance(raw_options, Sequence) or isinstance(raw_options, (str, bytes)) or not raw_options:
            msg = f"Onboarding prompt {title!r} requires a non-empty 'options' list."
            raise ValueError(msg)
        typed_options = cast("Sequence[Any]", raw_options)

        option_builders: list[special_endpoints_api.GuildOnboardingPromptOptionBuilder] = []
        for raw_opt in typed_options:
            if not isinstance(raw_opt, Mapping):
                msg = f"Onboarding prompt option must be a mapping, got {raw_opt!r}."
                raise ValueError(msg)
            opt_map = cast("Mapping[str, Any]", raw_opt)
            opt_title_raw = opt_map.get("title")
            if opt_title_raw is None or not str(opt_title_raw).strip():
                msg = f"Onboarding prompt {title!r} has an option missing 'title'."
                raise ValueError(msg)

            opt_roles_raw = opt_map.get("role_ids")
            opt_roles: list[Snowflake] = (
                [parse_snowflake(r) for r in cast("Sequence[str | int]", opt_roles_raw)]
                if isinstance(opt_roles_raw, Sequence) and not isinstance(opt_roles_raw, (str, bytes))
                else []
            )
            opt_channels_raw = opt_map.get("channel_ids")
            opt_channels: list[Snowflake] = (
                [parse_snowflake(c) for c in cast("Sequence[str | int]", opt_channels_raw)]
                if isinstance(opt_channels_raw, Sequence) and not isinstance(opt_channels_raw, (str, bytes))
                else []
            )
            if not opt_roles and not opt_channels:
                msg = f"Onboarding option {str(opt_title_raw)!r} must assign at least one role_id or channel_id."
                raise ValueError(msg)

            desc_raw = opt_map.get("description")
            desc_arg: serde.UnsetOr[str] = str(desc_raw) if desc_raw is not None else msgspec.UNSET
            emoji_raw = opt_map.get("emoji")
            emoji_arg: serde.UnsetOr[Emoji | str] = (
                parse_emoji_input(str(emoji_raw)) if emoji_raw is not None and str(emoji_raw).strip() else msgspec.UNSET
            )

            option_builders.append(
                special_endpoints_impl.GuildOnboardingPromptOptionBuilder(
                    title=str(opt_title_raw).strip(),
                    role_ids=opt_roles,
                    channel_ids=opt_channels,
                    description=desc_arg,
                    emoji=emoji_arg,
                )
            )

        prompt_builder = special_endpoints_impl.GuildOnboardingPromptBuilder(
            title=title,
            single_select=single_select,
            required=required,
            in_onboarding=in_onboarding,
            options=option_builders,
        )
        raw_id = raw_prompt.get("id")
        if raw_id is not None and str(raw_id).strip():
            prompt_builder.set_id(parse_snowflake(raw_id))
        builders.append(prompt_builder)

    return builders


def register_guild_admin_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 16 guild administration, asset, webhook, invite, event, stage, and onboarding tools."""

    @register_tool(server, idempotent=True)
    async def edit_guild(
        guild_id: str,
        name: str | None = None,
        description: str | None = None,
        verification_level: str | int | None = None,
        default_message_notifications: str | int | None = None,
        explicit_content_filter: str | int | None = None,
        afk_channel_id: str | None = None,
        afk_timeout_seconds: int | None = None,
        system_channel_id: str | None = None,
        rules_channel_id: str | None = None,
        public_updates_channel_id: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Update Discord server settings, verification/moderation levels, AFK settings, and special channels."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        updated = await engine.rest.edit_guild(
            gid,
            name=name if name is not None else msgspec.UNSET,
            description=description if description is not None else msgspec.UNSET,
            verification_level=_parse_verification_level(verification_level),
            default_message_notifications=_parse_notifications_level(default_message_notifications),
            explicit_content_filter_level=_parse_explicit_content_filter(explicit_content_filter),
            afk_channel=_parse_nullable_channel_snowflake(afk_channel_id),
            afk_timeout=afk_timeout_seconds if afk_timeout_seconds is not None else msgspec.UNSET,
            system_channel=_parse_nullable_channel_snowflake(system_channel_id),
            rules_channel=_parse_nullable_channel_snowflake(rules_channel_id),
            public_updates_channel=_parse_nullable_channel_snowflake(public_updates_channel_id),
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return serialize_guild(updated)

    @register_tool(server, read_only=False)
    async def create_role(
        guild_id: str,
        name: str | None = None,
        permissions: list[str] | str | int | None = None,
        color: str | int | None = None,
        hoist: bool = False,
        mentionable: bool = False,
        unicode_emoji: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create a new role in a Discord guild with optional permissions, hex/RGB color, and hoist/mentionable flags."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        parsed_color = parse_color(color)
        role = await engine.rest.create_role(
            gid,
            name=name if name is not None else msgspec.UNSET,
            permissions=(parse_permissions_list(permissions) if permissions is not None else msgspec.UNSET),
            color=parsed_color if parsed_color is not None else msgspec.UNSET,
            hoist=hoist,
            mentionable=mentionable,
            unicode_emoji=unicode_emoji if unicode_emoji is not None else msgspec.UNSET,
            reason=reason if reason is not None else msgspec.UNSET,
        )
        return serialize_role(role)

    @register_tool(server, idempotent=True)
    async def edit_role(
        guild_id: str,
        role_id: str,
        name: str | None = None,
        permissions: list[str] | str | int | None = None,
        color: str | int | None = None,
        hoist: bool | None = None,
        mentionable: bool | None = None,
        position: int | None = None,
        unicode_emoji: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Modify an existing guild role's attributes, permissions, color, and optional hierarchy position."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        rid = parse_snowflake(role_id)
        engine.require_guild_allowed(gid)

        parsed_color = parse_color(color)
        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET
        emoji_arg: serde.UnsetNoneOr[str] = (
            (None if unicode_emoji == "" else unicode_emoji) if unicode_emoji is not None else msgspec.UNSET
        )

        role = await engine.rest.edit_role(
            gid,
            rid,
            name=name if name is not None else msgspec.UNSET,
            permissions=(parse_permissions_list(permissions) if permissions is not None else msgspec.UNSET),
            color=parsed_color if parsed_color is not None else msgspec.UNSET,
            hoist=hoist if hoist is not None else msgspec.UNSET,
            mentionable=mentionable if mentionable is not None else msgspec.UNSET,
            unicode_emoji=emoji_arg,
            reason=reason_arg,
        )

        serialized = serialize_role(role)
        if position is not None:
            await engine.rest.reposition_roles(gid, {int(position): rid}, reason=reason_arg)
            serialized["position"] = int(position)
        return serialized

    @register_tool(server, destructive=True)
    async def delete_role(guild_id: str, role_id: str, reason: str | None = None) -> dict[str, Any]:
        """Permanently delete a role from a Discord guild."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        rid = parse_snowflake(role_id)
        engine.require_guild_allowed(gid)

        await engine.rest.delete_role(gid, rid, reason=reason if reason is not None else msgspec.UNSET)
        return {"deleted": True, "guild_id": str(int(gid)), "role_id": str(int(rid))}

    @register_tool(server, idempotent=True)
    async def update_member_roles(
        guild_id: str,
        user_id: str,
        add_role_ids: list[str] | None = None,
        remove_role_ids: list[str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Add and/or remove specific roles on a guild member and return their updated role list."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        uid = parse_snowflake(user_id)
        engine.require_guild_allowed(gid)

        to_add = list(dict.fromkeys(parse_snowflake(r) for r in (add_role_ids or [])))
        to_remove = list(dict.fromkeys(parse_snowflake(r) for r in (remove_role_ids or [])))
        if not to_add and not to_remove:
            msg = "Provide at least one role ID in 'add_role_ids' or 'remove_role_ids'."
            raise ValueError(msg)

        overlap = {int(r) for r in to_add} & {int(r) for r in to_remove}
        if overlap:
            overlap_str = ", ".join(str(r) for r in sorted(overlap))
            msg = f"Cannot add and remove the same role ID(s) in one call: {overlap_str}."
            raise ValueError(msg)

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET
        for rid in to_add:
            await engine.rest.add_role_to_member(gid, uid, rid, reason=reason_arg)
        for rid in to_remove:
            await engine.rest.remove_role_from_member(gid, uid, rid, reason=reason_arg)

        member = await engine.rest.fetch_member(gid, uid)
        return {
            "guild_id": str(int(gid)),
            "user_id": str(int(uid)),
            "added_role_ids": [str(int(r)) for r in to_add],
            "removed_role_ids": [str(int(r)) for r in to_remove],
            "role_ids": [str(int(r)) for r in member.role_ids],
            "member": serialize_member(member),
        }

    @register_tool(server)
    async def manage_custom_emoji(
        guild_id: str,
        action: Literal["create", "edit", "delete"],
        emoji_id: str | None = None,
        name: str | None = None,
        image: dict[str, Any] | str | None = None,
        role_ids: list[str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create, edit, or delete a custom emoji in a Discord guild."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET
        roles_arg: serde.UnsetOr[list[Snowflake]] = (
            [parse_snowflake(r) for r in role_ids] if role_ids is not None else msgspec.UNSET
        )

        if action == "create":
            if name is None or not name.strip():
                msg = "'name' is required when creating a custom emoji."
                raise ValueError(msg)
            if image is None:
                msg = "'image' (file path, URL, or base64 attachment dict) is required when creating a custom emoji."
                raise ValueError(msg)
            created = await engine.rest.create_emoji(
                gid, name.strip(), build_attachment(image), roles=roles_arg, reason=reason_arg
            )
            return {"action": "create", "emoji": serialize_emoji(created)}

        if action == "edit":
            eid = parse_optional_snowflake(emoji_id)
            if eid is None:
                msg = "'emoji_id' is required when editing a custom emoji."
                raise ValueError(msg)
            edited = await engine.rest.edit_emoji(
                gid,
                eid,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                roles=roles_arg,
                reason=reason_arg,
            )
            return {"action": "edit", "emoji": serialize_emoji(edited)}

        if action == "delete":
            eid = parse_optional_snowflake(emoji_id)
            if eid is None:
                msg = "'emoji_id' is required when deleting a custom emoji."
                raise ValueError(msg)
            await engine.rest.delete_emoji(gid, eid, reason=reason_arg)
            return {"action": "delete", "deleted": True, "guild_id": str(int(gid)), "emoji_id": str(int(eid))}

        msg = f"Unsupported custom emoji action {action!r}; expected 'create', 'edit', or 'delete'."
        raise ValueError(msg)

    @register_tool(server)
    async def manage_guild_sticker(
        guild_id: str,
        action: Literal["create", "edit", "delete"],
        sticker_id: str | None = None,
        name: str | None = None,
        tag: str | None = None,
        description: str | None = None,
        image: dict[str, Any] | str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create, edit, or delete a custom guild sticker."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        if action == "create":
            if name is None or not name.strip():
                msg = "'name' is required when creating a guild sticker."
                raise ValueError(msg)
            if tag is None or not tag.strip():
                msg = "'tag' (related autocomplete/Unicode emoji tag) is required when creating a guild sticker."
                raise ValueError(msg)
            if image is None:
                msg = "'image' (PNG/APNG/GIF/Lottie file or attachment dict) is required when creating a sticker."
                raise ValueError(msg)
            created = await engine.rest.create_sticker(
                gid,
                name.strip(),
                tag.strip(),
                build_attachment(image),
                description=description if description is not None else msgspec.UNSET,
                reason=reason_arg,
            )
            return {"action": "create", "sticker": serialize_sticker(created)}

        if action == "edit":
            sid = parse_optional_snowflake(sticker_id)
            if sid is None:
                msg = "'sticker_id' is required when editing a guild sticker."
                raise ValueError(msg)
            edited = await engine.rest.edit_sticker(
                gid,
                sid,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                tag=tag.strip() if tag is not None and tag.strip() else msgspec.UNSET,
                description=description if description is not None else msgspec.UNSET,
                reason=reason_arg,
            )
            return {"action": "edit", "sticker": serialize_sticker(edited)}

        if action == "delete":
            sid = parse_optional_snowflake(sticker_id)
            if sid is None:
                msg = "'sticker_id' is required when deleting a guild sticker."
                raise ValueError(msg)
            await engine.rest.delete_sticker(gid, sid, reason=reason_arg)
            return {"action": "delete", "deleted": True, "guild_id": str(int(gid)), "sticker_id": str(int(sid))}

        msg = f"Unsupported guild sticker action {action!r}; expected 'create', 'edit', or 'delete'."
        raise ValueError(msg)

    @register_tool(server)
    async def manage_soundboard(
        action: Literal["create", "edit", "delete", "send"],
        guild_id: str | None = None,
        sound_id: str | None = None,
        channel_id: str | None = None,
        source_guild_id: str | None = None,
        name: str | None = None,
        sound_file: dict[str, Any] | str | None = None,
        volume: float | None = None,
        emoji: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create, edit, delete, or play a Discord soundboard sound in a voice/stage channel."""
        engine = get_engine()
        engine.require_write()

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET
        if volume is not None and not (0.0 <= float(volume) <= 1.0):
            msg = f"'volume' must be between 0.0 and 1.0, got {volume}."
            raise ValueError(msg)

        if action == "send":
            cid = parse_optional_snowflake(channel_id)
            if cid is None:
                msg = "'channel_id' is required when action='send'."
                raise ValueError(msg)
            sid = parse_optional_snowflake(sound_id)
            if sid is None:
                msg = "'sound_id' is required when action='send'."
                raise ValueError(msg)
            if guild_id is not None and guild_id.strip():
                engine.require_guild_allowed(parse_snowflake(guild_id))
            await engine.ensure_channel_access(cid)

            src_gid = parse_optional_snowflake(source_guild_id)
            if src_gid is not None:
                engine.require_guild_allowed(src_gid)
            await engine.rest.send_soundboard_sound(
                cid, sid, source_guild=src_gid if src_gid is not None else msgspec.UNSET
            )
            return {
                "action": "send",
                "sent": True,
                "channel_id": str(int(cid)),
                "sound_id": str(int(sid)),
                "source_guild_id": str(int(src_gid)) if src_gid is not None else None,
            }

        gid = parse_optional_snowflake(guild_id)
        if gid is None:
            msg = f"'guild_id' is required when action={action!r}."
            raise ValueError(msg)
        engine.require_guild_allowed(gid)

        if action == "create":
            if name is None or not name.strip():
                msg = "'name' is required when creating a soundboard sound."
                raise ValueError(msg)
            if sound_file is None:
                msg = "'sound_file' is required when creating a soundboard sound."
                raise ValueError(msg)
            create_emoji_arg: serde.UnsetOr[str | Emoji | Snowflake] = (
                parse_emoji_input(emoji) if emoji is not None and emoji.strip() else msgspec.UNSET
            )
            created = await engine.rest.create_soundboard_sound(
                gid,
                name.strip(),
                build_attachment(sound_file),
                volume=float(volume) if volume is not None else msgspec.UNSET,
                emoji=create_emoji_arg,
                reason=reason_arg,
            )
            return {"action": "create", "sound": serialize_soundboard_sound(created)}

        if action == "edit":
            sid = parse_optional_snowflake(sound_id)
            if sid is None:
                msg = "'sound_id' is required when editing a soundboard sound."
                raise ValueError(msg)
            edit_emoji_arg: serde.UnsetNoneOr[str | Emoji | Snowflake]
            if emoji is None:
                edit_emoji_arg = msgspec.UNSET
            elif not emoji.strip():
                edit_emoji_arg = None
            else:
                edit_emoji_arg = parse_emoji_input(emoji)

            edited = await engine.rest.edit_soundboard_sound(
                gid,
                sid,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                volume=float(volume) if volume is not None else msgspec.UNSET,
                emoji=edit_emoji_arg,
                reason=reason_arg,
            )
            return {"action": "edit", "sound": serialize_soundboard_sound(edited)}

        if action == "delete":
            sid = parse_optional_snowflake(sound_id)
            if sid is None:
                msg = "'sound_id' is required when deleting a soundboard sound."
                raise ValueError(msg)
            await engine.rest.delete_soundboard_sound(gid, sid, reason=reason_arg)
            return {"action": "delete", "deleted": True, "guild_id": str(int(gid)), "sound_id": str(int(sid))}

        msg = f"Unsupported soundboard action {action!r}; expected 'create', 'edit', 'delete', or 'send'."
        raise ValueError(msg)

    @register_tool(server, read_only=True)
    async def list_webhooks(guild_id: str | None = None, channel_id: str | None = None) -> dict[str, Any]:
        """List webhooks configured for a Discord channel or entire guild."""
        engine = get_engine()
        cid = parse_optional_snowflake(channel_id)
        gid = parse_optional_snowflake(guild_id)

        if cid is not None:
            resolved_gid = await engine.ensure_channel_access(cid)
            webhooks = await engine.rest.fetch_channel_webhooks(cid)
            serialized = [serialize_webhook(w) for w in webhooks]
            return {
                "channel_id": str(int(cid)),
                "guild_id": str(resolved_gid) if resolved_gid is not None else None,
                "count": len(serialized),
                "webhooks": serialized,
            }

        if gid is not None:
            engine.require_guild_allowed(gid)
            webhooks = await engine.rest.fetch_guild_webhooks(gid)
            serialized = [serialize_webhook(w) for w in webhooks]
            return {"guild_id": str(int(gid)), "count": len(serialized), "webhooks": serialized}

        msg = "Specify either 'guild_id' or 'channel_id' to list webhooks."
        raise ValueError(msg)

    @register_tool(server)
    async def manage_webhook(
        action: Literal["get", "create", "edit", "delete"],
        webhook_id: str | None = None,
        channel_id: str | None = None,
        name: str | None = None,
        avatar: dict[str, Any] | str | None = None,
        webhook_token: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Fetch, create, edit, or delete a Discord webhook (`action='get'` is permitted in read-only mode)."""
        engine = get_engine()
        token_arg: serde.UnsetOr[str] = (
            webhook_token.strip() if webhook_token is not None and webhook_token.strip() else msgspec.UNSET
        )
        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        if action == "get":
            wid = parse_optional_snowflake(webhook_id)
            if wid is None:
                msg = "'webhook_id' is required when action='get'."
                raise ValueError(msg)
            wh = await engine.rest.fetch_webhook(wid, token=token_arg)
            wh_gid = getattr(wh, "guild_id", None)
            if wh_gid is not None or engine.config.allowed_guild_ids is not None:
                engine.require_guild_allowed(wh_gid)
            return {"action": "get", "webhook": serialize_webhook(wh)}

        engine.require_write()

        if action == "create":
            cid = parse_optional_snowflake(channel_id)
            if cid is None:
                msg = "'channel_id' is required when creating a webhook."
                raise ValueError(msg)
            if name is None or not name.strip():
                msg = "'name' is required when creating a webhook."
                raise ValueError(msg)
            await engine.ensure_channel_access(cid)
            created = await engine.rest.create_webhook(
                cid,
                name.strip(),
                avatar=build_attachment(avatar) if avatar is not None else msgspec.UNSET,
                reason=reason_arg,
            )
            return {"action": "create", "webhook": serialize_webhook(created)}

        wid = parse_optional_snowflake(webhook_id)
        if wid is None:
            msg = f"'webhook_id' is required when action={action!r}."
            raise ValueError(msg)

        if engine.config.allowed_guild_ids is not None:
            existing = await engine.rest.fetch_webhook(wid, token=token_arg)
            engine.require_guild_allowed(getattr(existing, "guild_id", None))

        if action == "edit":
            new_cid = parse_optional_snowflake(channel_id)
            if new_cid is not None:
                await engine.ensure_channel_access(new_cid)
            edited = await engine.rest.edit_webhook(
                wid,
                token=msgspec.UNSET if new_cid is not None else token_arg,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                avatar=build_attachment(avatar) if avatar is not None else msgspec.UNSET,
                channel=new_cid if new_cid is not None else msgspec.UNSET,
                reason=reason_arg,
            )
            edited_gid = getattr(edited, "guild_id", None)
            if edited_gid is not None:
                engine.require_guild_allowed(edited_gid)
            return {"action": "edit", "webhook": serialize_webhook(edited)}

        if action == "delete":
            await engine.rest.delete_webhook(wid, token=token_arg, reason=reason_arg)
            return {"action": "delete", "deleted": True, "webhook_id": str(int(wid))}

        msg = f"Unsupported webhook action {action!r}; expected 'get', 'create', 'edit', or 'delete'."
        raise ValueError(msg)

    @register_tool(server)
    async def execute_webhook(
        webhook_id: str,
        webhook_token: str,
        content: str | None = None,
        username: str | None = None,
        avatar_url: str | None = None,
        thread_id: str | None = None,
        embeds: list[dict[str, Any]] | None = None,
        components: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any] | str] | None = None,
        poll: dict[str, Any] | None = None,
        tts: bool = False,
        silent: bool = False,
        suppress_embeds: bool = False,
        allow_everyone: bool = False,
        allow_user_mentions: bool | list[str] | None = None,
        allow_role_mentions: bool | list[str] = False,
    ) -> dict[str, Any]:
        """Execute an incoming Discord webhook with custom persona, embeds, Components V2, polls, attachments, and safe mentions."""
        engine = get_engine()
        engine.require_write()

        wid = parse_snowflake(webhook_id)
        token_clean = webhook_token.strip()
        if not token_clean:
            msg = "'webhook_token' cannot be empty."
            raise ValueError(msg)

        tid = parse_optional_snowflake(thread_id)
        resolved_gid: int | None = None
        if tid is not None:
            resolved_gid = await engine.ensure_channel_access(tid)
        if engine.config.allowed_guild_ids is not None:
            wh = await engine.rest.fetch_webhook(wid, token=token_clean)
            wh_gid = getattr(wh, "guild_id", None)
            engine.require_guild_allowed(wh_gid)
            if resolved_gid is None and wh_gid is not None:
                resolved_gid = int(wh_gid)

        has_content = content is not None and bool(content.strip())
        if not (has_content or embeds or components or attachments or poll is not None):
            msg = "Webhook execution requires at least one of 'content', 'embeds', 'components', 'attachments', or 'poll'."
            raise ValueError(msg)

        built_embeds = [build_embed(e) for e in embeds] if embeds else msgspec.UNSET
        built_components = build_components(components) if components else msgspec.UNSET
        has_v2 = isinstance(built_components, list) and any(
            comp.type in COMPONENT_V2_TYPES for comp in built_components
        )
        if has_v2 and (content is not None or embeds):
            msg = (
                "Discord Components V2 webhook messages cannot include top-level 'content' or 'embeds'. "
                "Place text inside a 'text_display' or 'container' component."
            )
            raise ValueError(msg)

        msg_flags = MessageFlag.NONE
        if silent:
            msg_flags |= MessageFlag.SUPPRESS_NOTIFICATIONS
        if suppress_embeds:
            msg_flags |= MessageFlag.SUPPRESS_EMBEDS
        if has_v2:
            msg_flags |= MessageFlag.IS_COMPONENTS_V2
        flags_arg: serde.UnsetOr[MessageFlag] = msg_flags if msg_flags != MessageFlag.NONE else msgspec.UNSET

        allow_users_val: bool | list[str] = (
            engine.config.default_allow_user_mentions if allow_user_mentions is None else allow_user_mentions
        )
        mention_kwargs = build_safe_mentions(
            allow_everyone=allow_everyone, allow_users=allow_users_val, allow_roles=allow_role_mentions
        )

        message = await engine.rest.execute_webhook(
            wid,
            token_clean,
            content=content if content is not None else msgspec.UNSET,
            thread=tid if tid is not None else msgspec.UNSET,
            username=username if username is not None else msgspec.UNSET,
            avatar_url=avatar_url if avatar_url is not None else msgspec.UNSET,
            embeds=built_embeds,
            components=built_components,
            attachments=[build_attachment(a) for a in attachments] if attachments else msgspec.UNSET,
            poll=build_poll(poll) if poll is not None else msgspec.UNSET,
            tts=tts or msgspec.UNSET,
            flags=flags_arg,
            mentions_everyone=mention_kwargs["mentions_everyone"],
            user_mentions=mention_kwargs["user_mentions"],
            role_mentions=mention_kwargs["role_mentions"],
        )
        if engine.config.auto_index_rest and engine.store.is_open:
            msg_gid = int(message.guild_id) if message.guild_id is not None else resolved_gid
            if msg_gid is None and engine.cache is not None:
                ch_cached = engine.cache.get_guild_channel(message.channel_id) or engine.cache.get_thread(
                    message.channel_id
                )
                if ch_cached is not None:
                    msg_gid = int(ch_cached.guild_id)
            if msg_gid is None:
                ch_meta = await engine.store.get_channel_meta(int(message.channel_id))
                if ch_meta is not None:
                    msg_gid = ch_meta.guild_id
            await engine.store.upsert_message(message_to_stored(message, guild_id_override=msg_gid))
        return serialize_discord_message(message)

    @register_tool(server, read_only=True)
    async def list_invites(
        guild_id: str | None = None, channel_id: str | None = None, invite_code: str | None = None
    ) -> dict[str, Any]:
        """Inspect a specific invite code or list active invites for a channel or guild."""
        engine = get_engine()

        if invite_code is not None and invite_code.strip():
            code = _clean_invite_code(invite_code)
            inv = await engine.rest.fetch_invite(code, with_counts=True)
            if inv.guild_id is not None or engine.config.allowed_guild_ids is not None:
                engine.require_guild_allowed(inv.guild_id)
            return {"invite": serialize_invite(inv)}

        cid = parse_optional_snowflake(channel_id)
        if cid is not None:
            resolved_gid = await engine.ensure_channel_access(cid)
            ch_invites = await engine.rest.fetch_channel_invites(cid)
            serialized = [serialize_invite(i) for i in ch_invites]
            return {
                "channel_id": str(int(cid)),
                "guild_id": str(resolved_gid) if resolved_gid is not None else None,
                "count": len(serialized),
                "invites": serialized,
            }

        gid = parse_optional_snowflake(guild_id)
        if gid is not None:
            engine.require_guild_allowed(gid)
            g_invites = await engine.rest.fetch_guild_invites(gid)
            serialized = [serialize_invite(i) for i in g_invites]
            return {"guild_id": str(int(gid)), "count": len(serialized), "invites": serialized}

        msg = "Specify one of 'guild_id', 'channel_id', or 'invite_code'."
        raise ValueError(msg)

    @register_tool(server)
    async def manage_invite(
        action: Literal["create", "delete"],
        channel_id: str | None = None,
        invite_code: str | None = None,
        max_age_seconds: int = 86400,
        max_uses: int = 0,
        temporary: bool = False,
        unique: bool = False,
        target_user_id: str | None = None,
        target_user_ids: list[str] | None = None,
        role_ids: list[str] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create a channel invite (supporting target users and auto-assigned roles) or delete an existing invite."""
        engine = get_engine()
        engine.require_write()

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        if action == "create":
            cid = parse_optional_snowflake(channel_id)
            if cid is None:
                msg = "'channel_id' is required when creating an invite."
                raise ValueError(msg)
            await engine.ensure_channel_access(cid)

            t_user = parse_optional_snowflake(target_user_id)
            t_users_arg: serde.UnsetOr[list[Snowflake]] = (
                [parse_snowflake(u) for u in target_user_ids] if target_user_ids is not None else msgspec.UNSET
            )
            roles_arg: serde.UnsetOr[list[Snowflake]] = (
                [parse_snowflake(r) for r in role_ids] if role_ids is not None else msgspec.UNSET
            )

            created = await engine.rest.create_invite(
                cid,
                max_age=int(max_age_seconds),
                max_uses=int(max_uses),
                temporary=temporary,
                unique=unique,
                target_type=TargetType.STREAM if t_user is not None else msgspec.UNSET,
                target_user=t_user if t_user is not None else msgspec.UNSET,
                target_users=t_users_arg,
                role_ids=roles_arg,
                reason=reason_arg,
            )
            return {"action": "create", "invite": serialize_invite(created)}

        if action == "delete":
            if invite_code is None or not invite_code.strip():
                msg = "'invite_code' is required when deleting an invite."
                raise ValueError(msg)
            code = _clean_invite_code(invite_code)
            if engine.config.allowed_guild_ids is not None:
                existing = await engine.rest.fetch_invite(code, with_counts=False)
                engine.require_guild_allowed(existing.guild_id)
            deleted = await engine.rest.delete_invite(code, reason=reason_arg)
            return {"action": "delete", "deleted": True, "invite": serialize_invite(deleted)}

        msg = f"Unsupported invite action {action!r}; expected 'create' or 'delete'."
        raise ValueError(msg)

    @register_tool(server, read_only=True)
    async def list_scheduled_events(
        guild_id: str,
        event_id: str | None = None,
        with_user_count: bool = True,
        include_subscribers: bool = False,
        subscribers_limit: int = 100,
    ) -> dict[str, Any]:
        """List scheduled events in a guild (or inspect one event) with optional subscriber lists."""
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        clamped_sub_limit = max(1, min(1000, int(subscribers_limit)))

        async def _format_event(ev: Any) -> dict[str, Any]:
            entry = serialize_scheduled_event(ev)
            if not with_user_count:
                entry.pop("user_count", None)
            if include_subscribers:
                sub_items = await _collect_async_items(
                    engine.rest.fetch_scheduled_event_users(gid, ev.id), limit=clamped_sub_limit
                )
                entry["subscribers"] = [
                    serialize_member(su.member) if su.member is not None else serialize_user(su.user)
                    for su in sub_items
                ]
            return entry

        eid = parse_optional_snowflake(event_id)
        if eid is not None:
            single = await engine.rest.fetch_scheduled_event(gid, eid)
            return {"guild_id": str(int(gid)), "event": await _format_event(single)}

        events = await engine.rest.fetch_scheduled_events(gid)
        formatted = [await _format_event(ev) for ev in events]
        return {"guild_id": str(int(gid)), "count": len(formatted), "events": formatted}

    @register_tool(server)
    async def manage_scheduled_event(
        guild_id: str,
        action: Literal["create", "edit", "delete"],
        event_id: str | None = None,
        event_type: Literal["stage", "voice", "external"] | None = None,
        name: str | None = None,
        description: str | None = None,
        start_time_iso: str | None = None,
        end_time_iso: str | None = None,
        channel_id: str | None = None,
        location: str | None = None,
        status: Literal["scheduled", "active", "completed", "cancelled"] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Create, edit, or delete a guild scheduled event (stage, voice, or external)."""
        engine = get_engine()
        engine.require_write()
        gid = parse_snowflake(guild_id)
        engine.require_guild_allowed(gid)

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        if action == "create":
            if event_type is None:
                msg = "'event_type' ('stage', 'voice', or 'external') is required when creating a scheduled event."
                raise ValueError(msg)
            if name is None or not name.strip():
                msg = "'name' is required when creating a scheduled event."
                raise ValueError(msg)
            if start_time_iso is None or not start_time_iso.strip():
                msg = "'start_time_iso' (ISO8601 timestamp) is required when creating a scheduled event."
                raise ValueError(msg)

            start_dt = _parse_iso_datetime(start_time_iso, field_name="start_time_iso")
            end_dt = (
                _parse_iso_datetime(end_time_iso, field_name="end_time_iso")
                if end_time_iso is not None and end_time_iso.strip()
                else None
            )
            desc_arg: serde.UnsetOr[str] = description if description is not None else msgspec.UNSET

            if event_type == "external":
                if location is None or not location.strip():
                    msg = "'location' is required when creating an 'external' scheduled event."
                    raise ValueError(msg)
                if end_dt is None:
                    msg = "'end_time_iso' is required when creating an 'external' scheduled event."
                    raise ValueError(msg)
                created_ext = await engine.rest.create_external_event(
                    gid, name.strip(), location.strip(), start_dt, end_dt, description=desc_arg, reason=reason_arg
                )
                return {"action": "create", "event": serialize_scheduled_event(created_ext)}

            cid = parse_optional_snowflake(channel_id)
            if cid is None:
                msg = f"'channel_id' is required when creating a {event_type!r} scheduled event."
                raise ValueError(msg)
            end_arg: serde.UnsetOr[datetime.datetime] = end_dt if end_dt is not None else msgspec.UNSET
            if event_type == "stage":
                created_stage = await engine.rest.create_stage_event(
                    gid, cid, name.strip(), start_dt, description=desc_arg, end_time=end_arg, reason=reason_arg
                )
                return {"action": "create", "event": serialize_scheduled_event(created_stage)}
            if event_type == "voice":
                created_voice = await engine.rest.create_voice_event(
                    gid, cid, name.strip(), start_dt, description=desc_arg, end_time=end_arg, reason=reason_arg
                )
                return {"action": "create", "event": serialize_scheduled_event(created_voice)}

            msg = f"Unsupported event_type {event_type!r}; expected 'stage', 'voice', or 'external'."
            raise ValueError(msg)

        eid = parse_optional_snowflake(event_id)
        if eid is None:
            msg = f"'event_id' is required when action={action!r}."
            raise ValueError(msg)

        if action == "edit":
            entity_type_arg: serde.UnsetOr[ScheduledEventType] = (
                _EVENT_TYPE_MAP[event_type.lower()] if event_type is not None else msgspec.UNSET
            )
            status_arg: serde.UnsetOr[ScheduledEventStatus] = (
                _EVENT_STATUS_MAP[status.lower()] if status is not None else msgspec.UNSET
            )
            start_edit_arg: serde.UnsetOr[datetime.datetime] = (
                _parse_iso_datetime(start_time_iso, field_name="start_time_iso")
                if start_time_iso is not None and start_time_iso.strip()
                else msgspec.UNSET
            )
            end_edit_arg: serde.UnsetNoneOr[datetime.datetime] = (
                _parse_iso_datetime(end_time_iso, field_name="end_time_iso")
                if end_time_iso is not None and end_time_iso.strip()
                else msgspec.UNSET
            )
            channel_edit_arg: serde.UnsetNoneOr[Snowflake]
            if channel_id is not None:
                channel_edit_arg = _parse_nullable_channel_snowflake(channel_id)
            elif event_type == "external":
                channel_edit_arg = None
            else:
                channel_edit_arg = msgspec.UNSET

            edited = await engine.rest.edit_scheduled_event(
                gid,
                eid,
                channel=channel_edit_arg,
                description=description if description is not None else msgspec.UNSET,
                entity_type=entity_type_arg,
                location=location if location is not None else msgspec.UNSET,
                name=name.strip() if name is not None and name.strip() else msgspec.UNSET,
                start_time=start_edit_arg,
                end_time=end_edit_arg,
                status=status_arg,
                reason=reason_arg,
            )
            return {"action": "edit", "event": serialize_scheduled_event(edited)}

        if action == "delete":
            await engine.rest.delete_scheduled_event(gid, eid, reason=reason_arg)
            return {"action": "delete", "deleted": True, "guild_id": str(int(gid)), "event_id": str(int(eid))}

        msg = f"Unsupported scheduled event action {action!r}; expected 'create', 'edit', or 'delete'."
        raise ValueError(msg)

    @register_tool(server)
    async def manage_stage_and_onboarding(
        action: Literal["get_stage", "create_stage", "edit_stage", "delete_stage", "get_onboarding", "edit_onboarding"],
        channel_id: str | None = None,
        guild_id: str | None = None,
        topic: str | None = None,
        send_start_notification: bool = False,
        onboarding_enabled: bool | None = None,
        onboarding_mode: Literal["default", "advanced"] | None = None,
        default_channel_ids: list[str] | None = None,
        prompts: list[dict[str, Any]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Read or manage live Stage Instances and Guild Onboarding configuration (`get_*` actions work in read-only mode)."""
        engine = get_engine()
        if action not in ("get_stage", "get_onboarding"):
            engine.require_write()

        reason_arg: serde.UnsetOr[str] = reason if reason is not None else msgspec.UNSET

        if action in ("get_stage", "create_stage", "edit_stage", "delete_stage"):
            cid = parse_optional_snowflake(channel_id)
            if cid is None:
                msg = f"'channel_id' is required for action={action!r}."
                raise ValueError(msg)
            if guild_id is not None and guild_id.strip():
                engine.require_guild_allowed(parse_snowflake(guild_id))
            await engine.ensure_channel_access(cid)

            if action == "get_stage":
                stage = await engine.rest.fetch_stage_instance(cid)
                return {"action": "get_stage", "stage": serialize_stage_instance(stage)}

            if action == "create_stage":
                if topic is None or not topic.strip():
                    msg = "'topic' is required when creating a stage instance."
                    raise ValueError(msg)
                created_stage = await engine.rest.create_stage_instance(
                    cid,
                    topic=topic.strip(),
                    privacy_level=StageInstancePrivacyLevel.GUILD_ONLY,
                    send_start_notification=send_start_notification,
                    reason=reason_arg,
                )
                return {"action": "create_stage", "stage": serialize_stage_instance(created_stage)}

            if action == "edit_stage":
                edited_stage = await engine.rest.edit_stage_instance(
                    cid,
                    topic=topic.strip() if topic is not None and topic.strip() else msgspec.UNSET,
                    reason=reason_arg,
                )
                return {"action": "edit_stage", "stage": serialize_stage_instance(edited_stage)}

            await engine.rest.delete_stage_instance(cid, reason=reason_arg)
            return {"action": "delete_stage", "deleted": True, "channel_id": str(int(cid))}

        if action in ("get_onboarding", "edit_onboarding"):
            gid = parse_optional_snowflake(guild_id)
            if gid is None:
                msg = f"'guild_id' is required for action={action!r}."
                raise ValueError(msg)
            engine.require_guild_allowed(gid)

            if action == "get_onboarding":
                onboarding = await engine.rest.fetch_guild_onboarding(gid)
                return {"action": "get_onboarding", "onboarding": serialize_onboarding(onboarding)}

            mode_arg: serde.UnsetOr[GuildOnboardingMode]
            if onboarding_mode is None:
                mode_arg = msgspec.UNSET
            elif onboarding_mode == "default":
                mode_arg = GuildOnboardingMode.ONBOARDING_DEFAULT
            elif onboarding_mode == "advanced":
                mode_arg = GuildOnboardingMode.ONBOARDING_ADVANCED
            else:
                msg = f"Unsupported onboarding_mode {onboarding_mode!r}; expected 'default' or 'advanced'."
                raise ValueError(msg)

            default_cids_arg: serde.UnsetOr[list[Snowflake]] = (
                [parse_snowflake(c) for c in default_channel_ids] if default_channel_ids is not None else msgspec.UNSET
            )
            prompts_arg: serde.UnsetOr[list[special_endpoints_api.GuildOnboardingPromptBuilder]] = (
                _build_onboarding_prompts(prompts) if prompts is not None else msgspec.UNSET
            )

            updated_ob = await engine.rest.edit_guild_onboarding(
                gid,
                default_channel_ids=default_cids_arg,
                enabled=onboarding_enabled if onboarding_enabled is not None else msgspec.UNSET,
                mode=mode_arg,
                prompts=prompts_arg,
                reason=reason_arg,
            )
            return {"action": "edit_onboarding", "onboarding": serialize_onboarding(updated_ob)}

        msg = f"Unsupported action {action!r}."
        raise ValueError(msg)
