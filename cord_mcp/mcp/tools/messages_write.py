"""MCP write tools for Discord messages, Components V2, reactions, pins, polls, and forwarding."""

from typing import Any

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.components import COMPONENT_V2_TYPES
from cord_mcp.discord.emojis import CustomEmoji, Emoji
from cord_mcp.discord.errors import ForbiddenError, RateLimitTooLongError
from cord_mcp.discord.messages import Message, MessageFlag
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.mcp.common import EngineGetter, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import (
    build_attachment,
    build_components,
    build_embed,
    build_poll,
    build_safe_mentions,
    message_to_stored,
    parse_emoji_input,
    parse_optional_snowflake,
    parse_snowflake,
    reaction_emoji_key,
)
from cord_mcp.runtime.engine import CordMCPEngine
from cord_mcp.runtime.serializers import serialize_stored_message
from cord_mcp.store.models import StoredMessage

__all__ = ["register_messages_write_tools"]


def _emoji_store_key(emoji: Emoji | str) -> str:
    if isinstance(emoji, CustomEmoji):
        return reaction_emoji_key(emoji.name, emoji.id)
    return reaction_emoji_key(str(emoji), None)


def _token_label(engine: CordMCPEngine) -> str:
    return "OAuth2 bearer tokens" if engine.token_type == "bearer" else "User tokens"


async def _known_author_id(
    engine: CordMCPEngine, stored: StoredMessage | None, channel_id: Snowflake, message_id: Snowflake
) -> int | None:
    if stored is not None:
        return stored.author_id
    try:
        return int((await engine.rest.fetch_message(channel_id, message_id)).author.id)
    except ForbiddenError, RateLimitTooLongError:
        # Discord rejects foreign messages itself, so an unreadable author must not block a write it would allow.
        return None


async def _index_and_serialize(engine: CordMCPEngine, msg: Message, guild_id: int | None) -> dict[str, Any]:
    stored = message_to_stored(msg, guild_id_override=guild_id)
    if engine.config.auto_index_rest and engine.store.is_open:
        await engine.store.upsert_message(stored)
    return serialize_stored_message(stored)


