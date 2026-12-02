"""MCP integration tests for guild admin, moderation, resources, prompts, and security guardrails."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from multidict import CIMultiDict, CIMultiDictProxy

from cord_mcp.config import CordMCPConfig
from cord_mcp.discord.auto_mod import AutoModEventType
from cord_mcp.discord.errors import ForbiddenError, NotFoundError
from cord_mcp.discord.impl.special_endpoints import AutoModBlockMemberInteractionActionBuilder
from cord_mcp.discord.snowflakes import Snowflake
from cord_mcp.mcp.protocol import MCPError
from cord_mcp.mcp.server import create_mcp_server
from cord_mcp.runtime.converters import message_to_stored
from cord_mcp.runtime.engine import CordMCPEngine
from tests.mcp.conftest import (
    AUDIT_ENTRY_ID,
    AUTOMOD_RULE_ID,
    CH_STAGE_ID,
    CH_TEXT_ID,
    CH_VOICE_ID,
    EMOJI_ID,
    EVENT_ID,
    GUILD_ID,
    MSG_REPLY_ID,
    MSG_ROOT_ID,
    MSG_V2_ID,
    OTHER_GUILD_CH_ID,
    OTHER_GUILD_ID,
    ROLE_BOT_ID,
    ROLE_MOD_ID,
    SECOND_USER_ID,
    SOUND_ID,
    STAGE_INSTANCE_ID,
    STICKER_ID,
    USER_ID,
    WEBHOOK_ID,
    InMemoryLazyIterator,
    MCPTestClient,
    call_tool_json,
    make_message,
    open_native_mcp_client,
)

TINY_PNG_B64 = base64.b64encode(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR").decode("ascii")


def _empty_headers() -> CIMultiDictProxy[str]:
    return CIMultiDictProxy(CIMultiDict())


# ---------------------------------------------------------------------------
# 1. All 16 `guild_admin` Tools
# ---------------------------------------------------------------------------


async def test_guild_admin_settings_roles_and_assets(mcp_client: MCPTestClient, spec_rest_client: Any) -> None:
    # 1. edit_guild
    edited_guild = await call_tool_json(
        mcp_client,
        "edit_guild",
        {
            "guild_id": str(GUILD_ID),
            "name": "Asgard Prime",
            "description": "Updated realm description",
            "verification_level": "high",
            "default_message_notifications": "only_mentions",
            "explicit_content_filter": "all_members",
            "afk_channel_id": str(CH_VOICE_ID),
            "afk_timeout_seconds": 300,
            "system_channel_id": "none",
            "reason": "Security hardening",
        },
    )
    assert edited_guild["id"] == str(GUILD_ID)
    eg_kw = spec_rest_client.edit_guild.await_args.kwargs
    assert eg_kw["system_channel"] is None

    # 2. create_role
    created_role = await call_tool_json(
        mcp_client,
        "create_role",
        {
            "guild_id": str(GUILD_ID),
            "name": "Valkyries",
            "permissions": ["MANAGE_MESSAGES", "KICK_MEMBERS"],
            "color": "#57F287",
            "hoist": True,
            "mentionable": False,
            "reason": "Create staff role",
        },
    )
    assert created_role["id"] == str(ROLE_MOD_ID)
    spec_rest_client.create_role.assert_awaited_once()

    # 3. edit_role (with hierarchy position reorder)
    edited_role = await call_tool_json(
        mcp_client,
        "edit_role",
        {
            "guild_id": str(GUILD_ID),
            "role_id": str(ROLE_MOD_ID),
            "name": "Senior Moderators",
            "color": "#FEE75C",
            "position": 8,
            "reason": "Promote mod role",
        },
    )
    assert edited_role["id"] == str(ROLE_MOD_ID)
    assert edited_role["position"] == 8
    spec_rest_client.edit_role.assert_awaited_once()
    spec_rest_client.reposition_roles.assert_awaited_once_with(
        Snowflake(GUILD_ID), {8: Snowflake(ROLE_MOD_ID)}, reason="Promote mod role"
    )

    # 4. delete_role
    del_role = await call_tool_json(
        mcp_client, "delete_role", {"guild_id": str(GUILD_ID), "role_id": str(ROLE_MOD_ID), "reason": "Retire role"}
    )
    assert del_role["deleted"] is True
    spec_rest_client.delete_role.assert_awaited_once()

    # 5. update_member_roles (add + remove)
    updated_roles = await call_tool_json(
        mcp_client,
        "update_member_roles",
        {
            "guild_id": str(GUILD_ID),
            "user_id": str(USER_ID),
            "add_role_ids": [str(ROLE_BOT_ID)],
            "remove_role_ids": [str(ROLE_MOD_ID)],
            "reason": "Role rotation",
        },
    )
    assert updated_roles["added_role_ids"] == [str(ROLE_BOT_ID)]
    assert updated_roles["removed_role_ids"] == [str(ROLE_MOD_ID)]
    spec_rest_client.add_role_to_member.assert_awaited_once()
    spec_rest_client.remove_role_from_member.assert_awaited_once()

    # 6. manage_custom_emoji (create, edit, delete)
    em_create = await call_tool_json(
        mcp_client,
        "manage_custom_emoji",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "name": "raven",
            "image": {"content_base64": TINY_PNG_B64, "filename": "raven.png"},
            "role_ids": [str(ROLE_MOD_ID)],
        },
    )
    assert em_create["action"] == "create"
    assert em_create["emoji"]["id"] == str(EMOJI_ID)

    em_edit = await call_tool_json(
        mcp_client,
        "manage_custom_emoji",
        {"guild_id": str(GUILD_ID), "action": "edit", "emoji_id": str(EMOJI_ID), "name": "muninn"},
    )
    assert em_edit["action"] == "edit"

    em_del = await call_tool_json(
        mcp_client, "manage_custom_emoji", {"guild_id": str(GUILD_ID), "action": "delete", "emoji_id": str(EMOJI_ID)}
    )
    assert em_del["deleted"] is True

    # 7. manage_guild_sticker (create, edit, delete)
    st_create = await call_tool_json(
        mcp_client,
        "manage_guild_sticker",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "name": "cord_wave",
            "tag": "🐦",
            "description": "Greeting raven",
            "image": {"content_base64": TINY_PNG_B64, "filename": "wave.png"},
        },
    )
    assert st_create["action"] == "create"
    assert st_create["sticker"]["id"] == str(STICKER_ID)

    st_edit = await call_tool_json(
        mcp_client,
        "manage_guild_sticker",
        {
            "guild_id": str(GUILD_ID),
            "action": "edit",
            "sticker_id": str(STICKER_ID),
            "description": "Updated description",
        },
    )
    assert st_edit["action"] == "edit"

    st_del = await call_tool_json(
        mcp_client,
        "manage_guild_sticker",
        {"guild_id": str(GUILD_ID), "action": "delete", "sticker_id": str(STICKER_ID)},
    )
    assert st_del["deleted"] is True

    # 8. manage_soundboard (create, edit, send, delete)
    sb_create = await call_tool_json(
        mcp_client,
        "manage_soundboard",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "name": "horn_blast",
            "sound_file": {"content_base64": TINY_PNG_B64, "filename": "horn.ogg"},
            "volume": 0.75,
            "emoji": "📯",
        },
    )
    assert sb_create["action"] == "create"
    assert sb_create["sound"]["id"] == str(SOUND_ID)

    sb_edit = await call_tool_json(
        mcp_client,
        "manage_soundboard",
        {"guild_id": str(GUILD_ID), "action": "edit", "sound_id": str(SOUND_ID), "volume": 0.5},
    )
    assert sb_edit["action"] == "edit"

    sb_send = await call_tool_json(
        mcp_client,
        "manage_soundboard",
        {"action": "send", "channel_id": str(CH_VOICE_ID), "sound_id": str(SOUND_ID), "source_guild_id": str(GUILD_ID)},
    )
    assert sb_send["sent"] is True
    spec_rest_client.send_soundboard_sound.assert_awaited_once()

    sb_del = await call_tool_json(
        mcp_client, "manage_soundboard", {"guild_id": str(GUILD_ID), "action": "delete", "sound_id": str(SOUND_ID)}
    )
    assert sb_del["deleted"] is True


async def test_guild_admin_webhooks_invites_events_stage_and_onboarding(
    mcp_client: MCPTestClient, spec_rest_client: Any
) -> None:
    # 9. list_webhooks (channel & guild)
    ch_wh = await call_tool_json(mcp_client, "list_webhooks", {"channel_id": str(CH_TEXT_ID)})
    assert ch_wh["count"] == 1
    assert ch_wh["webhooks"][0]["id"] == str(WEBHOOK_ID)

    guild_wh = await call_tool_json(mcp_client, "list_webhooks", {"guild_id": str(GUILD_ID)})
    assert guild_wh["count"] == 1

    # 10. manage_webhook (get, create, edit, delete)
    wh_get = await call_tool_json(mcp_client, "manage_webhook", {"action": "get", "webhook_id": str(WEBHOOK_ID)})
    assert wh_get["webhook"]["name"] == "CI Alerts"

    wh_create = await call_tool_json(
        mcp_client, "manage_webhook", {"action": "create", "channel_id": str(CH_TEXT_ID), "name": "Deploy Hook"}
    )
    assert wh_create["action"] == "create"

    wh_edit = await call_tool_json(
        mcp_client, "manage_webhook", {"action": "edit", "webhook_id": str(WEBHOOK_ID), "name": "Updated Hook"}
    )
    assert wh_edit["action"] == "edit"

    wh_del = await call_tool_json(mcp_client, "manage_webhook", {"action": "delete", "webhook_id": str(WEBHOOK_ID)})
    assert wh_del["deleted"] is True

    # 11. execute_webhook with Components V2 & safe mentions
    wh_msg = await call_tool_json(
        mcp_client,
        "execute_webhook",
        {
            "webhook_id": str(WEBHOOK_ID),
            "webhook_token": "wh_secret_token_123",
            "username": "Release Bot",
            "components": [
                {
                    "type": "container",
                    "accent_color": "#57F287",
                    "components": [{"type": "text_display", "content": "Webhook V2 deployment notice"}],
                }
            ],
        },
    )
    assert wh_msg["id"] == str(MSG_V2_ID)
    ex_kw = spec_rest_client.execute_webhook.await_args.kwargs
    assert ex_kw["mentions_everyone"] is False
    assert ex_kw["role_mentions"] is False
    assert ex_kw["user_mentions"] is True
    assert len(ex_kw["components"]) == 1

    # 12. list_invites (by URL/code, channel, guild)
    inv_single = await call_tool_json(mcp_client, "list_invites", {"invite_code": "https://discord.gg/asgard-welcome"})
    assert inv_single["invite"]["code"] == "asgard-welcome"

    inv_ch = await call_tool_json(mcp_client, "list_invites", {"channel_id": str(CH_TEXT_ID)})
    assert inv_ch["count"] == 1

    inv_guild = await call_tool_json(mcp_client, "list_invites", {"guild_id": str(GUILD_ID)})
    assert inv_guild["count"] == 1

    # 13. manage_invite (create with target_user_ids & role_ids, and delete)
    inv_created = await call_tool_json(
        mcp_client,
        "manage_invite",
        {
            "action": "create",
            "channel_id": str(CH_TEXT_ID),
            "max_age_seconds": 3600,
            "max_uses": 5,
            "unique": True,
            "target_user_ids": [str(USER_ID), str(SECOND_USER_ID)],
            "role_ids": [str(ROLE_MOD_ID)],
            "reason": "VIP onboarding invite",
        },
    )
    assert inv_created["action"] == "create"
    inv_kw = spec_rest_client.create_invite.await_args.kwargs
    assert inv_kw["target_users"] == [Snowflake(USER_ID), Snowflake(SECOND_USER_ID)]
    assert inv_kw["role_ids"] == [Snowflake(ROLE_MOD_ID)]

    inv_del = await call_tool_json(mcp_client, "manage_invite", {"action": "delete", "invite_code": "asgard-welcome"})
    assert inv_del["deleted"] is True

    # 14. list_scheduled_events (list & single with subscribers)
    ev_list = await call_tool_json(mcp_client, "list_scheduled_events", {"guild_id": str(GUILD_ID)})
    assert ev_list["count"] == 1

    ev_single = await call_tool_json(
        mcp_client,
        "list_scheduled_events",
        {"guild_id": str(GUILD_ID), "event_id": str(EVENT_ID), "include_subscribers": True},
    )
    assert ev_single["event"]["id"] == str(EVENT_ID)
    assert len(ev_single["event"]["subscribers"]) == 1

    # 15. manage_scheduled_event (create external/stage/voice, edit, delete)
    ev_ext = await call_tool_json(
        mcp_client,
        "manage_scheduled_event",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "event_type": "external",
            "name": "Bifrost Summit",
            "location": "Heimdall Observatory",
            "start_time_iso": "2026-07-01T17:00:00Z",
            "end_time_iso": "2026-07-01T18:30:00Z",
        },
    )
    assert ev_ext["action"] == "create"
    spec_rest_client.create_external_event.assert_awaited_once()

    ev_stage = await call_tool_json(
        mcp_client,
        "manage_scheduled_event",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "event_type": "stage",
            "channel_id": str(CH_STAGE_ID),
            "name": "Town Hall",
            "start_time_iso": "2026-07-02T17:00:00Z",
        },
    )
    assert ev_stage["action"] == "create"
    spec_rest_client.create_stage_event.assert_awaited_once()

    ev_voice = await call_tool_json(
        mcp_client,
        "manage_scheduled_event",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "event_type": "voice",
            "channel_id": str(CH_VOICE_ID),
            "name": "Game Night",
            "start_time_iso": "2026-07-03T19:00:00Z",
        },
    )
    assert ev_voice["action"] == "create"
    spec_rest_client.create_voice_event.assert_awaited_once()

    ev_edit = await call_tool_json(
        mcp_client,
        "manage_scheduled_event",
        {"guild_id": str(GUILD_ID), "action": "edit", "event_id": str(EVENT_ID), "status": "active"},
    )
    assert ev_edit["action"] == "edit"

    ev_del = await call_tool_json(
        mcp_client, "manage_scheduled_event", {"guild_id": str(GUILD_ID), "action": "delete", "event_id": str(EVENT_ID)}
    )
    assert ev_del["deleted"] is True

    # 16. manage_stage_and_onboarding (all 6 actions)
    st_get = await call_tool_json(
        mcp_client, "manage_stage_and_onboarding", {"action": "get_stage", "channel_id": str(CH_STAGE_ID)}
    )
    assert st_get["stage"]["id"] == str(STAGE_INSTANCE_ID)

    st_cr = await call_tool_json(
        mcp_client,
        "manage_stage_and_onboarding",
        {
            "action": "create_stage",
            "channel_id": str(CH_STAGE_ID),
            "topic": "Live Keynote",
            "send_start_notification": True,
        },
    )
    assert st_cr["action"] == "create_stage"

    st_ed = await call_tool_json(
        mcp_client,
        "manage_stage_and_onboarding",
        {"action": "edit_stage", "channel_id": str(CH_STAGE_ID), "topic": "Closing Q&A"},
    )
    assert st_ed["action"] == "edit_stage"

    st_dl = await call_tool_json(
        mcp_client, "manage_stage_and_onboarding", {"action": "delete_stage", "channel_id": str(CH_STAGE_ID)}
    )
    assert st_dl["deleted"] is True

    ob_get = await call_tool_json(
        mcp_client, "manage_stage_and_onboarding", {"action": "get_onboarding", "guild_id": str(GUILD_ID)}
    )
    assert ob_get["onboarding"]["enabled"] is True

    ob_edit = await call_tool_json(
        mcp_client,
        "manage_stage_and_onboarding",
        {
            "action": "edit_onboarding",
            "guild_id": str(GUILD_ID),
            "onboarding_enabled": True,
            "onboarding_mode": "advanced",
            "default_channel_ids": [str(CH_TEXT_ID)],
            "prompts": [
                {
                    "title": "Pick your team",
                    "required": True,
                    "options": [
                        {
                            "title": "Ravens",
                            "role_ids": [str(ROLE_MOD_ID)],
                            "channel_ids": [str(CH_TEXT_ID)],
                            "emoji": "🐦",
                        }
                    ],
                }
            ],
        },
    )
    assert ob_edit["action"] == "edit_onboarding"
    spec_rest_client.edit_guild_onboarding.assert_awaited_once()


# ---------------------------------------------------------------------------
# 2. All 11 `moderation` Tools
# ---------------------------------------------------------------------------


async def test_all_moderation_tools(mcp_client: MCPTestClient, spec_rest_client: Any) -> None:
    # 1. kick_member
    kicked = await call_tool_json(
        mcp_client,
        "kick_member",
        {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID), "reason": "Rule violation"},
    )
    assert kicked["kicked"] is True
    spec_rest_client.kick_user.assert_awaited_once()

    # 2. ban_member
    banned = await call_tool_json(
        mcp_client,
        "ban_member",
        {
            "guild_id": str(GUILD_ID),
            "user_id": str(SECOND_USER_ID),
            "delete_message_seconds": 3600,
            "reason": "Spam bot",
        },
    )
    assert banned["banned"] is True
    spec_rest_client.ban_user.assert_awaited_once()

    # 3. bulk_ban_members
    bulk_ban = await call_tool_json(
        mcp_client,
        "bulk_ban_members",
        {
            "guild_id": str(GUILD_ID),
            "user_ids": [str(SECOND_USER_ID)],
            "delete_message_seconds": 86400,
            "reason": "Raid cleanup",
        },
    )
    assert bulk_ban["banned_count"] == 1
    assert bulk_ban["banned_users"] == [str(SECOND_USER_ID)]
    spec_rest_client.bulk_ban_users.assert_awaited_once()

    # 4. unban_user
    unbanned = await call_tool_json(
        mcp_client,
        "unban_user",
        {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID), "reason": "Appeal accepted"},
    )
    assert unbanned["unbanned"] is True
    spec_rest_client.unban_user.assert_awaited_once()

    # 5. list_bans (all & single user)
    bans_all = await call_tool_json(mcp_client, "list_bans", {"guild_id": str(GUILD_ID)})
    assert bans_all["count"] == 1
    assert bans_all["bans"][0]["user"]["id"] == str(SECOND_USER_ID)

    ban_single = await call_tool_json(
        mcp_client, "list_bans", {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID)}
    )
    assert ban_single["ban"]["reason"] == "Phishing links"

    # 6. timeout_member (set & clear)
    to_set = await call_tool_json(
        mcp_client,
        "timeout_member",
        {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID), "duration_minutes": 30, "reason": "Cool down"},
    )
    assert to_set["timed_out"] is True
    assert spec_rest_client.edit_member.await_args.kwargs["communication_disabled_until"] is not None

    to_clear = await call_tool_json(
        mcp_client,
        "timeout_member",
        {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID), "clear": True, "reason": "Resolved"},
    )
    assert to_clear["timed_out"] is False
    assert spec_rest_client.edit_member.await_args.kwargs["communication_disabled_until"] is None

    # 7. edit_member_moderation (voice move & voice disconnect)
    await call_tool_json(
        mcp_client,
        "edit_member_moderation",
        {
            "guild_id": str(GUILD_ID),
            "user_id": str(USER_ID),
            "nickname": "Allfather",
            "mute": False,
            "voice_channel_id": str(CH_VOICE_ID),
        },
    )
    assert spec_rest_client.edit_member.await_args.kwargs["voice_channel"] == Snowflake(CH_VOICE_ID)

    await call_tool_json(
        mcp_client,
        "edit_member_moderation",
        {"guild_id": str(GUILD_ID), "user_id": str(USER_ID), "clear_nickname": True, "disconnect_from_voice": True},
    )
    mod_kw = spec_rest_client.edit_member.await_args.kwargs
    assert mod_kw["nickname"] is None
    assert mod_kw["voice_channel"] is None

    # 8. prune_inactive_members (dry_run & execute)
    prune_dry = await call_tool_json(
        mcp_client,
        "prune_inactive_members",
        {"guild_id": str(GUILD_ID), "days": 14, "include_role_ids": [str(ROLE_MOD_ID)], "dry_run": True},
    )
    assert prune_dry["dry_run"] is True
    assert prune_dry["pruned_count"] == 4
    spec_rest_client.estimate_guild_prune_count.assert_awaited_once()

    prune_exec = await call_tool_json(
        mcp_client,
        "prune_inactive_members",
        {
            "guild_id": str(GUILD_ID),
            "days": 14,
            "dry_run": False,
            "compute_prune_count": True,
            "reason": "Quarterly cleanup",
        },
    )
    assert prune_exec["dry_run"] is False
    assert prune_exec["pruned_count"] == 4
    spec_rest_client.begin_guild_prune.assert_awaited_once()

    # 9. read_audit_logs
    audit = await call_tool_json(
        mcp_client,
        "read_audit_logs",
        {"guild_id": str(GUILD_ID), "user_id": str(USER_ID), "action_type": "MESSAGE_DELETE", "limit": 20},
    )
    assert audit["count"] == 1
    assert audit["entries"][0]["id"] == str(AUDIT_ENTRY_ID)
    assert audit["entries"][0]["user_username"] == "odin"
    assert audit["entries"][0]["target_username"] == "thor"

    # 10. list_automod_rules (list & single)
    am_list = await call_tool_json(mcp_client, "list_automod_rules", {"guild_id": str(GUILD_ID)})
    assert am_list["count"] == 1
    assert am_list["rules"][0]["id"] == str(AUTOMOD_RULE_ID)

    am_single = await call_tool_json(
        mcp_client, "list_automod_rules", {"guild_id": str(GUILD_ID), "rule_id": str(AUTOMOD_RULE_ID)}
    )
    assert am_single["rule"]["name"] == "Block Scam Links"

    # 11. manage_automod_rule (create with block_member_interaction, edit, delete)
    am_created = await call_tool_json(
        mcp_client,
        "manage_automod_rule",
        {
            "guild_id": str(GUILD_ID),
            "action": "create",
            "name": "Block Bad Profile Names",
            "trigger_type": "member_profile",
            "keyword_filter": ["impersonator*"],
            "actions": [
                {"type": "block_member_interaction"},
                {"type": "send_alert_message", "channel_id": str(CH_TEXT_ID)},
            ],
            "exempt_role_ids": [str(ROLE_MOD_ID)],
        },
    )
    assert am_created["action"] == "create"
    am_call_kw = spec_rest_client.create_auto_mod_rule.await_args.kwargs
    assert am_call_kw["event_type"] == AutoModEventType.MEMBER_UPDATE
    assert any(isinstance(a, AutoModBlockMemberInteractionActionBuilder) for a in am_call_kw["actions"])

    am_edited = await call_tool_json(
        mcp_client,
        "manage_automod_rule",
        {
            "guild_id": str(GUILD_ID),
            "action": "edit",
            "rule_id": str(AUTOMOD_RULE_ID),
            "keyword_filter": ["nitro-scam*"],
            "actions": [
                {"type": "block_message", "custom_message": "Scam blocked"},
                {"type": "timeout", "duration_minutes": 5},
            ],
            "enabled": False,
        },
    )
    assert am_edited["action"] == "edit"

    for trig_spec in (
        {"trigger_type": "spam"},
        {"trigger_type": "keyword_preset", "presets": ["profanity", "slurs"]},
        {"trigger_type": "mention_spam", "mention_total_limit": 10, "mention_raid_protection_enabled": True},
    ):
        await call_tool_json(
            mcp_client,
            "manage_automod_rule",
            {
                "guild_id": str(GUILD_ID),
                "action": "create",
                "name": f"Rule {trig_spec['trigger_type']}",
                "actions": [{"type": "block_message"}],
                **trig_spec,
            },
        )

    am_deleted = await call_tool_json(
        mcp_client,
        "manage_automod_rule",
        {"guild_id": str(GUILD_ID), "action": "delete", "rule_id": str(AUTOMOD_RULE_ID)},
    )
    assert am_deleted["deleted"] is True


# ---------------------------------------------------------------------------
# 3. All 6 MCP Resources & All 5 MCP Prompts
# ---------------------------------------------------------------------------


async def test_all_6_resources_and_all_5_prompts(mcp_client: MCPTestClient, engine: CordMCPEngine) -> None:
    # 1. discord://status
    r_status = await mcp_client.read_resource("discord://status")
    status_data = json.loads(r_status.contents[0].text)  # type: ignore[union-attr]
    assert status_data["mode"] == "rest"

    # 2. discord://guilds
    r_guilds = await mcp_client.read_resource("discord://guilds")
    guilds_data = json.loads(r_guilds.contents[0].text)  # type: ignore[union-attr]
    assert guilds_data["count"] == 1
    assert guilds_data["guilds"][0]["id"] == str(GUILD_ID)

    # 3. discord://guilds/{guild_id}/overview
    r_overview = await mcp_client.read_resource(f"discord://guilds/{GUILD_ID}/overview")
    overview_data = json.loads(r_overview.contents[0].text)  # type: ignore[union-attr]
    assert overview_data["guild"]["id"] == str(GUILD_ID)
    assert len(overview_data["roles"]) == 3

    # 4. discord://guilds/{guild_id}/channels
    r_channels = await mcp_client.read_resource(f"discord://guilds/{GUILD_ID}/channels")
    channels_data = json.loads(r_channels.contents[0].text)  # type: ignore[union-attr]
    assert channels_data["guild_id"] == str(GUILD_ID)
    assert channels_data["total_channels"] == 8

    # 5. discord://channels/{channel_id}/recent (first via REST when <10 cached, then via store when >=10 cached)
    r_recent_rest = await mcp_client.read_resource(f"discord://channels/{CH_TEXT_ID}/recent")
    recent_rest_data = json.loads(r_recent_rest.contents[0].text)  # type: ignore[union-attr]
    assert recent_rest_data["source"] == "rest"
    assert recent_rest_data["count"] == 3

    await engine.store.upsert_messages(
        [message_to_stored(make_message(MSG_ROOT_ID + 100 + i, content=f"cached {i}")) for i in range(12)]
    )
    r_recent_store = await mcp_client.read_resource(f"discord://channels/{CH_TEXT_ID}/recent")
    recent_store_data = json.loads(r_recent_store.contents[0].text)  # type: ignore[union-attr]
    assert recent_store_data["source"] == "store"
    assert recent_store_data["count"] >= 12

    # 6. discord://channels/{channel_id}/pins
    r_pins = await mcp_client.read_resource(f"discord://channels/{CH_TEXT_ID}/pins")
    pins_data = json.loads(r_pins.contents[0].text)  # type: ignore[union-attr]
    assert pins_data["count"] == 1
    assert pins_data["pins"][0]["id"] == str(MSG_REPLY_ID)

    # All 5 Prompts
    p1 = await mcp_client.get_prompt(
        "summarize_channel_activity",
        {"channel_id": str(CH_TEXT_ID), "message_count": "75", "focus_topic": "Raft consensus"},
    )
    assert "Raft consensus" in p1.messages[0].content.text  # type: ignore[union-attr]

    p2 = await mcp_client.get_prompt(
        "investigate_moderation_incident",
        {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID), "channel_id": str(CH_TEXT_ID)},
    )
    assert str(SECOND_USER_ID) in p2.messages[0].content.text  # type: ignore[union-attr]

    p3 = await mcp_client.get_prompt("audit_server_permissions", {"guild_id": str(GUILD_ID)})
    assert "ADMINISTRATOR" in p3.messages[0].content.text  # type: ignore[union-attr]

    p4 = await mcp_client.get_prompt(
        "search_server_knowledge", {"guild_id": str(GUILD_ID), "question": "How is FTS5 configured?"}
    )
    assert "How is FTS5 configured?" in p4.messages[0].content.text  # type: ignore[union-attr]

    p5_v2 = await mcp_client.get_prompt(
        "draft_rich_announcement",
        {"channel_id": str(CH_TEXT_ID), "topic": "Cord MCP v0.1.0 Launch", "use_components_v2": "true"},
    )
    assert "Components V2" in p5_v2.messages[0].content.text  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# 4. Security Guardrails & Discord Error Translation
# ---------------------------------------------------------------------------


async def test_security_guardrails_read_only_allowed_guilds_and_discord_errors(
    spec_rest_client: Any, sample_entities: dict[str, Any]
) -> None:
    spec_rest_client.fetch_my_guilds.side_effect = lambda **_kw: InMemoryLazyIterator(
        [sample_entities["own_guild"], sample_entities["other_own_guild"]]
    )

    restricted_cfg = CordMCPConfig(
        token="test-bot-token", mode="rest", db_path=":memory:", read_only=True, allowed_guild_ids=frozenset({GUILD_ID})
    )
    async with CordMCPEngine(restricted_cfg, rest_client=spec_rest_client) as restricted_engine:
        server = create_mcp_server(config=restricted_cfg, engine=restricted_engine, manage_lifecycle=False)
        async with open_native_mcp_client(server, mode="legacy") as client:
            # 1. read_only=True blocks mutations across tool suites
            for blocked_tool, blocked_args in (
                ("send_message", {"channel_id": str(CH_TEXT_ID), "content": "blocked"}),
                ("manage_webhook", {"action": "create", "channel_id": str(CH_TEXT_ID), "name": "blocked"}),
                ("prune_inactive_members", {"guild_id": str(GUILD_ID), "days": 7, "dry_run": False}),
                ("kick_member", {"guild_id": str(GUILD_ID), "user_id": str(SECOND_USER_ID)}),
                (
                    "manage_stage_and_onboarding",
                    {"action": "create_stage", "channel_id": str(CH_STAGE_ID), "topic": "blocked"},
                ),
            ):
                blocked_res = await client.call_tool(blocked_tool, blocked_args)
                assert blocked_res.is_error is True, f"Expected {blocked_tool} to fail in read_only"
                assert "read-only mode" in blocked_res.content[0].text  # type: ignore[union-attr]

            # 2. read_only=True ALLOWS read-safe actions on hybrid tools!
            wh_get = await call_tool_json(client, "manage_webhook", {"action": "get", "webhook_id": str(WEBHOOK_ID)})
            assert wh_get["action"] == "get"

            prune_est = await call_tool_json(
                client, "prune_inactive_members", {"guild_id": str(GUILD_ID), "days": 7, "dry_run": True}
            )
            assert prune_est["dry_run"] is True
            assert prune_est["pruned_count"] == 4

            stage_get = await call_tool_json(
                client, "manage_stage_and_onboarding", {"action": "get_stage", "channel_id": str(CH_STAGE_ID)}
            )
            assert stage_get["action"] == "get_stage"

            # 3. allowed_guild_ids filters list_guilds and blocks unauthorized guild/channel/resource access
            visible_guilds = await call_tool_json(client, "list_guilds")
            assert [g["id"] for g in visible_guilds["guilds"]] == [str(GUILD_ID)]

            denied_guild = await client.call_tool("get_guild_overview", {"guild_id": str(OTHER_GUILD_ID)})
            assert denied_guild.is_error is True
            assert "CORD_MCP_ALLOWED_GUILDS" in denied_guild.content[0].text  # type: ignore[union-attr]

            denied_channel = await client.call_tool("read_channel_messages", {"channel_id": str(OTHER_GUILD_CH_ID)})
            assert denied_channel.is_error is True
            assert "CORD_MCP_ALLOWED_GUILDS" in denied_channel.content[0].text  # type: ignore[union-attr]

            with pytest.raises(MCPError, match="CORD_MCP_ALLOWED_GUILDS"):
                await client.read_resource(f"discord://guilds/{OTHER_GUILD_ID}/overview")

            # 4. Discord ForbiddenError & NotFoundError translate into clean MCP `is_error=True` messages
            spec_rest_client.fetch_message.side_effect = ForbiddenError(
                url="https://discord.com/api/v10/channels/messages",
                headers=_empty_headers(),
                raw_body=b"",
                message="Missing Access",
                code=50001,
            )
            forbidden_res = await client.call_tool(
                "get_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_ROOT_ID)}
            )
            assert forbidden_res.is_error is True
            assert "Discord 403 Forbidden (Discord code 50001): Missing Access" in (
                forbidden_res.content[0].text  # type: ignore[union-attr]
            )

            spec_rest_client.fetch_message.side_effect = NotFoundError(
                url="https://discord.com/api/v10/channels/messages",
                headers=_empty_headers(),
                raw_body=b"",
                message="Unknown Message",
                code=10008,
            )
            not_found_res = await client.call_tool(
                "get_message", {"channel_id": str(CH_TEXT_ID), "message_id": str(MSG_ROOT_ID)}
            )
            assert not_found_res.is_error is True
            assert "Discord 404 Not Found (Discord code 10008): Unknown Message" in (
                not_found_res.content[0].text  # type: ignore[union-attr]
            )
