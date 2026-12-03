"""MCP integration tests for all 13 `messages_write` tools and all 12 `channels_threads` tools."""

from __future__ import annotations

import contextlib
from typing import Any
from unittest.mock import AsyncMock

import pytest

from cord_mcp.discord.channels import ChannelFlag, PermissionOverwriteType
from cord_mcp.discord.emojis import CustomEmoji
from cord_mcp.discord.errors import ForbiddenError, RateLimitTooLongError
from cord_mcp.discord.files import Bytes
from cord_mcp.discord.impl import config as config_impl
from cord_mcp.discord.impl.rest import RESTClientImpl
from cord_mcp.discord.internal import routes
from cord_mcp.discord.messages import MessageFlag
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.runtime.converters import message_to_stored
from cord_mcp.runtime.engine import CordMCPEngine
from cord_mcp.store.models import SearchQuery
from tests.mcp.conftest import (
    ARCHIVED_PRIV_THREAD_ID,
    ARCHIVED_PUB_THREAD_ID,
    BOT_ID,
    CAT_ID,
    CH_FORUM_ID,
    CH_NEWS_ID,
    CH_TEXT_ID,
    EMOJI_ID,
    FORUM_POST_THREAD_ID,
    GUILD_ID,
    MSG_FORWARD_ID,
    MSG_POLL_ID,
    MSG_REPLY_ID,
    MSG_ROOT_ID,
    MSG_TARGET_ID,
    MSG_V2_ID,
    ROLE_MOD_ID,
    TAG_BUG_ID,
    TAG_FEATURE_ID,
    THREAD_ID,
    USER_ID,
    MCPTestClient,
    call_tool_json,
    make_message,
    make_public_thread,
    make_user,
)

# ---------------------------------------------------------------------------
# 1. All 13 `messages_write` Tools
# ---------------------------------------------------------------------------


