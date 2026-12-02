"""Pure typed data models for the Cord MCP local SQLite + FTS5 message store."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

__all__ = [
    "ChannelMeta",
    "ChannelSyncState",
    "GuildMeta",
    "SearchHit",
    "SearchQuery",
    "SearchResultPage",
    "StoreStats",
    "StoredMessage",
]

DISCORD_EPOCH_MS = 1_420_070_400_000


def _empty_dict_list() -> list[dict[str, Any]]:
    return []


def snowflake_to_timestamp_ms(snowflake_id: int) -> int:
    """Extract UTC epoch milliseconds from a 64-bit Discord Snowflake ID."""
    return (snowflake_id >> 22) + DISCORD_EPOCH_MS


@dataclass(slots=True)
class StoredMessage:
    """Normalized Discord message record stored in SQLite and indexed in FTS5."""

    message_id: int
    channel_id: int
    guild_id: int | None
    author_id: int
    author_name: str
    author_display_name: str | None = None
    author_is_bot: bool = False
    content: str = ""
    extra_search_text: str = ""
    created_at_ms: int = 0
    edited_at_ms: int | None = None
    message_type: int = 0
    flags: int = 0
    is_pinned: bool = False
    has_attachments: bool = False
    has_embeds: bool = False
    has_links: bool = False
    has_poll: bool = False
    has_components: bool = False
    has_stickers: bool = False
    is_forwarded: bool = False
    reply_to_id: int | None = None
    mention_everyone: bool = False
    mention_user_ids: tuple[int, ...] = ()
    mention_role_ids: tuple[int, ...] = ()
    attachments: list[dict[str, Any]] = field(default_factory=_empty_dict_list)
    embeds: list[dict[str, Any]] = field(default_factory=_empty_dict_list)
    reactions: list[dict[str, Any]] = field(default_factory=_empty_dict_list)
    poll: dict[str, Any] | None = None
    components_summary: list[dict[str, Any]] = field(default_factory=_empty_dict_list)
    snapshots: list[dict[str, Any]] = field(default_factory=_empty_dict_list)

    def __post_init__(self) -> None:
        self.mention_user_ids = tuple(self.mention_user_ids)
        self.mention_role_ids = tuple(self.mention_role_ids)

        if not self.has_links and ("http://" in self.content or "https://" in self.content):
            self.has_links = True
        if self.attachments and not self.has_attachments:
            self.has_attachments = True
        if self.embeds and not self.has_embeds:
            self.has_embeds = True
        if self.poll is not None and not self.has_poll:
            self.has_poll = True
        if self.components_summary and not self.has_components:
            self.has_components = True
        if self.snapshots and not self.is_forwarded:
            self.is_forwarded = True


@dataclass(slots=True)
class ChannelSyncState:
    """Per-channel backfill and synchronization watermark state."""

    channel_id: int
    guild_id: int | None
    oldest_message_id: int | None
    newest_message_id: int | None
    indexed_count: int
    fully_backfilled: bool
    last_synced_at_ms: int


@dataclass(slots=True)
class ChannelMeta:
    """Cached channel metadata for fast display enrichment in search results."""

    channel_id: int
    guild_id: int | None
    name: str
    channel_type: int
    parent_id: int | None = None
    topic: str | None = None


@dataclass(slots=True)
class GuildMeta:
    """Cached guild metadata for fast display enrichment in search results."""

    guild_id: int
    name: str
    member_count: int | None = None


@dataclass(slots=True)
class SearchQuery:
    """Full-text + structured filter query specification for `MessageStore.search`."""

    query: str | None = None
    raw_fts: bool = False
    guild_id: int | None = None
    guild_ids: Sequence[int] | None = None
    channel_ids: Sequence[int] | None = None
    author_ids: Sequence[int] | None = None
    exclude_author_ids: Sequence[int] | None = None
    include_bots: bool = True
    mentions_user_id: int | None = None
    mentions_role_id: int | None = None
    mention_everyone: bool | None = None
    reply_to_id: int | None = None
    before_id: int | None = None
    after_id: int | None = None
    before_timestamp_ms: int | None = None
    after_timestamp_ms: int | None = None
    is_pinned: bool | None = None
    has_attachments: bool | None = None
    has_embeds: bool | None = None
    has_links: bool | None = None
    has_poll: bool | None = None
    has_components: bool | None = None
    is_forwarded: bool | None = None
    sort: Literal["relevance", "newest", "oldest"] = "relevance"
    limit: int = 50
    offset: int = 0

    def __post_init__(self) -> None:
        self.limit = max(1, min(500, int(self.limit)))
        self.offset = max(0, int(self.offset))


@dataclass(slots=True)
class SearchHit:
    """Single matched message with optional BM25 relevance score, snippet, and context names."""

    message: StoredMessage
    score: float | None = None
    snippet: str | None = None
    channel_name: str | None = None
    guild_name: str | None = None


@dataclass(slots=True)
class SearchResultPage:
    """Paginated search response with timing and match count metadata."""

    hits: list[SearchHit]
    total_matches: int
    query_time_ms: float
    has_more: bool


@dataclass(slots=True)
class StoreStats:
    """Aggregate message store statistics globally or scoped to a guild."""

    total_messages: int
    total_channels: int
    total_guilds: int
    oldest_message_ms: int | None
    newest_message_ms: int | None
    db_size_bytes: int | None
    channels_fully_backfilled: int
