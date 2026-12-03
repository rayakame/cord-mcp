"""MCP integration tests for catalog surface, 15 discovery tools, and 10 message read/search tools."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

import pytest
from multidict import CIMultiDict, CIMultiDictProxy

from cord_mcp.discord.errors import (
    ClientHTTPResponseError,
    ForbiddenError,
    NotFoundError,
    RateLimitTooLongError,
    UnauthorizedError,
)
from cord_mcp.discord.internal import routes
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.engine import CordMCPEngine
from tests.mcp.conftest import (
    BOT_ID,
    CAT_ID,
    CH_FORUM_ID,
    CH_LOCKED_ID,
    CH_NEWS_ID,
    CH_TEXT_ID,
    CH_VOICE_ID,
    DEFAULT_SOUND_ID,
    EMOJI_ID,
    GUILD_ID,
    MSG_POLL_ID,
    MSG_REPLY_ID,
    MSG_ROOT_ID,
    MSG_TARGET_ID,
    MSG_V2_ID,
    OWNER_ID,
    ROLE_BOT_ID,
    ROLE_EVERYONE_ID,
    ROLE_MOD_ID,
    SECOND_USER_ID,
    SOUND_ID,
    STICKER_ID,
    TAG_BUG_ID,
    THREAD_ID,
    USER_ID,
    InMemoryLazyIterator,
    MCPTestClient,
    call_tool_json,
    make_message,
    open_native_mcp_client,
)

EXPECTED_77_TOOLS: frozenset[str] = frozenset(
    {
        # Discovery (15)
        "get_bot_status",
        "list_guilds",
        "get_guild_overview",
        "get_channel_tree",
        "get_channel_details",
        "get_effective_permissions",
        "list_roles",
        "list_members",
        "get_member_info",
        "get_user_info",
        "list_presences",
        "list_voice_states",
        "list_emojis_and_stickers",
        "list_soundboard_sounds",
        "get_guild_widget",
        # Messages Read & Search (10)
        "get_message",
        "read_channel_messages",
        "get_message_context",
        "list_pinned_messages",
        "list_reaction_users",
        "get_poll_results",
        "search_messages",
        "backfill_channel_messages",
        "backfill_guild_messages",
        "get_message_store_stats",
        # Messages Write (13)
        "send_message",
        "forward_message",
        "edit_message",
        "delete_message",
        "bulk_delete_messages",
        "pin_message",
        "unpin_message",
        "add_reaction",
        "remove_reaction",
        "clear_reactions",
        "end_poll",
        "trigger_typing",
        "crosspost_message",
        # Channels & Threads (12)
        "create_channel",
        "edit_channel",
        "delete_channel",
        "reorder_channels",
        "set_channel_permission_overwrite",
        "delete_channel_permission_overwrite",
        "list_threads",
        "create_thread",
        "create_forum_post",
        "edit_thread",
        "list_thread_members",
        "manage_thread_membership",
        # Guild Admin (16)
        "edit_guild",
        "create_role",
        "edit_role",
        "delete_role",
        "update_member_roles",
        "manage_custom_emoji",
        "manage_guild_sticker",
        "manage_soundboard",
        "list_webhooks",
        "manage_webhook",
        "execute_webhook",
        "list_invites",
        "manage_invite",
        "list_scheduled_events",
        "manage_scheduled_event",
        "manage_stage_and_onboarding",
        # Moderation (11)
        "kick_member",
        "ban_member",
        "bulk_ban_members",
        "unban_user",
        "list_bans",
        "timeout_member",
        "edit_member_moderation",
        "prune_inactive_members",
        "read_audit_logs",
        "list_automod_rules",
        "manage_automod_rule",
    }
)


def _empty_headers() -> CIMultiDictProxy[str]:
    return CIMultiDictProxy(CIMultiDict())


# ---------------------------------------------------------------------------
# 1. MCP Surface Listing (Both `Client(server)` and `Client(server, mode="legacy")`)
# ---------------------------------------------------------------------------


async def test_mcp_surface_counts_and_names_over_jsonrpc_and_direct_client(engine: CordMCPEngine) -> None:
    assert len(EXPECTED_77_TOOLS) == 77
    server = create_mcp_server(config=engine.config, engine=engine, manage_lifecycle=False)

    for client_ctx in (
        open_native_mcp_client(server, mode="auto"),
        open_native_mcp_client(server, mode="legacy"),
    ):
        async with client_ctx as client:
            tools_res = await client.list_tools()
            tool_names = {t.name for t in tools_res.tools}
            assert len(tools_res.tools) == 77
            assert tool_names == EXPECTED_77_TOOLS

            resources_res = await client.list_resources()
            resource_uris = {str(r.uri) for r in resources_res.resources}
            assert len(resources_res.resources) == 2
            assert resource_uris == {"discord://status", "discord://guilds"}

            templates_res = await client.list_resource_templates()
            template_uris = {t.uri_template for t in templates_res.resource_templates}
            assert len(templates_res.resource_templates) == 4
            assert template_uris == {
                "discord://guilds/{guild_id}/overview",
                "discord://guilds/{guild_id}/channels",
                "discord://channels/{channel_id}/recent",
                "discord://channels/{channel_id}/pins",
            }

            prompts_res = await client.list_prompts()
            prompt_names = {p.name for p in prompts_res.prompts}
            assert len(prompts_res.prompts) == 5
            assert prompt_names == {
                "summarize_channel_activity",
                "investigate_moderation_incident",
                "audit_server_permissions",
                "search_server_knowledge",
                "draft_rich_announcement",
            }


# ---------------------------------------------------------------------------
# 2. All 15 Discovery Tools
# ---------------------------------------------------------------------------


async def test_discovery_bot_status_guilds_overview_and_channel_tree(mcp_client: MCPTestClient) -> None:
    # 1. get_bot_status
    status = await call_tool_json(mcp_client, "get_bot_status")
    assert status["mode"] == "rest"
    assert status["read_only"] is False
    assert status["bot_user"]["id"] == str(BOT_ID)
    assert status["bot_user"]["username"] == "cord-mcp-bot"
    assert status["store"]["total_messages"] == 0

    # 2. list_guilds
    guilds = await call_tool_json(mcp_client, "list_guilds")
    assert guilds["count"] == 1
    assert guilds["guilds"][0]["id"] == str(GUILD_ID)
    assert guilds["guilds"][0]["name"] == "Asgard"

    # 3. get_guild_overview
    overview = await call_tool_json(mcp_client, "get_guild_overview", {"guild_id": str(GUILD_ID)})
    assert overview["id"] == str(GUILD_ID)
    assert overview["owner_id"] == str(OWNER_ID)
    assert overview["roles_count"] == 3
    assert overview["channels_count"] == 8
    assert overview["emojis_count"] == 1
    assert overview["stickers_count"] == 1
    assert overview["vanity_url"] == "https://discord.gg/asgard"
    assert overview["boost_tier"] == 2
    assert overview["boost_count"] == 7

    # 4. get_channel_tree (with include_bot_permissions=True)
    tree = await call_tool_json(
        mcp_client,
        "get_channel_tree",
        {"guild_id": str(GUILD_ID), "include_active_threads": True, "include_bot_permissions": True},
    )
    assert tree["guild_id"] == str(GUILD_ID)
    assert tree["total_channels"] == 8
    assert tree["total_active_threads"] == 1
    assert len(tree["categories"]) == 1
    cat_node = tree["categories"][0]
    assert cat_node["id"] == str(CAT_ID)
    assert "bot_permissions" in cat_node

    children_by_id = {c["id"]: c for c in cat_node["channels"]}
    general_node = children_by_id[str(CH_TEXT_ID)]
    assert "VIEW_CHANNEL" in general_node["bot_permissions"]["allowed"]
    assert len(general_node["threads"]) == 1
    assert general_node["threads"][0]["id"] == str(THREAD_ID)
    assert "SEND_MESSAGES" in general_node["threads"][0]["bot_permissions"]["allowed"]

    locked_node = children_by_id[str(CH_LOCKED_ID)]
    assert "VIEW_CHANNEL" not in locked_node["bot_permissions"]["allowed"]


async def test_discovery_channel_details_permissions_roles_members_and_users(
    mcp_client: MCPTestClient, spec_rest_client: Any
) -> None:
    # 5. get_channel_details (text, forum with tags, news, thread)
    text_details = await call_tool_json(mcp_client, "get_channel_details", {"channel_id": str(CH_TEXT_ID)})
    assert text_details["id"] == str(CH_TEXT_ID)
    assert text_details["topic"] == "Main hall discussions"
    assert text_details["default_auto_archive_duration_minutes"] == 1440

    forum_details = await call_tool_json(mcp_client, "get_channel_details", {"channel_id": str(CH_FORUM_ID)})
    assert forum_details["type"] == "guild_forum"
    assert len(forum_details["available_tags"]) == 2
    assert forum_details["available_tags"][0]["id"] == str(TAG_BUG_ID)
    assert forum_details["available_tags"][0]["name"] == "Bug Report"

    news_details = await call_tool_json(mcp_client, "get_channel_details", {"channel_id": str(CH_NEWS_ID)})
    assert news_details["topic"] == "Official dispatches"

    # 6. get_effective_permissions (bot self, specific user, owner, locked channel)
    bot_guild_perms = await call_tool_json(mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID)})
    assert bot_guild_perms["is_bot_self"] is True
    assert bot_guild_perms["is_self"] is True
    explicit_self = await call_tool_json(
        mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID), "user_id": str(BOT_ID)}
    )
    assert explicit_self["is_self"] is True
    assert bot_guild_perms["user_id"] == str(BOT_ID)
    assert bot_guild_perms["scope"] == "guild"
    assert "MANAGE_CHANNELS" in bot_guild_perms["permissions"]["allowed"]

    locked_perms = await call_tool_json(
        mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID), "channel_id": str(CH_LOCKED_ID)}
    )
    assert locked_perms["scope"] == "channel"
    assert "VIEW_CHANNEL" not in locked_perms["permissions"]["allowed"]

    owner_perms = await call_tool_json(
        mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID), "user_id": str(OWNER_ID)}
    )
    assert owner_perms["permissions"]["is_administrator"] is True

    # 7. list_roles (sorted highest position -> lowest)
    roles = await call_tool_json(mcp_client, "list_roles", {"guild_id": str(GUILD_ID)})
    assert roles["count"] == 3
    assert [r["id"] for r in roles["roles"]] == [str(ROLE_BOT_ID), str(ROLE_MOD_ID), str(ROLE_EVERYONE_ID)]

    # 8. list_members (all, role_id filter, and prefix query)
    all_members = await call_tool_json(mcp_client, "list_members", {"guild_id": str(GUILD_ID), "limit": 10})
    assert all_members["count"] == 3

    mod_members = await call_tool_json(
        mcp_client, "list_members", {"guild_id": str(GUILD_ID), "role_id": str(ROLE_MOD_ID)}
    )
    assert mod_members["count"] == 1
    assert mod_members["members"][0]["id"] == str(USER_ID)

    queried_members = await call_tool_json(mcp_client, "list_members", {"guild_id": str(GUILD_ID), "query": "od"})
    assert queried_members["count"] == 1
    spec_rest_client.search_members.assert_awaited_once()

    # 9. get_member_info
    member_info = await call_tool_json(
        mcp_client, "get_member_info", {"guild_id": str(GUILD_ID), "user_id": str(USER_ID)}
    )
    assert member_info["id"] == str(USER_ID)
    assert member_info["role_names"] == ["Moderators"]
    assert "KICK_MEMBERS" in member_info["permissions"]["allowed"]

    # 10. get_user_info
    user_info = await call_tool_json(mcp_client, "get_user_info", {"user_id": str(SECOND_USER_ID)})
    assert user_info["id"] == str(SECOND_USER_ID)
    assert user_info["username"] == "thor"


async def test_effective_permissions_resolve_the_account_before_reporting_is_self(
    mcp_client: MCPTestClient, engine: CordMCPEngine, spec_rest_client: Any
) -> None:
    engine._me = None
    spec_rest_client.fetch_my_user.reset_mock()

    explicit_self = await call_tool_json(
        mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID), "user_id": str(BOT_ID)}
    )

    assert explicit_self["is_self"] is True
    assert explicit_self["is_bot_self"] is True
    spec_rest_client.fetch_my_user.assert_awaited_once()


async def test_effective_permissions_still_answer_when_the_account_cannot_be_resolved(
    mcp_client: MCPTestClient, engine: CordMCPEngine, spec_rest_client: Any
) -> None:
    engine._me = None
    spec_rest_client.fetch_my_user.side_effect = UnauthorizedError(
        "https://discord.com/api/v10/users/@me", {}, b"", "401: Unauthorized"
    )

    explicit_self = await call_tool_json(
        mcp_client, "get_effective_permissions", {"guild_id": str(GUILD_ID), "user_id": str(BOT_ID)}
    )

    assert explicit_self["is_self"] is False
    assert explicit_self["user_id"] == str(BOT_ID)


async def test_discovery_presences_voice_states_assets_soundboard_and_widget(
    mcp_client: MCPTestClient, gateway_engine: CordMCPEngine, spec_rest_client: Any
) -> None:
    # REST-only fallback notes for presences & voice states
    rest_presences = await call_tool_json(mcp_client, "list_presences", {"guild_id": str(GUILD_ID)})
    assert rest_presences["count"] == 0
    assert "Gateway mode" in rest_presences["note"]

    rest_vs = await call_tool_json(mcp_client, "list_voice_states", {"guild_id": str(GUILD_ID)})
    assert rest_vs["count"] == 0
    assert "Gateway events" in rest_vs["note"]

    # 11 & 12. Gateway-cached presences & voice states via open_native_mcp_client(gw_server)
    gw_server = create_mcp_server(config=gateway_engine.config, engine=gateway_engine, manage_lifecycle=False)
    async with open_native_mcp_client(gw_server) as gw_client:
        gw_presences = await call_tool_json(
            gw_client, "list_presences", {"guild_id": str(GUILD_ID), "status_filter": "online"}
        )
        assert gw_presences["count"] == 1
        assert gw_presences["presences_intent_active"] is True
        assert gw_presences["presences"][0]["user_id"] == str(USER_ID)
        assert gw_presences["presences"][0]["activities"][0]["name"] == "Monitoring Midgard"

        gw_idle = await call_tool_json(
            gw_client, "list_presences", {"guild_id": str(GUILD_ID), "status_filter": "idle"}
        )
        assert gw_idle["count"] == 0

        gw_vs = await call_tool_json(
            gw_client, "list_voice_states", {"guild_id": str(GUILD_ID), "channel_id": str(CH_VOICE_ID)}
        )
        assert gw_vs["count"] == 1
        assert gw_vs["voice_states"][0]["user_id"] == str(USER_ID)
        assert gw_vs["voice_states"][0]["channel_name"] == "mead-hall"
        assert gw_vs["voice_states"][0]["streaming"] is True

        gw_members = await call_tool_json(
            gw_client, "list_members", {"guild_id": str(GUILD_ID), "include_presences": True}
        )
        by_id = {m["id"]: m for m in gw_members["members"]}
        assert by_id[str(USER_ID)]["presence"]["status"] == "online"

    # 13. list_emojis_and_stickers
    assets = await call_tool_json(mcp_client, "list_emojis_and_stickers", {"guild_id": str(GUILD_ID)})
    assert assets["emojis_count"] == 1
    assert assets["emojis"][0]["id"] == str(EMOJI_ID)
    assert assets["stickers_count"] == 1
    assert assets["stickers"][0]["id"] == str(STICKER_ID)

    # 14. list_soundboard_sounds
    sounds = await call_tool_json(
        mcp_client, "list_soundboard_sounds", {"guild_id": str(GUILD_ID), "include_defaults": True}
    )
    assert sounds["guild_sounds_count"] == 1
    assert sounds["guild_sounds"][0]["id"] == str(SOUND_ID)
    assert sounds["default_sounds_count"] == 1
    assert sounds["default_sounds"][0]["id"] == str(DEFAULT_SOUND_ID)

    # 15. get_guild_widget (enabled, then disabled/forbidden graceful fallback)
    widget_ok = await call_tool_json(mcp_client, "get_guild_widget", {"guild_id": str(GUILD_ID)})
    assert widget_ok["settings"]["enabled"] is True
    assert widget_ok["widget"]["presence_count"] == 7

    spec_rest_client.fetch_widget_settings.side_effect = ForbiddenError(
        url="https://discord.com/api/v10/guilds/widget",
        headers=_empty_headers(),
        raw_body=b"",
        message="Missing Permissions",
        code=50013,
    )
    spec_rest_client.fetch_widget.side_effect = ForbiddenError(
        url="https://discord.com/api/v10/guilds/widget.json",
        headers=_empty_headers(),
        raw_body=b"",
        message="Widget Disabled",
        code=50004,
    )
    widget_disabled = await call_tool_json(mcp_client, "get_guild_widget", {"guild_id": str(GUILD_ID)})
    assert widget_disabled["settings"] is None
    assert widget_disabled["widget"] is None
    assert "MANAGE_GUILD" in widget_disabled["settings_note"]
    assert "disabled" in widget_disabled["widget_note"].lower()


# ---------------------------------------------------------------------------
# 3. All 10 Message Read & Search Tools
# ---------------------------------------------------------------------------


async def test_messages_get_read_context_pins_reactions_and_polls(
    mcp_client: MCPTestClient, spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    # 1. get_message (REST fetch -> indexed -> prefer_store=True hits SQLite without REST)
    fetched = await call_tool_json(
        mcp_client, "get_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_V2_ID)}
    )
    assert fetched["id"] == str(MSG_V2_ID)
    assert fetched["components"][0]["type"] == "container"
    assert spec_rest_client.fetch_message.await_count == 1

    from_store = await call_tool_json(
        mcp_client, "get_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_V2_ID), "prefer_store": True}
    )
    assert from_store["id"] == str(MSG_V2_ID)
    assert spec_rest_client.fetch_message.await_count == 1

    # 2. read_channel_messages (chronological oldest -> newest + cursor)
    history = await call_tool_json(mcp_client, "read_channel_messages", {"channel_id": str(CH_TEXT_ID), "limit": 10})
    assert history["count"] == 3
    assert [m["id"] for m in history["messages"]] == [str(MSG_ROOT_ID), str(MSG_REPLY_ID), str(MSG_TARGET_ID)]

    before_page = await call_tool_json(
        mcp_client, "read_channel_messages", {"channel_id": str(CH_TEXT_ID), "before_message_id": str(MSG_TARGET_ID)}
    )
    assert [m["id"] for m in before_page["messages"]] == [str(MSG_ROOT_ID), str(MSG_REPLY_ID)]

    # 3. get_message_context (walks 2-hop reply chain: MSG_ROOT_ID -> MSG_REPLY_ID -> MSG_TARGET_ID)
    ctx = await call_tool_json(
        mcp_client,
        "get_message_context",
        {
            "channel_id": str(CH_TEXT_ID),
            "message_id": str(MSG_TARGET_ID),
            "window_size": 10,
            "resolve_reply_chain_depth": 5,
        },
    )
    assert ctx["target_message_id"] == str(MSG_TARGET_ID)
    assert ctx["reply_chain_count"] == 2
    assert [m["id"] for m in ctx["reply_chain"]] == [str(MSG_ROOT_ID), str(MSG_REPLY_ID)]
    assert ctx["unresolved_reply_to_id"] is None

    # Test unresolved reply ancestor when parent was deleted (404)
    orphan_id = MSG_TARGET_ID + 900
    missing_parent_id = MSG_TARGET_ID + 899
    orphan_msg = make_message(orphan_id, content="Replying to a deleted parent", reply_to_id=missing_parent_id)
    sample_entities["messages_by_id"][orphan_id] = orphan_msg

    async def _fetch_with_missing_parent(_ch: Any, mid: Any) -> Any:
        int_mid = int(mid)
        if int_mid == missing_parent_id:
            raise NotFoundError(
                url="https://discord.com/api/v10/channels/messages",
                headers=_empty_headers(),
                raw_body=b"",
                message="Unknown Message",
                code=10008,
            )
        return sample_entities["messages_by_id"][int_mid]

    spec_rest_client.fetch_message.side_effect = _fetch_with_missing_parent
    spec_rest_client.fetch_messages.side_effect = lambda *_a, **_kw: InMemoryLazyIterator([orphan_msg])
    ctx_unresolved = await call_tool_json(
        mcp_client, "get_message_context", {"channel_id": str(CH_TEXT_ID), "message_id": str(orphan_id)}
    )
    assert ctx_unresolved["unresolved_reply_to_id"] == str(missing_parent_id)

    # 4. list_pinned_messages
    pins = await call_tool_json(
        mcp_client,
        "list_pinned_messages",
        {"channel_id": str(CH_TEXT_ID), "limit": 10, "before_iso": "2025-12-01T00:00:00Z"},
    )
    assert pins["count"] == 1
    assert pins["pins"][0]["message"]["id"] == str(MSG_REPLY_ID)
    assert pins["pins"][0]["message"]["pinned"] is True

    # 5. list_reaction_users (Unicode & custom emoji)
    react_uni = await call_tool_json(
        mcp_client,
        "list_reaction_users",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_REPLY_ID), "emoji": "🔥"},
    )
    assert react_uni["emoji"] == "🔥"
    assert react_uni["count"] == 2

    react_custom = await call_tool_json(
        mcp_client,
        "list_reaction_users",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_REPLY_ID), "emoji": f"<:raven:{EMOJI_ID}>"},
    )
    assert react_custom["emoji"] == f"raven:{EMOJI_ID}"
    assert react_custom["count"] == 2

    # 6. get_poll_results
    sample_entities["messages_by_id"][MSG_POLL_ID] = sample_entities["msg_poll"]
    spec_rest_client.fetch_message.side_effect = lambda _c, m: sample_entities["messages_by_id"][int(m)]
    poll_res = await call_tool_json(
        mcp_client,
        "get_poll_results",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID), "include_voters": True},
    )
    assert poll_res["question"] == "Which transport should be default?"
    assert poll_res["total_votes"] == 3
    assert len(poll_res["answers"]) == 2
    assert poll_res["answers"][0]["text"] == "stdio"
    assert poll_res["answers"][0]["voters_fetched_count"] == 1


async def test_search_messages_bm25_filters_auto_backfill_and_store_stats(
    mcp_client: MCPTestClient, engine: CordMCPEngine, spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    # Store starts completely empty
    initial_stats = await call_tool_json(mcp_client, "get_message_store_stats")
    assert initial_stats["stats"]["total_messages"] == 0

    # 7. search_messages with auto_backfill_if_empty=True triggers automatic channel backfill!
    auto_res = await call_tool_json(
        mcp_client,
        "search_messages",
        {
            "query": "Raft",
            "channel_ids": [str(CH_TEXT_ID)],
            "auto_backfill_if_empty": True,
            "auto_backfill_max_messages": 50,
        },
    )
    assert "auto_backfill" in auto_res
    assert auto_res["auto_backfill"]["scope"] == "channels"
    assert auto_res["total_matches"] == 2
    hit_ids = [h["message"]["id"] for h in auto_res["hits"]]
    assert set(hit_ids) == {str(MSG_REPLY_ID), str(MSG_TARGET_ID)}
    assert all(h["score"] is not None for h in auto_res["hits"])

    # Structured filter search: has_embeds + has_attachments + has_links + is_pinned
    filtered = await call_tool_json(
        mcp_client,
        "search_messages",
        {
            "query": "Build Green",
            "guild_id": str(GUILD_ID),
            "has_embeds": True,
            "has_attachments": True,
            "has_links": True,
            "is_pinned": True,
            "author_ids": [str(SECOND_USER_ID)],
            "include_bots": False,
        },
    )
    assert filtered["total_matches"] == 1
    assert filtered["hits"][0]["message"]["id"] == str(MSG_REPLY_ID)

    # 8. backfill_channel_messages (incremental, backward, full)
    older_id = MSG_ROOT_ID - 10
    older_msg = make_message(older_id, content="Ancient rune inscription from Asgard genesis")

    def _paginated_messages(
        _ch: Any, *, before: Any = None, after: Any = None, around: Any = None
    ) -> InMemoryLazyIterator[Any]:
        _ = around
        if before is not None and repr(before) not in ("UNDEFINED", "UNSET") and int(before) <= MSG_ROOT_ID:
            return InMemoryLazyIterator([older_msg])
        if after is not None and repr(after) not in ("UNDEFINED", "UNSET"):
            return InMemoryLazyIterator([])
        return InMemoryLazyIterator(
            [sample_entities["msg_target"], sample_entities["msg_reply"], sample_entities["msg_root"]]
        )

    spec_rest_client.fetch_messages.side_effect = _paginated_messages
    bf_backward = await call_tool_json(
        mcp_client, "backfill_channel_messages", {"channel_id": str(CH_TEXT_ID), "max_messages": 50, "mode": "backward"}
    )
    assert bf_backward["fetched_count"] == 1
    assert bf_backward["oldest_message_id"] == str(older_id)
    assert bf_backward["fully_backfilled"] is True
    assert bf_backward["total_indexed_in_channel"] == 4

    # 9. backfill_guild_messages (skips CH_LOCKED_ID due to missing VIEW_CHANNEL permission)
    bf_guild = await call_tool_json(
        mcp_client,
        "backfill_guild_messages",
        {
            "guild_id": str(GUILD_ID),
            "max_messages_per_channel": 20,
            "include_active_threads": True,
            "mode": "incremental",
        },
    )
    assert bf_guild["guild_id"] == str(GUILD_ID)
    assert bf_guild["backfilled_channels_count"] >= 4
    skipped_ids = {s["channel_id"]: s["reason"] for s in bf_guild["skipped_channels"]}
    assert skipped_ids[str(CH_LOCKED_ID)] == "missing_permissions"

    # 10. get_message_store_stats
    final_stats = await call_tool_json(mcp_client, "get_message_store_stats", {"guild_id": str(GUILD_ID)})
    assert final_stats["guild_id"] == str(GUILD_ID)
    assert final_stats["stats"]["total_messages"] >= 4
    assert final_stats["synced_channels_count"] >= 4
    ch_stats_by_id = {c["channel_id"]: c for c in final_stats["channels"]}
    assert ch_stats_by_id[str(CH_TEXT_ID)]["fully_backfilled"] is True
    assert ch_stats_by_id[str(CH_TEXT_ID)]["channel_name"] == "general"
    assert engine.store.is_open


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            RateLimitTooLongError(
                route=routes.GET_CHANNEL_MESSAGE.compile(channel=CH_TEXT_ID, message=999),
                is_global=False,
                retry_after=620.0,
                max_retry_after=300.0,
                reset_at=0.0,
                limit=None,
                period=None,
            ),
            "Discord's rate limits would delay this request by 620s in total, more than the 300s",
        ),
        (
            ClientHTTPResponseError(
                "https://discord.com/api/v10/channels/1/messages/999",
                HTTPStatus.TOO_MANY_REQUESTS,
                CIMultiDictProxy(CIMultiDict({"Retry-After": "12"})),
                b"",
            ),
            "Discord 429 Too Many Requests",
        ),
    ],
)
async def test_rate_limit_errors_are_explained(
    mcp_client: MCPTestClient, spec_rest_client: Any, error: Exception, expected: str
) -> None:
    spec_rest_client.fetch_message.side_effect = error

    result = await mcp_client.call_tool("get_message", {"channel_id": str(CH_TEXT_ID), "message_id": "999"})

    assert result.is_error is True
    text = result.content[0].text
    assert expected in text
    assert "rate limit" in text.lower()