async def test_send_message_safe_mentions_components_v2_poll_and_attachments(
    mcp_client: MCPTestClient, spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    # 1a. Default safe mentions block @everyone/@here and @role pings
    sent = await call_tool_json(
        mcp_client,
        "send_message",
        {
            "channel_id": str(CH_TEXT_ID),
            "content": f"Hello @everyone and <@&{ROLE_MOD_ID}>!",
            "reply_to_message_id": str(MSG_ROOT_ID),
        },
    )
    assert sent["id"] == str(MSG_TARGET_ID)
    kw = spec_rest_client.create_message.await_args.kwargs
    assert kw["mentions_everyone"] is False
    assert kw["role_mentions"] is False
    assert kw["user_mentions"] is True
    assert kw["mentions_reply"] is True
    assert kw["reply"] == Snowflake(MSG_ROOT_ID)

    # Explicit opt-in for @everyone and specific role IDs
    await call_tool_json(
        mcp_client,
        "send_message",
        {
            "channel_id": str(CH_TEXT_ID),
            "content": "Maintenance alert",
            "allow_everyone": True,
            "allow_role_mentions": [str(ROLE_MOD_ID)],
            "allow_user_mentions": [str(USER_ID)],
            "silent": True,
        },
    )
    kw_opt_in = spec_rest_client.create_message.await_args.kwargs
    assert kw_opt_in["mentions_everyone"] is True
    assert kw_opt_in["role_mentions"] == [Snowflake(ROLE_MOD_ID)]
    assert kw_opt_in["user_mentions"] == [Snowflake(USER_ID)]
    assert kw_opt_in["flags"] == MessageFlag.SUPPRESS_NOTIFICATIONS

    # 1b. Components V2: container + section + text_display sets IS_COMPONENTS_V2
    spec_rest_client.create_message.return_value = sample_entities["msg_v2"]
    v2_payload = [
        {
            "type": "container",
            "accent_color": "#5865F2",
            "components": [
                {
                    "type": "section",
                    "components": [{"type": "text_display", "content": "### Deployment Complete\nAll shards healthy."}],
                    "accessory": {
                        "type": "thumbnail",
                        "url": "https://cdn.discordapp.com/icons/1/badge.png",
                        "description": "Status badge",
                    },
                },
                {"type": "separator", "divider": True, "spacing": "small"},
                {"type": "text_display", "content": "Footer note"},
            ],
        }
    ]
    v2_sent = await call_tool_json(
        mcp_client, "send_message", {"channel_id": str(CH_TEXT_ID), "components": v2_payload}
    )
    assert v2_sent["id"] == str(MSG_V2_ID)
    v2_kw = spec_rest_client.create_message.await_args.kwargs
    assert bool(v2_kw["flags"] & MessageFlag.IS_COMPONENTS_V2)
    assert len(v2_kw["components"]) == 1

    # Passing top-level `content` alongside Components V2 is rejected cleanly
    bad_v2 = await mcp_client.call_tool(
        "send_message", {"channel_id": str(CH_TEXT_ID), "content": "Forbidden top-level text", "components": v2_payload}
    )
    assert bad_v2.is_error is True
    assert "Components V2" in bad_v2.content[0].text  # type: ignore[union-attr]

    # 1c. Poll + inline text attachment
    spec_rest_client.create_message.return_value = sample_entities["msg_poll"]
    poll_sent = await call_tool_json(
        mcp_client,
        "send_message",
        {
            "channel_id": str(CH_TEXT_ID),
            "poll": {
                "question": "Ship v0.2.0 on Friday?",
                "answers": [{"text": "Yes", "emoji": "🚀"}, {"text": "Wait until Monday", "emoji": "⏳"}],
                "duration_hours": 24,
                "allow_multiselect": False,
            },
            "attachments": [
                {"content_text": "Release checklist:\n- Run pytest\n- Tag v0.2.0\n", "filename": "checklist.md"}
            ],
        },
    )
    assert poll_sent["id"] == str(MSG_POLL_ID)
    poll_kw = spec_rest_client.create_message.await_args.kwargs
    assert poll_kw["poll"] is not None
    assert len(poll_kw["attachments"]) == 1
    assert isinstance(poll_kw["attachments"][0], Bytes)
    assert poll_kw["attachments"][0].filename == "checklist.md"


async def test_forward_edit_delete_bulk_delete_pins_reactions_poll_typing_crosspost(
    mcp_client: MCPTestClient, engine: CordMCPEngine, spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    # 2. forward_message
    fwd = await call_tool_json(
        mcp_client,
        "forward_message",
        {
            "source_channel_id": str(CH_TEXT_ID),
            "message_id": str(MSG_ROOT_ID),
            "target_channel_id": str(CH_NEWS_ID),
            "silent": True,
        },
    )
    assert fwd["id"] == str(MSG_FORWARD_ID)
    assert fwd["is_forwarded"] is True
    spec_rest_client.forward_message.assert_awaited_once_with(
        Snowflake(CH_NEWS_ID),
        Snowflake(MSG_ROOT_ID),
        channel_from=Snowflake(CH_TEXT_ID),
        flags=MessageFlag.SUPPRESS_NOTIFICATIONS,
    )

    # 3. edit_message (with is_components_v2=True preserving MessageFlag.IS_COMPONENTS_V2)
    spec_rest_client.edit_message.return_value = sample_entities["msg_v2"]
    edited_v2 = await call_tool_json(
        mcp_client,
        "edit_message",
        {
            "channel_id": str(CH_TEXT_ID),
            "message_id": str(MSG_V2_ID),
            "components": [
                {"type": "container", "components": [{"type": "text_display", "content": "Updated V2 body"}]}
            ],
            "is_components_v2": True,
        },
    )
    assert edited_v2["id"] == str(MSG_V2_ID)
    edit_kw = spec_rest_client.edit_message.await_args.kwargs
    assert bool(edit_kw["flags"] & MessageFlag.IS_COMPONENTS_V2)
    assert edit_kw["mentions_everyone"] is False
    assert edit_kw["role_mentions"] is False

    # Pre-populate SQLite FTS5 store with 3 messages to verify delete/bulk_delete/pin/unpin/reactions
    m1 = make_message(MSG_ROOT_ID, content="unique_delete_token_alpha")
    m2 = make_message(MSG_REPLY_ID, content="unique_bulk_token_beta")
    m3 = make_message(
        MSG_TARGET_ID, content="unique_bulk_token_gamma", reactions=sample_entities["msg_reply"].reactions
    )
    await engine.store.upsert_messages([message_to_stored(m) for m in (m1, m2, m3)])
    assert (await engine.store.search(SearchQuery(query="unique_delete_token_alpha"))).total_matches == 1

    # 4. delete_message -> removes from Discord AND purges from SQLite FTS5
    del_res = await call_tool_json(
        mcp_client, "delete_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_ROOT_ID)}
    )
    assert del_res["deleted"] is True
    assert del_res["removed_from_store"] is True
    assert await engine.store.get_message(MSG_ROOT_ID) is None
    assert (await engine.store.search(SearchQuery(query="unique_delete_token_alpha"))).total_matches == 0

    # 6 & 7. pin_message & unpin_message -> updates SQLite store `is_pinned`
    pin_res = await call_tool_json(
        mcp_client,
        "pin_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "reason": "Important"},
    )
    assert pin_res["pinned"] is True
    assert pin_res["updated_in_store"] is True
    stored_after_pin = await engine.store.get_message(MSG_TARGET_ID)
    assert stored_after_pin is not None and stored_after_pin.is_pinned is True

    unpin_res = await call_tool_json(
        mcp_client, "unpin_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID)}
    )
    assert unpin_res["pinned"] is False
    assert unpin_res["updated_in_store"] is True
    stored_after_unpin = await engine.store.get_message(MSG_TARGET_ID)
    assert stored_after_unpin is not None and stored_after_unpin.is_pinned is False

    # 8. add_reaction (Unicode & custom emoji)
    add_uni = await call_tool_json(
        mcp_client, "add_reaction", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "emoji": "👍"}
    )
    assert add_uni["reacted"] is True
    assert add_uni["emoji"] == "👍"

    add_custom = await call_tool_json(
        mcp_client,
        "add_reaction",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "emoji": f"<:raven:{EMOJI_ID}>"},
    )
    assert add_custom["reacted"] is True
    assert add_custom["emoji"] == f"raven:{EMOJI_ID}"
    last_emoji_arg = spec_rest_client.add_reaction.await_args.args[2]
    assert isinstance(last_emoji_arg, CustomEmoji)
    assert int(last_emoji_arg.id) == EMOJI_ID

    # 9. remove_reaction (self `@me` and explicit `user_id`)
    rem_me = await call_tool_json(
        mcp_client, "remove_reaction", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "emoji": "👍"}
    )
    assert rem_me["user_id"] == "@me"
    spec_rest_client.delete_my_reaction.assert_awaited_once()

    rem_user = await call_tool_json(
        mcp_client,
        "remove_reaction",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "emoji": "👍", "user_id": str(USER_ID)},
    )
    assert rem_user["user_id"] == str(USER_ID)
    spec_rest_client.delete_reaction.assert_awaited_once()

    # 10. clear_reactions (single emoji & all)
    clr_single = await call_tool_json(
        mcp_client, "clear_reactions", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "emoji": "🔥"}
    )
    assert clr_single["cleared"] is True
    assert clr_single["emoji"] == "🔥"
    spec_rest_client.delete_all_reactions_for_emoji.assert_awaited_once()

    clr_all = await call_tool_json(
        mcp_client, "clear_reactions", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID)}
    )
    assert clr_all["cleared"] is True
    assert clr_all["emoji"] is None
    spec_rest_client.delete_all_reactions.assert_awaited_once()
    stored_cleared = await engine.store.get_message(MSG_TARGET_ID)
    assert stored_cleared is not None and stored_cleared.reactions == []

    # 11. end_poll
    ended_poll = await call_tool_json(
        mcp_client, "end_poll", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID)}
    )
    assert ended_poll["id"] == str(MSG_POLL_ID)
    spec_rest_client.end_poll.assert_awaited_once_with(Snowflake(CH_TEXT_ID), Snowflake(MSG_POLL_ID))

    # 12. trigger_typing (awaits real `TypingIndicator`)
    typing_res = await call_tool_json(mcp_client, "trigger_typing", {"channel_id": str(CH_TEXT_ID)})
    assert typing_res["typing_triggered"] is True
    spec_rest_client.trigger_typing.assert_called_once_with(Snowflake(CH_TEXT_ID))
    assert spec_rest_client._mock_request_call.await_count >= 1

    # 13. crosspost_message
    crossposted = await call_tool_json(
        mcp_client, "crosspost_message", {"channel_id": str(CH_NEWS_ID), "message_id": str(MSG_TARGET_ID)}
    )
    assert crossposted["id"] == str(MSG_TARGET_ID)
    spec_rest_client.crosspost_message.assert_awaited_once_with(Snowflake(CH_NEWS_ID), Snowflake(MSG_TARGET_ID))

    # 5. bulk_delete_messages -> removes multiple messages from Discord AND SQLite FTS5
    bulk_res = await call_tool_json(
        mcp_client,
        "bulk_delete_messages",
        {"channel_id": str(CH_TEXT_ID), "message_ids": [str(MSG_REPLY_ID), str(MSG_TARGET_ID)], "reason": "Cleanup"},
    )
    assert bulk_res["deleted_count"] == 2
    assert bulk_res["removed_from_store_count"] == 2
    assert (await engine.store.search(SearchQuery(query="unique_bulk_token_beta"))).total_matches == 0
    assert (await engine.store.search(SearchQuery(query="unique_bulk_token_gamma"))).total_matches == 0


