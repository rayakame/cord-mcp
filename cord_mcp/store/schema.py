"""SQLite + FTS5 schema DDL, connection pragmas, and schema migrations."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import aiosqlite

__all__ = ["PRAGMAS_READER", "PRAGMAS_WRITER", "SCHEMA_DDL", "SCHEMA_VERSION", "apply_pragmas", "initialize_schema"]

SCHEMA_VERSION = 1

PRAGMAS_WRITER: tuple[str, ...] = (
    "PRAGMA journal_mode = WAL;",
    "PRAGMA synchronous = NORMAL;",
    "PRAGMA foreign_keys = ON;",
    "PRAGMA temp_store = MEMORY;",
    "PRAGMA busy_timeout = 5000;",
)

PRAGMAS_READER: tuple[str, ...] = (
    "PRAGMA synchronous = NORMAL;",
    "PRAGMA foreign_keys = ON;",
    "PRAGMA temp_store = MEMORY;",
    "PRAGMA busy_timeout = 5000;",
    "PRAGMA query_only = ON;",
)

SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS guilds_meta (
    guild_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    member_count INTEGER
);

CREATE TABLE IF NOT EXISTS channels_meta (
    channel_id INTEGER PRIMARY KEY,
    guild_id INTEGER,
    name TEXT NOT NULL,
    channel_type INTEGER NOT NULL DEFAULT 0,
    parent_id INTEGER,
    topic TEXT
);

CREATE INDEX IF NOT EXISTS idx_channels_meta_guild
    ON channels_meta (guild_id);

CREATE TABLE IF NOT EXISTS channel_sync_state (
    channel_id INTEGER PRIMARY KEY,
    guild_id INTEGER,
    oldest_message_id INTEGER,
    newest_message_id INTEGER,
    indexed_count INTEGER NOT NULL DEFAULT 0,
    fully_backfilled INTEGER NOT NULL DEFAULT 0,
    last_synced_at_ms INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_channel_sync_state_guild
    ON channel_sync_state (guild_id);

CREATE TABLE IF NOT EXISTS messages (
    message_id INTEGER PRIMARY KEY,
    channel_id INTEGER NOT NULL,
    guild_id INTEGER,
    author_id INTEGER NOT NULL,
    author_name TEXT NOT NULL,
    author_display_name TEXT,
    author_is_bot INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL DEFAULT '',
    extra_search_text TEXT NOT NULL DEFAULT '',
    created_at_ms INTEGER NOT NULL,
    edited_at_ms INTEGER,
    message_type INTEGER NOT NULL DEFAULT 0,
    flags INTEGER NOT NULL DEFAULT 0,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    has_attachments INTEGER NOT NULL DEFAULT 0,
    has_embeds INTEGER NOT NULL DEFAULT 0,
    has_links INTEGER NOT NULL DEFAULT 0,
    has_poll INTEGER NOT NULL DEFAULT 0,
    has_components INTEGER NOT NULL DEFAULT 0,
    has_stickers INTEGER NOT NULL DEFAULT 0,
    is_forwarded INTEGER NOT NULL DEFAULT 0,
    reply_to_id INTEGER,
    mention_everyone INTEGER NOT NULL DEFAULT 0,
    mention_user_ids_json TEXT NOT NULL DEFAULT '[]',
    mention_role_ids_json TEXT NOT NULL DEFAULT '[]',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    embeds_json TEXT NOT NULL DEFAULT '[]',
    reactions_json TEXT NOT NULL DEFAULT '[]',
    poll_json TEXT,
    components_summary_json TEXT NOT NULL DEFAULT '[]',
    snapshots_json TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_messages_channel_msg
    ON messages (channel_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_guild_msg
    ON messages (guild_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_author_msg
    ON messages (author_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_guild_author_msg
    ON messages (guild_id, author_id, message_id DESC);

CREATE INDEX IF NOT EXISTS idx_messages_channel_pinned
    ON messages (channel_id, is_pinned)
    WHERE is_pinned = 1;

CREATE TABLE IF NOT EXISTS message_user_mentions (
    message_id INTEGER NOT NULL REFERENCES messages (message_id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, message_id)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS idx_message_user_mentions_msg
    ON message_user_mentions (message_id);

CREATE TABLE IF NOT EXISTS message_role_mentions (
    message_id INTEGER NOT NULL REFERENCES messages (message_id) ON DELETE CASCADE,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (role_id, message_id)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS idx_message_role_mentions_msg
    ON message_role_mentions (message_id);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    extra_search_text,
    author_name,
    author_display_name,
    content='messages',
    content_rowid='message_id',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS trg_messages_fts_ai
AFTER INSERT ON messages
BEGIN
    INSERT INTO messages_fts (
        rowid,
        content,
        extra_search_text,
        author_name,
        author_display_name
    )
    VALUES (
        new.message_id,
        new.content,
        new.extra_search_text,
        new.author_name,
        new.author_display_name
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_messages_fts_ad
AFTER DELETE ON messages
BEGIN
    INSERT INTO messages_fts (
        messages_fts,
        rowid,
        content,
        extra_search_text,
        author_name,
        author_display_name
    )
    VALUES (
        'delete',
        old.message_id,
        old.content,
        old.extra_search_text,
        old.author_name,
        old.author_display_name
    );
END;

CREATE TRIGGER IF NOT EXISTS trg_messages_fts_au
AFTER UPDATE OF content, extra_search_text, author_name, author_display_name ON messages
BEGIN
    INSERT INTO messages_fts (
        messages_fts,
        rowid,
        content,
        extra_search_text,
        author_name,
        author_display_name
    )
    VALUES (
        'delete',
        old.message_id,
        old.content,
        old.extra_search_text,
        old.author_name,
        old.author_display_name
    );
    INSERT INTO messages_fts (
        rowid,
        content,
        extra_search_text,
        author_name,
        author_display_name
    )
    VALUES (
        new.message_id,
        new.content,
        new.extra_search_text,
        new.author_name,
        new.author_display_name
    );
END;
"""


async def apply_pragmas(conn: aiosqlite.Connection, *, readonly: bool = False) -> None:
    """Apply high-performance WAL and safety pragmas to an `aiosqlite` connection."""
    pragmas = PRAGMAS_READER if readonly else PRAGMAS_WRITER
    for stmt in pragmas:
        await conn.execute(stmt)


async def initialize_schema(conn: aiosqlite.Connection, *, now_ms: int) -> None:
    """Create tables, indexes, FTS5 virtual table, triggers, and record migration version."""
    await apply_pragmas(conn, readonly=False)
    await conn.executescript(SCHEMA_DDL)
    await apply_pragmas(conn, readonly=False)
    await conn.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, applied_at_ms) VALUES (?, ?)", (SCHEMA_VERSION, now_ms)
    )
