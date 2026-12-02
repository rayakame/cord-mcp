"""Read-only Discord message reading, context resolution, FTS5 search, and local SQLite backfill MCP tools."""

import contextlib
import datetime
import inspect
from collections.abc import AsyncIterable
from typing import Any, Literal, cast

import msgspec

from cord_mcp.discord import serde
from cord_mcp.discord.emojis import CustomEmoji
from cord_mcp.discord.errors import ForbiddenError, NotFoundError
from cord_mcp.discord.messages import PinnedMessage
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.discord.users import User
from cord_mcp.mcp.common import EngineGetter, register_tool
from cord_mcp.mcp.protocol import MCPServer
from cord_mcp.runtime.converters import message_to_stored, parse_emoji_input, parse_optional_snowflake, parse_snowflake
from cord_mcp.runtime.engine import BackfillMode, CordMCPEngine
from cord_mcp.runtime.serializers import serialize_stored_message, serialize_user
from cord_mcp.store.models import ChannelSyncState, SearchQuery, StoredMessage

__all__ = ["register_messages_read_tools"]


def _opt_sf_str(value: int | Snowflake | None) -> str | None:
    if value is None:
        return None
    return str(int(value))


def _ms_to_iso(timestamp_ms: int | None) -> str | None:
    if timestamp_ms is None:
        return None
    return datetime.datetime.fromtimestamp(timestamp_ms / 1000.0, tz=datetime.UTC).isoformat()


def _parse_iso_datetime(raw: str | None, *, param_name: str) -> datetime.datetime | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.endswith(("Z", "z")):
        cleaned = f"{cleaned[:-1]}+00:00"
    try:
        dt = datetime.datetime.fromisoformat(cleaned)
    except ValueError as exc:
        msg = f"Invalid ISO-8601 timestamp for {param_name!r}: {raw!r}."
        raise ValueError(msg) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.UTC)
    return dt


def _parse_iso_ms(raw: str | None, *, param_name: str) -> int | None:
    dt = _parse_iso_datetime(raw, param_name=param_name)
    if dt is None:
        return None
    return int(dt.timestamp() * 1000)


async def _collect_async_items(source: Any, *, limit: int) -> list[Any]:
    """Collect up to `limit` items from a Hikari `LazyIterator`, async iterable, awaitable, or sequence."""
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
        if isinstance(resolved, AsyncIterable):
            return await _collect_async_items(resolved, limit=limit)
        return list(resolved)[:limit]

    return list(source)[:limit]


async def _resolve_context_names(
    engine: CordMCPEngine, channel_id: int, guild_id: int | None
) -> tuple[str | None, str | None]:
    """Resolve optional display `channel_name` and `guild_name` from Gateway cache or SQLite metadata."""
    channel_name: str | None = None
    guild_name: str | None = None

    if engine.cache is not None:
        ch = engine.cache.get_guild_channel(Snowflake(channel_id)) or engine.cache.get_thread(Snowflake(channel_id))
        if ch is not None:
            channel_name = ch.name
        if guild_id is not None:
            g = engine.cache.get_guild(Snowflake(guild_id))
            if g is not None:
                guild_name = g.name

    if engine.store.is_open:
        if channel_name is None:
            ch_meta = await engine.store.get_channel_meta(channel_id)
            if ch_meta is not None:
                channel_name = ch_meta.name
        if guild_name is None and guild_id is not None:
            g_meta = await engine.store.get_guild_meta(guild_id)
            if g_meta is not None:
                guild_name = g_meta.name

    return (channel_name, guild_name)


def _serialize_sync_state(state: ChannelSyncState, *, channel_name: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "channel_id": str(state.channel_id),
        "guild_id": _opt_sf_str(state.guild_id),
        "oldest_message_id": _opt_sf_str(state.oldest_message_id),
        "newest_message_id": _opt_sf_str(state.newest_message_id),
        "indexed_count": state.indexed_count,
        "fully_backfilled": state.fully_backfilled,
        "last_synced_at_ms": state.last_synced_at_ms,
        "last_synced_at": _ms_to_iso(state.last_synced_at_ms),
    }
    if channel_name is not None:
        out["channel_name"] = channel_name
    return out