# ---------------------------------------------------------------------------
# 2. All 12 `channels_threads` Tools
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("token_type", "label"), [("user", "User tokens"), ("bearer", "OAuth2 bearer tokens")])
async def test_edit_message_user_token_rejects_foreign_author(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, token_type: str, label: str
) -> None:
    engine._token_type = token_type  # type: ignore[assignment]
    spec_rest_client.fetch_message.side_effect = AsyncMock(return_value=make_message(author=make_user()))

    result = await mcp_client.call_tool(
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "content": "nope"},
    )

    assert result.is_error is True
    assert f"{label} can only edit messages authored by the authenticated account" in result.content[0].text


@pytest.mark.parametrize(("token_type", "label"), [("user", "User tokens"), ("bearer", "OAuth2 bearer tokens")])
async def test_end_poll_names_the_token_type_for_foreign_polls(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, token_type: str, label: str
) -> None:
    engine._token_type = token_type  # type: ignore[assignment]
    spec_rest_client.fetch_message.side_effect = AsyncMock(return_value=make_message(author=make_user()))

    result = await mcp_client.call_tool("end_poll", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID)})

    assert result.is_error is True
    assert f"{label} can only end polls on messages authored by the authenticated account" in result.content[0].text


async def test_edit_message_user_token_allows_own_message(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    assert engine.me is not None
    assert engine.me.id == BOT_ID
    spec_rest_client.fetch_message.side_effect = AsyncMock(return_value=make_message(author=make_user(user_id=BOT_ID)))
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]

    result = await call_tool_json(
        mcp_client,
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "content": "mine"},
    )

    assert result["id"] == str(MSG_TARGET_ID)


