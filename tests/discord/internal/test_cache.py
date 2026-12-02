"""Tests for internal cache view and GuildRecord primitives."""

from __future__ import annotations

import pytest

from cord_mcp.discord import snowflakes
from cord_mcp.discord.internal import cache, collections


class TestGuildRecord:
    def test_empty_by_default(self) -> None:
        assert cache.GuildRecord().empty() is True

    def test_empty_when_only_stickers_cached(self) -> None:
        sticker_ids = collections.SnowflakeSet()
        sticker_ids.add(snowflakes.Snowflake(1))

        assert cache.GuildRecord(stickers=sticker_ids).empty() is False

    def test_empty_when_only_threads_cached(self) -> None:
        thread_ids = collections.SnowflakeSet()
        thread_ids.add(snowflakes.Snowflake(1))

        assert cache.GuildRecord(threads=thread_ids).empty() is False

    def test_empty_when_only_soundboard_sounds_cached(self) -> None:
        sound_ids = collections.SnowflakeSet()
        sound_ids.add(snowflakes.Snowflake(1))

        assert cache.GuildRecord(soundboard_sounds=sound_ids).empty() is False


class TestCacheViews:
    def test_empty_cache_view(self) -> None:
        view: cache.EmptyCacheView[int, str] = cache.EmptyCacheView()
        assert len(view) == 0
        assert 1 not in view
        assert list(view) == []
        with pytest.raises(KeyError):
            _ = view[1]
        with pytest.raises(IndexError):
            _ = view.get_item_at(0)

    def test_cache_mapping_view_and_3d_view(self) -> None:
        sf1 = snowflakes.Snowflake(10)
        sf2 = snowflakes.Snowflake(20)
        mapping = cache.CacheMappingView({sf1: "alpha", sf2: "beta"})
        assert len(mapping) == 2
        assert sf1 in mapping
        assert mapping[sf2] == "beta"
        assert mapping.get_item_at(0) == "alpha"
        assert mapping.get_item_at(slice(0, 2)) == ("alpha", "beta")

        outer = cache.Cache3DMappingView({snowflakes.Snowflake(1): mapping})
        assert len(outer) == 1
        assert outer[snowflakes.Snowflake(1)][sf1] == "alpha"