def register_messages_read_tools(server: MCPServer[Any], get_engine: EngineGetter) -> None:
    """Register all 10 read-only message reading, context, poll, reaction, FTS5 search, and backfill tools."""

    @register_tool(server, title="Get Single Message", read_only=True)
    async def get_message(channel_id: str, message_id: str, prefer_store: bool = False) -> dict[str, Any]:
        """Fetch a single Discord message by ID from a channel (optionally checking the local SQLite store first).

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            message_id: Discord message Snowflake ID as a string.
            prefer_store: If True, return the locally indexed message when available without an HTTP request.

        Returns:
            Serialized message object with author, content, timestamps, embeds, attachments, reactions,
            poll, components, and reply/forward references.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        guild_id = await engine.ensure_channel_access(cid)
        channel_name, guild_name = await _resolve_context_names(engine, int(cid), guild_id)

        if prefer_store and engine.store.is_open:
            cached_msg = await engine.store.get_message(int(mid))
            if cached_msg is not None and cached_msg.channel_id == int(cid):
                return serialize_stored_message(cached_msg, channel_name=channel_name, guild_name=guild_name)

        raw_msg = await engine.rest.fetch_message(cid, mid)
        stored = message_to_stored(raw_msg, guild_id_override=guild_id)
        if engine.config.auto_index_rest and engine.store.is_open:
            await engine.store.upsert_message(stored)

        return serialize_stored_message(stored, channel_name=channel_name, guild_name=guild_name)

    @register_tool(server, title="Read Channel Messages", read_only=True)
    async def read_channel_messages(
        channel_id: str,
        limit: int = 50,
        before_message_id: str | None = None,
        after_message_id: str | None = None,
        around_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Read channel or thread messages in chronological order (1..1000) with cursor pagination.

        Fetched messages are automatically indexed into the local SQLite FTS5 store when enabled.
        Specify at most one pagination cursor (`before_message_id`, `after_message_id`, or `around_message_id`).

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            limit: Number of messages to fetch (1..1000, default 50; capped at 100 when `around_message_id` is set).
            before_message_id: Fetch messages strictly older than this message ID.
            after_message_id: Fetch messages strictly newer than this message ID.
            around_message_id: Fetch messages centered around this message ID.

        Returns:
            JSON object with `channel_id`, `count`, `oldest_message_id`, `newest_message_id`, and `messages`.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        before = parse_optional_snowflake(before_message_id)
        after = parse_optional_snowflake(after_message_id)
        around = parse_optional_snowflake(around_message_id)

        stored_msgs = await engine.read_channel_messages(cid, limit=limit, before=before, after=after, around=around)

        guild_id = stored_msgs[0].guild_id if stored_msgs else None
        channel_name, guild_name = await _resolve_context_names(engine, int(cid), guild_id)
        serialized = [
            serialize_stored_message(m, channel_name=channel_name, guild_name=guild_name) for m in stored_msgs
        ]

        return {
            "channel_id": str(int(cid)),
            "count": len(serialized),
            "oldest_message_id": str(stored_msgs[0].message_id) if stored_msgs else None,
            "newest_message_id": str(stored_msgs[-1].message_id) if stored_msgs else None,
            "messages": serialized,
        }

    @register_tool(server, title="Get Message Context & Reply Chain", read_only=True)
    async def get_message_context(
        channel_id: str, message_id: str, window_size: int = 20, resolve_reply_chain_depth: int = 3
    ) -> dict[str, Any]:
        """Fetch both the surrounding message neighborhood and the parent reply chain for a target message.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            message_id: Target Discord message Snowflake ID as a string.
            window_size: Total number of messages around `message_id` to fetch (1..100, default 20).
            resolve_reply_chain_depth: Maximum ancestor hops to walk along `reply_to_id` (0..20, default 3).

        Returns:
            JSON object with `target_message`, `reply_chain` (ordered oldest ancestor -> immediate parent),
            `unresolved_reply_to_id` (if truncated/deleted), and chronological `messages` neighborhood.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        clamped_window = max(1, min(100, int(window_size)))
        clamped_depth = max(0, min(20, int(resolve_reply_chain_depth)))

        guild_id = await engine.ensure_channel_access(cid)
        window_msgs = await engine.read_channel_messages(cid, limit=clamped_window, around=mid)
        window_by_id: dict[int, StoredMessage] = {m.message_id: m for m in window_msgs}

        target_msg = window_by_id.get(int(mid))
        if target_msg is None and engine.store.is_open:
            from_store = await engine.store.get_message(int(mid))
            if from_store is not None and from_store.channel_id == int(cid):
                target_msg = from_store
        if target_msg is None:
            raw_target = await engine.rest.fetch_message(cid, mid)
            target_msg = message_to_stored(raw_target, guild_id_override=guild_id)
            if engine.config.auto_index_rest and engine.store.is_open:
                await engine.store.upsert_message(target_msg)

        ancestors_newest_first: list[StoredMessage] = []
        visited_ids: set[int] = {target_msg.message_id}
        current_reply_id = target_msg.reply_to_id
        unresolved_reply_to_id: str | None = None

        for _ in range(clamped_depth):
            if current_reply_id is None or current_reply_id in visited_ids:
                break
            visited_ids.add(current_reply_id)

            parent_msg = window_by_id.get(current_reply_id)
            if parent_msg is None and engine.store.is_open:
                stored_parent = await engine.store.get_message(current_reply_id)
                if (
                    stored_parent is not None
                    and stored_parent.channel_id == int(cid)
                    and engine.config.is_guild_allowed(
                        stored_parent.guild_id if stored_parent.guild_id is not None else guild_id
                    )
                ):
                    parent_msg = stored_parent

            if parent_msg is None:
                with contextlib.suppress(ForbiddenError, NotFoundError):
                    fetched_parent = await engine.rest.fetch_message(cid, Snowflake(current_reply_id))
                    parent_msg = message_to_stored(fetched_parent, guild_id_override=guild_id)
                    if engine.config.auto_index_rest and engine.store.is_open:
                        await engine.store.upsert_message(parent_msg)

            if parent_msg is None:
                unresolved_reply_to_id = str(current_reply_id)
                break

            ancestors_newest_first.append(parent_msg)
            current_reply_id = parent_msg.reply_to_id

        reply_chain = list(reversed(ancestors_newest_first))
        channel_name, guild_name = await _resolve_context_names(engine, int(cid), guild_id)

        return {
            "channel_id": str(int(cid)),
            "target_message_id": str(int(mid)),
            "target_message": serialize_stored_message(target_msg, channel_name=channel_name, guild_name=guild_name),
            "reply_chain_count": len(reply_chain),
            "reply_chain": [
                serialize_stored_message(m, channel_name=channel_name, guild_name=guild_name) for m in reply_chain
            ],
            "unresolved_reply_to_id": unresolved_reply_to_id,
            "window_count": len(window_msgs),
            "oldest_window_message_id": str(window_msgs[0].message_id) if window_msgs else None,
            "newest_window_message_id": str(window_msgs[-1].message_id) if window_msgs else None,
            "messages": [
                serialize_stored_message(m, channel_name=channel_name, guild_name=guild_name) for m in window_msgs
            ],
        }

    @register_tool(server, title="List Pinned Messages", read_only=True)
    async def list_pinned_messages(channel_id: str, limit: int = 50, before_iso: str | None = None) -> dict[str, Any]:
        """List pinned messages in a channel or thread with pin timestamps, auto-indexing into SQLite.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            limit: Maximum number of pinned messages to return (1..250, default 50).
            before_iso: Optional ISO-8601 timestamp cursor to fetch pins pinned before that time.

        Returns:
            JSON object with `channel_id`, `count`, `oldest_pinned_at`, and `pins` (each containing
            `pinned_at` ISO timestamp and serialized `message`).
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        guild_id = await engine.ensure_channel_access(cid)
        clamped_limit = max(1, min(250, int(limit)))

        parsed_before = _parse_iso_datetime(before_iso, param_name="before_iso")
        before_arg: serde.UnsetOr[datetime.datetime] = parsed_before if parsed_before is not None else msgspec.UNSET

        raw_pins: list[PinnedMessage] = await _collect_async_items(
            engine.rest.fetch_pins(cid, before=before_arg), limit=clamped_limit
        )

        channel_name, guild_name = await _resolve_context_names(engine, int(cid), guild_id)
        stored_list: list[StoredMessage] = []
        pins_out: list[dict[str, Any]] = []

        for pin in raw_pins:
            stored = message_to_stored(pin.message, guild_id_override=guild_id)
            stored.is_pinned = True
            stored_list.append(stored)
            pins_out.append(
                {
                    "pinned_at": pin.pinned_at.isoformat(),
                    "message": serialize_stored_message(stored, channel_name=channel_name, guild_name=guild_name),
                }
            )

        if engine.config.auto_index_rest and engine.store.is_open and stored_list:
            await engine.store.upsert_messages(stored_list)

        return {
            "channel_id": str(int(cid)),
            "count": len(pins_out),
            "oldest_pinned_at": pins_out[-1]["pinned_at"] if pins_out else None,
            "pins": pins_out,
        }

    @register_tool(server, title="List Reaction Users", read_only=True)
    async def list_reaction_users(channel_id: str, message_id: str, emoji: str, limit: int = 100) -> dict[str, Any]:
        """List users who reacted with a specific Unicode or custom emoji on a message.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            message_id: Discord message Snowflake ID as a string.
            emoji: Unicode emoji (e.g. `"👍"`) or custom emoji (`"name:123456"` or `"<:name:123456>"`).
            limit: Maximum number of users to fetch (1..500, default 100).

        Returns:
            JSON object with `channel_id`, `message_id`, `emoji`, `count`, and `users`.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        await engine.ensure_channel_access(cid)

        parsed_emoji = parse_emoji_input(emoji)
        clamped_limit = max(1, min(500, int(limit)))

        users_raw: list[User] = await _collect_async_items(
            engine.rest.fetch_reactions_for_emoji(cid, mid, parsed_emoji), limit=clamped_limit
        )
        emoji_label = (
            f"{parsed_emoji.name}:{int(parsed_emoji.id)}"
            if isinstance(parsed_emoji, CustomEmoji)
            else str(parsed_emoji)
        )
        users_out = [serialize_user(u) for u in users_raw]

        return {
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "emoji": emoji_label,
            "count": len(users_out),
            "users": users_out,
        }

    @register_tool(server, title="Get Poll Results & Voters", read_only=True)
    async def get_poll_results(
        channel_id: str, message_id: str, include_voters: bool = True, voters_limit_per_answer: int = 50
    ) -> dict[str, Any]:
        """Fetch live Discord poll results and optionally list voters for each poll answer.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            message_id: Discord message Snowflake ID containing the poll.
            include_voters: Fetch user profiles of voters per answer via `fetch_poll_voters`.
            voters_limit_per_answer: Max voters to retrieve per answer (1..100, default 50).

        Returns:
            JSON object with `question`, `allow_multiselect`, `is_finalized`, `expiry`, `total_votes`,
            and `answers` (each with `id`, `text`, `emoji`, `votes`, `me_voted`, and optional `voters`).
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        mid = parse_snowflake(message_id)
        guild_id = await engine.ensure_channel_access(cid)

        msg = await engine.rest.fetch_message(cid, mid)
        if engine.config.auto_index_rest and engine.store.is_open:
            await engine.store.upsert_message(message_to_stored(msg, guild_id_override=guild_id))

        if msg.poll is None:
            err_msg = f"Message {int(mid)} in channel {int(cid)} does not contain a poll."
            raise ValueError(err_msg)

        poll = msg.poll
        counts_by_id: dict[int, tuple[int, bool]] = {}
        is_finalized = False
        if poll.results is not None:
            is_finalized = poll.results.is_finalized
            for ac in poll.results.answer_counts:
                counts_by_id[ac.id] = (ac.count, ac.me_voted)

        voter_limit = max(1, min(100, int(voters_limit_per_answer)))
        answers_out: list[dict[str, Any]] = []
        total_votes = 0

        for answer in poll.answers:
            ans_id = answer.answer_id
            vote_count, me_voted = counts_by_id.get(ans_id, (0, False))
            emoji_obj = answer.poll_media.emoji
            emoji_str = (
                f"{emoji_obj.name}:{int(emoji_obj.id)}"
                if isinstance(emoji_obj, CustomEmoji)
                else (str(emoji_obj) if emoji_obj is not None else None)
            )

            ans_dict: dict[str, Any] = {
                "id": ans_id,
                "text": answer.poll_media.text or "",
                "emoji": emoji_str,
                "votes": vote_count,
                "me_voted": me_voted,
            }

            if include_voters:
                voters = await engine.rest.fetch_poll_voters(cid, mid, ans_id, limit=voter_limit)
                serialized_voters = [serialize_user(u) for u in voters]
                ans_dict["voters_fetched_count"] = len(serialized_voters)
                ans_dict["voters"] = serialized_voters
                if vote_count == 0 and serialized_voters:
                    vote_count = len(serialized_voters)
                    ans_dict["votes"] = vote_count

            total_votes += vote_count
            answers_out.append(ans_dict)

        return {
            "channel_id": str(int(cid)),
            "message_id": str(int(mid)),
            "question": poll.question.text or "",
            "allow_multiselect": poll.allow_multiselect,
            "is_finalized": is_finalized,
            "expiry": poll.expiry.isoformat() if poll.expiry is not None else None,
            "total_votes": total_votes,
            "answers": answers_out,
        }

    @register_tool(server, title="Search Indexed Messages (FTS5)", read_only=True)
    async def search_messages(
        query: str | None = None,
        raw_fts: bool = False,
        guild_id: str | None = None,
        channel_ids: list[str] | None = None,
        author_ids: list[str] | None = None,
        exclude_author_ids: list[str] | None = None,
        include_bots: bool = True,
        mentions_user_id: str | None = None,
        mentions_role_id: str | None = None,
        mention_everyone: bool | None = None,
        reply_to_id: str | None = None,
        before_message_id: str | None = None,
        after_message_id: str | None = None,
        before_iso: str | None = None,
        after_iso: str | None = None,
        is_pinned: bool | None = None,
        has_attachments: bool | None = None,
        has_embeds: bool | None = None,
        has_links: bool | None = None,
        has_poll: bool | None = None,
        has_components: bool | None = None,
        is_forwarded: bool | None = None,
        sort: Literal["relevance", "newest", "oldest"] = "relevance",
        limit: int = 50,
        offset: int = 0,
        auto_backfill_if_empty: bool = False,
        auto_backfill_max_messages: int = 300,
    ) -> dict[str, Any]:
        """Search locally indexed Discord messages using SQLite FTS5 BM25 ranking and structured filters.

        Supports natural-language queries, `"exact phrases"`, `prefix*`, and `-excluded` terms across
        message content, embed titles/descriptions/fields, attachment filenames, polls, and components.

        Args:
            query: Optional search query text (phrases, `prefix*`, `-negation`). Omit for filter-only queries.
            raw_fts: Interpret `query` as raw SQLite FTS5 MATCH syntax (falls back safely on syntax error).
            guild_id: Optional guild Snowflake ID filter.
            channel_ids: Optional list of channel/thread Snowflake IDs to restrict search to.
            author_ids: Optional list of author user Snowflake IDs to include.
            exclude_author_ids: Optional list of author user Snowflake IDs to exclude.
            include_bots: Include messages authored by bots (default True).
            mentions_user_id: Filter messages mentioning a specific user Snowflake ID.
            mentions_role_id: Filter messages mentioning a specific role Snowflake ID.
            mention_everyone: Filter messages with/without `@everyone` or `@here`.
            reply_to_id: Filter messages replying directly to a specific message ID.
            before_message_id: Filter messages strictly older than this message ID.
            after_message_id: Filter messages strictly newer than this message ID.
            before_iso: Filter messages created strictly before this ISO-8601 timestamp.
            after_iso: Filter messages created strictly after this ISO-8601 timestamp.
            is_pinned: Filter pinned (`True`) or unpinned (`False`) messages.
            has_attachments: Filter messages with (`True`) or without (`False`) file attachments.
            has_embeds: Filter messages with/without embeds.
            has_links: Filter messages with/without HTTP(S) links.
            has_poll: Filter messages with/without polls.
            has_components: Filter messages with/without interactive components.
            is_forwarded: Filter forwarded messages (`True`) or non-forwarded (`False`).
            sort: Sort order: `"relevance"` (BM25), `"newest"`, or `"oldest"`.
            limit: Maximum hits per page (1..500, default 50).
            offset: Pagination offset (default 0).
            auto_backfill_if_empty: Automatically backfill target channel(s) or guild if 0 hits/messages exist.
            auto_backfill_max_messages: Max messages per channel to backfill when `auto_backfill_if_empty=True`.

        Returns:
            JSON object with `hits` (`score`, `snippet`, `channel_name`, `guild_name`, `message`),
            `total_matches`, `has_more`, and `query_time_ms`.
        """
        if sort not in ("relevance", "newest", "oldest"):
            msg = f"Invalid sort {sort!r}; expected 'relevance', 'newest', or 'oldest'."
            raise ValueError(msg)

        engine = get_engine()
        parsed_gid_sf = parse_optional_snowflake(guild_id)
        explicit_gid = int(parsed_gid_sf) if parsed_gid_sf is not None else None
        if explicit_gid is not None:
            engine.require_guild_allowed(explicit_gid)

        explicit_cids: list[int] | None = None
        if channel_ids is not None:
            explicit_cids = [int(parse_snowflake(c)) for c in channel_ids]
            for cid in explicit_cids:
                await engine.ensure_channel_access(cid)

        parsed_aids = [int(parse_snowflake(a)) for a in author_ids] if author_ids is not None else None
        parsed_ex_aids = (
            [int(parse_snowflake(a)) for a in exclude_author_ids] if exclude_author_ids is not None else None
        )
        parsed_mentions_uid = parse_optional_snowflake(mentions_user_id)
        parsed_mentions_rid = parse_optional_snowflake(mentions_role_id)
        parsed_reply_id = parse_optional_snowflake(reply_to_id)
        parsed_before_id = parse_optional_snowflake(before_message_id)
        parsed_after_id = parse_optional_snowflake(after_message_id)
        before_ts_ms = _parse_iso_ms(before_iso, param_name="before_iso")
        after_ts_ms = _parse_iso_ms(after_iso, param_name="after_iso")

        allowed_gids = engine.config.allowed_guild_ids
        effective_gid = explicit_gid
        effective_gids: list[int] | None = None
        effective_cids: list[int] | None = explicit_cids

        if allowed_gids is not None and effective_gid is None:
            if len(allowed_gids) == 1:
                effective_gid = next(iter(allowed_gids))
            else:
                effective_gids = sorted(allowed_gids)

        def _make_search_query(cids_override: list[int] | None) -> SearchQuery:
            return SearchQuery(
                query=query,
                raw_fts=raw_fts,
                guild_id=effective_gid,
                guild_ids=effective_gids,
                channel_ids=cids_override,
                author_ids=parsed_aids,
                exclude_author_ids=parsed_ex_aids,
                include_bots=include_bots,
                mentions_user_id=int(parsed_mentions_uid) if parsed_mentions_uid is not None else None,
                mentions_role_id=int(parsed_mentions_rid) if parsed_mentions_rid is not None else None,
                mention_everyone=mention_everyone,
                reply_to_id=int(parsed_reply_id) if parsed_reply_id is not None else None,
                before_id=int(parsed_before_id) if parsed_before_id is not None else None,
                after_id=int(parsed_after_id) if parsed_after_id is not None else None,
                before_timestamp_ms=before_ts_ms,
                after_timestamp_ms=after_ts_ms,
                is_pinned=is_pinned,
                has_attachments=has_attachments,
                has_embeds=has_embeds,
                has_links=has_links,
                has_poll=has_poll,
                has_components=has_components,
                is_forwarded=is_forwarded,
                sort=sort,
                limit=limit,
                offset=offset,
            )

        backfill_max = max(1, int(auto_backfill_max_messages))
        auto_backfill_info: dict[str, Any] | None = None

        async def _run_auto_backfill(target_cids: list[int] | None) -> dict[str, Any] | None:
            if target_cids:
                reports = [
                    await engine.backfill_channel(cid, max_messages=backfill_max, mode="incremental")
                    for cid in target_cids
                ]
                return {"scope": "channels", "reports": reports}
            if effective_gid is not None:
                report = await engine.backfill_guild(
                    effective_gid, max_messages_per_channel=backfill_max, mode="incremental"
                )
                return {"scope": "guild", "report": report}
            if allowed_gids is not None:
                guild_reports = [
                    await engine.backfill_guild(agid, max_messages_per_channel=backfill_max, mode="incremental")
                    for agid in sorted(allowed_gids)
                ]
                return {"scope": "allowed_guilds", "reports": guild_reports}
            return None

        # Pre-check if target channels or guild(s) have 0 indexed messages when auto_backfill_if_empty=True
        if auto_backfill_if_empty:
            if explicit_cids:
                empty_cids: list[int] = []
                for cid in explicit_cids:
                    st = await engine.store.get_sync_state(cid)
                    if st is None or st.indexed_count == 0:
                        empty_cids.append(cid)
                if empty_cids:
                    auto_backfill_info = await _run_auto_backfill(empty_cids)
            elif effective_gid is not None:
                stats = await engine.store.get_stats(effective_gid)
                if stats.total_messages == 0:
                    auto_backfill_info = await _run_auto_backfill(None)
            elif effective_gids is not None:
                empty_gids: list[int] = []
                for agid in effective_gids:
                    g_stats = await engine.store.get_stats(agid)
                    if g_stats.total_messages == 0:
                        empty_gids.append(agid)
                if empty_gids:
                    guild_reports = [
                        await engine.backfill_guild(agid, max_messages_per_channel=backfill_max, mode="incremental")
                        for agid in empty_gids
                    ]
                    auto_backfill_info = {"scope": "allowed_guilds", "reports": guild_reports}

        search_q = _make_search_query(effective_cids)
        page = await engine.store.search(search_q)

        if auto_backfill_if_empty and page.total_matches == 0 and auto_backfill_info is None:
            auto_backfill_info = await _run_auto_backfill(explicit_cids)
            if auto_backfill_info is not None:
                page = await engine.store.search(search_q)

        hits_out: list[dict[str, Any]] = []
        for hit in page.hits:
            if allowed_gids is not None and not engine.config.is_guild_allowed(hit.message.guild_id):
                continue
            hits_out.append(
                {
                    "score": round(hit.score, 4) if hit.score is not None else None,
                    "snippet": hit.snippet,
                    "channel_name": hit.channel_name,
                    "guild_name": hit.guild_name,
                    "message": serialize_stored_message(
                        hit.message, channel_name=hit.channel_name, guild_name=hit.guild_name
                    ),
                }
            )

        result: dict[str, Any] = {
            "total_matches": page.total_matches,
            "returned_count": len(hits_out),
            "offset": search_q.offset,
            "limit": search_q.limit,
            "has_more": page.has_more,
            "query_time_ms": round(page.query_time_ms, 3),
            "hits": hits_out,
        }
        if auto_backfill_info is not None:
            result["auto_backfill"] = auto_backfill_info
        return result

    @register_tool(server, title="Backfill Channel Messages to SQLite", read_only=True)
    async def backfill_channel_messages(
        channel_id: str, max_messages: int = 500, mode: Literal["incremental", "backward", "full"] = "incremental"
    ) -> dict[str, Any]:
        """Populate the local SQLite FTS5 search index by backfilling messages from a Discord channel.

        Performs zero mutations on Discord; only fetches message history and indexes it locally.

        Args:
            channel_id: Discord channel or thread Snowflake ID as a string.
            max_messages: Maximum messages to fetch during this call (default 500).
            mode: `"incremental"` (fetch newer than watermark, or latest if unindexed),
                `"backward"` (walk older than oldest watermark), or `"full"` (both).

        Returns:
            Backfill report with `fetched_count`, `oldest_message_id`, `newest_message_id`,
            `fully_backfilled`, and `total_indexed_in_channel`.
        """
        engine = get_engine()
        cid = parse_snowflake(channel_id)
        backfill_mode: BackfillMode = mode
        return await engine.backfill_channel(cid, max_messages=max_messages, mode=backfill_mode)

    @register_tool(server, title="Backfill Guild Messages to SQLite", read_only=True)
    async def backfill_guild_messages(
        guild_id: str,
        max_messages_per_channel: int = 200,
        channel_ids: list[str] | None = None,
        include_active_threads: bool = True,
        mode: Literal["incremental", "backward", "full"] = "incremental",
    ) -> dict[str, Any]:
        """Populate the local SQLite FTS5 search index across accessible channels and threads in a guild.

        Performs zero mutations on Discord; automatically skips channels lacking read permissions.

        Args:
            guild_id: Discord guild Snowflake ID as a string.
            max_messages_per_channel: Maximum messages to fetch per channel (default 200).
            channel_ids: Optional subset of channel/thread Snowflake IDs to backfill.
            include_active_threads: Also backfill active threads in the guild (default True).
            mode: `"incremental"`, `"backward"`, or `"full"`.

        Returns:
            Guild backfill summary with `total_fetched`, `backfilled_channels_count`,
            `skipped_channels_count`, per-channel `channels` reports, and `skipped_channels`.
        """
        engine = get_engine()
        gid = parse_snowflake(guild_id)
        parsed_cids = [parse_snowflake(c) for c in channel_ids] if channel_ids is not None else None
        backfill_mode: BackfillMode = mode
        return await engine.backfill_guild(
            gid,
            max_messages_per_channel=max_messages_per_channel,
            channel_ids=parsed_cids,
            include_active_threads=include_active_threads,
            mode=backfill_mode,
        )

    @register_tool(server, title="Get Local Message Store Stats", read_only=True)
    async def get_message_store_stats(guild_id: str | None = None) -> dict[str, Any]:
        """Inspect local SQLite FTS5 message index statistics and per-channel synchronization watermarks.

        Args:
            guild_id: Optional Discord guild Snowflake ID to scope stats and sync states to one guild.

        Returns:
            JSON object with aggregate `stats` (message/channel/guild counts, timestamps, DB size)
            and `channels` sync watermarks (`oldest_message_id`, `newest_message_id`, `indexed_count`,
            `fully_backfilled`).
        """
        engine = get_engine()
        parsed_gid = parse_optional_snowflake(guild_id)
        scoped_gid: int | None = int(parsed_gid) if parsed_gid is not None else None

        if scoped_gid is not None:
            engine.require_guild_allowed(scoped_gid)
        elif engine.config.allowed_guild_ids is not None and len(engine.config.allowed_guild_ids) == 1:
            scoped_gid = next(iter(engine.config.allowed_guild_ids))

        stats = (
            await engine.store.get_stats(scoped_gid)
            if scoped_gid is not None
            else await engine.store.get_stats(guild_ids=engine.config.allowed_guild_ids)
        )
        sync_states = await engine.store.list_sync_states(scoped_gid)
        channels_meta = await engine.store.list_channels_meta(scoped_gid)

        if scoped_gid is None and engine.config.allowed_guild_ids is not None:
            allowed = engine.config.allowed_guild_ids
            sync_states = [st for st in sync_states if st.guild_id in allowed]
            channels_meta = [cm for cm in channels_meta if cm.guild_id in allowed]

        channel_names: dict[int, str] = {cm.channel_id: cm.name for cm in channels_meta}
        if engine.cache is not None:
            for st in sync_states:
                if st.channel_id not in channel_names:
                    ch = engine.cache.get_guild_channel(Snowflake(st.channel_id)) or engine.cache.get_thread(
                        Snowflake(st.channel_id)
                    )
                    if ch is not None and ch.name is not None:
                        channel_names[st.channel_id] = ch.name

        serialized_states = [
            _serialize_sync_state(st, channel_name=channel_names.get(st.channel_id)) for st in sync_states
        ]

        return {
            "guild_id": str(scoped_gid) if scoped_gid is not None else None,
            "db_path": engine.store.db_path,
            "stats": {
                "total_messages": stats.total_messages,
                "total_channels": stats.total_channels,
                "total_guilds": stats.total_guilds,
                "channels_fully_backfilled": stats.channels_fully_backfilled,
                "oldest_message_ms": stats.oldest_message_ms,
                "oldest_message_at": _ms_to_iso(stats.oldest_message_ms),
                "newest_message_ms": stats.newest_message_ms,
                "newest_message_at": _ms_to_iso(stats.newest_message_ms),
                "db_size_bytes": stats.db_size_bytes,
            },
            "synced_channels_count": len(serialized_states),
            "channels": serialized_states,
        }