@pytest.mark.parametrize("token_type", ["user", "bearer"])
async def test_edit_message_user_token_leaves_unreadable_authors_to_discord(
    mcp_client: MCPTestClient,
    spec_rest_client: Any,
    engine: CordMCPEngine,
    sample_entities: dict[str, Any],
    token_type: str,
) -> None:
    engine._token_type = token_type  # type: ignore[assignment]
    spec_rest_client.fetch_message.side_effect = ForbiddenError(
        url="https://discord.com/api/v10/channels/1/messages/2", headers={}, raw_body=b"", message="Missing Access"
    )
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]

    result = await call_tool_json(
        mcp_client,
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "content": "mine"},
    )

    assert result["id"] == str(MSG_TARGET_ID)
    spec_rest_client.edit_message.assert_awaited_once()


async def test_edit_message_user_token_defers_to_discord_when_the_author_lookup_is_rate_limited(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    spec_rest_client.fetch_message.side_effect = RateLimitTooLongError(
        route=routes.GET_CHANNEL_MESSAGE.compile(channel=CH_TEXT_ID, message=MSG_TARGET_ID),
        is_global=False,
        retry_after=1200.0,
        max_retry_after=900.0,
        reset_at=0.0,
        limit=None,
        period=None,
    )
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]

    result = await call_tool_json(
        mcp_client,
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "content": "mine"},
    )

    assert result["id"] == str(MSG_TARGET_ID)
    spec_rest_client.edit_message.assert_awaited_once()


