"""Type parsers, Discord-to-Store converters, and declarative outbound payload builders."""

from __future__ import annotations

import base64
import datetime
import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.api import special_endpoints as special_endpoints_api
from cord_mcp.discord.channels import ChannelType, GuildChannel, GuildThreadChannel
from cord_mcp.discord.colors import Color
from cord_mcp.discord.components import (
    ActionRowComponent,
    AutoPopulatedSelectMenuComponent,
    ButtonComponent,
    ButtonStyle,
    ContainerComponent,
    FileComponent,
    MediaGalleryComponent,
    PartialComponent,
    SectionComponent,
    SelectMenuComponent,
    SeparatorComponent,
    SpacingType,
    TextDisplayComponent,
    TextSelectMenuComponent,
    ThumbnailComponent,
)
from cord_mcp.discord.embeds import Embed
from cord_mcp.discord.emojis import CustomEmoji, Emoji, UnicodeEmoji
from cord_mcp.discord.files import URL, Bytes, File, Resource
from cord_mcp.discord.guilds import GatewayGuild, GuildPreview, PartialGuild, RESTGuild
from cord_mcp.discord.impl import special_endpoints as special_endpoints_impl
from cord_mcp.discord.messages import (
    Attachment,
    Message,
    MessageReferenceType,
    MessageSnapshot,
    PartialMessage,
    Reaction,
)
from cord_mcp.discord.polls import Poll
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.stickers import PartialSticker
from cord_mcp.store.models import ChannelMeta, GuildMeta, StoredMessage, snowflake_to_timestamp_ms

__all__ = [
    "build_attachment",
    "build_components",
    "build_embed",
    "build_poll",
    "build_safe_mentions",
    "channel_to_meta",
    "guild_to_meta",
    "message_to_stored",
    "parse_color",
    "parse_emoji_input",
    "parse_optional_snowflake",
    "parse_snowflake",
    "partial_message_update_kwargs",
    "reaction_emoji_key",
]

