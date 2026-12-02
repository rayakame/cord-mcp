"""Targeted regression tests for Deep Codebase Audit & E2E findings across Cord MCP."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any
from unittest import mock

import msgspec
import pytest

from cord_mcp.config import CordMCPConfig
from cord_mcp.discord import serde, snowflakes
from cord_mcp.discord.api.cache import Cache
from cord_mcp.discord.auto_mod import AutoModEventType
from cord_mcp.discord.channels import ForumTag
from cord_mcp.discord.embeds import Embed
from cord_mcp.discord.events.message_events import MessageUpdateEvent
from cord_mcp.discord.impl import config as config_impl
from cord_mcp.discord.impl import special_endpoints as impl_special_endpoints
from cord_mcp.discord.impl.gateway_bot import GatewayBot
from cord_mcp.discord.impl.rest import RESTApp, RESTClientImpl
from cord_mcp.discord.impl.special_endpoints import AutoModKeywordTriggerBuilder
from cord_mcp.discord.intents import Intents
from cord_mcp.discord.messages import MessageFlag, PartialMessage
from cord_mcp.discord.permissions import Permissions
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.mcp.common import parse_permissions_list
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.converters import build_components, build_poll, message_to_stored
from cord_mcp.runtime.engine import CordMCPEngine
from cord_mcp.store import ChannelMeta, GuildMeta, StoredMessage
from tests.mcp.conftest import (
    AUTOMOD_RULE_ID,
    CH_FORUM_ID,
    CH_TEXT_ID,
    CH_VOICE_ID,
    EVENT_ID,
    GUILD_ID,
    MSG_ROOT_ID,
    MSG_TARGET_ID,
    MSG_V2_ID,
    OTHER_GUILD_CH_ID,
    OTHER_GUILD_ID,
    SOUND_ID,
    THREAD_ID,
    WEBHOOK_ID,
    InMemoryLazyIterator,
    MCPTestClient,
    call_tool_json,
    make_gateway_guild,
    make_message,
    make_public_thread,
    make_text_channel,
    open_native_mcp_client,
)

SECOND_ALLOWED_GUILD_ID = 1_234_567_890_123_456_888
SECOND_ALLOWED_CH_ID = 1_300_000_000_000_000_888


@asynccontextmanager
async def _open_mcp_session(engine: CordMCPEngine) -> AsyncGenerator[MCPTestClient]:
    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)
    async with open_native_mcp_client(server, mode="legacy") as client:
        yield client


# ---------------------------------------------------------------------------
# 1. Permission Aliases
# ---------------------------------------------------------------------------


def test_parse_permissions_list_official_discord_aliases() -> None:
    parsed = parse_permissions_list(
        ["MENTION_EVERYONE", "USE_VAD", "MANAGE_EMOJIS_AND_STICKERS", "USE_SLASH_COMMANDS", "USE_EMBEDDED_ACTIVITIES"]
    )
    assert parsed == (
        Permissions.MENTION_ROLES
        | Permissions.USE_VOICE_ACTIVITY
        | Permissions.MANAGE_GUILD_EXPRESSIONS
        | Permissions.USE_APPLICATION_COMMANDS
        | Permissions.START_EMBEDDED_ACTIVITIES
    )
    assert parse_permissions_list("MANAGE_EMOJIS") == Permissions.MANAGE_GUILD_EXPRESSIONS


# ---------------------------------------------------------------------------
# 2. MessageIterator `around` & CordMCPEngine.read_channel_messages Windowing
# ---------------------------------------------------------------------------


async def test_message_iterator_around_terminates_after_single_page() -> None:
    def _msg_payload(msg_id: str) -> dict[str, Any]:
        return {
            "id": msg_id,
            "channel_id": "555",
            "author": {"id": "1", "username": "odin", "discriminator": "0"},
            "content": f"msg-{msg_id}",
            "timestamp": "2025-06-01T10:00:00+00:00",
            "edited_timestamp": None,
            "tts": False,
            "mention_everyone": False,
            "mentions": [],
            "mention_roles": [],
            "attachments": [],
            "embeds": [],
            "pinned": False,
            "type": 0,
        }

    request_call = mock.AsyncMock(return_value=[_msg_payload("103"), _msg_payload("102"), _msg_payload("101")])

    iterator = impl_special_endpoints.MessageIterator(
        request_call=request_call, channel=555, direction="around", first_id="102"
    )
    items = await iterator.limit(50)
    assert [int(m.id) for m in items] == [103, 102, 101]
    assert request_call.await_count == 1


async def test_read_channel_messages_around_centers_window_and_indexes_all(spec_rest_client: Any) -> None:
    # Build 20 chronological messages; target is index 10 (MSG_ROOT_ID + 10)
    all_msgs = [make_message(MSG_ROOT_ID + i, content=f"msg-{i}") for i in range(20)]
    # Discord returns newest-first
    spec_rest_client.fetch_messages.side_effect = lambda _ch, **_kw: InMemoryLazyIterator(list(reversed(all_msgs)))

    cfg = CordMCPConfig(token="test-bot-token", mode="rest", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=spec_rest_client) as engine:
        target_id = MSG_ROOT_ID + 10
        window = await engine.read_channel_messages(CH_TEXT_ID, limit=5, around=target_id)
        assert [m.message_id for m in window] == [
            MSG_ROOT_ID + 8,
            MSG_ROOT_ID + 9,
            MSG_ROOT_ID + 10,
            MSG_ROOT_ID + 11,
            MSG_ROOT_ID + 12,
        ]
        # Full fetched page of 20 messages was indexed into SQLite
        stats = await engine.store.get_stats(GUILD_ID)
        assert stats.total_messages == 20


# ---------------------------------------------------------------------------
# 3. ThreadMembersIterator & deserialize_thread_member Thread Cache Lookup
# ---------------------------------------------------------------------------


async def test_thread_members_iterator_uses_user_id_cursor_and_stops_without_with_member() -> None:
    def _tm_payload(uid: int) -> dict[str, Any]:
        return {"id": "999", "user_id": str(uid), "join_timestamp": "2025-01-01T00:00:00+00:00", "flags": 0}

    # Unpaginated (`with_member` omitted): even 100 items must NOT issue a second request
    hundred_unpaginated = [_tm_payload(1000 + i) for i in range(100)]
    req_unpaginated = mock.AsyncMock(return_value=hundred_unpaginated)
    it_unpaginated = impl_special_endpoints.ThreadMembersIterator(
        request_call=req_unpaginated, channel=999, last_id=serde.UNSET
    )
    res_unpaginated = [x async for x in it_unpaginated]
    assert len(res_unpaginated) == 100
    assert req_unpaginated.await_count == 1

    # Paginated (`with_member=True`): advances cursor using `user_id`, stops when chunk < 100
    page1 = [_tm_payload(2000 + i) for i in range(100)]
    page2 = [_tm_payload(3000)]
    req_paginated = mock.AsyncMock(side_effect=[page1, page2])
    it_paginated = impl_special_endpoints.ThreadMembersIterator(
        request_call=req_paginated, channel=999, last_id=serde.UNSET, with_member=True
    )
    res_paginated = [x async for x in it_paginated]
    assert len(res_paginated) == 101
    assert req_paginated.await_count == 2
    second_query = dict(req_paginated.await_args_list[1].kwargs["query"])
    assert second_query == {"after": "2099", "limit": "100", "with_member": "true"}


async def test_fetch_thread_member_resolves_guild_id_from_cached_thread() -> None:
    cache = mock.MagicMock()
    cached_thread = make_public_thread(THREAD_ID, "cached-thread", guild_id=GUILD_ID)
    cache.get_thread.return_value = cached_thread

    rest = RESTClientImpl(
        cache=cache,
        executor=None,
        http_settings=config_impl.HTTPSettings(),
        proxy_settings=config_impl.ProxySettings(),
        token="test-token",
        token_type="Bot",
        rest_url=None,
    )
    payload = {
        "id": str(THREAD_ID),
        "user_id": "222",
        "join_timestamp": "2025-01-01T00:00:00+00:00",
        "flags": 0,
        "member": {
            "user": {"id": "222", "username": "alice", "discriminator": "0", "global_name": "Alice", "avatar": None},
            "roles": [],
            "joined_at": "2024-06-01T00:00:00+00:00",
            "deaf": False,
            "mute": False,
            "flags": 0,
        },
    }
    with mock.patch.object(RESTClientImpl, "_request", new=mock.AsyncMock(return_value=payload)):
        tm = await rest.fetch_thread_member(THREAD_ID, 222, with_member=True)

    assert tm.member is not None
    assert tm.member.guild_id == snowflakes.Snowflake(GUILD_ID)
    cache.get_thread.assert_called_once_with(THREAD_ID)


# ---------------------------------------------------------------------------
# 4. CordMCPEngine Startup Failure Resource Cleanup & Partial Update Preservation
# ---------------------------------------------------------------------------


async def test_engine_start_closes_store_and_rest_app_on_startup_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    # Case A: GatewayBot.start raises -> MessageStore must be closed cleanly
    def _failing_bot_factory(self: CordMCPEngine, intents: Intents) -> Any:
        _ = intents
        fake_bot = mock.MagicMock()
        fake_bot.is_alive = False
        fake_bot.start = mock.AsyncMock(side_effect=RuntimeError("gateway boom"))
        fake_bot.close = mock.AsyncMock()
        return fake_bot

    monkeypatch.setattr(CordMCPEngine, "_create_gateway_bot", _failing_bot_factory)
    gw_cfg = CordMCPConfig(token="test-bot-token", mode="gateway", intents="unprivileged", db_path=":memory:")
    gw_engine = CordMCPEngine(gw_cfg)
    with pytest.raises(RuntimeError, match="gateway boom"):
        await gw_engine.start()
    assert gw_engine.store.is_open is False

    # Case B: RESTApp starts, then acquire raises -> both RESTApp and MessageStore close
    closed_rest_app = False

    class _FakeRESTApp:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def start(self) -> None:
            return None

        def acquire(self, *_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("acquire failed")

        async def close(self) -> None:
            nonlocal closed_rest_app
            closed_rest_app = True

    monkeypatch.setattr("cord_mcp.runtime.engine.RESTApp", _FakeRESTApp)
    rest_cfg = CordMCPConfig(token="test-bot-token", mode="rest", db_path=":memory:")
    rest_engine = CordMCPEngine(rest_cfg)
    with pytest.raises(RuntimeError, match="acquire failed"):
        await rest_engine.start()
    assert closed_rest_app is True
    assert rest_engine.store.is_open is False
    _ = RESTApp


async def test_engine_partial_message_update_preserves_existing_attachment_search_text(
    spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    cfg = CordMCPConfig(token="test-bot-token", mode="rest", db_path=":memory:")
    async with CordMCPEngine(cfg, rest_client=spec_rest_client) as engine:
        # msg_reply has attachment `report.txt` ("CI summary report") + embed ("Build Green")
        initial = message_to_stored(sample_entities["msg_reply"], guild_id_override=GUILD_ID)
        await engine.store.upsert_message(initial)

        # Simulate partial MESSAGE_UPDATE where embeds unfurled/changed, while attachments is UNSET
        partial_msg = PartialMessage(
            id=Snowflake(initial.message_id),
            channel_id=Snowflake(CH_TEXT_ID),
            guild_id=Snowflake(GUILD_ID),
            embeds=[Embed(title="Updated Embed Title", description="New body")],
            message_snapshots=[],
        )

        ev = mock.MagicMock(spec=MessageUpdateEvent)
        ev.message = partial_msg
        ev.message_id = Snowflake(initial.message_id)
        ev.channel_id = Snowflake(CH_TEXT_ID)

        await engine._on_message_update(ev)
        updated = await engine.store.get_message(initial.message_id)
        assert updated is not None
        assert "Updated Embed Title" in updated.extra_search_text
        assert "report.txt" in updated.extra_search_text
        assert "CI summary report" in updated.extra_search_text


# ---------------------------------------------------------------------------
# 5. Multi-Guild `allowed_guild_ids` Scoping (Stats, Status, Search, Backfill)
# ---------------------------------------------------------------------------


async def test_multi_guild_allowlist_scoping_across_status_stats_and_search(
    spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    e = sample_entities
    second_guild = make_gateway_guild(SECOND_ALLOWED_GUILD_ID, "Vanaheim")
    disallowed_guild = make_gateway_guild(OTHER_GUILD_ID, "Jotunheim")
    second_ch = make_text_channel(SECOND_ALLOWED_CH_ID, "vanaheim-chat", guild_id=SECOND_ALLOWED_GUILD_ID)

    cache = mock.create_autospec(Cache, instance=True)
    cache.get_guilds_view.return_value = {
        Snowflake(GUILD_ID): e["gateway_guild"],
        Snowflake(SECOND_ALLOWED_GUILD_ID): second_guild,
        Snowflake(OTHER_GUILD_ID): disallowed_guild,
    }
    cache.get_guild.side_effect = lambda g: {
        GUILD_ID: e["gateway_guild"],
        SECOND_ALLOWED_GUILD_ID: second_guild,
        OTHER_GUILD_ID: disallowed_guild,
    }.get(int(g))
    ch_map = {
        Snowflake(CH_TEXT_ID): e["text_channel"],
        Snowflake(SECOND_ALLOWED_CH_ID): second_ch,
        Snowflake(OTHER_GUILD_CH_ID): e["other_guild_channel"],
    }
    cache.get_guild_channels_view.return_value = ch_map
    cache.get_guild_channels_view_for_guild.side_effect = lambda g: {
        k: v for k, v in ch_map.items() if int(v.guild_id) == int(g)
    }
    cache.get_guild_channel.side_effect = lambda c: ch_map.get(Snowflake(int(c)))

    disallowed_thread = make_public_thread(
        THREAD_ID + 99, "secret-thread", guild_id=OTHER_GUILD_ID, parent_id=OTHER_GUILD_CH_ID
    )
    th_map = {Snowflake(THREAD_ID): e["public_thread"], Snowflake(THREAD_ID + 99): disallowed_thread}
    cache.get_threads_view.return_value = th_map
    cache.get_threads_view_for_guild.side_effect = lambda g: {
        k: v for k, v in th_map.items() if int(v.guild_id) == int(g)
    }
    cache.get_thread.side_effect = lambda t: th_map.get(Snowflake(int(t)))
    cache.get_users_view.return_value = {Snowflake(e["odin_user"].id): e["odin_user"]}
    cache.get_roles_view_for_guild.return_value = e["roles_map"]
    cache.get_members_view_for_guild.return_value = {}
    cache.get_member.return_value = e["bot_member"]

    disallowed_msg = make_message(
        MSG_ROOT_ID + 999, channel_id=OTHER_GUILD_CH_ID, guild_id=OTHER_GUILD_ID, content="secret frost giant plans"
    )
    cache.get_messages_view.return_value = {
        Snowflake(MSG_TARGET_ID): e["msg_target"],
        Snowflake(MSG_ROOT_ID + 999): disallowed_msg,
    }

    bot = mock.create_autospec(GatewayBot, instance=True)
    bot.cache = cache
    bot.rest = spec_rest_client
    bot.intents = Intents.ALL
    bot.is_alive = True
    bot.get_me.return_value = e["bot_user"]

    cfg = CordMCPConfig(
        token="test-bot-token",
        mode="gateway",
        db_path=":memory:",
        allowed_guild_ids=frozenset({GUILD_ID, SECOND_ALLOWED_GUILD_ID}),
    )
    async with CordMCPEngine(cfg, rest_client=spec_rest_client, gateway_bot=bot) as engine:
        # Seed messages in GUILD_ID AND disallowed OTHER_GUILD_ID (leave SECOND_ALLOWED_GUILD_ID empty!)
        await engine.store.upsert_guilds_meta(
            [
                GuildMeta(guild_id=GUILD_ID, name="Asgard"),
                GuildMeta(guild_id=SECOND_ALLOWED_GUILD_ID, name="Vanaheim"),
                GuildMeta(guild_id=OTHER_GUILD_ID, name="Jotunheim"),
            ]
        )
        await engine.store.upsert_channels_meta(
            [
                ChannelMeta(channel_id=CH_TEXT_ID, guild_id=GUILD_ID, name="general", channel_type=0),
                ChannelMeta(
                    channel_id=SECOND_ALLOWED_CH_ID,
                    guild_id=SECOND_ALLOWED_GUILD_ID,
                    name="vanaheim-chat",
                    channel_type=0,
                ),
                ChannelMeta(channel_id=OTHER_GUILD_CH_ID, guild_id=OTHER_GUILD_ID, name="frost-giants", channel_type=0),
            ]
        )
        await engine.store.upsert_messages(
            [
                StoredMessage(
                    message_id=5001,
                    channel_id=CH_TEXT_ID,
                    guild_id=GUILD_ID,
                    author_id=1,
                    author_name="odin",
                    content="shared token alpha",
                    created_at_ms=1_700_000_001_000,
                ),
                StoredMessage(
                    message_id=6001,
                    channel_id=OTHER_GUILD_CH_ID,
                    guild_id=OTHER_GUILD_ID,
                    author_id=2,
                    author_name="ymir",
                    content="shared token forbidden",
                    created_at_ms=1_700_000_002_000,
                ),
            ]
        )

        # Backfill mock for SECOND_ALLOWED_GUILD_ID when auto_backfill_if_empty triggers
        vanaheim_msg = make_message(
            7001, channel_id=SECOND_ALLOWED_CH_ID, guild_id=SECOND_ALLOWED_GUILD_ID, content="shared token vanaheim"
        )
        spec_rest_client.fetch_messages.side_effect = lambda ch, **_kw: InMemoryLazyIterator(
            [vanaheim_msg] if int(ch) == SECOND_ALLOWED_CH_ID else []
        )
        spec_rest_client.fetch_active_threads.return_value = []

        async with _open_mcp_session(engine) as client:
            status = await call_tool_json(client, "get_bot_status")
            assert status["cache"]["guilds"] == 2
            assert status["cache"]["channels"] == 2
            assert status["cache"]["threads"] == 1
            assert status["cache"]["messages"] == 1
            assert status["store"]["total_messages"] == 1
            assert status["store"]["total_guilds"] == 2

            stats_resp = await call_tool_json(client, "get_message_store_stats")
            assert stats_resp["stats"]["total_messages"] == 1
            # 2 allowed text channels + 1 allowed thread (disallowed guild channel & thread excluded)
            assert stats_resp["stats"]["total_channels"] == 3

            # Search with auto_backfill_if_empty=True must backfill empty SECOND_ALLOWED_GUILD_ID
            # while NEVER returning OTHER_GUILD_ID's message!
            search_resp = await call_tool_json(
                client, "search_messages", {"query": "shared token", "auto_backfill_if_empty": True}
            )
            hit_ids = {h["message"]["id"] for h in search_resp["hits"]}
            assert hit_ids == {"5001", "7001"}
            assert search_resp["total_matches"] == 2
            assert "auto_backfill" in search_resp


# ---------------------------------------------------------------------------
# 6. AutoMod Partial Trigger Merge & Event Type Forwarding + Edge-Case Checks
# ---------------------------------------------------------------------------


async def test_automod_partial_trigger_merge_and_event_type_forwarding(
    mcp_client: MCPTestClient, spec_rest_client: Any
) -> None:
    # Existing rule in conftest has keyword_filter=["free-nitro*"],
    # regex_patterns=[r"discord-gift\.\w+"], allow_list=["discord.com"]
    edited = await call_tool_json(
        mcp_client,
        "manage_automod_rule",
        {
            "guild_id": str(GUILD_ID),
            "action": "edit",
            "rule_id": str(AUTOMOD_RULE_ID),
            "allow_list": ["discord.com", "discord.gg"],
            "event_type": "member_update",
        },
    )
    assert edited["action"] == "edit"
    spec_rest_client.fetch_auto_mod_rule.assert_awaited_with(Snowflake(GUILD_ID), Snowflake(AUTOMOD_RULE_ID))
    edit_kw = spec_rest_client.edit_auto_mod_rule.await_args.kwargs
    assert edit_kw["event_type"] == AutoModEventType.MEMBER_UPDATE
    trig = edit_kw["trigger"]
    assert isinstance(trig, AutoModKeywordTriggerBuilder)
    assert list(trig.keyword_filter) == ["free-nitro*"]
    assert list(trig.regex_patterns) == [r"discord-gift\.\w+"]
    assert list(trig.allow_list) == ["discord.com", "discord.gg"]


async def test_webhook_guild_guard_reason_forwarding_afk_clear_and_v2_validations(
    spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    # 1. Converter V2 & Poll validations
    with pytest.raises(ValueError, match="between 1 and 3"):
        build_components(
            [
                {
                    "type": "section",
                    "components": [],
                    "accessory": {"type": "thumbnail", "url": "https://example.com/a.png"},
                }
            ]
        )
    with pytest.raises(ValueError, match="between 1 and 10 items"):
        build_components([{"type": "media_gallery", "items": [f"https://example.com/{i}.png" for i in range(11)]}])
    with pytest.raises(ValueError, match="attachment://"):
        build_components([{"type": "file", "file": "https://example.com/report.pdf"}])
    with pytest.raises(ValueError, match="768"):
        build_poll({"question": "Q?", "answers": ["A", "B"], "duration_hours": 800})
    with pytest.raises(ValueError, match="between 1 and 10 answers"):
        build_poll({"question": "Q?", "answers": [f"A{i}" for i in range(11)]})

    # 2. MCP tool edge cases under guild allowlist
    cfg = CordMCPConfig(
        token="test-bot-token",
        mode="rest",
        db_path=":memory:",
        allowed_guild_ids=frozenset({GUILD_ID}),
        default_allow_user_mentions=False,
    )
    async with CordMCPEngine(cfg, rest_client=spec_rest_client) as engine:
        # Seed a V2 message in store to test edit_message rejecting content on existing V2
        await engine.store.upsert_message(message_to_stored(sample_entities["msg_v2"], guild_id_override=GUILD_ID))
        # Seed a parent message in a DIFFERENT channel to test get_message_context channel guard
        await engine.store.upsert_message(
            StoredMessage(
                message_id=MSG_ROOT_ID,
                channel_id=CH_VOICE_ID,
                guild_id=GUILD_ID,
                author_id=1,
                author_name="odin",
                content="wrong channel parent",
                created_at_ms=1_700_000_000_000,
            )
        )

        async with _open_mcp_session(engine) as client:
            # edit_guild with afk_channel_id="none" passes afk_channel=None
            await call_tool_json(client, "edit_guild", {"guild_id": str(GUILD_ID), "afk_channel_id": "none"})
            assert spec_rest_client.edit_guild.await_args.kwargs["afk_channel"] is None

            # delete_message and manage_scheduled_event(delete) forward reason
            await call_tool_json(
                client,
                "delete_message",
                {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "reason": "duplicate post"},
            )
            assert spec_rest_client.delete_message.await_args.kwargs["reason"] == "duplicate post"

            await call_tool_json(
                client,
                "manage_scheduled_event",
                {
                    "guild_id": str(GUILD_ID),
                    "action": "delete",
                    "event_id": str(EVENT_ID),
                    "reason": "weather cancellation",
                },
            )
            assert spec_rest_client.delete_scheduled_event.await_args.kwargs["reason"] == "weather cancellation"

            # manage_webhook edit moving channel drops webhook_token so bot auth is used
            await call_tool_json(
                client,
                "manage_webhook",
                {
                    "action": "edit",
                    "webhook_id": str(WEBHOOK_ID),
                    "webhook_token": "wh_secret_token_123",
                    "channel_id": str(CH_TEXT_ID),
                },
            )
            assert spec_rest_client.edit_webhook.await_args.kwargs["token"] is msgspec.UNSET

            # execute_webhook indexes message, honors default_allow_user_mentions=False, sets V2 flag
            await call_tool_json(
                client,
                "execute_webhook",
                {
                    "webhook_id": str(WEBHOOK_ID),
                    "webhook_token": "wh_secret_token_123",
                    "thread_id": str(THREAD_ID),
                    "components": [
                        {"type": "container", "components": [{"type": "text_display", "content": "Indexed V2 webhook"}]}
                    ],
                },
            )
            ex_kw = spec_rest_client.execute_webhook.await_args.kwargs
            assert ex_kw["user_mentions"] is False
            assert bool(ex_kw["flags"] & MessageFlag.IS_COMPONENTS_V2)
            assert await engine.store.get_message(MSG_V2_ID) is not None

            # execute_webhook rejects webhook belonging to disallowed guild even when thread_id is allowed
            foreign_wh = mock.MagicMock()
            foreign_wh.guild_id = Snowflake(OTHER_GUILD_ID)
            spec_rest_client.fetch_webhook.return_value = foreign_wh
            res_wh_denied = await client.call_tool(
                "execute_webhook",
                {
                    "webhook_id": str(WEBHOOK_ID),
                    "webhook_token": "wh_secret_token_123",
                    "thread_id": str(THREAD_ID),
                    "content": "spoof",
                },
            )
            assert res_wh_denied.is_error is True

            # manage_soundboard(action="send") blocks disallowed source_guild_id
            res_sb_denied = await client.call_tool(
                "manage_soundboard",
                {
                    "action": "send",
                    "channel_id": str(CH_VOICE_ID),
                    "sound_id": str(SOUND_ID),
                    "source_guild_id": str(OTHER_GUILD_ID),
                },
            )
            assert res_sb_denied.is_error is True

            # edit_message rejects top-level content on existing V2 message in store
            res_v2_edit = await client.call_tool(
                "edit_message",
                {
                    "channel_id": str(CH_TEXT_ID),
                    "message_id": str(MSG_V2_ID),
                    "content": "illegal top-level content on V2 message",
                },
            )
            assert res_v2_edit.is_error is True

            # create_forum_post resolves numeric tag name ("2026") and Unicode digit ("²")
            numeric_tag_id = Snowflake(1_350_000_000_000_000_099)
            sup_tag_id = Snowflake(1_350_000_000_000_000_100)
            forum_with_numeric = msgspec.structs.replace(
                sample_entities["forum_channel"],
                available_tags=[
                    ForumTag(id=numeric_tag_id, name="2026", moderated=False, emoji=None),
                    ForumTag(id=sup_tag_id, name="²", moderated=False, emoji=None),
                ],
            )
            sample_entities["channels_by_id"][CH_FORUM_ID] = forum_with_numeric
            await call_tool_json(
                client,
                "create_forum_post",
                {
                    "channel_id": str(CH_FORUM_ID),
                    "title": "2026 Roadmap",
                    "content": "Planning post",
                    "tag_ids_or_names": ["2026", "²"],
                },
            )
            assert spec_rest_client.create_forum_post.await_args.kwargs["tags"] == [numeric_tag_id, sup_tag_id]