async def test_edit_message_user_token_defers_to_discord_when_the_account_lookup_is_rate_limited(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    engine._me = None
    spec_rest_client.fetch_my_user.side_effect = RateLimitTooLongError(
        route=routes.GET_MY_USER.compile(),
        is_global=False,
        retry_after=1200.0,
        max_retry_after=900.0,
        reset_at=0.0,
        limit=None,
        period=None,
    )
    spec_rest_client.fetch_message.side_effect = AsyncMock(return_value=make_message(author=make_user()))
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]

    result = await call_tool_json(
        mcp_client,
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "content": "mine"},
    )

    assert result["id"] == str(MSG_TARGET_ID)
    spec_rest_client.edit_message.assert_awaited_once()


async def test_end_poll_user_token_leaves_unreadable_authors_to_discord(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    spec_rest_client.fetch_message.side_effect = ForbiddenError(
        url="https://discord.com/api/v10/channels/1/messages/2", headers={}, raw_body=b"", message="Missing Access"
    )
    spec_rest_client.end_poll.return_value = sample_entities["msg_poll"]

    own = await call_tool_json(mcp_client, "end_poll", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID)})

    assert own["id"] == str(MSG_POLL_ID)
    spec_rest_client.end_poll.assert_awaited_once()


async def test_end_poll_user_token_checks_author(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    spec_rest_client.fetch_message.side_effect = AsyncMock(return_value=make_message(author=make_user()))
    foreign = await mcp_client.call_tool("end_poll", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID)})
    assert foreign.is_error is True
    assert "authenticated account" in foreign.content[0].text

    spec_rest_client.fetch_message.side_effect = AsyncMock(
        return_value=make_message(message_id=MSG_POLL_ID, author=make_user(user_id=BOT_ID))
    )
    spec_rest_client.end_poll.return_value = sample_entities["msg_poll"]
    own = await call_tool_json(mcp_client, "end_poll", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_POLL_ID)})
    assert own["id"] == str(MSG_POLL_ID)


async def test_edit_message_user_token_allows_flag_only_foreign(
    mcp_client: MCPTestClient, spec_rest_client: Any, engine: CordMCPEngine, sample_entities: dict[str, Any]
) -> None:
    engine._token_type = "user"
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]

    result = await call_tool_json(
        mcp_client,
        "edit_message",
        {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), "suppress_embeds": True},
    )

    assert result["id"] == str(MSG_TARGET_ID)
    spec_rest_client.fetch_message.assert_not_called()
    spec_rest_client.edit_message.assert_awaited_once()
    assert "mentions_everyone" not in spec_rest_client.edit_message.await_args.kwargs


async def test_edit_message_passes_omit_allowed_mentions_only_for_flag_only_edits(
    mcp_client: MCPTestClient, spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    spec_rest_client.edit_message.return_value = sample_entities["msg_target"]
    target = {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID)}

    await call_tool_json(mcp_client, "edit_message", {**target, "content": "edited"})
    assert "omit_allowed_mentions" not in spec_rest_client.edit_message.await_args.kwargs

    await call_tool_json(mcp_client, "edit_message", {**target, "suppress_embeds": True})
    assert spec_rest_client.edit_message.await_args.kwargs["omit_allowed_mentions"] is True


