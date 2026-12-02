"""High-throughput async SQLite + FTS5 local Discord message and metadata store."""

from __future__ import annotations

import asyncio
import itertools
import json
import sqlite3
import time
from collections.abc import AsyncGenerator, Collection, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self, cast

import aiosqlite

from cord_mcp.store.models import (
    ChannelMeta,
    ChannelSyncState,
    GuildMeta,
    SearchHit,
    SearchQuery,
    SearchResultPage,
    StoredMessage,
    StoreStats,
)
from cord_mcp.store.schema import apply_pragmas, initialize_schema

if TYPE_CHECKING:
    from types import TracebackType

__all__ = ["MessageStore", "parse_safe_fts_query"]

_CHUNK_SIZE = 500

_MESSAGE_COLS = (
    "message_id",
    "channel_id",
    "guild_id",
    "author_id",
    "author_name",
    "author_display_name",
    "author_is_bot",
    "content",
    "extra_search_text",
    "created_at_ms",
    "edited_at_ms",
    "message_type",
    "flags",
    "is_pinned",
    "has_attachments",
    "has_embeds",
    "has_links",
    "has_poll",
    "has_components",
    "has_stickers",
    "is_forwarded",
    "reply_to_id",
    "mention_everyone",
    "mention_user_ids_json",
    "mention_role_ids_json",
    "attachments_json",
    "embeds_json",
    "reactions_json",
    "poll_json",
    "components_summary_json",
    "snapshots_json",
)

_MESSAGE_SELECT_PLAIN = ", ".join(_MESSAGE_COLS)
_MESSAGE_SELECT_ALIASED = ", ".join(f"m.{col}" for col in _MESSAGE_COLS)
_MESSAGE_COL_COUNT = len(_MESSAGE_COLS)

_UPSERT_MESSAGE_SQL = f"""
INSERT INTO messages ({_MESSAGE_SELECT_PLAIN})
VALUES ({", ".join("?" for _ in _MESSAGE_COLS)})
ON CONFLICT (message_id) DO UPDATE SET
    channel_id = excluded.channel_id,
    guild_id = excluded.guild_id,
    author_id = excluded.author_id,
    author_name = excluded.author_name,
    author_display_name = excluded.author_display_name,
    author_is_bot = excluded.author_is_bot,
    content = excluded.content,
    extra_search_text = excluded.extra_search_text,
    created_at_ms = excluded.created_at_ms,
    edited_at_ms = excluded.edited_at_ms,
    message_type = excluded.message_type,
    flags = excluded.flags,
    is_pinned = excluded.is_pinned,
    has_attachments = excluded.has_attachments,
    has_embeds = excluded.has_embeds,
    has_links = excluded.has_links,
    has_poll = excluded.has_poll,
    has_components = excluded.has_components,
    has_stickers = excluded.has_stickers,
    is_forwarded = excluded.is_forwarded,
    reply_to_id = excluded.reply_to_id,
    mention_everyone = excluded.mention_everyone,
    mention_user_ids_json = excluded.mention_user_ids_json,
    mention_role_ids_json = excluded.mention_role_ids_json,
    attachments_json = excluded.attachments_json,
    embeds_json = excluded.embeds_json,
    reactions_json = excluded.reactions_json,
    poll_json = excluded.poll_json,
    components_summary_json = excluded.components_summary_json,
    snapshots_json = excluded.snapshots_json
"""


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _loads_list_dict(raw: str | None) -> list[dict[str, Any]]:
    if not raw or raw == "[]":
        return []
    parsed: Any = json.loads(raw)
    if isinstance(parsed, list):
        return cast("list[dict[str, Any]]", parsed)
    return []


def _loads_int_tuple(raw: str | None) -> tuple[int, ...]:
    if not raw or raw == "[]":
        return ()
    parsed: Any = json.loads(raw)
    if not isinstance(parsed, list):
        return ()
    items = cast("list[Any]", parsed)
    return tuple(int(v) for v in items)