def register_messages_write_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 13 Discord message creation, mutation, reaction, pin, and poll tools."""

    @register_tool(server, title="Send Message", read_only=False)
    async def send_message(
        channel_id: str,
        content: str | None = None,
        reply_to_message_id: str | None = None,
        fail_if_reply_not_exists: bool = False,
        embeds: list[dict[str, Any]] | None = None,
        components: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any] | str] | None = None,
        poll: dict[str, Any] | None = None,
        sticker_ids: list[str] | None = None,
        silent: bool = False,
        suppress_embeds: bool = False,
        tts: bool = False,
        allow_everyone: bool = False,
        allow_user_mentions: bool | list[str] | None = None,
        allow_role_mentions: bool | list[str] = False,
        mention_replied_user: bool | None = None,
    ) -> dict[str, Any]:
        """Send a message to a Discord channel or thread with safe-mention defaults.

        Supports plain/Markdown text, replies, rich `embeds`, file `attachments`
        (local path, URL, `{"content_text": ..., "filename": ...}`, or
        `{"content_base64": ..., "filename": ...}`), native `poll`s, `sticker_ids`,
        and full **Discord Components V2 + ActionRow** layouts via `components`.

        **Components V2 note**: When `components` includes V2 layout blocks such as
        `{"type": "container", "accent_color": "#5865F2", "components": [{"type": "text_display", "content": "..."}]}`,
        `text_display`, `section`, `media_gallery`, `file`, or `separator`, Discord
        sets `IS_COMPONENTS_V2` and **forbids** top-level `content` and `embeds`—place
        all message copy inside `text_display` / `container` components instead.

        Mentions are locked down by default (`@everyone`/`@here` and `@role` pings are
        blocked unless `allow_everyone=True` or `allow_role_mentions` is explicitly set).
        """
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        reply_sf = parse_optional_snowflake(reply_to_message_id)

        if content is None and not embeds and not components and not attachments and poll is None and not sticker_ids:
            msg = (
                "Message payload cannot be empty: provide at least one of "
                "'content', 'embeds', 'components', 'attachments', 'poll', or 'sticker_ids'."
            )
            raise ValueError(msg)

        built_embeds = [build_embed(spec) for spec in embeds] if embeds is not None else msgspec.UNSET
        built_components = build_components(components) if components is not None else msgspec.UNSET
        has_v2 = isinstance(built_components, list) and any(
            comp.type in COMPONENT_V2_TYPES for comp in built_components
        )
        if has_v2 and (content is not None or embeds):
            msg = (
                "Discord Components V2 messages cannot include top-level 'content' or 'embeds'. "
                "Place text inside a {'type': 'text_display', 'content': '...'} or "
                "{'type': 'container', 'components': [...]} component and omit 'content'/'embeds'."
            )
            raise ValueError(msg)

        built_attachments = [build_attachment(att) for att in attachments] if attachments is not None else msgspec.UNSET
        built_poll = build_poll(poll) if poll is not None else msgspec.UNSET
        built_stickers = [parse_snowflake(sid) for sid in sticker_ids] if sticker_ids is not None else msgspec.UNSET

        effective_users: bool | list[str] = (
            engine.config.default_allow_user_mentions if allow_user_mentions is None else allow_user_mentions
        )
        effective_reply: bool = (
            engine.config.default_allow_replied_user_mention if mention_replied_user is None else mention_replied_user
        )
        mentions_kwargs = build_safe_mentions(
            allow_everyone=allow_everyone,
            allow_users=effective_users,
            allow_roles=allow_role_mentions,
            reply_mention=effective_reply,
        )

        flags = MessageFlag.NONE
        if silent:
            flags |= MessageFlag.SUPPRESS_NOTIFICATIONS
        if suppress_embeds:
            flags |= MessageFlag.SUPPRESS_EMBEDS
        if has_v2:
            flags |= MessageFlag.IS_COMPONENTS_V2
        flags_arg: serde.UnsetOr[MessageFlag] = flags if flags != MessageFlag.NONE else msgspec.UNSET

        guild_id = await engine.ensure_channel_access(cid)
        created = await engine.rest.create_message(
            cid,
            content=content if content is not None else msgspec.UNSET,
            embeds=built_embeds,
            components=built_components,
            attachments=built_attachments,
            poll=built_poll,
            stickers=built_stickers,
            tts=True if tts else msgspec.UNSET,
            reply=reply_sf if reply_sf is not None else msgspec.UNSET,
            reply_must_exist=fail_if_reply_not_exists if reply_sf is not None else msgspec.UNSET,
            mentions_everyone=mentions_kwargs["mentions_everyone"],
            user_mentions=mentions_kwargs["user_mentions"],
            role_mentions=mentions_kwargs["role_mentions"],
            mentions_reply=mentions_kwargs["mentions_reply"],
            flags=flags_arg,
        )
        return await _index_and_serialize(engine, created, guild_id)

    @register_tool(server, title="Forward Message", read_only=False)
    async def forward_message(
        source_channel_id: str, message_id: str, target_channel_id: str, silent: bool = False
    ) -> dict[str, Any]:
        """Forward an existing Discord message from `source_channel_id` to `target_channel_id`."""
        engine = get_engine()
        engine.require_write()

        src_cid = parse_snowflake(source_channel_id)
        mid = parse_snowflake(message_id)
        dst_cid = parse_snowflake(target_channel_id)

        await engine.ensure_channel_access(src_cid)
        target_guild_id = await engine.ensure_channel_access(dst_cid)

        forwarded = await engine.rest.forward_message(
            dst_cid,
            mid,
            channel_from=src_cid,
            flags=MessageFlag.SUPPRESS_NOTIFICATIONS if silent else msgspec.UNSET,
        )
        return await _index_and_serialize(engine, forwarded, target_guild_id)

    @register_tool(server, title="Edit Message", idempotent=True)
    async def edit_message(
        channel_id: str,
        message_id: str,
        content: str | None = None,
        clear_content: bool = False,
        embeds: list[dict[str, Any]] | None = None,
        clear_embeds: bool = False,
        components: list[dict[str, Any]] | None = None,
        clear_components: bool = False,
        attachments: list[dict[str, Any] | str] | None = None,
        suppress_embeds: bool | None = None,
        is_components_v2: bool = False,
        allow_everyone: bool = False,
        allow_user_mentions: bool | list[str] | None = None,
        allow_role_mentions: bool | list[str] = False,
        mention_replied_user: bool | None = None,
    ) -> dict[str, Any]:
        """Edit an existing message authored by the authenticated account.

        When editing a message that was originally sent with Components V2, Discord
        requires `MessageFlag.IS_COMPONENTS_V2` to remain set—pass `is_components_v2=True`
        if clearing components (`clear_components=True`) or updating flags on a V2 message.
        Pass `attachments=[]` to clear existing attachments, or provide new attachment specs.
        """
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)

        if clear_content and content is not None:
            msg = "Cannot specify both 'content' and 'clear_content=True'."
            raise ValueError(msg)
        if clear_embeds and embeds is not None:
            msg = "Cannot specify both 'embeds' and 'clear_embeds=True'."
            raise ValueError(msg)
        if clear_components and components is not None:
            msg = "Cannot specify both 'components' and 'clear_components=True'."
            raise ValueError(msg)

        if (
            content is None
            and not clear_content
            and embeds is None
            and not clear_embeds
            and components is None
            and not clear_components
            and attachments is None
            and suppress_embeds is None
            and not is_components_v2
        ):
            msg = "No edit fields specified for edit_message."
            raise ValueError(msg)

        content_arg: serde.UnsetOr[str | None]
        if clear_content:
            content_arg = None
        elif content is not None:
            content_arg = content
        else:
            content_arg = msgspec.UNSET

        embeds_arg = (
            [] if clear_embeds else ([build_embed(spec) for spec in embeds] if embeds is not None else msgspec.UNSET)
        )
        components_arg = (
            [] if clear_components else (build_components(components) if components is not None else msgspec.UNSET)
        )
        has_v2 = isinstance(components_arg, list) and any(comp.type in COMPONENT_V2_TYPES for comp in components_arg)
        if (has_v2 or is_components_v2) and (content is not None or embeds):
            msg = (
                "Discord Components V2 messages cannot include top-level 'content' or 'embeds'. "
                "Update V2 content via 'components' instead."
            )
            raise ValueError(msg)

        attachments_arg = (
            None
            if attachments is not None and len(attachments) == 0
            else ([build_attachment(att) for att in attachments] if attachments is not None else msgspec.UNSET)
        )

        guild_id = await engine.ensure_channel_access(cid)

        stored_existing = await engine.store.get_message(int(mid)) if engine.store.is_open else None
        flags_only = (
            suppress_embeds is not None
            and content is None
            and not clear_content
            and embeds is None
            and not clear_embeds
            and components is None
            and not clear_components
            and attachments is None
        )
        if engine.token_type in ("user", "bearer") and not flags_only:
            me = await engine.rest_account()
            existing_author_id = await _known_author_id(engine, stored_existing, cid, mid) if me else None
            if me is not None and existing_author_id is not None and existing_author_id != me.id:
                msg = f"{_token_label(engine)} can only edit messages authored by the authenticated account."
                raise ValueError(msg)
        existing_is_v2 = bool(
            stored_existing is not None and (stored_existing.flags & int(MessageFlag.IS_COMPONENTS_V2))
        )
        if existing_is_v2 and (content is not None or embeds):
            msg = (
                "Discord Components V2 messages cannot include top-level 'content' or 'embeds'. "
                "Update V2 content via 'components' instead."
            )
            raise ValueError(msg)
        existing_suppress = bool(
            stored_existing is not None and (stored_existing.flags & int(MessageFlag.SUPPRESS_EMBEDS))
        )

        need_v2_flag = is_components_v2 or has_v2 or existing_is_v2
        if suppress_embeds is not None or is_components_v2 or has_v2 or (clear_components and existing_is_v2):
            computed_flags = MessageFlag.NONE
            if need_v2_flag:
                computed_flags |= MessageFlag.IS_COMPONENTS_V2
            if suppress_embeds is True or (suppress_embeds is None and existing_suppress):
                computed_flags |= MessageFlag.SUPPRESS_EMBEDS
            flags_arg: serde.UnsetOr[MessageFlag] = computed_flags
        else:
            flags_arg = msgspec.UNSET

        mentions_kwargs: dict[str, Any] = {}
        if not flags_only:
            effective_users: bool | list[str] = (
                engine.config.default_allow_user_mentions if allow_user_mentions is None else allow_user_mentions
            )
            effective_reply: bool = (
                engine.config.default_allow_replied_user_mention
                if mention_replied_user is None
                else mention_replied_user
            )
            mentions_kwargs = build_safe_mentions(
                allow_everyone=allow_everyone,
                allow_users=effective_users,
                allow_roles=allow_role_mentions,
                reply_mention=effective_reply,
            )

        # Only passed when needed, so REST clients predating the parameter keep working for other edits.
        flags_only_kwargs: dict[str, Any] = {"omit_allowed_mentions": True} if flags_only else {}
        edited = await engine.rest.edit_message(
            cid,
            mid,
            content=content_arg,
            embeds=embeds_arg,
            components=components_arg,
            attachments=attachments_arg,
            **mentions_kwargs,
            flags=flags_arg,
            **flags_only_kwargs,
        )
        return await _index_and_serialize(engine, edited, guild_id)

    @register_tool(server, title="Delete Message", destructive=True)
    async def delete_message(channel_id: str, message_id: str, reason: str | None = None) -> dict[str, Any]:
        """Delete a single message from a Discord channel and remove it from the local FTS5 store."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        await engine.ensure_channel_access(cid)

        await engine.rest.delete_message(cid, mid, reason=reason if reason is not None else msgspec.UNSET)
        removed_from_store = await engine.store.delete_message(int(mid)) if engine.store.is_open else False
        return {
            "deleted": True,
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "removed_from_store": removed_from_store,
        }

    @register_tool(server, title="Bulk Delete Messages", destructive=True)
    async def bulk_delete_messages(
        channel_id: str, message_ids: list[str], reason: str | None = None
    ) -> dict[str, Any]:
        """Bulk-delete one or more messages (<14 days old for 2+ messages) and purge from local store."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        if not message_ids:
            msg = "'message_ids' must contain at least one message ID."
            raise ValueError(msg)

        parsed_ids = list(dict.fromkeys(parse_snowflake(raw) for raw in message_ids))
        await engine.ensure_channel_access(cid)

        await engine.rest.delete_messages(cid, parsed_ids, reason=reason if reason is not None else msgspec.UNSET)
        removed_count = (
            await engine.store.bulk_delete_messages([int(m) for m in parsed_ids]) if engine.store.is_open else 0
        )
        return {
            "deleted_count": len(parsed_ids),
            "channel_id": str(int(cid)),
            "message_ids": [str(int(m)) for m in parsed_ids],
            "removed_from_store_count": removed_count,
        }

    @register_tool(server, title="Pin Message", idempotent=True)
    async def pin_message(channel_id: str, message_id: str, reason: str | None = None) -> dict[str, Any]:
        """Pin a message in a channel and mark `is_pinned=True` in the local store."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        await engine.ensure_channel_access(cid)

        await engine.rest.pin_message(cid, mid, reason=reason if reason is not None else msgspec.UNSET)
        updated_in_store = (
            await engine.store.apply_partial_update(int(mid), is_pinned=True) if engine.store.is_open else False
        )
        return {
            "pinned": True,
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "updated_in_store": updated_in_store,
        }

    @register_tool(server, title="Unpin Message", idempotent=True)
    async def unpin_message(channel_id: str, message_id: str, reason: str | None = None) -> dict[str, Any]:
        """Unpin a message in a channel and mark `is_pinned=False` in the local store."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        await engine.ensure_channel_access(cid)

        await engine.rest.unpin_message(cid, mid, reason=reason if reason is not None else msgspec.UNSET)
        updated_in_store = (
            await engine.store.apply_partial_update(int(mid), is_pinned=False) if engine.store.is_open else False
        )
        return {
            "pinned": False,
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "updated_in_store": updated_in_store,
        }

    @register_tool(server, title="Add Reaction", idempotent=True)
    async def add_reaction(channel_id: str, message_id: str, emoji: str) -> dict[str, Any]:
        """Add a reaction emoji (Unicode like `'👍'` or custom `'<:name:123>'` / `'name:123'`) to a message."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        parsed_emoji = parse_emoji_input(emoji)
        await engine.ensure_channel_access(cid)

        await engine.rest.add_reaction(cid, mid, parsed_emoji)
        return {
            "reacted": True,
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "emoji": _emoji_store_key(parsed_emoji),
        }

    @register_tool(server, title="Remove Reaction", idempotent=True)
    async def remove_reaction(
        channel_id: str, message_id: str, emoji: str, user_id: str | None = None
    ) -> dict[str, Any]:
        """Remove the bot's own reaction (`user_id=None`) or another user's reaction from a message."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        parsed_emoji = parse_emoji_input(emoji)
        uid = parse_optional_snowflake(user_id)
        await engine.ensure_channel_access(cid)

        if uid is None:
            await engine.rest.delete_my_reaction(cid, mid, parsed_emoji)
        else:
            await engine.rest.delete_reaction(cid, mid, uid, parsed_emoji)

        return {
            "removed": True,
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "emoji": _emoji_store_key(parsed_emoji),
            "user_id": str(int(uid)) if uid is not None else "@me",
        }

    @register_tool(server, title="Clear Reactions", destructive=True)
    async def clear_reactions(channel_id: str, message_id: str, emoji: str | None = None) -> dict[str, Any]:
        """Clear all reactions on a message, or clear all reactions for a single `emoji`."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        await engine.ensure_channel_access(cid)

        if emoji is not None and emoji.strip():
            parsed_emoji = parse_emoji_input(emoji)
            emoji_key: str | None = _emoji_store_key(parsed_emoji)
            await engine.rest.delete_all_reactions_for_emoji(cid, mid, parsed_emoji)
            if engine.store.is_open:
                await engine.store.clear_reactions(int(mid), emoji_key=emoji_key)
        else:
            emoji_key = None
            await engine.rest.delete_all_reactions(cid, mid)
            if engine.store.is_open:
                await engine.store.clear_reactions(int(mid))

        return {"cleared": True, "channel_id": str(int(cid)), "message_id": str(int(mid)), "emoji": emoji_key}

    @register_tool(server, title="End Poll", idempotent=True)
    async def end_poll(channel_id: str, message_id: str) -> dict[str, Any]:
        """Immediately expire/finalize an active poll on a message authored by the authenticated account."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        guild_id = await engine.ensure_channel_access(cid)

        if engine.token_type in ("user", "bearer"):
            me = await engine.rest_account()
            stored = await engine.store.get_message(int(mid)) if engine.store.is_open else None
            author_id = await _known_author_id(engine, stored, cid, mid) if me else None
            if me is not None and author_id is not None and author_id != me.id:
                msg = f"{_token_label(engine)} can only end polls on messages authored by the authenticated account."
                raise ValueError(msg)

        updated = await engine.rest.end_poll(cid, mid)
        return await _index_and_serialize(engine, updated, guild_id)

    @register_tool(server, title="Trigger Typing Indicator", read_only=False)
    async def trigger_typing(channel_id: str) -> dict[str, Any]:
        """Trigger the authenticated account's typing indicator in a channel (~10 seconds or until a message is sent)."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        await engine.ensure_channel_access(cid)

        await engine.rest.trigger_typing(cid)
        return {"typing_triggered": True, "channel_id": str(int(cid)), "duration_seconds": 10}

    @register_tool(server, title="Crosspost Announcement Message", idempotent=True)
    async def crosspost_message(channel_id: str, message_id: str) -> dict[str, Any]:
        """Publish (crosspost) a message in an announcement/news channel to all following channels."""
        engine = get_engine()
        engine.require_write()

        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        guild_id = await engine.ensure_channel_access(cid)

        published = await engine.rest.crosspost_message(cid, mid)
        return await _index_and_serialize(engine, published, guild_id)