class _CapturedRequest(Exception):
    pass


@pytest.mark.parametrize(
    ("arguments", "sends_allowed_mentions"),
    [({"suppress_embeds": True}, False), ({"content": "edited"}, True)],
    ids=["flags-only", "content"],
)
async def test_edit_message_bot_patch_body(
    mcp_client: MCPTestClient,
    spec_rest_client: Any,
    engine: CordMCPEngine,
    sample_entities: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, Any],
    sends_allowed_mentions: bool,
) -> None:
    assert engine.token_type == "bot"
    bodies: list[Any] = []

    async def _request(_self: RESTClientImpl, _route: Any, **kwargs: Any) -> Any:
        bodies.append(kwargs.get("json"))
        raise _CapturedRequest

    monkeypatch.setattr(RESTClientImpl, "_request", _request)
    real = RESTClientImpl(
        cache=None,
        executor=None,
        http_settings=config_impl.HTTPSettings(),
        proxy_settings=config_impl.ProxySettings(),
        token="a.b.c",
        token_type="Bot",
        rest_url=None,
    )

    async def _edit_through_the_real_client(*args: Any, **kwargs: Any) -> Any:
        with contextlib.suppress(_CapturedRequest):
            await real.edit_message(*args, **kwargs)
        return sample_entities["msg_target"]

    spec_rest_client.edit_message.side_effect = _edit_through_the_real_client

    await call_tool_json(
        mcp_client, "edit_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_TARGET_ID), **arguments}
    )

    (body,) = bodies
    assert ("allowed_mentions" in body) is sends_allowed_mentions
    if not sends_allowed_mentions:
        assert body == {"flags": int(MessageFlag.SUPPRESS_EMBEDS)}
    spec_rest_client.fetch_message.assert_not_called()