def _loads_optional_dict(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    parsed: Any = json.loads(raw)
    if isinstance(parsed, dict):
        return cast("dict[str, Any]", parsed)
    return None


def _message_to_params(msg: StoredMessage) -> tuple[Any, ...]:
    has_links = msg.has_links or ("http://" in msg.content or "https://" in msg.content)
    has_attachments = msg.has_attachments or bool(msg.attachments)
    has_embeds = msg.has_embeds or bool(msg.embeds)
    has_poll = msg.has_poll or (msg.poll is not None)
    has_components = msg.has_components or bool(msg.components_summary)
    is_forwarded = msg.is_forwarded or bool(msg.snapshots)
    return (
        msg.message_id,
        msg.channel_id,
        msg.guild_id,
        msg.author_id,
        msg.author_name,
        msg.author_display_name,
        int(msg.author_is_bot),
        msg.content,
        msg.extra_search_text,
        msg.created_at_ms,
        msg.edited_at_ms,
        msg.message_type,
        msg.flags,
        int(msg.is_pinned),
        int(has_attachments),
        int(has_embeds),
        int(has_links),
        int(has_poll),
        int(has_components),
        int(msg.has_stickers),
        int(is_forwarded),
        msg.reply_to_id,
        int(msg.mention_everyone),
        _dumps(list(msg.mention_user_ids)) if msg.mention_user_ids else "[]",
        _dumps(list(msg.mention_role_ids)) if msg.mention_role_ids else "[]",
        _dumps(msg.attachments) if msg.attachments else "[]",
        _dumps(msg.embeds) if msg.embeds else "[]",
        _dumps(msg.reactions) if msg.reactions else "[]",
        _dumps(msg.poll) if msg.poll is not None else None,
        _dumps(msg.components_summary) if msg.components_summary else "[]",
        _dumps(msg.snapshots) if msg.snapshots else "[]",
    )


def _row_to_message(row: sqlite3.Row | tuple[Any, ...]) -> StoredMessage:
    return StoredMessage(
        message_id=int(row[0]),
        channel_id=int(row[1]),
        guild_id=int(row[2]) if row[2] is not None else None,
        author_id=int(row[3]),
        author_name=str(row[4]),
        author_display_name=str(row[5]) if row[5] is not None else None,
        author_is_bot=bool(row[6]),
        content=str(row[7]),
        extra_search_text=str(row[8]),
        created_at_ms=int(row[9]),
        edited_at_ms=int(row[10]) if row[10] is not None else None,
        message_type=int(row[11]),
        flags=int(row[12]),
        is_pinned=bool(row[13]),
        has_attachments=bool(row[14]),
        has_embeds=bool(row[15]),
        has_links=bool(row[16]),
        has_poll=bool(row[17]),
        has_components=bool(row[18]),
        has_stickers=bool(row[19]),
        is_forwarded=bool(row[20]),
        reply_to_id=int(row[21]) if row[21] is not None else None,
        mention_everyone=bool(row[22]),
        mention_user_ids=_loads_int_tuple(row[23]),
        mention_role_ids=_loads_int_tuple(row[24]),
        attachments=_loads_list_dict(row[25]),
        embeds=_loads_list_dict(row[26]),
        reactions=_loads_list_dict(row[27]),
        poll=_loads_optional_dict(row[28]),
        components_summary=_loads_list_dict(row[29]),
        snapshots=_loads_list_dict(row[30]),
    )


def _reaction_matches_key(entry: dict[str, Any], emoji_key: str) -> bool:
    emoji_val = entry.get("emoji")
    if isinstance(emoji_val, str):
        return emoji_val == emoji_key
    if isinstance(emoji_val, dict):
        emoji_dict = cast("dict[str, Any]", emoji_val)
        eid = emoji_dict.get("id")
        ename = emoji_dict.get("name")
        if eid is not None and ename is not None and f"{ename}:{eid}" == emoji_key:
            return True
        if eid is not None and str(eid) == emoji_key:
            return True
        if ename is not None and str(ename) == emoji_key:
            return True
    return False


def _has_word_char(text: str) -> bool:
    return any(ch.isalnum() for ch in text)


def _quote_fts_phrase(text: str, *, prefix: bool = False) -> str:
    escaped = text.replace('"', '""')
    return f'"{escaped}"*' if prefix else f'"{escaped}"'


def parse_safe_fts_query(raw: str) -> tuple[str | None, str | None]:
    """Parse natural-language search input into safe FTS5 MATCH expressions.

    Supports:
    - `"exact phrases"` (including gracefully closing unclosed quotes)
    - `prefix*` and `"exact phrase"*` prefix wildcards
    - `-excluded` and `-"excluded phrase"` negations
    - Hostile punctuation (`C++`, `@everyone`, URLs, `foo:bar`, `AND OR NOT () : * ^`)
      safely quoted so SQLite FTS5 never raises syntax errors.

    Returns:
        `(positive_match_expr, pure_negative_exclude_expr)`:
        - If positive terms exist, returns `(fts_expr, None)` where negations are
          appended using binary `NOT`.
        - If ONLY `-negated` terms exist, returns `(None, exclude_or_expr)` for a
          `NOT EXISTS (... MATCH ?)` filter.
        - If input is non-empty but contains only non-token punctuation, returns
          `('""', None)` which safely matches 0 rows in FTS5.
    """
    cleaned = raw.replace("\x00", "").strip()
    if not cleaned:
        return (None, None)

    positive_terms: list[str] = []
    negative_terms: list[str] = []

    i = 0
    n = len(cleaned)
    while i < n:
        while i < n and cleaned[i].isspace():
            i += 1
        if i >= n:
            break

        negated = False
        if cleaned[i] == "-" and (i + 1) < n and not cleaned[i + 1].isspace() and cleaned[i + 1] != "-":
            negated = True
            i += 1

        prefix = False
        if i < n and cleaned[i] == '"':
            i += 1
            start = i
            while i < n and cleaned[i] != '"':
                i += 1
            token_text = cleaned[start:i]
            if i < n and cleaned[i] == '"':
                i += 1
            if i < n and cleaned[i] == "*":
                while i < n and cleaned[i] == "*":
                    i += 1
                if _has_word_char(token_text):
                    prefix = True
        else:
            start = i
            while i < n and not cleaned[i].isspace() and cleaned[i] != '"':
                i += 1
            token_text = cleaned[start:i]
            if token_text.endswith("*"):
                stripped = token_text.rstrip("*")
                if _has_word_char(stripped):
                    token_text = stripped
                    prefix = True

        if _has_word_char(token_text):
            formatted = _quote_fts_phrase(token_text, prefix=prefix)
            if negated:
                negative_terms.append(formatted)
            else:
                positive_terms.append(formatted)

    if positive_terms:
        pos_expr = " ".join(positive_terms)
        if negative_terms:
            return (f"{pos_expr} NOT " + " NOT ".join(negative_terms), None)
        return (pos_expr, None)

    if negative_terms:
        return (None, " OR ".join(negative_terms))

    return ('""', None)


def _min_non_null(*values: int | None) -> int | None:
    present = [v for v in values if v is not None]
    return min(present) if present else None


def _max_non_null(*values: int | None) -> int | None:
    present = [v for v in values if v is not None]
    return max(present) if present else None


def _ensure_parent_dir(file_path: Path) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)


def _compute_file_db_size(file_path: Path | None) -> int | None:
    if file_path is None or not file_path.exists():
        return None
    total_bytes = file_path.stat().st_size
    wal_path = Path(f"{file_path}-wal")
    if wal_path.exists():
        total_bytes += wal_path.stat().st_size
    return total_bytes


