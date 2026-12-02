"""Comprehensive test suite for `cord_mcp.store` (SQLite + FTS5 local message store)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from cord_mcp.store import (
    ChannelMeta,
    ChannelSyncState,
    GuildMeta,
    MessageStore,
    SearchQuery,
    StoredMessage,
    snowflake_to_timestamp_ms,
)


def _make_msg(
    message_id: int,
    *,
    channel_id: int = 100,
    guild_id: int | None = 1,
    author_id: int = 10,
    author_name: str = "alice",
    author_display_name: str | None = "Alice",
    author_is_bot: bool = False,
    content: str = "hello world",
    extra_search_text: str = "",
    created_at_ms: int | None = None,
    **kwargs: object,
) -> StoredMessage:
    ts = created_at_ms if created_at_ms is not None else (1_700_000_000_000 + message_id)
    return StoredMessage(
        message_id=message_id,
        channel_id=channel_id,
        guild_id=guild_id,
        author_id=author_id,
        author_name=author_name,
        author_display_name=author_display_name,
        author_is_bot=author_is_bot,
        content=content,
        extra_search_text=extra_search_text,
        created_at_ms=ts,
        **kwargs,  # type: ignore[arg-type]
    )


async def test_lifecycle_parent_dir_creation_and_closed_guard(tmp_path: Path) -> None:
    nested_db = tmp_path / "deep" / "nested" / "dir" / "messages.sqlite3"
    store = MessageStore(nested_db)
    assert not store.is_open
    assert store.db_path == str(nested_db)

    with pytest.raises(RuntimeError, match="not open"):
        await store.get_message(1)

    await store.open()
    assert store.is_open
    assert nested_db.parent.exists()
    # Calling open() a second time is an idempotent no-op
    await store.open()

    await store.upsert_message(_make_msg(1001, content="persisted across reopen"))
    await store.close()
    assert not store.is_open

    async with MessageStore(nested_db) as reopened:
        loaded = await reopened.get_message(1001)
        assert loaded is not None
        assert loaded.content == "persisted across reopen"
        stats = await reopened.get_stats()
        assert stats.db_size_bytes is not None and stats.db_size_bytes > 0


async def test_snowflake_helper_and_model_auto_flags() -> None:
    sf = 100_000 << 22
    assert snowflake_to_timestamp_ms(sf) == 1_420_070_500_000

    msg = StoredMessage(
        message_id=50,
        channel_id=10,
        guild_id=1,
        author_id=2,
        author_name="bob",
        content="Check out https://discord.com/developers/docs please",
        mention_user_ids=[11, 22],  # type: ignore[arg-type]
        mention_role_ids=[33],  # type: ignore[arg-type]
        attachments=[{"id": "1", "filename": "spec.pdf"}],
        embeds=[{"title": "Docs"}],
        poll={"question": "Ship it?"},
        components_summary=[{"type": "TextDisplay", "content": "v2"}],
        snapshots=[{"content": "forwarded"}],
    )
    assert msg.has_links is True
    assert msg.has_attachments is True
    assert msg.has_embeds is True
    assert msg.has_poll is True
    assert msg.has_components is True
    assert msg.is_forwarded is True
    assert msg.mention_user_ids == (11, 22)
    assert msg.mention_role_ids == (33,)


async def test_bulk_upsert_1200_messages_idempotency_and_fts_sync() -> None:
    async with MessageStore(":memory:") as store:
        batch = [
            _make_msg(
                10_000 + i,
                channel_id=100 + (i % 3),
                guild_id=1,
                author_id=500 + (i % 5),
                author_name=f"user_{i % 5}",
                content=f"Synthetic message {i} discussing distributed consensus raft_{i}",
                extra_search_text=f"embed_footer_{i}" if i % 10 == 0 else "",
                mention_user_ids=(9001, 9002) if i % 25 == 0 else (),
                mention_role_ids=(8001,) if i % 50 == 0 else (),
            )
            for i in range(1200)
        ]
        inserted = await store.upsert_messages(batch)
        assert inserted == 1200

        stats = await store.get_stats()
        assert stats.total_messages == 1200
        assert stats.total_channels == 3
        assert stats.total_guilds == 1

        # Re-upserting with updated content & changed mentions must be idempotent and update FTS5
        edited = _make_msg(
            10_000,
            channel_id=100,
            guild_id=1,
            author_id=500,
            author_name="user_0",
            content="Completely replaced content with xylophone_token",
            mention_user_ids=(7777,),
            mention_role_ids=(),
        )
        await store.upsert_message(edited)

        assert (await store.get_stats()).total_messages == 1200

        old_hit = await store.search(SearchQuery(query="raft_0"))
        assert old_hit.total_matches == 0

        new_hit = await store.search(SearchQuery(query="xylophone_token"))
        assert new_hit.total_matches == 1
        assert new_hit.hits[0].message.message_id == 10_000
        assert new_hit.hits[0].message.mention_user_ids == (7777,)

        # Old mention 9001 on message 10_000 was removed; remaining 1200/25 - 1 = 47 messages still mention 9001
        m_old = await store.search(SearchQuery(mentions_user_id=9001))
        assert m_old.total_matches == 47
        m_new = await store.search(SearchQuery(mentions_user_id=7777))
        assert m_new.total_matches == 1

        await store.optimize()


async def test_partial_message_update_preserves_cached_fields() -> None:
    async with MessageStore(":memory:") as store:
        original = _make_msg(
            2001,
            channel_id=55,
            guild_id=9,
            author_id=42,
            author_name="rayakame",
            author_display_name="Rayakame",
            content="Check https://example.org/article for details",
            mention_user_ids=(111, 222),
            mention_role_ids=(333,),
            reactions=[{"emoji": "🔥", "count": 2}],
        )
        await store.upsert_message(original)

        # Simulate Discord MESSAGE_UPDATE when an embed unfurls (author & content omitted/None!)
        updated = await store.apply_partial_update(
            2001,
            content=None,
            embeds=[{"title": "Example Article", "description": "Deep dive into async Rust & Python"}],
            extra_search_text="Example Article Deep dive into async Rust & Python",
        )
        assert updated is True

        after_unfurl = await store.get_message(2001)
        assert after_unfurl is not None
        assert after_unfurl.author_id == 42
        assert after_unfurl.author_name == "rayakame"
        assert after_unfurl.author_display_name == "Rayakame"
        assert after_unfurl.content == "Check https://example.org/article for details"
        assert after_unfurl.has_links is True
        assert after_unfurl.has_embeds is True
        assert len(after_unfurl.embeds) == 1
        assert after_unfurl.reactions == [{"emoji": "🔥", "count": 2}]
        assert after_unfurl.mention_user_ids == (111, 222)

        # Searchable via newly unfurled extra_search_text AND original content
        assert (await store.search(SearchQuery(query="Rust"))).total_matches == 1
        assert (await store.search(SearchQuery(query="details"))).total_matches == 1

        # Simulate pin toggle only
        assert await store.apply_partial_update(2001, is_pinned=True) is True
        pinned_msg = await store.get_message(2001)
        assert pinned_msg is not None and pinned_msg.is_pinned is True
        assert pinned_msg.content == "Check https://example.org/article for details"

        # Simulate content edit removing URL and updating mentions
        assert await store.apply_partial_update(
            2001, content="Plain text after edit without links", edited_at_ms=1_700_000_099_000, mention_user_ids=[999]
        )
        edited_msg = await store.get_message(2001)
        assert edited_msg is not None
        assert edited_msg.has_links is False
        assert edited_msg.edited_at_ms == 1_700_000_099_000
        assert edited_msg.mention_user_ids == (999,)
        assert (await store.search(SearchQuery(mentions_user_id=111))).total_matches == 0
        assert (await store.search(SearchQuery(mentions_user_id=999))).total_matches == 1

        # Non-existent message returns False
        assert await store.apply_partial_update(999_999, is_pinned=True) is False


async def test_reactions_mutations() -> None:
    async with MessageStore(":memory:") as store:
        await store.upsert_message(_make_msg(3001, content="React here"))

        await store.adjust_reaction(3001, "👍", 1)
        await store.adjust_reaction(3001, "👍", 2)
        await store.adjust_reaction(3001, "🎉", 1)
        msg = await store.get_message(3001)
        assert msg is not None
        assert msg.reactions == [{"emoji": "👍", "count": 3}, {"emoji": "🎉", "count": 1}]

        # Decrement to zero removes reaction entry cleanly
        await store.adjust_reaction(3001, "🎉", -1)
        msg = await store.get_message(3001)
        assert msg is not None
        assert msg.reactions == [{"emoji": "👍", "count": 3}]

        # Replace with custom emoji object format and test clear_reactions by key & all
        assert await store.update_reactions(
            3001, [{"emoji": {"id": "12345", "name": "shipit"}, "count": 4}, {"emoji": "❤️", "count": 2}]
        )
        await store.adjust_reaction(3001, "shipit:12345", 1)
        msg = await store.get_message(3001)
        assert msg is not None
        assert msg.reactions[0]["count"] == 5

        await store.clear_reactions(3001, "shipit:12345")
        msg = await store.get_message(3001)
        assert msg is not None
        assert msg.reactions == [{"emoji": "❤️", "count": 2}]

        await store.clear_reactions(3001)
        msg = await store.get_message(3001)
        assert msg is not None
        assert msg.reactions == []


async def test_hard_deletes_cascade_fts_mentions_and_counts() -> None:
    async with MessageStore(":memory:") as store:
        msgs = [
            _make_msg(
                4000 + i,
                channel_id=200,
                content=f"ephemeral_secret_{i} shared_token",
                mention_user_ids=(5001,),
                mention_role_ids=(6001,),
            )
            for i in range(600)
        ]
        await store.upsert_messages(msgs)
        sync = await store.get_sync_state(200)
        assert sync is not None and sync.indexed_count == 600

        # Single delete
        assert await store.delete_message(4000) is True
        assert await store.delete_message(4000) is False
        assert await store.get_message(4000) is None
        assert (await store.search(SearchQuery(query="ephemeral_secret_0"))).total_matches == 0
        sync = await store.get_sync_state(200)
        assert sync is not None and sync.indexed_count == 599

        # Bulk delete across >500 chunk boundary
        bulk_ids = [4000 + i for i in range(1, 551)]
        deleted_count = await store.bulk_delete_messages(bulk_ids)
        assert deleted_count == 550
        sync = await store.get_sync_state(200)
        assert sync is not None and sync.indexed_count == 49
        assert (await store.search(SearchQuery(mentions_user_id=5001))).total_matches == 49
        assert (await store.search(SearchQuery(mentions_role_id=6001))).total_matches == 49

        # Channel purge
        purged = await store.delete_channel_messages(200)
        assert purged == 49
        assert (await store.search(SearchQuery(query="shared_token"))).total_matches == 0
        assert (await store.search(SearchQuery(mentions_user_id=5001))).total_matches == 0
        sync = await store.get_sync_state(200)
        assert sync is not None
        assert sync.indexed_count == 0
        assert sync.oldest_message_id is None
        assert sync.newest_message_id is None


async def test_fts5_bm25_ranking_phrases_prefixes_negation_umlauts_and_hostile_queries() -> None:
    async with MessageStore(":memory:") as store:
        await store.upsert_guild_meta(GuildMeta(guild_id=1, name="Cord MCP HQ", member_count=42))
        await store.upsert_channel_meta(ChannelMeta(channel_id=100, guild_id=1, name="engineering", channel_type=0))

        await store.upsert_messages(
            [
                # Match only in author_name (weight 2.0)
                _make_msg(1, author_name="nebula", content="unrelated chat message", extra_search_text=""),
                # Match only in extra_search_text (weight 4.0)
                _make_msg(2, author_name="bob", content="unrelated chat message", extra_search_text="nebula cluster"),
                # Match directly in content (weight 10.0)
                _make_msg(3, author_name="carol", content="nebula cluster observation", extra_search_text=""),
                # Phrase & negation targets
                _make_msg(4, content="zero copy serialization in python is fast"),
                _make_msg(5, content="zero overhead copy in java is verbose"),
                # German umlauts & unicode
                _make_msg(6, content="Schöne Grüße aus München: äöüß funktionieren perfekt!"),
                # Hostile special characters
                _make_msg(
                    7, content="Modern C++20 notify @everyone at https://discord.com/channels/1/2 key=foo:bar --verbose"
                ),
            ]
        )

        # 1. BM25 column weight ordering: content (id=3) > extra_search_text (id=2) > author_name (id=1)
        ranked = await store.search(SearchQuery(query="nebula", sort="relevance"))
        assert [h.message.message_id for h in ranked.hits] == [3, 2, 1]
        assert (
            ranked.hits[0].score is not None and ranked.hits[1].score is not None and ranked.hits[2].score is not None
        )
        assert ranked.hits[0].score > ranked.hits[1].score > ranked.hits[2].score
        assert ranked.hits[0].snippet is not None and "nebula" in ranked.hits[0].snippet.lower()
        assert ranked.hits[0].channel_name == "engineering"
        assert ranked.hits[0].guild_name == "Cord MCP HQ"

        # 2. Exact phrase
        phrase_res = await store.search(SearchQuery(query='"zero copy"'))
        assert [h.message.message_id for h in phrase_res.hits] == [4]

        # 3. Prefix wildcard
        prefix_res = await store.search(SearchQuery(query="serializ*"))
        assert [h.message.message_id for h in prefix_res.hits] == [4]

        # 4. Negation (both `a -b` and `-b a` orderings, plus pure `-negation`)
        neg_res = await store.search(SearchQuery(query="zero -java"))
        assert [h.message.message_id for h in neg_res.hits] == [4]
        neg_first_res = await store.search(SearchQuery(query="-java zero"))
        assert [h.message.message_id for h in neg_first_res.hits] == [4]
        pure_neg = await store.search(SearchQuery(query="-nebula"))
        assert all(h.message.message_id not in {1, 2, 3} for h in pure_neg.hits)
        assert pure_neg.total_matches == 4

        # 5. German umlauts (exact & diacritic-folded)
        umlaut_exact = await store.search(SearchQuery(query="Grüße München äöüß"))
        assert [h.message.message_id for h in umlaut_exact.hits] == [6]
        umlaut_folded = await store.search(SearchQuery(query=" Munchen "))
        assert [h.message.message_id for h in umlaut_folded.hits] == [6]

        # 6. Hostile / punctuation-heavy queries MUST NEVER raise OperationalError
        hostile_queries = [
            "C++20",
            "C++",
            "@everyone",
            "https://discord.com/channels/1/2",
            "foo:bar",
            "--verbose",
            '"unclosed quote C++20',
            "AND OR NOT () : * ^",
            '""',
            "() : * ^ +++",
            "-",
            "C++20\x00",
        ]
        for hq in hostile_queries:
            page = await store.search(SearchQuery(query=hq))
            assert page.total_matches >= 0

        assert [h.message.message_id for h in (await store.search(SearchQuery(query="C++20"))).hits] == [7]
        assert [h.message.message_id for h in (await store.search(SearchQuery(query="@everyone"))).hits] == [7]
        assert [
            h.message.message_id
            for h in (await store.search(SearchQuery(query="https://discord.com/channels/1/2"))).hits
        ] == [7]
        assert [h.message.message_id for h in (await store.search(SearchQuery(query="foo:bar"))).hits] == [7]

        # 7. raw_fts=True supports native NEAR/OR and falls back safely on invalid syntax
        raw_ok = await store.search(SearchQuery(query="NEAR(zero fast, 6)", raw_fts=True))
        assert [h.message.message_id for h in raw_ok.hits] == [4]

        raw_fallback = await store.search(SearchQuery(query="C++20 (", raw_fts=True))
        assert [h.message.message_id for h in raw_fallback.hits] == [7]

        unclosed_quote_fallback = await store.search(SearchQuery(query='"Modern C++20', raw_fts=True))
        assert [h.message.message_id for h in unclosed_quote_fallback.hits] == [7]


async def test_structured_filters_and_pagination() -> None:
    async with MessageStore(":memory:") as store:
        await store.upsert_messages(
            [
                _make_msg(
                    101,
                    guild_id=1,
                    channel_id=10,
                    author_id=1000,
                    author_is_bot=False,
                    content="alpha report https://a.dev",
                    created_at_ms=1_000,
                    is_pinned=True,
                    mention_user_ids=(42,),
                    mention_everyone=True,
                ),
                _make_msg(
                    102,
                    guild_id=1,
                    channel_id=11,
                    author_id=2000,
                    author_is_bot=True,
                    content="alpha bot log",
                    created_at_ms=2_000,
                    attachments=[{"id": "1", "filename": "log.txt"}],
                ),
                _make_msg(
                    103,
                    guild_id=1,
                    channel_id=11,
                    author_id=3000,
                    author_is_bot=False,
                    content="alpha poll & embed",
                    created_at_ms=3_000,
                    embeds=[{"title": "Chart"}],
                    poll={"question": "Approve?"},
                    components_summary=[{"type": "Container"}],
                    mention_role_ids=(77,),
                    reply_to_id=101,
                ),
                _make_msg(
                    104,
                    guild_id=2,
                    channel_id=20,
                    author_id=1000,
                    author_is_bot=False,
                    content="alpha forwarded snapshot",
                    created_at_ms=4_000,
                    snapshots=[{"content": "inner"}],
                ),
            ]
        )

        # Pure filter (no query, sort="relevance" falls back to "newest")
        all_g1 = await store.search(SearchQuery(guild_id=1))
        assert [h.message.message_id for h in all_g1.hits] == [103, 102, 101]
        assert all_g1.hits[0].score is None

        # Oldest sort
        oldest_g1 = await store.search(SearchQuery(guild_id=1, sort="oldest"))
        assert [h.message.message_id for h in oldest_g1.hits] == [101, 102, 103]

        # Bot exclusion + FTS
        humans = await store.search(SearchQuery(query="alpha", guild_id=1, include_bots=False, sort="newest"))
        assert [h.message.message_id for h in humans.hits] == [103, 101]

        # Author inclusion & exclusion + channel_ids
        assert [
            h.message.message_id
            for h in (await store.search(SearchQuery(channel_ids=[10, 11], exclude_author_ids=[2000, 3000]))).hits
        ] == [101]
        assert (await store.search(SearchQuery(channel_ids=[]))).total_matches == 0
        assert (await store.search(SearchQuery(author_ids=[]))).total_matches == 0

        # Individual structured boolean & ID filters
        assert [h.message.message_id for h in (await store.search(SearchQuery(is_pinned=True))).hits] == [101]
        assert [h.message.message_id for h in (await store.search(SearchQuery(has_links=True))).hits] == [101]
        assert [h.message.message_id for h in (await store.search(SearchQuery(has_attachments=True))).hits] == [102]
        assert [h.message.message_id for h in (await store.search(SearchQuery(has_embeds=True))).hits] == [103]
        assert [h.message.message_id for h in (await store.search(SearchQuery(has_poll=True))).hits] == [103]
        assert [h.message.message_id for h in (await store.search(SearchQuery(has_components=True))).hits] == [103]
        assert [h.message.message_id for h in (await store.search(SearchQuery(is_forwarded=True))).hits] == [104]
        assert [h.message.message_id for h in (await store.search(SearchQuery(mentions_user_id=42))).hits] == [101]
        assert [h.message.message_id for h in (await store.search(SearchQuery(mentions_role_id=77))).hits] == [103]
        assert [h.message.message_id for h in (await store.search(SearchQuery(mention_everyone=True))).hits] == [101]
        assert [h.message.message_id for h in (await store.search(SearchQuery(reply_to_id=101))).hits] == [103]
        assert [h.message.message_id for h in (await store.search(SearchQuery(after_id=101, before_id=104))).hits] == [
            103,
            102,
        ]
        assert [
            h.message.message_id
            for h in (await store.search(SearchQuery(after_timestamp_ms=1_500, before_timestamp_ms=3_500))).hits
        ] == [103, 102]

        # Pagination: limit, offset, total_matches, has_more
        p1 = await store.search(SearchQuery(query="alpha", sort="oldest", limit=2, offset=0))
        assert p1.total_matches == 4
        assert p1.has_more is True
        assert [h.message.message_id for h in p1.hits] == [101, 102]

        p2 = await store.search(SearchQuery(query="alpha", sort="oldest", limit=2, offset=2))
        assert p2.total_matches == 4
        assert p2.has_more is False
        assert [h.message.message_id for h in p2.hits] == [103, 104]

        p3 = await store.search(SearchQuery(query="alpha", sort="oldest", limit=2, offset=10))
        assert p3.total_matches == 4
        assert p3.has_more is False
        assert p3.hits == []


async def test_get_channel_messages_windows() -> None:
    async with MessageStore(":memory:") as store:
        await store.upsert_messages([_make_msg(i, channel_id=77, content=f"m{i}") for i in range(1, 11)])

        # Default latest N in chronological oldest -> newest order
        latest_3 = await store.get_channel_messages(77, limit=3)
        assert [m.message_id for m in latest_3] == [8, 9, 10]

        # Reversible order
        latest_3_desc = await store.get_channel_messages(77, limit=3, oldest_first=False)
        assert [m.message_id for m in latest_3_desc] == [10, 9, 8]

        # before_id fetches closest messages strictly preceding before_id
        before_8 = await store.get_channel_messages(77, before_id=8, limit=3)
        assert [m.message_id for m in before_8] == [5, 6, 7]

        # after_id fetches closest messages strictly following after_id
        after_3 = await store.get_channel_messages(77, after_id=3, limit=3)
        assert [m.message_id for m in after_3] == [4, 5, 6]

        # around_id fetches limit // 2 before + target + limit // 2 after
        around_5 = await store.get_channel_messages(77, around_id=5, limit=5)
        assert [m.message_id for m in around_5] == [3, 4, 5, 6, 7]

        # around_id near start boundary
        around_1 = await store.get_channel_messages(77, around_id=1, limit=5)
        assert [m.message_id for m in around_1] == [1, 2, 3]

        # around_id when target snowflake itself was deleted
        await store.delete_message(5)
        around_deleted = await store.get_channel_messages(77, around_id=5, limit=4)
        assert [m.message_id for m in around_deleted] == [3, 4, 6, 7]


async def test_sync_state_watermarks_and_stats() -> None:
    async with MessageStore(":memory:") as store:
        empty_stats = await store.get_stats()
        assert empty_stats.total_messages == 0
        assert empty_stats.oldest_message_ms is None
        assert empty_stats.newest_message_ms is None
        assert await store.get_sync_state(500) is None

        # Watermark tracking on empty channel first
        s1: ChannelSyncState = await store.update_sync_state(
            500, guild_id=10, oldest_message_id=200, newest_message_id=400
        )
        assert s1.oldest_message_id == 200
        assert s1.newest_message_id == 400
        assert s1.fully_backfilled is False

        # Monotonic min/max: passing newer oldest (300) and older newest (350) preserves [200, 400]
        s2 = await store.update_sync_state(500, oldest_message_id=300, newest_message_id=350)
        assert s2.oldest_message_id == 200
        assert s2.newest_message_id == 400

        # Expanding bounds to [100, 900] and marking fully_backfilled=True
        s3 = await store.update_sync_state(500, oldest_message_id=100, newest_message_id=900, fully_backfilled=True)
        assert s3.oldest_message_id == 100
        assert s3.newest_message_id == 900
        assert s3.fully_backfilled is True

        await store.upsert_messages(
            [
                _make_msg(250, channel_id=500, guild_id=10, created_at_ms=5_000),
                _make_msg(950, channel_id=500, guild_id=10, created_at_ms=9_000),
                _make_msg(50, channel_id=600, guild_id=20, created_at_ms=2_000),
            ]
        )
        s4 = await store.get_sync_state(500)
        assert s4 is not None
        assert s4.oldest_message_id == 100
        assert s4.newest_message_id == 950
        assert s4.indexed_count == 2
        assert s4.fully_backfilled is True

        g10_states = await store.list_sync_states(guild_id=10)
        assert len(g10_states) == 1 and g10_states[0].channel_id == 500

        global_stats = await store.get_stats()
        assert global_stats.total_messages == 3
        assert global_stats.total_channels == 2
        assert global_stats.total_guilds == 2
        assert global_stats.oldest_message_ms == 2_000
        assert global_stats.newest_message_ms == 9_000
        assert global_stats.channels_fully_backfilled == 1

        g10_stats = await store.get_stats(guild_id=10)
        assert g10_stats.total_messages == 2
        assert g10_stats.total_channels == 1
        assert g10_stats.total_guilds == 1
        assert g10_stats.oldest_message_ms == 5_000
        assert g10_stats.newest_message_ms == 9_000
        assert g10_stats.channels_fully_backfilled == 1


@pytest.mark.parametrize("use_file", [False, True])
async def test_concurrent_reads_writes_updates_and_deletes(tmp_path: Path, use_file: bool) -> None:
    target: str | Path = (tmp_path / "concurrent_wal.db") if use_file else ":memory:"
    async with MessageStore(target) as store:

        async def writer_worker(worker_id: int) -> int:
            batch = [
                _make_msg(
                    worker_id * 1_000 + j,
                    channel_id=300 + (worker_id % 2),
                    guild_id=1,
                    content=f"concurrent_payload worker_{worker_id} item_{j}",
                    mention_user_ids=(worker_id,),
                )
                for j in range(50)
            ]
            return await store.upsert_messages(batch)

        async def updater_worker(worker_id: int) -> None:
            base_id = worker_id * 1_000
            await store.apply_partial_update(base_id, is_pinned=True, extra_search_text="pinned_concurrent")
            await store.adjust_reaction(base_id, "⚡", 1)

        async def reader_worker(worker_id: int) -> int:
            page = await store.search(SearchQuery(query="concurrent_payload", limit=25))
            _ = await store.get_channel_messages(300 + (worker_id % 2), limit=20)
            _ = await store.get_stats()
            return page.total_matches

        async def deleter_worker(worker_id: int) -> bool:
            # Delete the last message of each worker's range if already inserted
            return await store.delete_message(worker_id * 1_000 + 49)

        # Phase 1: interleaved concurrent writes + reads
        await asyncio.gather(*(writer_worker(w) for w in range(1, 11)), *(reader_worker(r) for r in range(1, 15)))

        # Phase 2: interleaved concurrent partial updates + reactions + deletes + FTS searches
        await asyncio.gather(
            *(updater_worker(w) for w in range(1, 11)),
            *(deleter_worker(w) for w in range(1, 11)),
            *(reader_worker(r) for r in range(1, 15)),
        )

        # 10 workers * 50 messages - 10 deleted = 490 messages
        final_stats = await store.get_stats()
        assert final_stats.total_messages == 490

        pinned_hits = await store.search(SearchQuery(query="pinned_concurrent", is_pinned=True))
        assert pinned_hits.total_matches == 10