async def test_channels_crud_reorder_and_permission_overwrites(
    mcp_client: MCPTestClient, engine: CordMCPEngine, spec_rest_client: Any
) -> None:
    # 1. create_channel (text with permission_overwrites, voice, forum)
    created_text = await call_tool_json(
        mcp_client,
        "create_channel",
        {
            "guild_id": str(GUILD_ID),
            "name": "ops-war-room",
            "channel_type": "text",
            "category_id": str(CAT_ID),
            "topic": "Incident coordination",
            "default_auto_archive_duration": 1440,
            "permission_overwrites": [
                {
                    "id": str(ROLE_MOD_ID),
                    "target_type": "role",
                    "allow": ["VIEW_CHANNEL", "SEND_MESSAGES"],
                    "deny": ["MENTION_ROLES"],
                }
            ],
            "reason": "Incident response setup",
        },
    )
    assert created_text["id"] == str(CH_TEXT_ID)
    spec_rest_client.create_guild_text_channel.assert_awaited_once()

    created_voice = await call_tool_json(
        mcp_client,
        "create_channel",
        {
            "guild_id": str(GUILD_ID),
            "name": "bridge-voice",
            "channel_type": "voice",
            "bitrate": 64000,
            "user_limit": 25,
            "video_quality_mode": "full",
        },
    )
    assert created_voice["type"] == "guild_voice"
    spec_rest_client.create_guild_voice_channel.assert_awaited_once()

    for ctype in ("news", "stage", "category", "forum", "media"):
        await call_tool_json(
            mcp_client, "create_channel", {"guild_id": str(GUILD_ID), "name": f"sample-{ctype}", "channel_type": ctype}
        )
    spec_rest_client.create_guild_news_channel.assert_awaited_once()
    spec_rest_client.create_guild_stage_channel.assert_awaited_once()
    spec_rest_client.create_guild_category.assert_awaited_once()
    spec_rest_client.create_guild_forum_channel.assert_awaited_once()
    spec_rest_client.create_guild_media_channel.assert_awaited_once()

    # 2. edit_channel
    edited_ch = await call_tool_json(
        mcp_client,
        "edit_channel",
        {
            "channel_id": str(CH_TEXT_ID),
            "name": "general-chat",
            "topic": "Updated topic",
            "rate_limit_per_user": 5,
            "clear_category": True,
            "rtc_region": "auto",
            "available_tags": [{"name": "Bug Report", "emoji": "🐛"}],
        },
    )
    assert edited_ch["id"] == str(CH_TEXT_ID)
    edit_ch_kw = spec_rest_client.edit_channel.await_args.kwargs
    assert edit_ch_kw["parent_category"] is None
    assert edit_ch_kw["region"] is None
    assert len(edit_ch_kw["available_tags"]) == 1

    # 4. reorder_channels (uses real ChannelRepositioner!)
    reordered = await call_tool_json(
        mcp_client,
        "reorder_channels",
        {
            "guild_id": str(GUILD_ID),
            "positions": [
                {"channel_id": str(CH_TEXT_ID), "position": 0, "category_id": str(CAT_ID)},
                {"channel_id": str(CH_NEWS_ID), "position": 1, "lock_permissions": True},
            ],
            "reason": "Organize top channels",
        },
    )
    assert reordered["reordered"] is True
    assert reordered["updated_count"] == 2
    spec_rest_client.reposition_channels.assert_called_once()
    assert spec_rest_client._mock_request_call.await_count >= 1

    # 5. set_channel_permission_overwrite
    ow_set = await call_tool_json(
        mcp_client,
        "set_channel_permission_overwrite",
        {
            "channel_id": str(CH_TEXT_ID),
            "target_id": str(USER_ID),
            "target_type": "member",
            "allow": ["VIEW_CHANNEL", "SEND_MESSAGES"],
            "deny": ["MANAGE_MESSAGES"],
            "reason": "Grant guest access",
        },
    )
    assert ow_set["updated"] is True
    assert ow_set["target_type"] == "member"
    spec_rest_client.edit_permission_overwrite.assert_awaited_once()
    assert spec_rest_client.edit_permission_overwrite.await_args.kwargs["target_type"] == PermissionOverwriteType.MEMBER

    # 6. delete_channel_permission_overwrite
    ow_del = await call_tool_json(
        mcp_client,
        "delete_channel_permission_overwrite",
        {"channel_id": str(CH_TEXT_ID), "target_id": str(USER_ID), "reason": "Revoke guest access"},
    )
    assert ow_del["deleted"] is True
    spec_rest_client.delete_permission_overwrite.assert_awaited_once()

    # 3. delete_channel -> deletes channel AND purges its messages from SQLite store
    await engine.store.upsert_message(
        message_to_stored(make_message(MSG_ROOT_ID, channel_id=CH_TEXT_ID, content="purge_me_on_ch_del"))
    )
    del_ch = await call_tool_json(
        mcp_client, "delete_channel", {"channel_id": str(CH_TEXT_ID), "reason": "Retire channel"}
    )
    assert del_ch["deleted"] is True
    assert del_ch["purged_stored_messages"] == 1
    assert (await engine.store.search(SearchQuery(query="purge_me_on_ch_del"))).total_matches == 0