class MessageStore:
    """Async SQLite + FTS5 local Discord message and metadata store.

    Uses WAL mode with a serialized single-writer `asyncio.Lock` and explicit
    `BEGIN IMMEDIATE` transactions so concurrent Gateway event writes, reaction
    mutations, and background backfill batches never collide. For file-backed
    databases, reads execute concurrently on a dedicated read-only WAL connection.
    """

    __slots__ = (
        "_db_target",
        "_file_path",
        "_is_memory",
        "_reader_conn",
        "_write_lock",
        "_writer_conn",
    )

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        if isinstance(db_path, Path):
            self._db_target = str(db_path)
            self._file_path: Path | None = db_path
        elif db_path == ":memory:" or db_path.startswith("file:"):
            self._db_target = db_path
            self._file_path = None
        else:
            resolved = Path(db_path)
            self._db_target = str(resolved)
            self._file_path = resolved

        self._is_memory = self._file_path is None
        self._writer_conn: aiosqlite.Connection | None = None
        self._reader_conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    @property
    def is_open(self) -> bool:
        """Whether the underlying SQLite connection(s) are currently open."""
        return self._writer_conn is not None

    @property
    def db_path(self) -> str:
        """Configured SQLite database target path or `:memory:`."""
        return self._db_target

    async def __aenter__(self) -> Self:
        await self.open()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None
    ) -> None:
        await self.close()

    async def open(self) -> None:
        """Open SQLite connection(s), apply WAL pragmas, and run DDL migrations."""
        async with self._write_lock:
            if self._writer_conn is not None:
                return

            if self._file_path is not None:
                await asyncio.to_thread(_ensure_parent_dir, self._file_path)

            writer = await aiosqlite.connect(self._db_target, isolation_level=None)
            try:
                await initialize_schema(writer, now_ms=_now_ms())
                if self._is_memory:
                    reader = writer
                else:
                    reader = await aiosqlite.connect(self._db_target, isolation_level=None)
                    try:
                        await apply_pragmas(reader, readonly=True)
                    except BaseException:
                        await reader.close()
                        raise
            except BaseException:
                await writer.close()
                raise

            self._writer_conn = writer
            self._reader_conn = reader

    async def close(self) -> None:
        """Flush and close all open SQLite connections."""
        async with self._write_lock:
            reader = self._reader_conn
            writer = self._writer_conn
            self._reader_conn = None
            self._writer_conn = None

            if reader is not None and reader is not writer:
                await reader.close()
            if writer is not None:
                await writer.close()

    def _require_writer(self) -> aiosqlite.Connection:
        if self._writer_conn is None:
            raise RuntimeError("MessageStore is not open. Call `await store.open()` or use `async with`.")
        return self._writer_conn

    def _require_reader(self) -> aiosqlite.Connection:
        if self._reader_conn is None:
            raise RuntimeError("MessageStore is not open. Call `await store.open()` or use `async with`.")
        return self._reader_conn

    @asynccontextmanager
    async def _write_tx(self) -> AsyncGenerator[aiosqlite.Connection]:
        async with self._write_lock:
            conn = self._require_writer()
            await conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                try:
                    await conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            else:
                await conn.execute("COMMIT")

    @asynccontextmanager
    async def _read_conn(self) -> AsyncGenerator[aiosqlite.Connection]:
        if self._is_memory:
            async with self._write_lock:
                yield self._require_reader()
        else:
            yield self._require_reader()

    async def _refresh_channels_sync_after_upsert(
        self, conn: aiosqlite.Connection, channel_bounds: dict[int, tuple[int | None, int, int]], now_ms: int
    ) -> None:
        for channel_id, (guild_id, batch_min, batch_max) in channel_bounds.items():
            async with conn.execute("SELECT COUNT(*) FROM messages WHERE channel_id = ?", (channel_id,)) as cur:
                cnt_row = await cur.fetchone()
            indexed_count = int(cnt_row[0]) if cnt_row is not None else 0

            async with conn.execute(
                """
                SELECT guild_id, oldest_message_id, newest_message_id, fully_backfilled
                FROM channel_sync_state
                WHERE channel_id = ?
                """,
                (channel_id,),
            ) as cur:
                existing = await cur.fetchone()

            if existing is None:
                await conn.execute(
                    """
                    INSERT INTO channel_sync_state (
                        channel_id,
                        guild_id,
                        oldest_message_id,
                        newest_message_id,
                        indexed_count,
                        fully_backfilled,
                        last_synced_at_ms
                    )
                    VALUES (?, ?, ?, ?, ?, 0, ?)
                    """,
                    (channel_id, guild_id, batch_min, batch_max, indexed_count, now_ms),
                )
            else:
                merged_guild = (
                    guild_id if guild_id is not None else (int(existing[0]) if existing[0] is not None else None)
                )
                prev_oldest = int(existing[1]) if existing[1] is not None else None
                prev_newest = int(existing[2]) if existing[2] is not None else None
                merged_oldest = _min_non_null(prev_oldest, batch_min)
                merged_newest = _max_non_null(prev_newest, batch_max)
                await conn.execute(
                    """
                    UPDATE channel_sync_state
                    SET guild_id = ?,
                        oldest_message_id = ?,
                        newest_message_id = ?,
                        indexed_count = ?,
                        last_synced_at_ms = ?
                    WHERE channel_id = ?
                    """,
                    (merged_guild, merged_oldest, merged_newest, indexed_count, now_ms, channel_id),
                )

    async def upsert_message(self, msg: StoredMessage) -> None:
        """Insert or replace a single message, syncing FTS5, mentions, and channel state."""
        await self.upsert_messages((msg,))

    async def upsert_messages(self, msgs: Sequence[StoredMessage]) -> int:
        """Batch-upsert messages in a single atomic transaction."""
        if not msgs:
            return 0

        deduped_map: dict[int, StoredMessage] = {}
        for m in msgs:
            deduped_map[m.message_id] = m
        deduped = list(deduped_map.values())

        msg_rows = [_message_to_params(m) for m in deduped]
        msg_id_tuples = [(m.message_id,) for m in deduped]
        user_mention_rows = [
            (m.message_id, uid) for m in deduped if m.mention_user_ids for uid in dict.fromkeys(m.mention_user_ids)
        ]
        role_mention_rows = [
            (m.message_id, rid) for m in deduped if m.mention_role_ids for rid in dict.fromkeys(m.mention_role_ids)
        ]

        channel_bounds: dict[int, tuple[int | None, int, int]] = {}
        for m in deduped:
            prev = channel_bounds.get(m.channel_id)
            if prev is None:
                channel_bounds[m.channel_id] = (m.guild_id, m.message_id, m.message_id)
            else:
                prev_guild, prev_min, prev_max = prev
                channel_bounds[m.channel_id] = (
                    m.guild_id if m.guild_id is not None else prev_guild,
                    min(prev_min, m.message_id),
                    max(prev_max, m.message_id),
                )

        now_ms = _now_ms()
        async with self._write_tx() as conn:
            await conn.executemany(_UPSERT_MESSAGE_SQL, msg_rows)
            await conn.executemany("DELETE FROM message_user_mentions WHERE message_id = ?", msg_id_tuples)
            await conn.executemany("DELETE FROM message_role_mentions WHERE message_id = ?", msg_id_tuples)
            if user_mention_rows:
                await conn.executemany(
                    "INSERT INTO message_user_mentions (message_id, user_id) VALUES (?, ?)", user_mention_rows
                )
            if role_mention_rows:
                await conn.executemany(
                    "INSERT INTO message_role_mentions (message_id, role_id) VALUES (?, ?)", role_mention_rows
                )
            await self._refresh_channels_sync_after_upsert(conn, channel_bounds, now_ms)

        return len(deduped)

    async def apply_partial_update(
        self,
        message_id: int,
        *,
        content: str | None = None,
        extra_search_text: str | None = None,
        edited_at_ms: int | None = None,
        is_pinned: bool | None = None,
        embeds: list[dict[str, Any]] | None = None,
        attachments: list[dict[str, Any]] | None = None,
        components_summary: list[dict[str, Any]] | None = None,
        poll: dict[str, Any] | None = None,
        reactions: list[dict[str, Any]] | None = None,
        flags: int | None = None,
        mention_user_ids: Sequence[int] | None = None,
        mention_role_ids: Sequence[int] | None = None,
        mention_everyone: bool | None = None,
        has_links: bool | None = None,
        has_stickers: bool | None = None,
    ) -> bool:
        """Apply a partial Discord `MESSAGE_UPDATE` payload without overwriting omitted fields.

        Returns `True` if `message_id` existed in the store and was updated, else `False`.
        """
        assignments: list[str] = []
        params: list[Any] = []

        if content is not None:
            assignments.append("content = ?")
            params.append(content)
            if has_links is None:
                inferred_links = "http://" in content or "https://" in content
                assignments.append("has_links = ?")
                params.append(int(inferred_links))

        if has_links is not None:
            assignments.append("has_links = ?")
            params.append(int(has_links))

        if extra_search_text is not None:
            assignments.append("extra_search_text = ?")
            params.append(extra_search_text)

        if edited_at_ms is not None:
            assignments.append("edited_at_ms = ?")
            params.append(edited_at_ms)

        if is_pinned is not None:
            assignments.append("is_pinned = ?")
            params.append(int(is_pinned))

        if embeds is not None:
            assignments.append("embeds_json = ?")
            params.append(_dumps(embeds) if embeds else "[]")
            assignments.append("has_embeds = ?")
            params.append(int(bool(embeds)))

        if attachments is not None:
            assignments.append("attachments_json = ?")
            params.append(_dumps(attachments) if attachments else "[]")
            assignments.append("has_attachments = ?")
            params.append(int(bool(attachments)))

        if components_summary is not None:
            assignments.append("components_summary_json = ?")
            params.append(_dumps(components_summary) if components_summary else "[]")
            assignments.append("has_components = ?")
            params.append(int(bool(components_summary)))

        if poll is not None:
            assignments.append("poll_json = ?")
            params.append(_dumps(poll) if poll else None)
            assignments.append("has_poll = ?")
            params.append(int(bool(poll)))

        if reactions is not None:
            assignments.append("reactions_json = ?")
            params.append(_dumps(reactions) if reactions else "[]")

        if flags is not None:
            assignments.append("flags = ?")
            params.append(flags)

        if has_stickers is not None:
            assignments.append("has_stickers = ?")
            params.append(int(has_stickers))

        if mention_everyone is not None:
            assignments.append("mention_everyone = ?")
            params.append(int(mention_everyone))

        deduped_user_mentions: list[int] | None = None
        if mention_user_ids is not None:
            deduped_user_mentions = list(dict.fromkeys(int(u) for u in mention_user_ids))
            assignments.append("mention_user_ids_json = ?")
            params.append(_dumps(deduped_user_mentions) if deduped_user_mentions else "[]")

        deduped_role_mentions: list[int] | None = None
        if mention_role_ids is not None:
            deduped_role_mentions = list(dict.fromkeys(int(r) for r in mention_role_ids))
            assignments.append("mention_role_ids_json = ?")
            params.append(_dumps(deduped_role_mentions) if deduped_role_mentions else "[]")

        async with self._write_tx() as conn:
            if not assignments:
                async with conn.execute("SELECT 1 FROM messages WHERE message_id = ?", (message_id,)) as cur:
                    return (await cur.fetchone()) is not None

            params.append(message_id)
            sql = f"UPDATE messages SET {', '.join(assignments)} WHERE message_id = ?"
            cur = await conn.execute(sql, params)
            if cur.rowcount == 0:
                return False

            if deduped_user_mentions is not None:
                await conn.execute("DELETE FROM message_user_mentions WHERE message_id = ?", (message_id,))
                if deduped_user_mentions:
                    await conn.executemany(
                        "INSERT INTO message_user_mentions (message_id, user_id) VALUES (?, ?)",
                        [(message_id, uid) for uid in deduped_user_mentions],
                    )

            if deduped_role_mentions is not None:
                await conn.execute("DELETE FROM message_role_mentions WHERE message_id = ?", (message_id,))
                if deduped_role_mentions:
                    await conn.executemany(
                        "INSERT INTO message_role_mentions (message_id, role_id) VALUES (?, ?)",
                        [(message_id, rid) for rid in deduped_role_mentions],
                    )

            return True

    async def update_reactions(self, message_id: int, reactions: list[dict[str, Any]]) -> bool:
        """Replace the full reactions array on a message. Returns `True` if message existed."""
        payload = _dumps(reactions) if reactions else "[]"
        async with self._write_tx() as conn:
            cur = await conn.execute(
                "UPDATE messages SET reactions_json = ? WHERE message_id = ?", (payload, message_id)
            )
            return cur.rowcount > 0

    async def adjust_reaction(self, message_id: int, emoji_key: str, delta: int) -> None:
        """Increment or decrement a single emoji reaction count on a stored message."""
        if delta == 0:
            return

        async with self._write_tx() as conn:
            async with conn.execute("SELECT reactions_json FROM messages WHERE message_id = ?", (message_id,)) as cur:
                row = await cur.fetchone()
            if row is None:
                return

            reactions = _loads_list_dict(row[0])
            updated: list[dict[str, Any]] = []
            matched = False
            for entry in reactions:
                if not matched and _reaction_matches_key(entry, emoji_key):
                    matched = True
                    new_count = int(entry.get("count", 0)) + delta
                    if new_count > 0:
                        new_entry = dict(entry)
                        new_entry["count"] = new_count
                        updated.append(new_entry)
                else:
                    updated.append(entry)

            if not matched and delta > 0:
                updated.append({"emoji": emoji_key, "count": delta})

            await conn.execute(
                "UPDATE messages SET reactions_json = ? WHERE message_id = ?",
                (_dumps(updated) if updated else "[]", message_id),
            )

    async def clear_reactions(self, message_id: int, emoji_key: str | None = None) -> None:
        """Clear all reactions on a message, or remove only a specific emoji reaction."""
        async with self._write_tx() as conn:
            if emoji_key is None:
                await conn.execute("UPDATE messages SET reactions_json = '[]' WHERE message_id = ?", (message_id,))
                return

            async with conn.execute("SELECT reactions_json FROM messages WHERE message_id = ?", (message_id,)) as cur:
                row = await cur.fetchone()
            if row is None:
                return

            reactions = _loads_list_dict(row[0])
            filtered = [entry for entry in reactions if not _reaction_matches_key(entry, emoji_key)]
            await conn.execute(
                "UPDATE messages SET reactions_json = ? WHERE message_id = ?",
                (_dumps(filtered) if filtered else "[]", message_id),
            )

    async def _recount_channels(self, conn: aiosqlite.Connection, channel_ids: set[int]) -> None:
        now_ms = _now_ms()
        for cid in channel_ids:
            await conn.execute(
                """
                UPDATE channel_sync_state
                SET indexed_count = (SELECT COUNT(*) FROM messages WHERE channel_id = ?),
                    last_synced_at_ms = ?
                WHERE channel_id = ?
                """,
                (cid, now_ms, cid),
            )

    async def delete_message(self, message_id: int) -> bool:
        """Hard-delete a message, cascading FTS5 + mention rows and updating channel count."""
        async with self._write_tx() as conn:
            async with conn.execute("SELECT channel_id FROM messages WHERE message_id = ?", (message_id,)) as cur:
                row = await cur.fetchone()
            if row is None:
                return False

            channel_id = int(row[0])
            del_cur = await conn.execute("DELETE FROM messages WHERE message_id = ?", (message_id,))
            if del_cur.rowcount > 0:
                await self._recount_channels(conn, {channel_id})
                return True
            return False

    async def bulk_delete_messages(self, message_ids: Sequence[int]) -> int:
        """Hard-delete multiple messages atomically and return the number of deleted rows."""
        if not message_ids:
            return 0

        unique_ids = list(dict.fromkeys(int(mid) for mid in message_ids))
        deleted_total = 0
        affected_channels: set[int] = set()

        async with self._write_tx() as conn:
            for chunk in itertools.batched(unique_ids, _CHUNK_SIZE, strict=False):
                placeholders = ", ".join("?" for _ in chunk)
                async with conn.execute(
                    f"SELECT DISTINCT channel_id FROM messages WHERE message_id IN ({placeholders})", chunk
                ) as cur:
                    rows = await cur.fetchall()
                for r in rows:
                    affected_channels.add(int(r[0]))

                del_cur = await conn.execute(f"DELETE FROM messages WHERE message_id IN ({placeholders})", chunk)
                if del_cur.rowcount > 0:
                    deleted_total += del_cur.rowcount

            if affected_channels:
                await self._recount_channels(conn, affected_channels)

        return deleted_total

    async def delete_channel_messages(self, channel_id: int) -> int:
        """Hard-delete all messages in a channel and reset its sync state counters."""
        now_ms = _now_ms()
        async with self._write_tx() as conn:
            cur = await conn.execute("DELETE FROM messages WHERE channel_id = ?", (channel_id,))
            deleted = max(0, cur.rowcount)
            await conn.execute(
                """
                UPDATE channel_sync_state
                SET oldest_message_id = NULL,
                    newest_message_id = NULL,
                    indexed_count = 0,
                    fully_backfilled = 0,
                    last_synced_at_ms = ?
                WHERE channel_id = ?
                """,
                (now_ms, channel_id),
            )
            return deleted

    async def get_message(self, message_id: int) -> StoredMessage | None:
        """Fetch a single stored message by Discord Snowflake ID."""
        async with self._read_conn() as conn:
            async with conn.execute(
                f"SELECT {_MESSAGE_SELECT_PLAIN} FROM messages WHERE message_id = ?", (message_id,)
            ) as cur:
                row = await cur.fetchone()
            return _row_to_message(row) if row is not None else None

    async def get_channel_messages(
        self,
        channel_id: int,
        *,
        limit: int = 50,
        before_id: int | None = None,
        after_id: int | None = None,
        around_id: int | None = None,
        oldest_first: bool = True,
    ) -> list[StoredMessage]:
        """Fetch channel messages with cursor pagination (`before_id`, `after_id`, `around_id`).

        By default returns messages ordered chronologically (`oldest_first=True`).
        When `around_id` is supplied, fetches up to `limit // 2` messages before
        `around_id`, the target message (if present), and `limit // 2` messages after.
        """
        clamped_limit = max(1, min(500, int(limit)))

        async with self._read_conn() as conn:
            if around_id is not None:
                half = clamped_limit // 2
                before_rows: list[Any] = []
                if half > 0:
                    async with conn.execute(
                        f"""
                        SELECT {_MESSAGE_SELECT_PLAIN}
                        FROM messages
                        WHERE channel_id = ? AND message_id < ?
                        ORDER BY message_id DESC
                        LIMIT ?
                        """,
                        (channel_id, around_id, half),
                    ) as cur:
                        before_rows = list(await cur.fetchall())
                    before_rows.reverse()

                async with conn.execute(
                    f"""
                    SELECT {_MESSAGE_SELECT_PLAIN}
                    FROM messages
                    WHERE channel_id = ? AND message_id = ?
                    """,
                    (channel_id, around_id),
                ) as cur:
                    target_row = await cur.fetchone()

                after_rows: list[Any] = []
                if half > 0:
                    async with conn.execute(
                        f"""
                        SELECT {_MESSAGE_SELECT_PLAIN}
                        FROM messages
                        WHERE channel_id = ? AND message_id > ?
                        ORDER BY message_id ASC
                        LIMIT ?
                        """,
                        (channel_id, around_id, half),
                    ) as cur:
                        after_rows = list(await cur.fetchall())

                combined: list[Any] = list(before_rows)
                if target_row is not None:
                    combined.append(target_row)
                combined.extend(after_rows)
                if len(combined) > clamped_limit:
                    combined = combined[:clamped_limit]

                messages = [_row_to_message(r) for r in combined]
                if not oldest_first:
                    messages.reverse()
                return messages

            if after_id is not None and before_id is None:
                async with conn.execute(
                    f"""
                    SELECT {_MESSAGE_SELECT_PLAIN}
                    FROM messages
                    WHERE channel_id = ? AND message_id > ?
                    ORDER BY message_id ASC
                    LIMIT ?
                    """,
                    (channel_id, after_id, clamped_limit),
                ) as cur:
                    rows = list(await cur.fetchall())
                messages = [_row_to_message(r) for r in rows]
                if not oldest_first:
                    messages.reverse()
                return messages

            if before_id is not None and after_id is not None:
                async with conn.execute(
                    f"""
                    SELECT {_MESSAGE_SELECT_PLAIN}
                    FROM messages
                    WHERE channel_id = ? AND message_id > ? AND message_id < ?
                    ORDER BY message_id DESC
                    LIMIT ?
                    """,
                    (channel_id, after_id, before_id, clamped_limit),
                ) as cur:
                    rows = list(await cur.fetchall())
            elif before_id is not None:
                async with conn.execute(
                    f"""
                    SELECT {_MESSAGE_SELECT_PLAIN}
                    FROM messages
                    WHERE channel_id = ? AND message_id < ?
                    ORDER BY message_id DESC
                    LIMIT ?
                    """,
                    (channel_id, before_id, clamped_limit),
                ) as cur:
                    rows = list(await cur.fetchall())
            else:
                async with conn.execute(
                    f"""
                    SELECT {_MESSAGE_SELECT_PLAIN}
                    FROM messages
                    WHERE channel_id = ?
                    ORDER BY message_id DESC
                    LIMIT ?
                    """,
                    (channel_id, clamped_limit),
                ) as cur:
                    rows = list(await cur.fetchall())

            if oldest_first:
                rows.reverse()
            return [_row_to_message(r) for r in rows]

    def _build_filter_predicates(self, query: SearchQuery) -> tuple[list[str], list[Any], bool]:
        """Build SQL WHERE clauses and bound params for structured filters.

        Returns `(clauses, params, impossible)` where `impossible=True` short-circuits
        an empty `channel_ids=[]` or `author_ids=[]` sequence.
        """
        clauses: list[str] = []
        params: list[Any] = []

        if query.guild_id is not None:
            clauses.append("m.guild_id = ?")
            params.append(query.guild_id)

        if query.guild_ids is not None:
            gids = list(dict.fromkeys(int(g) for g in query.guild_ids))
            if not gids:
                return ([], [], True)
            if len(gids) == 1:
                clauses.append("m.guild_id = ?")
                params.append(gids[0])
            else:
                clauses.append(f"m.guild_id IN ({', '.join('?' for _ in gids)})")
                params.extend(gids)

        if query.channel_ids is not None:
            cids = list(dict.fromkeys(int(c) for c in query.channel_ids))
            if not cids:
                return ([], [], True)
            if len(cids) == 1:
                clauses.append("m.channel_id = ?")
                params.append(cids[0])
            else:
                clauses.append(f"m.channel_id IN ({', '.join('?' for _ in cids)})")
                params.extend(cids)

        if query.author_ids is not None:
            aids = list(dict.fromkeys(int(a) for a in query.author_ids))
            if not aids:
                return ([], [], True)
            if len(aids) == 1:
                clauses.append("m.author_id = ?")
                params.append(aids[0])
            else:
                clauses.append(f"m.author_id IN ({', '.join('?' for _ in aids)})")
                params.extend(aids)

        if query.exclude_author_ids:
            ex_aids = list(dict.fromkeys(int(a) for a in query.exclude_author_ids))
            if ex_aids:
                clauses.append(f"m.author_id NOT IN ({', '.join('?' for _ in ex_aids)})")
                params.extend(ex_aids)

        if not query.include_bots:
            clauses.append("m.author_is_bot = 0")

        if query.mentions_user_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM message_user_mentions um WHERE um.user_id = ? AND um.message_id = m.message_id)"
            )
            params.append(query.mentions_user_id)

        if query.mentions_role_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM message_role_mentions rm WHERE rm.role_id = ? AND rm.message_id = m.message_id)"
            )
            params.append(query.mentions_role_id)

        if query.mention_everyone is not None:
            clauses.append("m.mention_everyone = ?")
            params.append(int(query.mention_everyone))

        if query.reply_to_id is not None:
            clauses.append("m.reply_to_id = ?")
            params.append(query.reply_to_id)

        if query.before_id is not None:
            clauses.append("m.message_id < ?")
            params.append(query.before_id)

        if query.after_id is not None:
            clauses.append("m.message_id > ?")
            params.append(query.after_id)

        if query.before_timestamp_ms is not None:
            clauses.append("m.created_at_ms < ?")
            params.append(query.before_timestamp_ms)

        if query.after_timestamp_ms is not None:
            clauses.append("m.created_at_ms > ?")
            params.append(query.after_timestamp_ms)

        if query.is_pinned is not None:
            clauses.append("m.is_pinned = ?")
            params.append(int(query.is_pinned))

        if query.has_attachments is not None:
            clauses.append("m.has_attachments = ?")
            params.append(int(query.has_attachments))

        if query.has_embeds is not None:
            clauses.append("m.has_embeds = ?")
            params.append(int(query.has_embeds))

        if query.has_links is not None:
            clauses.append("m.has_links = ?")
            params.append(int(query.has_links))

        if query.has_poll is not None:
            clauses.append("m.has_poll = ?")
            params.append(int(query.has_poll))

        if query.has_components is not None:
            clauses.append("m.has_components = ?")
            params.append(int(query.has_components))

        if query.is_forwarded is not None:
            clauses.append("m.is_forwarded = ?")
            params.append(int(query.is_forwarded))

        return (clauses, params, False)

    async def _execute_search_plan(
        self,
        conn: aiosqlite.Connection,
        query: SearchQuery,
        base_clauses: list[str],
        base_params: list[Any],
        *,
        fts_match: str | None,
        fts_exclude: str | None,
    ) -> tuple[list[SearchHit], int]:
        limit = max(1, min(500, int(query.limit)))
        offset = max(0, int(query.offset))

        where_clauses = list(base_clauses)
        where_params: list[Any] = []

        if fts_match is not None:
            from_sql = "FROM messages_fts JOIN messages m ON m.message_id = messages_fts.rowid"
            where_clauses.insert(0, "messages_fts MATCH ?")
            where_params.append(fts_match)
            where_params.extend(base_params)

            effective_sort = query.sort
            if effective_sort == "relevance":
                order_sql = "ORDER BY bm25(messages_fts, 10.0, 4.0, 2.0, 2.0) ASC, m.message_id DESC"
            elif effective_sort == "oldest":
                order_sql = "ORDER BY m.message_id ASC"
            else:
                order_sql = "ORDER BY m.message_id DESC"

            where_sql = f"WHERE {' AND '.join(where_clauses)}"
            count_sql = f"SELECT COUNT(*) {from_sql} {where_sql}"
            async with conn.execute(count_sql, where_params) as cur:
                cnt_row = await cur.fetchone()
            total_matches = int(cnt_row[0]) if cnt_row is not None else 0

            if total_matches == 0 or offset >= total_matches:
                return ([], total_matches)

            data_sql = f"""
                SELECT {_MESSAGE_SELECT_ALIASED},
                       cm.name,
                       gm.name,
                       -bm25(messages_fts, 10.0, 4.0, 2.0, 2.0),
                       snippet(messages_fts, -1, '**', '**', '…', 24)
                {from_sql}
                LEFT JOIN channels_meta cm ON cm.channel_id = m.channel_id
                LEFT JOIN guilds_meta gm ON gm.guild_id = m.guild_id
                {where_sql}
                {order_sql}
                LIMIT ? OFFSET ?
            """
            async with conn.execute(data_sql, [*where_params, limit, offset]) as cur:
                rows = await cur.fetchall()

            hits: list[SearchHit] = []
            c_idx = _MESSAGE_COL_COUNT
            for r in rows:
                raw_score = float(r[c_idx + 2]) if r[c_idx + 2] is not None else 0.0
                hits.append(
                    SearchHit(
                        message=_row_to_message(r),
                        score=max(0.0, raw_score),
                        snippet=str(r[c_idx + 3]) if r[c_idx + 3] is not None else None,
                        channel_name=str(r[c_idx]) if r[c_idx] is not None else None,
                        guild_name=str(r[c_idx + 1]) if r[c_idx + 1] is not None else None,
                    )
                )
            return (hits, total_matches)

        where_params.extend(base_params)
        if fts_exclude is not None:
            where_clauses.append(
                "NOT EXISTS (SELECT 1 FROM messages_fts WHERE messages_fts.rowid = m.message_id AND messages_fts MATCH ?)"
            )
            where_params.append(fts_exclude)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        order_sql = "ORDER BY m.message_id ASC" if query.sort == "oldest" else "ORDER BY m.message_id DESC"

        count_sql = f"SELECT COUNT(*) FROM messages m {where_sql}"
        async with conn.execute(count_sql, where_params) as cur:
            cnt_row = await cur.fetchone()
        total_matches = int(cnt_row[0]) if cnt_row is not None else 0

        if total_matches == 0 or offset >= total_matches:
            return ([], total_matches)

        data_sql = f"""
            SELECT {_MESSAGE_SELECT_ALIASED},
                   cm.name,
                   gm.name
            FROM messages m
            LEFT JOIN channels_meta cm ON cm.channel_id = m.channel_id
            LEFT JOIN guilds_meta gm ON gm.guild_id = m.guild_id
            {where_sql}
            {order_sql}
            LIMIT ? OFFSET ?
        """
        async with conn.execute(data_sql, [*where_params, limit, offset]) as cur:
            rows = await cur.fetchall()

        c_idx = _MESSAGE_COL_COUNT
        hits = [
            SearchHit(
                message=_row_to_message(r),
                score=None,
                snippet=None,
                channel_name=str(r[c_idx]) if r[c_idx] is not None else None,
                guild_name=str(r[c_idx + 1]) if r[c_idx + 1] is not None else None,
            )
            for r in rows
        ]
        return (hits, total_matches)

    async def search(self, query: SearchQuery) -> SearchResultPage:
        """Execute a combined FTS5 BM25 + structured filter search with pagination."""
        t0 = time.perf_counter()

        base_clauses, base_params, impossible = self._build_filter_predicates(query)
        if impossible:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return SearchResultPage(hits=[], total_matches=0, query_time_ms=elapsed_ms, has_more=False)

        raw_text = (query.query or "").replace("\x00", "").strip()

        async with self._read_conn() as conn:
            if not raw_text:
                hits, total_matches = await self._execute_search_plan(
                    conn, query, base_clauses, base_params, fts_match=None, fts_exclude=None
                )
            elif query.raw_fts:
                try:
                    hits, total_matches = await self._execute_search_plan(
                        conn, query, base_clauses, base_params, fts_match=raw_text, fts_exclude=None
                    )
                except sqlite3.OperationalError:
                    safe_match, safe_exclude = parse_safe_fts_query(raw_text)
                    hits, total_matches = await self._execute_search_plan(
                        conn, query, base_clauses, base_params, fts_match=safe_match, fts_exclude=safe_exclude
                    )
            else:
                safe_match, safe_exclude = parse_safe_fts_query(raw_text)
                try:
                    hits, total_matches = await self._execute_search_plan(
                        conn, query, base_clauses, base_params, fts_match=safe_match, fts_exclude=safe_exclude
                    )
                except sqlite3.OperationalError:
                    hits, total_matches = ([], 0)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        has_more = (max(0, int(query.offset)) + len(hits)) < total_matches
        return SearchResultPage(hits=hits, total_matches=total_matches, query_time_ms=elapsed_ms, has_more=has_more)

    async def upsert_channel_meta(self, meta: ChannelMeta) -> None:
        """Insert or update metadata for a single channel."""
        await self.upsert_channels_meta((meta,))

    async def upsert_channels_meta(self, metas: Sequence[ChannelMeta]) -> int:
        """Batch-upsert channel metadata records."""
        if not metas:
            return 0
        rows = [(m.channel_id, m.guild_id, m.name, m.channel_type, m.parent_id, m.topic) for m in metas]
        async with self._write_tx() as conn:
            await conn.executemany(
                """
                INSERT INTO channels_meta (channel_id, guild_id, name, channel_type, parent_id, topic)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (channel_id) DO UPDATE SET
                    guild_id = excluded.guild_id,
                    name = excluded.name,
                    channel_type = excluded.channel_type,
                    parent_id = excluded.parent_id,
                    topic = excluded.topic
                """,
                rows,
            )
        return len(rows)

    async def get_channel_meta(self, channel_id: int) -> ChannelMeta | None:
        """Fetch cached metadata for a channel if stored."""
        async with self._read_conn() as conn:
            async with conn.execute(
                "SELECT channel_id, guild_id, name, channel_type, parent_id, topic FROM channels_meta WHERE channel_id = ?",
                (channel_id,),
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                return None
            return ChannelMeta(
                channel_id=int(row[0]),
                guild_id=int(row[1]) if row[1] is not None else None,
                name=str(row[2]),
                channel_type=int(row[3]),
                parent_id=int(row[4]) if row[4] is not None else None,
                topic=str(row[5]) if row[5] is not None else None,
            )

    async def list_channels_meta(self, guild_id: int | None = None) -> list[ChannelMeta]:
        """List stored channel metadata, optionally scoped to a guild."""
        async with self._read_conn() as conn:
            if guild_id is None:
                async with conn.execute(
                    "SELECT channel_id, guild_id, name, channel_type, parent_id, topic FROM channels_meta ORDER BY channel_id ASC"
                ) as cur:
                    rows = await cur.fetchall()
            else:
                async with conn.execute(
                    "SELECT channel_id, guild_id, name, channel_type, parent_id, topic FROM channels_meta WHERE guild_id = ? ORDER BY channel_id ASC",
                    (guild_id,),
                ) as cur:
                    rows = await cur.fetchall()
            return [
                ChannelMeta(
                    channel_id=int(r[0]),
                    guild_id=int(r[1]) if r[1] is not None else None,
                    name=str(r[2]),
                    channel_type=int(r[3]),
                    parent_id=int(r[4]) if r[4] is not None else None,
                    topic=str(r[5]) if r[5] is not None else None,
                )
                for r in rows
            ]

    async def upsert_guild_meta(self, meta: GuildMeta) -> None:
        """Insert or update metadata for a single guild."""
        await self.upsert_guilds_meta((meta,))

    async def upsert_guilds_meta(self, metas: Sequence[GuildMeta]) -> int:
        """Batch-upsert guild metadata records."""
        if not metas:
            return 0
        rows = [(m.guild_id, m.name, m.member_count) for m in metas]
        async with self._write_tx() as conn:
            await conn.executemany(
                """
                INSERT INTO guilds_meta (guild_id, name, member_count)
                VALUES (?, ?, ?)
                ON CONFLICT (guild_id) DO UPDATE SET
                    name = excluded.name,
                    member_count = COALESCE(excluded.member_count, guilds_meta.member_count)
                """,
                rows,
            )
        return len(rows)

    async def get_guild_meta(self, guild_id: int) -> GuildMeta | None:
        """Fetch cached metadata for a guild if stored."""
        async with self._read_conn() as conn:
            async with conn.execute(
                "SELECT guild_id, name, member_count FROM guilds_meta WHERE guild_id = ?", (guild_id,)
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                return None
            return GuildMeta(
                guild_id=int(row[0]), name=str(row[1]), member_count=int(row[2]) if row[2] is not None else None
            )

    async def get_sync_state(self, channel_id: int) -> ChannelSyncState | None:
        """Fetch synchronization and backfill watermarks for `channel_id`."""
        async with self._read_conn() as conn:
            async with conn.execute(
                """
                SELECT channel_id, guild_id, oldest_message_id, newest_message_id,
                       indexed_count, fully_backfilled, last_synced_at_ms
                FROM channel_sync_state
                WHERE channel_id = ?
                """,
                (channel_id,),
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                return None
            return ChannelSyncState(
                channel_id=int(row[0]),
                guild_id=int(row[1]) if row[1] is not None else None,
                oldest_message_id=int(row[2]) if row[2] is not None else None,
                newest_message_id=int(row[3]) if row[3] is not None else None,
                indexed_count=int(row[4]),
                fully_backfilled=bool(row[5]),
                last_synced_at_ms=int(row[6]),
            )

    async def list_sync_states(self, guild_id: int | None = None) -> list[ChannelSyncState]:
        """List channel synchronization states, optionally filtered by `guild_id`."""
        async with self._read_conn() as conn:
            if guild_id is None:
                async with conn.execute(
                    """
                    SELECT channel_id, guild_id, oldest_message_id, newest_message_id,
                           indexed_count, fully_backfilled, last_synced_at_ms
                    FROM channel_sync_state
                    ORDER BY channel_id ASC
                    """
                ) as cur:
                    rows = await cur.fetchall()
            else:
                async with conn.execute(
                    """
                    SELECT channel_id, guild_id, oldest_message_id, newest_message_id,
                           indexed_count, fully_backfilled, last_synced_at_ms
                    FROM channel_sync_state
                    WHERE guild_id = ?
                    ORDER BY channel_id ASC
                    """,
                    (guild_id,),
                ) as cur:
                    rows = await cur.fetchall()

            return [
                ChannelSyncState(
                    channel_id=int(r[0]),
                    guild_id=int(r[1]) if r[1] is not None else None,
                    oldest_message_id=int(r[2]) if r[2] is not None else None,
                    newest_message_id=int(r[3]) if r[3] is not None else None,
                    indexed_count=int(r[4]),
                    fully_backfilled=bool(r[5]),
                    last_synced_at_ms=int(r[6]),
                )
                for r in rows
            ]

    async def update_sync_state(
        self,
        channel_id: int,
        *,
        guild_id: int | None = None,
        oldest_message_id: int | None = None,
        newest_message_id: int | None = None,
        fully_backfilled: bool | None = None,
    ) -> ChannelSyncState:
        """Update monotonic backfill watermarks (`min` oldest, `max` newest) for a channel."""
        now_ms = _now_ms()
        async with self._write_tx() as conn:
            async with conn.execute(
                "SELECT COUNT(*), MIN(message_id), MAX(message_id), MAX(guild_id) FROM messages WHERE channel_id = ?",
                (channel_id,),
            ) as cur:
                msg_stats = await cur.fetchone()

            indexed_count = int(msg_stats[0]) if msg_stats is not None else 0
            msg_min = int(msg_stats[1]) if msg_stats is not None and msg_stats[1] is not None else None
            msg_max = int(msg_stats[2]) if msg_stats is not None and msg_stats[2] is not None else None
            msg_guild = int(msg_stats[3]) if msg_stats is not None and msg_stats[3] is not None else None

            async with conn.execute(
                """
                SELECT guild_id, oldest_message_id, newest_message_id, fully_backfilled
                FROM channel_sync_state
                WHERE channel_id = ?
                """,
                (channel_id,),
            ) as cur:
                existing = await cur.fetchone()

            prev_guild = int(existing[0]) if existing is not None and existing[0] is not None else None
            prev_oldest = int(existing[1]) if existing is not None and existing[1] is not None else None
            prev_newest = int(existing[2]) if existing is not None and existing[2] is not None else None
            prev_backfilled = bool(existing[3]) if existing is not None else False

            resolved_guild = guild_id if guild_id is not None else (prev_guild if prev_guild is not None else msg_guild)
            resolved_oldest = _min_non_null(prev_oldest, oldest_message_id, msg_min)
            resolved_newest = _max_non_null(prev_newest, newest_message_id, msg_max)
            resolved_backfilled = prev_backfilled if fully_backfilled is None else bool(fully_backfilled)

            await conn.execute(
                """
                INSERT INTO channel_sync_state (
                    channel_id,
                    guild_id,
                    oldest_message_id,
                    newest_message_id,
                    indexed_count,
                    fully_backfilled,
                    last_synced_at_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (channel_id) DO UPDATE SET
                    guild_id = excluded.guild_id,
                    oldest_message_id = excluded.oldest_message_id,
                    newest_message_id = excluded.newest_message_id,
                    indexed_count = excluded.indexed_count,
                    fully_backfilled = excluded.fully_backfilled,
                    last_synced_at_ms = excluded.last_synced_at_ms
                """,
                (
                    channel_id,
                    resolved_guild,
                    resolved_oldest,
                    resolved_newest,
                    indexed_count,
                    int(resolved_backfilled),
                    now_ms,
                ),
            )

        return ChannelSyncState(
            channel_id=channel_id,
            guild_id=resolved_guild,
            oldest_message_id=resolved_oldest,
            newest_message_id=resolved_newest,
            indexed_count=indexed_count,
            fully_backfilled=resolved_backfilled,
            last_synced_at_ms=now_ms,
        )

    async def get_stats(self, guild_id: int | None = None, *, guild_ids: Collection[int] | None = None) -> StoreStats:
        """Compute global or guild-scoped message, channel, backfill, and storage statistics."""
        effective_gids: list[int] | None = None
        if guild_id is not None:
            if guild_ids is not None:
                allowed_set = {int(g) for g in guild_ids}
                effective_gids = [int(guild_id)] if int(guild_id) in allowed_set else []
            else:
                effective_gids = [int(guild_id)]
        elif guild_ids is not None:
            effective_gids = sorted({int(g) for g in guild_ids})

        async with self._read_conn() as conn:
            msg_row: sqlite3.Row | tuple[Any, ...] | None
            ch_row: sqlite3.Row | tuple[Any, ...] | None
            g_row: sqlite3.Row | tuple[Any, ...] | None
            bf_row: sqlite3.Row | tuple[Any, ...] | None

            if effective_gids is None:
                async with conn.execute("SELECT COUNT(*), MIN(created_at_ms), MAX(created_at_ms) FROM messages") as cur:
                    msg_row = await cur.fetchone()
                async with conn.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT channel_id FROM channels_meta
                        UNION
                        SELECT channel_id FROM messages
                        UNION
                        SELECT channel_id FROM channel_sync_state
                    )
                    """
                ) as cur:
                    ch_row = await cur.fetchone()
                async with conn.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT guild_id FROM guilds_meta
                        UNION
                        SELECT guild_id FROM channels_meta WHERE guild_id IS NOT NULL
                        UNION
                        SELECT guild_id FROM messages WHERE guild_id IS NOT NULL
                    )
                    """
                ) as cur:
                    g_row = await cur.fetchone()
                async with conn.execute("SELECT COUNT(*) FROM channel_sync_state WHERE fully_backfilled = 1") as cur:
                    bf_row = await cur.fetchone()
            elif len(effective_gids) == 0:
                msg_row = (0, None, None)
                ch_row = (0,)
                g_row = (0,)
                bf_row = (0,)
            elif len(effective_gids) == 1:
                single_gid = effective_gids[0]
                async with conn.execute(
                    "SELECT COUNT(*), MIN(created_at_ms), MAX(created_at_ms) FROM messages WHERE guild_id = ?",
                    (single_gid,),
                ) as cur:
                    msg_row = await cur.fetchone()
                async with conn.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT channel_id FROM channels_meta WHERE guild_id = ?
                        UNION
                        SELECT channel_id FROM messages WHERE guild_id = ?
                        UNION
                        SELECT channel_id FROM channel_sync_state WHERE guild_id = ?
                    )
                    """,
                    (single_gid, single_gid, single_gid),
                ) as cur:
                    ch_row = await cur.fetchone()
                async with conn.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT guild_id FROM guilds_meta WHERE guild_id = ?
                        UNION
                        SELECT guild_id FROM channels_meta WHERE guild_id = ?
                        UNION
                        SELECT guild_id FROM messages WHERE guild_id = ?
                    )
                    """,
                    (single_gid, single_gid, single_gid),
                ) as cur:
                    g_row = await cur.fetchone()
                async with conn.execute(
                    "SELECT COUNT(*) FROM channel_sync_state WHERE fully_backfilled = 1 AND guild_id = ?", (single_gid,)
                ) as cur:
                    bf_row = await cur.fetchone()
            else:
                placeholders = ", ".join("?" for _ in effective_gids)
                tripled = [*effective_gids, *effective_gids, *effective_gids]
                async with conn.execute(
                    f"SELECT COUNT(*), MIN(created_at_ms), MAX(created_at_ms) FROM messages WHERE guild_id IN ({placeholders})",
                    effective_gids,
                ) as cur:
                    msg_row = await cur.fetchone()
                async with conn.execute(
                    f"""
                    SELECT COUNT(*) FROM (
                        SELECT channel_id FROM channels_meta WHERE guild_id IN ({placeholders})
                        UNION
                        SELECT channel_id FROM messages WHERE guild_id IN ({placeholders})
                        UNION
                        SELECT channel_id FROM channel_sync_state WHERE guild_id IN ({placeholders})
                    )
                    """,
                    tripled,
                ) as cur:
                    ch_row = await cur.fetchone()
                async with conn.execute(
                    f"""
                    SELECT COUNT(*) FROM (
                        SELECT guild_id FROM guilds_meta WHERE guild_id IN ({placeholders})
                        UNION
                        SELECT guild_id FROM channels_meta WHERE guild_id IN ({placeholders})
                        UNION
                        SELECT guild_id FROM messages WHERE guild_id IN ({placeholders})
                    )
                    """,
                    tripled,
                ) as cur:
                    g_row = await cur.fetchone()
                async with conn.execute(
                    f"SELECT COUNT(*) FROM channel_sync_state WHERE fully_backfilled = 1 AND guild_id IN ({placeholders})",
                    effective_gids,
                ) as cur:
                    bf_row = await cur.fetchone()

            db_size_bytes = await asyncio.to_thread(_compute_file_db_size, self._file_path)
            if db_size_bytes is None:
                async with conn.execute("PRAGMA page_count;") as cur:
                    pc = await cur.fetchone()
                async with conn.execute("PRAGMA page_size;") as cur:
                    ps = await cur.fetchone()
                if pc is not None and ps is not None:
                    db_size_bytes = int(pc[0]) * int(ps[0])

        return StoreStats(
            total_messages=int(msg_row[0]) if msg_row is not None else 0,
            total_channels=int(ch_row[0]) if ch_row is not None else 0,
            total_guilds=int(g_row[0]) if g_row is not None else 0,
            oldest_message_ms=int(msg_row[1]) if msg_row is not None and msg_row[1] is not None else None,
            newest_message_ms=int(msg_row[2]) if msg_row is not None and msg_row[2] is not None else None,
            db_size_bytes=db_size_bytes,
            channels_fully_backfilled=int(bf_row[0]) if bf_row is not None else 0,
        )

    async def optimize(self) -> None:
        """Merge FTS5 B-tree segments for optimal search query latency."""
        async with self._write_tx() as conn:
            await conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('optimize')")