_MAX_SQLITE_SNOWFLAKE = (1 << 63) - 1
_MENTION_SNOWFLAKE_RE = re.compile(r"^<(?:@!?|@&|#)(\d+)>$")
_CUSTOM_EMOJI_TAG_RE = re.compile(r"^<(?P<anim>a)?:(?P<name>[^:>\s]+):(?P<id>\d+)>$")
_CUSTOM_EMOJI_COLON_RE = re.compile(r"^(?:(?P<anim>a):)?(?P<name>[A-Za-z0-9_~-]+):(?P<id>\d+)$")
_HEX_COLOR_RE = re.compile(r"^[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?$")
_URL_IN_TEXT_RE = re.compile(r"https?://\S+", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Snowflake, Emoji, and Color Parsers
# ---------------------------------------------------------------------------


def parse_snowflake(value: str | int) -> Snowflake:
    """Parse an `int`, numeric `str`, or Discord mention wrapper into a `Snowflake`.

    Accepts `<@123>`, `<@!123>`, `<@&123>`, and `<#123>` mention wrappers.
    Raises `ValueError` on invalid, non-positive, or out-of-range inputs.
    """
    if isinstance(value, bool):
        msg = f"Invalid Discord Snowflake ID {value!r}: boolean is not a valid ID."
        raise ValueError(msg)

    if isinstance(value, int):
        if value <= 0 or value > _MAX_SQLITE_SNOWFLAKE:
            msg = f"Discord Snowflake ID must be between 1 and {_MAX_SQLITE_SNOWFLAKE}, got {value}."
            raise ValueError(msg)
        return Snowflake(value)

    if isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        cleaned = value.strip()
        if not cleaned:
            msg = "Discord Snowflake ID cannot be empty."
            raise ValueError(msg)

        mention_match = _MENTION_SNOWFLAKE_RE.match(cleaned)
        digits = mention_match.group(1) if mention_match is not None else cleaned
        if not (digits.isascii() and digits.isdigit()):
            msg = f"Invalid Discord Snowflake ID {value!r}."
            raise ValueError(msg)

        parsed = int(digits)
        if parsed <= 0 or parsed > _MAX_SQLITE_SNOWFLAKE:
            msg = f"Discord Snowflake ID out of range: {value!r}."
            raise ValueError(msg)
        return Snowflake(parsed)

    msg = f"Invalid Discord Snowflake ID type {type(value).__name__}: {value!r}."
    raise ValueError(msg)


def parse_optional_snowflake(value: str | int | None) -> Snowflake | None:
    """Parse an optional Snowflake input, returning `None` for `None` or blank strings."""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return parse_snowflake(value)


def parse_emoji_input(raw: str) -> Emoji | str:
    """Parse custom or Unicode emoji representations for reactions, polls, buttons, and tags.

    Supports:
    - `<a:name:123456>` and `<:name:123456>` -> `CustomEmoji`
    - `a:name:123456` and `name:123456` -> `CustomEmoji`
    - numeric `"123456"` -> `CustomEmoji`
    - Unicode emoji such as `"👍"` -> `UnicodeEmoji` (subclass of both `Emoji` and `str`)
    """
    cleaned = raw.strip()
    if not cleaned:
        msg = "Emoji input cannot be empty."
        raise ValueError(msg)

    tag_match = _CUSTOM_EMOJI_TAG_RE.match(cleaned)
    if tag_match is not None:
        return CustomEmoji(
            id=parse_snowflake(tag_match.group("id")),
            name=tag_match.group("name"),
            is_animated=bool(tag_match.group("anim")),
        )

    colon_match = _CUSTOM_EMOJI_COLON_RE.match(cleaned)
    if colon_match is not None:
        return CustomEmoji(
            id=parse_snowflake(colon_match.group("id")),
            name=colon_match.group("name"),
            is_animated=bool(colon_match.group("anim")),
        )

    if cleaned.isascii() and cleaned.isdigit():
        return CustomEmoji(id=parse_snowflake(cleaned), name="emoji", is_animated=False)

    return UnicodeEmoji(cleaned)


def parse_color(value: int | str | None) -> Color | None:
    """Parse a Discord RGB color from an `int` (`0x5865F2`) or hex `str` (`'#5865F2'`, `'5865F2'`)."""
    if value is None:
        return None
    if isinstance(value, bool):
        msg = f"Invalid color value {value!r}."
        raise ValueError(msg)
    if isinstance(value, Color):
        return value
    if isinstance(value, int):
        if value < 0 or value > 0xFFFFFF:
            msg = f"RGB color integer must be between 0x000000 and 0xFFFFFF, got {value:#x}."
            raise ValueError(msg)
        return Color(value)
    if isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.startswith("#"):
            hex_part = cleaned[1:]
            if not _HEX_COLOR_RE.match(hex_part):
                msg = f"Invalid hex color string {value!r}."
                raise ValueError(msg)
            if len(hex_part) == 3:
                hex_part = "".join(ch * 2 for ch in hex_part)
            return Color(int(hex_part, 16))
        if cleaned.lower().startswith("0x"):
            hex_part = cleaned[2:]
            if not hex_part or not all(ch in "0123456789abcdefABCDEF" for ch in hex_part):
                msg = f"Invalid hex color string {value!r}."
                raise ValueError(msg)
            parsed = int(hex_part, 16)
            if parsed < 0 or parsed > 0xFFFFFF:
                msg = f"RGB color out of range: {value!r}."
                raise ValueError(msg)
            return Color(parsed)
        if _HEX_COLOR_RE.match(cleaned):
            hex_part = "".join(ch * 2 for ch in cleaned) if len(cleaned) == 3 else cleaned
            return Color(int(hex_part, 16))
        msg = f"Invalid color string {value!r}; expected '#RRGGBB', 'RRGGBB', or integer."
        raise ValueError(msg)

    msg = f"Unsupported color type {type(value).__name__}: {value!r}."
    raise ValueError(msg)


# ---------------------------------------------------------------------------
# Internal Rich Extraction Helpers (Embeds, Components V2, Polls, Attachments)
# ---------------------------------------------------------------------------


def reaction_emoji_key(emoji_name: str | UnicodeEmoji | None, emoji_id: Snowflake | int | None) -> str:
    """Format a canonical reaction emoji key matching `MessageStore` reaction keys."""
    if emoji_id is not None:
        if emoji_name:
            return f"{emoji_name}:{int(emoji_id)}"
        return str(int(emoji_id))
    return str(emoji_name) if emoji_name is not None else ""


def _emoji_to_str(emoji: Emoji | str | None) -> str | None:
    if emoji is None:
        return None
    if isinstance(emoji, CustomEmoji):
        return f"{emoji.name}:{int(emoji.id)}"
    return str(emoji)


def _extract_embed_dict_and_text(embed: Embed, text_parts: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if embed.title:
        out["title"] = embed.title
        text_parts.append(embed.title)
    if embed.description:
        out["description"] = embed.description
        text_parts.append(embed.description)
    if embed.url:
        out["url"] = embed.url
    if embed.color is not None:
        out["color"] = int(embed.color)
    if embed.timestamp is not None:
        out["timestamp"] = embed.timestamp.isoformat()
    if embed.author is not None:
        author_dict: dict[str, Any] = {}
        if embed.author.name:
            author_dict["name"] = embed.author.name
            text_parts.append(embed.author.name)
        if embed.author.url:
            author_dict["url"] = embed.author.url
        if embed.author.icon is not None:
            author_dict["icon_url"] = embed.author.icon.url
        if author_dict:
            out["author"] = author_dict
    if embed.footer is not None:
        footer_dict: dict[str, Any] = {}
        if embed.footer.text:
            footer_dict["text"] = embed.footer.text
            text_parts.append(embed.footer.text)
        if embed.footer.icon is not None:
            footer_dict["icon_url"] = embed.footer.icon.url
        if footer_dict:
            out["footer"] = footer_dict
    if embed.image is not None:
        out["image_url"] = embed.image.url
    if embed.thumbnail is not None:
        out["thumbnail_url"] = embed.thumbnail.url
    if embed.fields:
        fields_out: list[dict[str, Any]] = []
        for f in embed.fields:
            if f.name:
                text_parts.append(f.name)
            if f.value:
                text_parts.append(f.value)
            fields_out.append({"name": f.name, "value": f.value, "inline": bool(f.is_inline)})
        out["fields"] = fields_out
    return out


def _extract_attachment_dict_and_text(att: Attachment, text_parts: list[str]) -> dict[str, Any]:
    if att.filename:
        text_parts.append(att.filename)
    if att.title:
        text_parts.append(att.title)
    if att.description:
        text_parts.append(att.description)

    data: dict[str, Any] = {"id": str(int(att.id)), "filename": att.filename, "url": att.url, "size": att.size}
    if att.media_type is not None:
        data["content_type"] = att.media_type
    if att.title is not None:
        data["title"] = att.title
    if att.description is not None:
        data["description"] = att.description
    if att.width is not None:
        data["width"] = att.width
    if att.height is not None:
        data["height"] = att.height
    if att.duration is not None:
        data["duration_secs"] = att.duration
    if att.is_ephemeral:
        data["ephemeral"] = True
    return data


def _extract_component_summary_and_text(comp: PartialComponent, text_parts: list[str]) -> dict[str, Any]:
    if isinstance(comp, TextDisplayComponent):
        if comp.content:
            text_parts.append(comp.content)
        return {"type": "text_display", "content": comp.content}

    if isinstance(comp, ButtonComponent):
        if comp.label:
            text_parts.append(comp.label)
        style_name = comp.style.name.lower() if comp.style.name else str(comp.style)
        btn: dict[str, Any] = {"type": "button", "style": style_name}
        if comp.label is not None:
            btn["label"] = comp.label
        if comp.emoji is not None:
            btn["emoji"] = _emoji_to_str(comp.emoji)
        if comp.url is not None:
            btn["url"] = comp.url
        if comp.custom_id is not None:
            btn["custom_id"] = comp.custom_id
        if comp.is_disabled:
            btn["disabled"] = True
        return btn

    if isinstance(comp, ThumbnailComponent):
        if comp.description:
            text_parts.append(comp.description)
        thumb: dict[str, Any] = {"type": "thumbnail", "url": comp.media.url}
        if comp.description is not None:
            thumb["description"] = comp.description
        if comp.is_spoiler:
            thumb["spoiler"] = True
        return thumb

    if isinstance(comp, SectionComponent):
        sub_summaries = [_extract_component_summary_and_text(sub, text_parts) for sub in comp.components]
        acc_summary = _extract_component_summary_and_text(comp.accessory, text_parts)
        return {"type": "section", "components": sub_summaries, "accessory": acc_summary}

    if isinstance(comp, MediaGalleryComponent):
        items_out: list[dict[str, Any]] = []
        for item in comp.items:
            if item.description:
                text_parts.append(item.description)
            item_dict: dict[str, Any] = {"url": item.media.url}
            if item.description is not None:
                item_dict["description"] = item.description
            if item.is_spoiler:
                item_dict["spoiler"] = True
            items_out.append(item_dict)
        return {"type": "media_gallery", "items": items_out}

    if isinstance(comp, FileComponent):
        filename = comp.name or comp.file.filename
        if filename:
            text_parts.append(filename)
        file_dict: dict[str, Any] = {"type": "file", "url": comp.file.url, "filename": filename}
        if comp.size is not None:
            file_dict["size"] = comp.size
        if comp.is_spoiler:
            file_dict["spoiler"] = True
        return file_dict

    if isinstance(comp, SeparatorComponent):
        spacing_name = comp.spacing.name.lower()
        return {"type": "separator", "divider": comp.divider, "spacing": spacing_name}

    if isinstance(comp, ContainerComponent):
        children = [_extract_component_summary_and_text(child, text_parts) for child in comp.components]
        cont: dict[str, Any] = {"type": "container", "components": children}
        if comp.accent_color is not None:
            cont["accent_color"] = int(comp.accent_color)
        if comp.is_spoiler:
            cont["spoiler"] = True
        return cont

    if isinstance(comp, ActionRowComponent):
        typed_row = cast("ActionRowComponent[PartialComponent]", comp)
        row_children = [_extract_component_summary_and_text(child, text_parts) for child in typed_row.components]
        return {"type": "action_row", "components": row_children}

    if isinstance(comp, SelectMenuComponent):
        if comp.placeholder:
            text_parts.append(comp.placeholder)
        type_name = comp.type.name.lower() if comp.type.name else str(comp.type)
        menu_dict: dict[str, Any] = {"type": type_name, "custom_id": comp.custom_id}
        if comp.placeholder is not None:
            menu_dict["placeholder"] = comp.placeholder
        if comp.is_disabled:
            menu_dict["disabled"] = True
        if isinstance(comp, TextSelectMenuComponent):
            opts: list[dict[str, Any]] = []
            for opt in comp.options:
                if opt.label:
                    text_parts.append(opt.label)
                if opt.description:
                    text_parts.append(opt.description)
                opt_dict: dict[str, Any] = {"label": opt.label, "value": opt.value}
                if opt.description is not None:
                    opt_dict["description"] = opt.description
                if opt.emoji is not None:
                    opt_dict["emoji"] = _emoji_to_str(opt.emoji)
                if opt.is_default:
                    opt_dict["default"] = True
                opts.append(opt_dict)
            menu_dict["options"] = opts
        elif isinstance(comp, AutoPopulatedSelectMenuComponent) and comp.default_values:
            menu_dict["default_values"] = [
                {
                    "id": str(int(dv.id)),
                    "type": str(dv.type.value),
                }
                for dv in comp.default_values
            ]
        return menu_dict

    type_label = comp.type.name.lower() if comp.type.name else str(comp.type)
    return {"type": type_label, "id": comp.id}


def _extract_poll_dict_and_text(poll: Poll, text_parts: list[str]) -> dict[str, Any]:
    question_text = poll.question.text or ""
    if question_text:
        text_parts.append(question_text)

    counts_by_id: dict[int, tuple[int, bool]] = {}
    is_finalized = False
    if poll.results is not None:
        is_finalized = poll.results.is_finalized
        for ac in poll.results.answer_counts:
            counts_by_id[ac.id] = (ac.count, ac.me_voted)

    answers_out: list[dict[str, Any]] = []
    for answer in poll.answers:
        ans_text = answer.poll_media.text or ""
        if ans_text:
            text_parts.append(ans_text)
        vote_count, me_voted = counts_by_id.get(answer.answer_id, (0, False))
        ans_dict: dict[str, Any] = {"id": answer.answer_id, "text": ans_text, "votes": vote_count}
        if answer.poll_media.emoji is not None:
            ans_dict["emoji"] = _emoji_to_str(answer.poll_media.emoji)
        if me_voted:
            ans_dict["me_voted"] = True
        answers_out.append(ans_dict)

    poll_dict: dict[str, Any] = {
        "question": question_text,
        "answers": answers_out,
        "allow_multiselect": poll.allow_multiselect,
        "is_finalized": is_finalized,
    }
    if poll.expiry is not None:
        poll_dict["expiry"] = poll.expiry.isoformat()
    return poll_dict


def _extract_reactions_list(reactions: Sequence[Reaction]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for reaction in reactions:
        if isinstance(reaction.emoji, CustomEmoji):
            key = reaction_emoji_key(reaction.emoji.name, reaction.emoji.id)
        else:
            key = reaction_emoji_key(reaction.emoji.name, None)
        entry: dict[str, Any] = {"emoji": key, "count": reaction.count}
        if reaction.is_me:
            entry["me"] = True
        result.append(entry)
    return result


def _extract_snapshot_dict_and_text(snap: MessageSnapshot, text_parts: list[str]) -> dict[str, Any]:
    snap_dict: dict[str, Any] = {"type": int(snap.type)}
    if snap.content:
        snap_dict["content"] = snap.content
        text_parts.append(snap.content)
    if snap.timestamp is not msgspec.UNSET:
        snap_dict["timestamp"] = snap.timestamp.isoformat()
    if snap.edited_timestamp is not None:
        snap_dict["edited_timestamp"] = snap.edited_timestamp.isoformat()
    if snap.attachments:
        snap_dict["attachments"] = [_extract_attachment_dict_and_text(a, text_parts) for a in snap.attachments]
    if snap.embeds:
        snap_dict["embeds"] = [_extract_embed_dict_and_text(e, text_parts) for e in snap.embeds]
    if snap.components:
        snap_dict["components"] = [_extract_component_summary_and_text(c, text_parts) for c in snap.components]
    if snap.stickers:
        for st in snap.stickers:
            if st.name:
                text_parts.append(st.name)
        snap_dict["stickers"] = [{"id": str(int(st.id)), "name": st.name} for st in snap.stickers]
    return snap_dict


def _extract_stickers_text(stickers: Sequence[PartialSticker], text_parts: list[str]) -> None:
    for st in stickers:
        if st.name:
            text_parts.append(st.name)


def _join_search_parts(parts: Sequence[str]) -> str:
    cleaned = [p.strip() for p in parts if p and p.strip()]
    return "\n".join(cleaned)


# ---------------------------------------------------------------------------
# Discord -> Store Converters
# ---------------------------------------------------------------------------


def message_to_stored(msg: PartialMessage | Message, *, guild_id_override: int | None = None) -> StoredMessage:
    """Convert a Hikari `Message` or `PartialMessage` into a normalized `StoredMessage`."""
    message_id = int(msg.id)
    channel_id = int(msg.channel_id)
    guild_id = int(msg.guild_id) if msg.guild_id is not None else guild_id_override

    if msg.author is not msgspec.UNSET:
        author_id = int(msg.author.id)
        author_name = msg.author.username
        author_is_bot = bool(msg.author.is_bot)
        if msg.member is not msgspec.UNSET and msg.member is not None:
            author_display_name: str | None = msg.member.display_name
        else:
            author_display_name = msg.author.global_name or msg.author.username
    else:
        author_id = 0
        author_name = ""
        author_display_name = None
        author_is_bot = False

    content = msg.content if (msg.content is not msgspec.UNSET and msg.content is not None) else ""

    if msg.timestamp is not msgspec.UNSET:
        created_at_ms = int(msg.timestamp.timestamp() * 1000)
    else:
        created_at_ms = snowflake_to_timestamp_ms(message_id)

    if msg.edited_timestamp is not msgspec.UNSET and msg.edited_timestamp is not None:
        edited_at_ms: int | None = int(msg.edited_timestamp.timestamp() * 1000)
    else:
        edited_at_ms = None

    message_type = int(msg.type) if msg.type is not msgspec.UNSET else 0
    flags = int(msg.flags) if msg.flags is not msgspec.UNSET else 0
    is_pinned = bool(msg.is_pinned) if msg.is_pinned is not msgspec.UNSET else False

    extra_parts: list[str] = []

    attachments_list: list[dict[str, Any]] = []
    if msg.attachments is not msgspec.UNSET and msg.attachments:
        attachments_list = [_extract_attachment_dict_and_text(a, extra_parts) for a in msg.attachments]

    embeds_list: list[dict[str, Any]] = []
    if msg.embeds is not msgspec.UNSET and msg.embeds:
        embeds_list = [_extract_embed_dict_and_text(e, extra_parts) for e in msg.embeds]

    reactions_list: list[dict[str, Any]] = []
    if msg.reactions is not msgspec.UNSET and msg.reactions:
        reactions_list = _extract_reactions_list(msg.reactions)

    poll_dict: dict[str, Any] | None = None
    if msg.poll is not msgspec.UNSET and msg.poll is not None:
        poll_dict = _extract_poll_dict_and_text(msg.poll, extra_parts)

    components_summary: list[dict[str, Any]] = []
    if msg.components is not msgspec.UNSET and msg.components:
        components_summary = [_extract_component_summary_and_text(c, extra_parts) for c in msg.components]

    has_stickers = False
    if msg.stickers is not msgspec.UNSET and msg.stickers:
        has_stickers = True
        _extract_stickers_text(msg.stickers, extra_parts)

    snapshots_list: list[dict[str, Any]] = []
    if msg.message_snapshots is not msgspec.UNSET and msg.message_snapshots:
        snapshots_list = [_extract_snapshot_dict_and_text(s, extra_parts) for s in msg.message_snapshots]

    is_forwarded = bool(snapshots_list)
    reply_to_id: int | None = None
    if msg.message_reference is not msgspec.UNSET and msg.message_reference is not None:
        ref = msg.message_reference
        if ref.type == MessageReferenceType.FORWARD:
            is_forwarded = True
        elif ref.id is not None:
            reply_to_id = int(ref.id)

    mention_everyone = bool(msg.mentions_everyone) if msg.mentions_everyone is not msgspec.UNSET else False

    mention_user_ids: tuple[int, ...] = ()
    if msg.user_mentions is not msgspec.UNSET and msg.user_mentions:
        mention_user_ids = tuple(int(uid) for uid in msg.user_mentions)

    mention_role_ids: tuple[int, ...] = ()
    if msg.role_mention_ids is not msgspec.UNSET and msg.role_mention_ids:
        mention_role_ids = tuple(int(rid) for rid in msg.role_mention_ids)

    has_links = bool(_URL_IN_TEXT_RE.search(content))

    return StoredMessage(
        message_id=message_id,
        channel_id=channel_id,
        guild_id=guild_id,
        author_id=author_id,
        author_name=author_name,
        author_display_name=author_display_name,
        author_is_bot=author_is_bot,
        content=content,
        extra_search_text=_join_search_parts(extra_parts),
        created_at_ms=created_at_ms,
        edited_at_ms=edited_at_ms,
        message_type=message_type,
        flags=flags,
        is_pinned=is_pinned,
        has_attachments=bool(attachments_list),
        has_embeds=bool(embeds_list),
        has_links=has_links,
        has_poll=poll_dict is not None,
        has_components=bool(components_summary),
        has_stickers=has_stickers,
        is_forwarded=is_forwarded,
        reply_to_id=reply_to_id,
        mention_everyone=mention_everyone,
        mention_user_ids=mention_user_ids,
        mention_role_ids=mention_role_ids,
        attachments=attachments_list,
        embeds=embeds_list,
        reactions=reactions_list,
        poll=poll_dict,
        components_summary=components_summary,
        snapshots=snapshots_list,
    )


def _append_stored_attachments_text(attachments: Sequence[Mapping[str, Any]], text_parts: list[str]) -> None:
    for att in attachments:
        for key in ("filename", "title", "description"):
            val = att.get(key)
            if isinstance(val, str) and val:
                text_parts.append(val)


def _append_stored_embeds_text(embeds: Sequence[Mapping[str, Any]], text_parts: list[str]) -> None:
    for emb in embeds:
        for key in ("title", "description"):
            val = emb.get(key)
            if isinstance(val, str) and val:
                text_parts.append(val)
        author = emb.get("author")
        if isinstance(author, Mapping):
            aname = cast("Mapping[str, Any]", author).get("name")
            if isinstance(aname, str) and aname:
                text_parts.append(aname)
        footer = emb.get("footer")
        if isinstance(footer, Mapping):
            ftext = cast("Mapping[str, Any]", footer).get("text")
            if isinstance(ftext, str) and ftext:
                text_parts.append(ftext)
        fields = emb.get("fields")
        if isinstance(fields, Sequence) and not isinstance(fields, (str, bytes)):
            for fld in cast("Sequence[Any]", fields):
                if isinstance(fld, Mapping):
                    fmap = cast("Mapping[str, Any]", fld)
                    fname = fmap.get("name")
                    fval = fmap.get("value")
                    if isinstance(fname, str) and fname:
                        text_parts.append(fname)
                    if isinstance(fval, str) and fval:
                        text_parts.append(fval)


def _append_stored_components_text(components: Sequence[Mapping[str, Any]], text_parts: list[str]) -> None:
    for comp in components:
        for key in ("content", "label", "description", "filename", "placeholder"):
            val = comp.get(key)
            if isinstance(val, str) and val:
                text_parts.append(val)
        nested = comp.get("components")
        if isinstance(nested, Sequence) and not isinstance(nested, (str, bytes)):
            nested_maps = [
                cast("Mapping[str, Any]", c) for c in cast("Sequence[Any]", nested) if isinstance(c, Mapping)
            ]
            if nested_maps:
                _append_stored_components_text(nested_maps, text_parts)
        acc = comp.get("accessory")
        if isinstance(acc, Mapping):
            _append_stored_components_text([cast("Mapping[str, Any]", acc)], text_parts)
        items = comp.get("items")
        if isinstance(items, Sequence) and not isinstance(items, (str, bytes)):
            for item in cast("Sequence[Any]", items):
                if isinstance(item, Mapping):
                    idesc = cast("Mapping[str, Any]", item).get("description")
                    if isinstance(idesc, str) and idesc:
                        text_parts.append(idesc)
        options = comp.get("options")
        if isinstance(options, Sequence) and not isinstance(options, (str, bytes)):
            for opt in cast("Sequence[Any]", options):
                if isinstance(opt, Mapping):
                    omap = cast("Mapping[str, Any]", opt)
                    olabel = omap.get("label")
                    odesc = omap.get("description")
                    if isinstance(olabel, str) and olabel:
                        text_parts.append(olabel)
                    if isinstance(odesc, str) and odesc:
                        text_parts.append(odesc)


def _append_stored_poll_text(poll: Mapping[str, Any], text_parts: list[str]) -> None:
    q = poll.get("question")
    if isinstance(q, str) and q:
        text_parts.append(q)
    answers = poll.get("answers")
    if isinstance(answers, Sequence) and not isinstance(answers, (str, bytes)):
        for answer in cast("Sequence[Any]", answers):
            if isinstance(answer, Mapping):
                atext = cast("Mapping[str, Any]", answer).get("text")
                if isinstance(atext, str) and atext:
                    text_parts.append(atext)


def _append_stored_snapshots_text(snapshots: Sequence[Mapping[str, Any]], text_parts: list[str]) -> None:
    for snap in snapshots:
        scontent = snap.get("content")
        if isinstance(scontent, str) and scontent:
            text_parts.append(scontent)
        satts = snap.get("attachments")
        if isinstance(satts, Sequence) and not isinstance(satts, (str, bytes)):
            _append_stored_attachments_text(
                [cast("Mapping[str, Any]", a) for a in cast("Sequence[Any]", satts) if isinstance(a, Mapping)],
                text_parts,
            )
        sembs = snap.get("embeds")
        if isinstance(sembs, Sequence) and not isinstance(sembs, (str, bytes)):
            _append_stored_embeds_text(
                [cast("Mapping[str, Any]", e) for e in cast("Sequence[Any]", sembs) if isinstance(e, Mapping)],
                text_parts,
            )
        scomps = snap.get("components")
        if isinstance(scomps, Sequence) and not isinstance(scomps, (str, bytes)):
            _append_stored_components_text(
                [cast("Mapping[str, Any]", c) for c in cast("Sequence[Any]", scomps) if isinstance(c, Mapping)],
                text_parts,
            )
        sstickers = snap.get("stickers")
        if isinstance(sstickers, Sequence) and not isinstance(sstickers, (str, bytes)):
            for st in cast("Sequence[Any]", sstickers):
                if isinstance(st, Mapping):
                    sname = cast("Mapping[str, Any]", st).get("name")
                    if isinstance(sname, str) and sname:
                        text_parts.append(sname)


def partial_message_update_kwargs(msg: PartialMessage, *, existing: StoredMessage | None = None) -> dict[str, Any]:
    """Extract defined fields from a `PartialMessage` for `MessageStore.apply_partial_update`.

    Fields left as `UNDEFINED` on Discord's partial `MESSAGE_UPDATE` payload (such as
    `author` or `content` during pin-only or embed-unfurl updates) are omitted so
    stored columns are never clobbered. When `existing` is provided, searchable text
    from unchanged rich fields (`attachments`, `embeds`, `components_summary`, `poll`,
    `snapshots`) is preserved whenever `extra_search_text` is recomputed.
    """
    kwargs: dict[str, Any] = {}
    extra_parts: list[str] = []
    recompute_extra_text = (
        msg.attachments is not msgspec.UNSET
        or msg.embeds is not msgspec.UNSET
        or msg.components is not msgspec.UNSET
        or msg.poll is not msgspec.UNSET
        or msg.stickers is not msgspec.UNSET
        or (msg.message_snapshots is not msgspec.UNSET and bool(msg.message_snapshots))
    )

    if msg.content is not msgspec.UNSET:
        content_str = msg.content if msg.content is not None else ""
        kwargs["content"] = content_str
        kwargs["has_links"] = bool(_URL_IN_TEXT_RE.search(content_str))

    if msg.edited_timestamp is not msgspec.UNSET and msg.edited_timestamp is not None:
        kwargs["edited_at_ms"] = int(msg.edited_timestamp.timestamp() * 1000)

    if msg.is_pinned is not msgspec.UNSET:
        kwargs["is_pinned"] = bool(msg.is_pinned)

    if msg.flags is not msgspec.UNSET:
        kwargs["flags"] = int(msg.flags)

    if msg.mentions_everyone is not msgspec.UNSET:
        kwargs["mention_everyone"] = bool(msg.mentions_everyone)

    if msg.user_mentions is not msgspec.UNSET:
        kwargs["mention_user_ids"] = [int(uid) for uid in msg.user_mentions]

    if msg.role_mention_ids is not msgspec.UNSET:
        kwargs["mention_role_ids"] = [int(rid) for rid in msg.role_mention_ids]

    if msg.attachments is not msgspec.UNSET:
        kwargs["attachments"] = [_extract_attachment_dict_and_text(a, extra_parts) for a in msg.attachments]
    elif recompute_extra_text and existing is not None and existing.attachments:
        _append_stored_attachments_text(existing.attachments, extra_parts)

    if msg.embeds is not msgspec.UNSET:
        kwargs["embeds"] = [_extract_embed_dict_and_text(e, extra_parts) for e in msg.embeds]
    elif recompute_extra_text and existing is not None and existing.embeds:
        _append_stored_embeds_text(existing.embeds, extra_parts)

    if msg.components is not msgspec.UNSET:
        kwargs["components_summary"] = [_extract_component_summary_and_text(c, extra_parts) for c in msg.components]
    elif recompute_extra_text and existing is not None and existing.components_summary:
        _append_stored_components_text(existing.components_summary, extra_parts)

    if msg.poll is not msgspec.UNSET:
        kwargs["poll"] = _extract_poll_dict_and_text(msg.poll, extra_parts) if msg.poll is not None else None
    elif recompute_extra_text and existing is not None and existing.poll is not None:
        _append_stored_poll_text(existing.poll, extra_parts)

    if msg.reactions is not msgspec.UNSET:
        kwargs["reactions"] = _extract_reactions_list(msg.reactions)

    if msg.stickers is not msgspec.UNSET:
        kwargs["has_stickers"] = bool(msg.stickers)
        _extract_stickers_text(msg.stickers, extra_parts)

    if msg.message_snapshots is not msgspec.UNSET and msg.message_snapshots:
        for snap in msg.message_snapshots:
            _extract_snapshot_dict_and_text(snap, extra_parts)
    elif recompute_extra_text and existing is not None and existing.snapshots:
        _append_stored_snapshots_text(existing.snapshots, extra_parts)

    if recompute_extra_text:
        kwargs["extra_search_text"] = _join_search_parts(extra_parts)

    return kwargs


def channel_to_meta(ch: GuildChannel | GuildThreadChannel) -> ChannelMeta:
    """Convert a `GuildChannel` or `GuildThreadChannel` into `ChannelMeta`."""
    topic: str | None = getattr(ch, "topic", None)
    return ChannelMeta(
        channel_id=int(ch.id),
        guild_id=int(ch.guild_id),
        name=ch.name or str(int(ch.id)),
        channel_type=int(ch.type),
        parent_id=int(ch.parent_id) if ch.parent_id is not None else None,
        topic=topic,
    )


def guild_to_meta(g: PartialGuild) -> GuildMeta:
    """Convert a `PartialGuild` (including `GatewayGuild`, `RESTGuild`, `OwnGuild`) into `GuildMeta`."""
    member_count: int | None = None
    if isinstance(g, GatewayGuild) and g.member_count is not None:
        member_count = g.member_count
    elif isinstance(g, (RESTGuild, GuildPreview)) and g.approximate_member_count is not None:
        member_count = g.approximate_member_count
    else:
        approx = getattr(g, "approximate_member_count", None)
        if isinstance(approx, int):
            member_count = approx

    return GuildMeta(guild_id=int(g.id), name=g.name, member_count=member_count)


# ---------------------------------------------------------------------------
# Declarative Outbound Payload Builders
# ---------------------------------------------------------------------------


def _parse_iso_timestamp(raw: str | datetime.datetime | None) -> datetime.datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime.datetime):
        if raw.tzinfo is None:
            return raw.replace(tzinfo=datetime.UTC)
        return raw
    if isinstance(raw, str):  # pyright: ignore[reportUnnecessaryIsInstance]
        cleaned = raw.strip()
        if not cleaned:
            return None
        if cleaned.endswith(("Z", "z")):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.UTC)
        return dt
    msg = f"Invalid timestamp {raw!r}; expected ISO8601 string or datetime."
    raise ValueError(msg)


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return cast("Mapping[str, Any]", value)
    return None


def _as_sequence(value: Any) -> Sequence[Any] | None:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return cast("Sequence[Any]", value)
    return None


def _to_media_resource(raw: Any) -> Resource[Any]:
    if isinstance(raw, Resource):
        return cast("Resource[Any]", raw)
    cleaned = str(raw).strip()
    if not cleaned:
        msg = "Media/file reference cannot be empty."
        raise ValueError(msg)
    if cleaned.startswith(("http://", "https://", "attachment://")):
        return URL(cleaned)
    return File(cleaned)


def build_embed(spec: Mapping[str, Any]) -> Embed:
    """Build a Hikari `Embed` from a declarative dictionary specification."""
    title = str(spec["title"]) if spec.get("title") is not None else None
    description = str(spec["description"]) if spec.get("description") is not None else None
    url = str(spec["url"]) if spec.get("url") is not None else None
    color = parse_color(spec.get("color"))
    timestamp = _parse_iso_timestamp(spec.get("timestamp"))

    embed = Embed(title=title, description=description, url=url, color=color, timestamp=timestamp)

    footer = spec.get("footer")
    footer_map = _as_mapping(footer)
    if isinstance(footer, str):
        embed.set_footer(text=footer)
    elif footer_map is not None:
        footer_text = str(footer_map["text"]) if footer_map.get("text") is not None else None
        icon_raw = footer_map.get("icon_url") or footer_map.get("icon")
        icon_res = _to_media_resource(icon_raw) if icon_raw is not None else None
        embed.set_footer(text=footer_text, icon=icon_res)

    image = spec.get("image")
    image_map = _as_mapping(image)
    if isinstance(image, str):
        embed.set_image(_to_media_resource(image))
    elif image_map is not None and image_map.get("url") is not None:
        embed.set_image(_to_media_resource(image_map["url"]))

    thumbnail = spec.get("thumbnail")
    thumb_map = _as_mapping(thumbnail)
    if isinstance(thumbnail, str):
        embed.set_thumbnail(_to_media_resource(thumbnail))
    elif thumb_map is not None and thumb_map.get("url") is not None:
        embed.set_thumbnail(_to_media_resource(thumb_map["url"]))

    author = spec.get("author")
    author_map = _as_mapping(author)
    if isinstance(author, str):
        embed.set_author(name=author)
    elif author_map is not None:
        author_name = str(author_map["name"]) if author_map.get("name") is not None else None
        author_url = str(author_map["url"]) if author_map.get("url") is not None else None
        author_icon_raw = author_map.get("icon_url") or author_map.get("icon")
        author_icon = _to_media_resource(author_icon_raw) if author_icon_raw is not None else None
        embed.set_author(name=author_name, url=author_url, icon=author_icon)

    fields_seq = _as_sequence(spec.get("fields"))
    if fields_seq is not None:
        for field_item in fields_seq:
            field_spec = _as_mapping(field_item)
            if field_spec is None:
                msg = f"Embed field must be a mapping, got {field_item!r}."
                raise ValueError(msg)
            embed.add_field(
                name=str(field_spec.get("name", "")),
                value=str(field_spec.get("value", "")),
                inline=bool(field_spec.get("inline", False)),
            )

    return embed


def _coerce_emoji_obj(raw: Any) -> Emoji:
    if isinstance(raw, Emoji):
        return raw
    parsed = parse_emoji_input(str(raw))
    if isinstance(parsed, Emoji):
        return parsed
    return UnicodeEmoji(parsed)


def build_poll(spec: Mapping[str, Any]) -> special_endpoints_impl.PollBuilder:
    """Build a Discord `PollBuilder` from a declarative dictionary specification."""
    raw_question = spec.get("question")
    question_map = _as_mapping(raw_question)
    if question_map is not None:
        question_text = str(question_map.get("text", "")).strip()
    elif raw_question is not None:
        question_text = str(raw_question).strip()
    else:
        question_text = ""

    if not question_text:
        msg = "Poll specification requires a non-empty 'question'."
        raise ValueError(msg)

    raw_answers = _as_sequence(spec.get("answers"))
    if raw_answers is None or not raw_answers:
        msg = "Poll specification requires a non-empty 'answers' list."
        raise ValueError(msg)
    if len(raw_answers) > 10:
        msg = f"Poll specification supports between 1 and 10 answers, got {len(raw_answers)}."
        raise ValueError(msg)

    duration_raw = spec.get("duration_hours", spec.get("duration", 24))
    duration_hours = int(duration_raw)
    if not (1 <= duration_hours <= 768):
        msg = f"Poll duration_hours must be between 1 and 768 (32 days), got {duration_hours}."
        raise ValueError(msg)

    allow_multiselect = bool(spec.get("allow_multiselect", False))

    builder = special_endpoints_impl.PollBuilder(
        question_text=question_text, duration=duration_hours, allow_multiselect=allow_multiselect
    )

    for answer_entry in raw_answers:
        ans_map = _as_mapping(answer_entry)
        if isinstance(answer_entry, str):
            text = answer_entry.strip()
            if not text:
                msg = "Poll answer text cannot be empty."
                raise ValueError(msg)
            builder.add_answer(text=text)
        elif ans_map is not None:
            raw_text = ans_map.get("text")
            text_opt: serde.UnsetOr[str] = (
                str(raw_text) if raw_text is not None and str(raw_text) != "" else msgspec.UNSET
            )
            raw_emoji = ans_map.get("emoji")
            emoji_opt: serde.UnsetOr[Emoji] = _coerce_emoji_obj(raw_emoji) if raw_emoji is not None else msgspec.UNSET
            if text_opt is msgspec.UNSET and emoji_opt is msgspec.UNSET:
                msg = "Each poll answer mapping must specify 'text' and/or 'emoji'."
                raise ValueError(msg)
            builder.add_answer(text=text_opt, emoji=emoji_opt)
        else:
            msg = f"Unsupported poll answer entry: {answer_entry!r}."
            raise ValueError(msg)

    return builder


def build_attachment(spec: Mapping[str, Any] | str) -> Resource[Any]:
    """Build a Hikari `Resource` (`URL`, `File`, or `Bytes`) from a path/URL or mapping spec."""
    if isinstance(spec, str):
        cleaned = spec.strip()
        if not cleaned:
            msg = "Attachment string cannot be empty."
            raise ValueError(msg)
        if cleaned.startswith(("http://", "https://")):
            return URL(cleaned)
        return File(cleaned)

    if isinstance(spec, Mapping):  # pyright: ignore[reportUnnecessaryIsInstance]
        filename_raw = spec.get("filename")
        filename = str(filename_raw) if filename_raw is not None and str(filename_raw).strip() else None
        spoiler = bool(spec.get("spoiler", False))
        mimetype_raw = spec.get("content_type") or spec.get("mimetype")
        mimetype = str(mimetype_raw) if mimetype_raw is not None else None

        if spec.get("path") is not None:
            return File(str(spec["path"]), filename, spoiler=spoiler)

        if spec.get("content_text") is not None:
            data = str(spec["content_text"]).encode("utf-8")
            return Bytes(data, filename or "attachment.txt", mimetype, spoiler=spoiler)

        if spec.get("content_base64") is not None:
            raw_b64 = str(spec["content_base64"])
            try:
                decoded = base64.b64decode(raw_b64, validate=False)
            except Exception as exc:
                msg = f"Invalid base64 payload in attachment specification: {exc}"
                raise ValueError(msg) from exc
            return Bytes(decoded, filename or "attachment.bin", mimetype, spoiler=spoiler)

        if spec.get("url") is not None:
            return URL(str(spec["url"]), filename=filename)

        msg = "Attachment mapping must specify one of 'path', 'content_text', 'content_base64', or 'url'."
        raise ValueError(msg)

    msg = f"Unsupported attachment specification {spec!r}."
    raise ValueError(msg)


_BUTTON_STYLE_MAP: dict[str, ButtonStyle] = {
    "primary": ButtonStyle.PRIMARY,
    "blurple": ButtonStyle.PRIMARY,
    "secondary": ButtonStyle.SECONDARY,
    "grey": ButtonStyle.SECONDARY,
    "gray": ButtonStyle.SECONDARY,
    "success": ButtonStyle.SUCCESS,
    "green": ButtonStyle.SUCCESS,
    "danger": ButtonStyle.DANGER,
    "red": ButtonStyle.DANGER,
}


def _parse_interactive_button_style(raw: Any) -> ButtonStyle:
    if raw is None:
        return ButtonStyle.PRIMARY
    if isinstance(raw, ButtonStyle):
        if raw in (ButtonStyle.LINK, ButtonStyle.PREMIUM):
            msg = f"Interactive button cannot use style {raw.name}."
            raise ValueError(msg)
        return raw
    if isinstance(raw, int) and not isinstance(raw, bool):
        style = ButtonStyle(raw)
        if style in (ButtonStyle.LINK, ButtonStyle.PREMIUM):
            msg = f"Interactive button cannot use style {style.name}."
            raise ValueError(msg)
        return style
    if isinstance(raw, str):
        key = raw.strip().lower()
        if key in _BUTTON_STYLE_MAP:
            return _BUTTON_STYLE_MAP[key]
        if key.isdigit():
            return _parse_interactive_button_style(int(key))
    msg = f"Invalid interactive button style {raw!r}; expected primary/secondary/success/danger."
    raise ValueError(msg)


def _parse_spacing(raw: Any) -> serde.UnsetOr[SpacingType]:
    if raw is None:
        return msgspec.UNSET
    if isinstance(raw, SpacingType):
        return raw
    if isinstance(raw, int) and not isinstance(raw, bool):
        return SpacingType(raw)
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered == "small":
            return SpacingType.SMALL
        if lowered == "large":
            return SpacingType.LARGE
    msg = f"Invalid separator spacing {raw!r}; expected 'small' or 'large'."
    raise ValueError(msg)


def _build_button_component(
    spec: Mapping[str, Any],
) -> special_endpoints_impl.LinkButtonBuilder | special_endpoints_impl.InteractiveButtonBuilder:
    comp_type = str(spec.get("type", "button")).strip().lower()
    label_raw = spec.get("label")
    label: serde.UnsetOr[str] = str(label_raw) if label_raw is not None else msgspec.UNSET
    emoji_raw = spec.get("emoji")
    emoji: Emoji | str | msgspec.UnsetType = (
        parse_emoji_input(str(emoji_raw)) if emoji_raw is not None else msgspec.UNSET
    )
    disabled = bool(spec.get("disabled", spec.get("is_disabled", False)))

    if comp_type == "link_button" or spec.get("url") is not None:
        url = spec.get("url")
        if url is None or not str(url).strip():
            msg = "Link button requires a non-empty 'url'."
            raise ValueError(msg)
        return special_endpoints_impl.LinkButtonBuilder(url=str(url), label=label, emoji=emoji, is_disabled=disabled)

    custom_id = spec.get("custom_id")
    if custom_id is None or not str(custom_id).strip():
        msg = "Interactive button requires a non-empty 'custom_id' (or 'url' for a link button)."
        raise ValueError(msg)

    style = _parse_interactive_button_style(spec.get("style"))
    return special_endpoints_impl.InteractiveButtonBuilder(
        style=style, custom_id=str(custom_id), label=label, emoji=emoji, is_disabled=disabled
    )


def _build_thumbnail_component(spec: Mapping[str, Any]) -> special_endpoints_impl.ThumbnailComponentBuilder:
    media_raw = spec.get("media") or spec.get("url")
    if media_raw is None:
        msg = "Thumbnail component requires 'media' (or 'url')."
        raise ValueError(msg)
    desc_raw = spec.get("description")
    desc: serde.UnsetOr[str] = str(desc_raw) if desc_raw is not None else msgspec.UNSET
    spoiler = bool(spec.get("spoiler", False))
    return special_endpoints_impl.ThumbnailComponentBuilder(
        media=_to_media_resource(media_raw), description=desc, spoiler=spoiler
    )


def _build_action_row_item(spec: Mapping[str, Any]) -> special_endpoints_api.MessageActionRowBuilderComponentsT:
    comp_type = str(spec.get("type", "button")).strip().lower()
    if comp_type in ("button", "link_button", "interactive_button"):
        return _build_button_component(spec)

    custom_id_raw = spec.get("custom_id")
    if custom_id_raw is None or not str(custom_id_raw).strip():
        msg = f"Select menu {comp_type!r} requires a non-empty 'custom_id'."
        raise ValueError(msg)
    custom_id = str(custom_id_raw)
    placeholder_raw = spec.get("placeholder")
    placeholder: serde.UnsetOr[str] = str(placeholder_raw) if placeholder_raw is not None else msgspec.UNSET
    min_values: serde.UnsetOr[int] = int(spec["min_values"]) if spec.get("min_values") is not None else msgspec.UNSET
    max_values: serde.UnsetOr[int] = int(spec["max_values"]) if spec.get("max_values") is not None else msgspec.UNSET
    disabled: serde.UnsetOr[bool] = (
        bool(spec.get("disabled", spec.get("is_disabled")))
        if ("disabled" in spec or "is_disabled" in spec)
        else msgspec.UNSET
    )

    if comp_type in ("text_select", "string_select", "select", "text_select_menu"):
        options_raw = _as_sequence(spec.get("options"))
        if options_raw is None or not options_raw:
            msg = "Text select menu requires a non-empty 'options' list."
            raise ValueError(msg)
        option_builders: list[special_endpoints_api.SelectOptionBuilder] = []
        for opt in options_raw:
            opt_map = _as_mapping(opt)
            if isinstance(opt, str):
                option_builders.append(special_endpoints_impl.SelectOptionBuilder(label=opt, value=opt))
            elif opt_map is not None:
                opt_label = str(opt_map["label"])
                opt_value = str(opt_map.get("value", opt_label))
                opt_desc: serde.UnsetOr[str] = (
                    str(opt_map["description"]) if opt_map.get("description") is not None else msgspec.UNSET
                )
                opt_emoji: Emoji | str | msgspec.UnsetType = (
                    parse_emoji_input(str(opt_map["emoji"])) if opt_map.get("emoji") is not None else msgspec.UNSET
                )
                is_def = bool(opt_map["default"]) if "default" in opt_map else bool(opt_map.get("is_default", False))
                option_builders.append(
                    special_endpoints_impl.SelectOptionBuilder(
                        label=opt_label, value=opt_value, description=opt_desc, emoji=opt_emoji, is_default=is_def
                    )
                )
            else:
                msg = f"Invalid select option {opt!r}."
                raise ValueError(msg)
        return special_endpoints_impl.TextSelectMenuBuilder(
            custom_id=custom_id,
            options=option_builders,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=disabled,
        )

    if comp_type in ("user_select", "user_select_menu"):
        return special_endpoints_impl.UserSelectMenuBuilder(
            custom_id=custom_id,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=disabled,
        )

    if comp_type in ("role_select", "role_select_menu"):
        return special_endpoints_impl.RoleSelectMenuBuilder(
            custom_id=custom_id,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=disabled,
        )

    if comp_type in ("mentionable_select", "mentionable_select_menu"):
        return special_endpoints_impl.MentionableSelectMenuBuilder(
            custom_id=custom_id,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=disabled,
        )

    if comp_type in ("channel_select", "channel_select_menu"):
        ch_types_raw = _as_sequence(spec.get("channel_types"))
        ch_types: serde.UnsetOr[Sequence[ChannelType]] = msgspec.UNSET
        if ch_types_raw is not None:
            parsed_types: list[ChannelType] = []
            for ct in ch_types_raw:
                if isinstance(ct, ChannelType):
                    parsed_types.append(ct)
                elif isinstance(ct, int):
                    parsed_types.append(ChannelType(ct))
                elif isinstance(ct, str):
                    parsed_types.append(ChannelType[ct.strip().upper()])
            ch_types = parsed_types
        return special_endpoints_impl.ChannelSelectMenuBuilder(
            custom_id=custom_id,
            channel_types=ch_types,
            placeholder=placeholder,
            min_values=min_values,
            max_values=max_values,
            is_disabled=disabled,
        )

    msg = f"Unsupported action_row child component type {comp_type!r}."
    raise ValueError(msg)


def _build_container_child(spec: Mapping[str, Any]) -> special_endpoints_api.ContainerBuilderComponentsT:
    comp_type = str(spec.get("type", "")).strip().lower()

    if comp_type == "text_display":
        if "content" not in spec or spec["content"] is None:
            msg = "text_display component requires 'content'."
            raise ValueError(msg)
        return special_endpoints_impl.TextDisplayComponentBuilder(content=str(spec["content"]))

    if comp_type == "separator":
        divider: serde.UnsetOr[bool] = bool(spec["divider"]) if spec.get("divider") is not None else msgspec.UNSET
        spacing = _parse_spacing(spec.get("spacing"))
        return special_endpoints_impl.SeparatorComponentBuilder(spacing=spacing, divider=divider)

    if comp_type == "section":
        raw_sub = _as_sequence(spec.get("components", ()))
        if raw_sub is None:
            msg = "section 'components' must be a sequence of text_display specs."
            raise ValueError(msg)
        text_builders: list[special_endpoints_api.SectionBuilderComponentsT] = []
        for sub in raw_sub:
            sub_map = _as_mapping(sub)
            if isinstance(sub, str):
                text_builders.append(special_endpoints_impl.TextDisplayComponentBuilder(content=sub))
            elif sub_map is not None:
                sub_type = str(sub_map.get("type", "text_display")).strip().lower()
                if sub_type != "text_display":
                    msg = f"section children must be 'text_display', got {sub_type!r}."
                    raise ValueError(msg)
                text_builders.append(
                    special_endpoints_impl.TextDisplayComponentBuilder(content=str(sub_map.get("content", "")))
                )
            else:
                msg = f"Invalid section child {sub!r}."
                raise ValueError(msg)

        if not (1 <= len(text_builders) <= 3):
            msg = f"section component requires between 1 and 3 'text_display' children, got {len(text_builders)}."
            raise ValueError(msg)

        acc_spec = _as_mapping(spec.get("accessory"))
        if acc_spec is None:
            msg = "section component requires an 'accessory' mapping (thumbnail or button)."
            raise ValueError(msg)
        acc_type = str(acc_spec.get("type", "")).strip().lower()
        if acc_type == "thumbnail":
            accessory: special_endpoints_api.SectionBuilderAccessoriesT = _build_thumbnail_component(acc_spec)
        elif acc_type in ("button", "link_button", "interactive_button"):
            accessory = _build_button_component(acc_spec)
        else:
            msg = f"section accessory must be 'thumbnail' or button, got {acc_type!r}."
            raise ValueError(msg)

        return special_endpoints_impl.SectionComponentBuilder(components=text_builders, accessory=accessory)

    if comp_type == "media_gallery":
        raw_items = _as_sequence(spec.get("items"))
        if raw_items is None or not raw_items:
            msg = "media_gallery component requires a non-empty 'items' list."
            raise ValueError(msg)
        item_builders: list[special_endpoints_api.MediaGalleryItemBuilder] = []
        for item in raw_items:
            item_map = _as_mapping(item)
            if isinstance(item, str):
                item_builders.append(special_endpoints_impl.MediaGalleryItemBuilder(media=_to_media_resource(item)))
            elif item_map is not None:
                media_val = item_map.get("media") or item_map.get("url")
                if media_val is None:
                    msg = "media_gallery item requires 'media' (or 'url')."
                    raise ValueError(msg)
                desc_opt: serde.UnsetOr[str] = (
                    str(item_map["description"]) if item_map.get("description") is not None else msgspec.UNSET
                )
                item_builders.append(
                    special_endpoints_impl.MediaGalleryItemBuilder(
                        media=_to_media_resource(media_val),
                        description=desc_opt,
                        spoiler=bool(item_map.get("spoiler", False)),
                    )
                )
            else:
                msg = f"Invalid media_gallery item {item!r}."
                raise ValueError(msg)
        if not (1 <= len(item_builders) <= 10):
            msg = f"media_gallery component supports between 1 and 10 items, got {len(item_builders)}."
            raise ValueError(msg)
        return special_endpoints_impl.MediaGalleryComponentBuilder(items=item_builders)

    if comp_type == "file":
        file_raw = spec.get("file") or spec.get("url")
        if file_raw is None:
            msg = "file component requires 'file' (e.g. 'attachment://report.pdf')."
            raise ValueError(msg)
        file_ref = file_raw.url if isinstance(file_raw, URL) else str(file_raw).strip()
        if not file_ref.startswith("attachment://") or not file_ref[len("attachment://") :].strip():
            msg = (
                f"file component 'file' must be an 'attachment://<filename>' reference "
                f"(got {file_raw!r}); attach the file in 'attachments' and reference 'attachment://<filename>'."
            )
            raise ValueError(msg)
        return special_endpoints_impl.FileComponentBuilder(
            file=_to_media_resource(file_ref), spoiler=bool(spec.get("spoiler", False))
        )

    if comp_type in ("action_row", "row"):
        raw_children = _as_sequence(spec.get("components"))
        if raw_children is None or not raw_children:
            msg = "action_row component requires a non-empty 'components' list."
            raise ValueError(msg)
        row = special_endpoints_impl.MessageActionRowBuilder()
        for child_item in raw_children:
            child_spec = _as_mapping(child_item)
            if child_spec is None:
                msg = f"action_row child must be a mapping, got {child_item!r}."
                raise ValueError(msg)
            row.add_component(_build_action_row_item(child_spec))
        return row

    msg = f"Unsupported component type {comp_type!r}."
    raise ValueError(msg)


def build_components(specs: Sequence[Mapping[str, Any]]) -> list[special_endpoints_api.ComponentBuilder]:
    """Build top-level Discord Components V2 + ActionRow builders from declarative specs."""
    builders: list[special_endpoints_api.ComponentBuilder] = []
    for spec in specs:
        comp_type = str(spec.get("type", "")).strip().lower()
        if comp_type == "container":
            raw_children = _as_sequence(spec.get("components"))
            if raw_children is None or not raw_children:
                msg = "container component requires a non-empty 'components' list."
                raise ValueError(msg)
            parsed_accent = parse_color(spec.get("accent_color"))
            accent: serde.UnsetOr[Color] = parsed_accent if parsed_accent is not None else msgspec.UNSET
            child_builders: list[special_endpoints_api.ContainerBuilderComponentsT] = []
            for child_item in raw_children:
                child_spec = _as_mapping(child_item)
                if child_spec is None:
                    msg = f"container child must be a mapping, got {child_item!r}."
                    raise ValueError(msg)
                child_builders.append(_build_container_child(child_spec))
            builders.append(
                special_endpoints_impl.ContainerComponentBuilder(
                    accent_color=accent, spoiler=bool(spec.get("spoiler", False)), components=child_builders
                )
            )
        else:
            builders.append(_build_container_child(spec))
    return builders


def _normalize_mention_targets(raw: bool | Sequence[str | int]) -> bool | list[Snowflake]:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (str, bytes)):
        msg = "Mention target list must be a boolean or sequence of IDs, not a bare string."
        raise ValueError(msg)
    return [parse_snowflake(item) for item in raw]


def build_safe_mentions(
    *,
    allow_everyone: bool = False,
    allow_users: bool | Sequence[str | int] = True,
    allow_roles: bool | Sequence[str | int] = False,
    reply_mention: bool = True,
) -> dict[str, Any]:
    """Return explicit mention-control kwargs blocking `@everyone`/`@here` and `@role` pings by default."""
    return {
        "mentions_everyone": bool(allow_everyone),
        "user_mentions": _normalize_mention_targets(allow_users),
        "role_mentions": _normalize_mention_targets(allow_roles),
        "mentions_reply": bool(reply_mention),
    }