async def test_threads_forum_posts_tag_resolution_pin_toggle_and_membership(
    mcp_client: MCPTestClient, spec_rest_client: Any
) -> None:
    # 7. list_threads (active + public/private/joined archived)
    threads_res = await call_tool_json(
        mcp_client,
        "list_threads",
        {
            "channel_id": str(CH_TEXT_ID),
            "include_active": True,
            "include_public_archived": True,
            "include_private_archived": True,
            "include_joined_private_archived": True,
        },
    )
    assert threads_res["count"] == 3
    returned_tids = {t["id"] for t in threads_res["threads"]}
    assert returned_tids == {str(THREAD_ID), str(ARCHIVED_PUB_THREAD_ID), str(ARCHIVED_PRIV_THREAD_ID)}

    # 8. create_thread (standalone & from_message_id)
    standalone_th = await call_tool_json(
        mcp_client,
        "create_thread",
        {
            "channel_id": str(CH_TEXT_ID),
            "name": "design-rfc",
            "thread_type": "public",
            "auto_archive_duration_minutes": 1440,
        },
    )
    assert standalone_th["id"] == str(THREAD_ID)
    spec_rest_client.create_thread.assert_awaited_once()

    msg_th = await call_tool_json(
        mcp_client,
        "create_thread",
        {"channel_id": str(CH_TEXT_ID), "name": "bug-followup", "from_message_id": str(MSG_TARGET_ID)},
    )
    assert msg_th["id"] == str(THREAD_ID)
    spec_rest_client.create_message_thread.assert_awaited_once()

    # 9. create_forum_post resolving forum tag names case-insensitively ("bug report" -> TAG_BUG_ID)
    forum_post = await call_tool_json(
        mcp_client,
        "create_forum_post",
        {
            "channel_id": str(CH_FORUM_ID),
            "title": "Crash when Gateway reconnects",
            "tag_ids_or_names": ["  bUg RePoRt  ", str(TAG_FEATURE_ID)],
            "components": [
                {
                    "type": "container",
                    "components": [
                        {"type": "text_display", "content": "Steps to reproduce:\n1. Drop network\n2. Observe resume"}
                    ],
                }
            ],
        },
    )
    assert forum_post["id"] == str(FORUM_POST_THREAD_ID)
    fp_kw = spec_rest_client.create_forum_post.await_args.kwargs
    assert fp_kw["tags"] == [Snowflake(TAG_BUG_ID), Snowflake(TAG_FEATURE_ID)]
    assert bool(fp_kw["flags"] & MessageFlag.IS_COMPONENTS_V2)
    assert fp_kw["mentions_everyone"] is False
    assert fp_kw["role_mentions"] is False

    # 10. edit_thread toggling `pinned=True` sets ChannelFlag.PINNED
    pinned_thread_entity = make_public_thread(
        FORUM_POST_THREAD_ID,
        "Fix memory leak in worker",
        parent_id=CH_FORUM_ID,
        pinned=True,
        applied_tag_ids=(TAG_BUG_ID,),
    )
    spec_rest_client.edit_channel.return_value = pinned_thread_entity

    edited_thread = await call_tool_json(
        mcp_client,
        "edit_thread",
        {"thread_id": str(FORUM_POST_THREAD_ID), "pinned": True, "locked": False, "applied_tag_ids": [str(TAG_BUG_ID)]},
    )
    assert edited_thread["pinned"] is True
    et_kw = spec_rest_client.edit_channel.await_args.kwargs
    assert et_kw["flags"] == ChannelFlag.PINNED
    assert et_kw["applied_tags"] == [Snowflake(TAG_BUG_ID)]

    # 11. list_thread_members
    t_members = await call_tool_json(
        mcp_client, "list_thread_members", {"thread_id": str(THREAD_ID), "with_member_details": True}
    )
    assert t_members["count"] == 1
    assert t_members["members"][0]["user_id"] == str(USER_ID)
    assert t_members["members"][0]["member"]["username"] == "odin"

    # 12. manage_thread_membership (join, leave, add_user, remove_user)
    for action, extra in (
        ("join", {}),
        ("leave", {}),
        ("add_user", {"user_id": str(USER_ID)}),
        ("remove_user", {"user_id": str(USER_ID)}),
    ):
        mem_res = await call_tool_json(
            mcp_client, "manage_thread_membership", {"thread_id": str(THREAD_ID), "action": action, **extra}
        )
        assert mem_res["ok"] is True
        assert mem_res["action"] == action

    spec_rest_client.join_thread.assert_awaited_once_with(Snowflake(THREAD_ID))
    spec_rest_client.leave_thread.assert_awaited_once_with(Snowflake(THREAD_ID))
    spec_rest_client.add_thread_member.assert_awaited_once_with(Snowflake(THREAD_ID), Snowflake(USER_ID))
    spec_rest_client.remove_thread_member.assert_awaited_once_with(Snowflake(THREAD_ID), Snowflake(USER_ID))
