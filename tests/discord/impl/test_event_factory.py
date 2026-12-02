"""Comprehensive unit tests for the stateless `msgspec`-backed `EventFactoryImpl`."""

from __future__ import annotations

import datetime
import typing
from unittest import mock

import pytest

from cord_mcp.discord import (
    applications,
    auto_mod,
    channels,
    emojis,
    errors,
    snowflakes,
)
from cord_mcp.discord.api import shard
from cord_mcp.discord.events import (
    auto_mod_events,
    channel_events,
    guild_events,
    lifetime_events,
    member_events,
    message_events,
    poll_events,
    reaction_events,
    scheduled_events,
    shard_events,
    soundboard_events,
    stage_events,
    typing_events,
    user_events,
    voice_events,
)
from cord_mcp.discord.impl import event_factory as event_factory_


def _user_payload(uid: str = "100", username: str = "alice") -> dict[str, typing.Any]:
    return {"id": uid, "username": username, "discriminator": "0", "avatar": None}


def _own_user_payload(uid: str = "999") -> dict[str, typing.Any]:
    return {
        "id": uid,
        "username": "bot",
        "discriminator": "0",
        "avatar": None,
        "bot": True,
        "mfa_enabled": True,
    }


def _member_payload(uid: str = "100") -> dict[str, typing.Any]:
    return {
        "user": _user_payload(uid),
        "roles": [],
        "joined_at": "2025-01-01T00:00:00+00:00",
        "deaf": False,
        "mute": False,
    }


def _channel_payload(cid: str = "10", gid: str = "1") -> dict[str, typing.Any]:
    return {
        "id": cid,
        "type": 0,
        "guild_id": gid,
        "name": "general",
        "position": 0,
        "permission_overwrites": [],
        "nsfw": False,
        "parent_id": None,
        "rate_limit_per_user": 0,
    }


def _thread_payload(tid: str = "20", cid: str = "10", gid: str = "1") -> dict[str, typing.Any]:
    return {
        "id": tid,
        "type": 11,
        "guild_id": gid,
        "parent_id": cid,
        "owner_id": "100",
        "name": "thread",
        "last_message_id": None,
        "message_count": 1,
        "member_count": 1,
        "rate_limit_per_user": 0,
        "thread_metadata": {
            "archived": False,
            "auto_archive_duration": 60,
            "archive_timestamp": "2025-01-01T00:00:00+00:00",
            "locked": False,
        },
    }


def _gateway_guild_payload(gid: str = "1") -> dict[str, typing.Any]:
    return {
        "id": gid,
        "name": "Guild",
        "icon": None,
        "owner_id": "100",
        "afk_channel_id": None,
        "afk_timeout": 300,
        "verification_level": 0,
        "default_message_notifications": 0,
        "explicit_content_filter": 0,
        "roles": [],
        "emojis": [],
        "features": [],
        "mfa_level": 0,
        "system_channel_id": None,
        "system_channel_flags": 0,
        "rules_channel_id": None,
        "preferred_locale": "en-US",
        "public_updates_channel_id": None,
        "nsfw_level": 0,
        "stickers": [],
        "premium_tier": 0,
    }


def _message_payload(mid: str = "500", cid: str = "10", gid: str | None = "1") -> dict[str, typing.Any]:
    payload: dict[str, typing.Any] = {
        "id": mid,
        "channel_id": cid,
        "author": _user_payload("100"),
        "content": "hello",
        "timestamp": "2025-01-01T00:00:00+00:00",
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
    if gid is not None:
        payload["guild_id"] = gid
        payload["member"] = _member_payload("100")
    return payload


@pytest.fixture
def mock_shard() -> mock.Mock:
    s = mock.Mock(spec=shard.GatewayShard)
    s.id = 2
    s.get_user_id.return_value = snowflakes.Snowflake(999)
    return s


@pytest.fixture
def factory() -> event_factory_.EventFactoryImpl:
    return event_factory_.EventFactoryImpl()


class TestChannelAndInviteAndTypingEvents:
    def test_guild_channel_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        p = _channel_payload()
        created = factory.deserialize_guild_channel_create_event(mock_shard, p)
        assert isinstance(created, channel_events.GuildChannelCreateEvent)
        assert created.shard_id == 2
        assert isinstance(created.channel, channels.GuildTextChannel)
        assert created.channel.id == 10

        updated = factory.deserialize_guild_channel_update_event(mock_shard, p, old_channel=created.channel)
        assert isinstance(updated, channel_events.GuildChannelUpdateEvent)
        assert updated.old_channel == created.channel

        deleted = factory.deserialize_guild_channel_delete_event(mock_shard, p)
        assert isinstance(deleted, channel_events.GuildChannelDeleteEvent)

    def test_pins_and_webhook_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        guild_pins = factory.deserialize_channel_pins_update_event(
            mock_shard, {"channel_id": "10", "guild_id": "1", "last_pin_timestamp": None}
        )
        assert isinstance(guild_pins, channel_events.GuildPinsUpdateEvent)
        assert guild_pins.guild_id == 1
        assert guild_pins.last_pin_timestamp is None

        dm_pins = factory.deserialize_channel_pins_update_event(
            mock_shard, {"channel_id": "10", "last_pin_timestamp": "2020-03-15T15:23:32.686000+00:00"}
        )
        assert isinstance(dm_pins, channel_events.DMPinsUpdateEvent)
        assert dm_pins.last_pin_timestamp == datetime.datetime(2020, 3, 15, 15, 23, 32, 686000, tzinfo=datetime.UTC)

        wh = factory.deserialize_webhook_update_event(mock_shard, {"channel_id": "10", "guild_id": "1"})
        assert isinstance(wh, channel_events.WebhookUpdateEvent)
        assert wh.channel_id == 10 and wh.guild_id == 1

    def test_thread_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        tp = _thread_payload()
        created = factory.deserialize_guild_thread_create_event(mock_shard, tp)
        assert isinstance(created, channel_events.GuildThreadCreateEvent)
        assert created.thread.id == 20

        access = factory.deserialize_guild_thread_access_event(mock_shard, tp)
        assert isinstance(access, channel_events.GuildThreadAccessEvent)

        updated = factory.deserialize_guild_thread_update_event(mock_shard, tp, old_thread=created.thread)
        assert isinstance(updated, channel_events.GuildThreadUpdateEvent)
        assert updated.old_thread == created.thread

        deleted = factory.deserialize_guild_thread_delete_event(
            mock_shard, {"id": "20", "guild_id": "1", "parent_id": "10", "type": 11}
        )
        assert isinstance(deleted, channel_events.GuildThreadDeleteEvent)
        assert deleted.thread_id == 20

        members_upd = factory.deserialize_thread_members_update_event(
            mock_shard,
            {
                "id": "20",
                "guild_id": "1",
                "member_count": 3,
                "added_members": [
                    {
                        "user_id": "100",
                        "join_timestamp": "2025-01-01T00:00:00+00:00",
                        "flags": 0,
                        "member": _member_payload("100"),
                    }
                ],
                "removed_member_ids": ["101"],
            },
        )
        assert members_upd.added_members[snowflakes.Snowflake(100)].thread_id == 20
        assert members_upd.guild_members[snowflakes.Snowflake(100)].guild_id == 1
        assert members_upd.removed_member_ids == [snowflakes.Snowflake(101)]

        sync = factory.deserialize_thread_list_sync_event(
            mock_shard,
            {
                "guild_id": "1",
                "channel_ids": ["10"],
                "threads": [tp],
                "members": [{"id": "20", "user_id": "999", "join_timestamp": "2025-01-01T00:00:00+00:00", "flags": 0}],
            },
        )
        assert sync.threads[snowflakes.Snowflake(20)].member is not None

    def test_invite_and_typing_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        inv = factory.deserialize_invite_create_event(
            mock_shard,
            {
                "code": "abc",
                "channel_id": "10",
                "guild_id": "1",
                "uses": 0,
                "max_uses": 0,
                "max_age": 0,
                "temporary": False,
                "created_at": "2025-01-01T00:00:00+00:00",
            },
        )
        assert isinstance(inv, channel_events.InviteCreateEvent)
        assert inv.invite.code == "abc"

        inv_del = factory.deserialize_invite_delete_event(
            mock_shard, {"code": "abc", "channel_id": "10", "guild_id": "1"}, old_invite=inv.invite
        )
        assert inv_del.old_invite == inv.invite

        with pytest.raises(errors.UnrecognisedEntityError):
            factory.deserialize_invite_delete_event(mock_shard, {"code": "abc", "channel_id": "10"})

        gt = factory.deserialize_typing_start_event(
            mock_shard, {"channel_id": "10", "guild_id": "1", "timestamp": 1700000000, "member": _member_payload()}
        )
        assert isinstance(gt, typing_events.GuildTypingEvent)
        assert gt.member.guild_id == 1

        dt = factory.deserialize_typing_start_event(
            mock_shard, {"channel_id": "10", "user_id": "100", "timestamp": 1700000000}
        )
        assert isinstance(dt, typing_events.DMTypingEvent)
        assert dt.user_id == 100


class TestGuildMemberRoleScheduledEvents:
    def test_guild_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        gp = _gateway_guild_payload()
        avail = factory.deserialize_guild_available_event(mock_shard, gp)
        assert isinstance(avail, guild_events.GuildAvailableEvent)
        assert avail.guild.id == 1

        join = factory.deserialize_guild_join_event(mock_shard, gp)
        assert isinstance(join, guild_events.GuildJoinEvent)

        upd = factory.deserialize_guild_update_event(mock_shard, gp, old_guild=avail.guild)
        assert isinstance(upd, guild_events.GuildUpdateEvent)
        assert upd.old_guild == avail.guild

        leave = factory.deserialize_guild_leave_event(mock_shard, {"id": "1"}, old_guild=avail.guild)
        assert isinstance(leave, guild_events.GuildLeaveEvent) and leave.guild_id == 1

        unavail = factory.deserialize_guild_unavailable_event(mock_shard, {"id": "1"})
        assert isinstance(unavail, guild_events.GuildUnavailableEvent) and unavail.guild_id == 1

        ban_add = factory.deserialize_guild_ban_add_event(mock_shard, {"guild_id": "1", "user": _user_payload()})
        ban_rem = factory.deserialize_guild_ban_remove_event(mock_shard, {"guild_id": "1", "user": _user_payload()})
        assert isinstance(ban_add, guild_events.BanCreateEvent)
        assert isinstance(ban_rem, guild_events.BanDeleteEvent)

        em_upd = factory.deserialize_guild_emojis_update_event(
            mock_shard, {"guild_id": "1", "emojis": [{"id": "50", "name": "yay", "animated": False}]}
        )
        assert em_upd.emojis[0].guild_id == 1

        st_upd = factory.deserialize_guild_stickers_update_event(
            mock_shard,
            {
                "guild_id": "1",
                "stickers": [
                    {
                        "id": "60",
                        "name": "s",
                        "tags": "s",
                        "type": 2,
                        "format_type": 1,
                        "available": True,
                        "guild_id": "1",
                    }
                ],
            },
        )
        assert st_upd.stickers[0].id == 60

        int_payload = {
            "id": "70",
            "name": "twitch",
            "type": "twitch",
            "enabled": True,
            "account": {"id": "acc1", "name": "Acc"},
        }
        assert isinstance(
            factory.deserialize_integration_create_event(mock_shard, int_payload), guild_events.IntegrationCreateEvent
        )
        assert isinstance(
            factory.deserialize_integration_update_event(mock_shard, int_payload), guild_events.IntegrationUpdateEvent
        )
        int_del = factory.deserialize_integration_delete_event(
            mock_shard, {"id": "70", "guild_id": "1", "application_id": "80"}
        )
        assert int_del.application_id == 80

        pres_full = factory.deserialize_presence_update_event(
            mock_shard,
            {
                "user": {"id": "100", "username": "alice"},
                "guild_id": "1",
                "status": "online",
                "activities": [],
                "client_status": {"desktop": "online"},
            },
        )
        assert pres_full.user is not None and pres_full.user.username == "alice"

        pres_id_only = factory.deserialize_presence_update_event(
            mock_shard,
            {
                "user": {"id": "100"},
                "guild_id": "1",
                "status": "offline",
                "activities": [],
                "client_status": {},
            },
        )
        assert pres_id_only.user is None

        audit_ev = factory.deserialize_audit_log_entry_create_event(
            mock_shard, {"id": "90", "action_type": 1, "target_id": None, "user_id": "100", "guild_id": "1"}
        )
        assert isinstance(audit_ev, guild_events.AuditLogEntryCreateEvent) and audit_ev.entry.id == 90

    def test_member_role_and_scheduled_events(
        self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock
    ) -> None:
        mp = {**_member_payload("100"), "guild_id": "1"}
        m_add = factory.deserialize_guild_member_add_event(mock_shard, mp)
        m_upd = factory.deserialize_guild_member_update_event(mock_shard, mp, old_member=m_add.member)
        m_rem = factory.deserialize_guild_member_remove_event(
            mock_shard, {"guild_id": "1", "user": _user_payload("100")}, old_member=m_add.member
        )
        assert isinstance(m_add, member_events.MemberCreateEvent)
        assert isinstance(m_upd, member_events.MemberUpdateEvent)
        assert isinstance(m_rem, member_events.MemberDeleteEvent)

        rp = {
            "guild_id": "1",
            "role": {
                "id": "30",
                "name": "Mod",
                "color": 0,
                "hoist": False,
                "position": 1,
                "permissions": "0",
                "managed": False,
                "mentionable": False,
            },
        }
        r_add = factory.deserialize_guild_role_create_event(mock_shard, rp)
        r_upd = factory.deserialize_guild_role_update_event(mock_shard, rp, old_role=r_add.role)
        r_del = factory.deserialize_guild_role_delete_event(
            mock_shard, {"guild_id": "1", "role_id": "30"}, old_role=r_add.role
        )
        assert r_add.role.guild_id == 1
        assert r_upd.old_role == r_add.role
        assert r_del.role_id == 30

        sp = {
            "id": "700",
            "guild_id": "1",
            "name": "Event",
            "scheduled_start_time": "2026-05-01T12:00:00+00:00",
            "scheduled_end_time": "2026-05-01T13:00:00+00:00",
            "privacy_level": 2,
            "status": 1,
            "entity_type": 3,
            "entity_metadata": {"location": "Online"},
        }
        assert isinstance(
            factory.deserialize_scheduled_event_create_event(mock_shard, sp), scheduled_events.ScheduledEventCreateEvent
        )
        assert isinstance(
            factory.deserialize_scheduled_event_update_event(mock_shard, sp), scheduled_events.ScheduledEventUpdateEvent
        )
        assert isinstance(
            factory.deserialize_scheduled_event_delete_event(mock_shard, sp), scheduled_events.ScheduledEventDeleteEvent
        )
        su_add = factory.deserialize_scheduled_event_user_add_event(
            mock_shard, {"guild_scheduled_event_id": "700", "user_id": "100", "guild_id": "1"}
        )
        su_rem = factory.deserialize_scheduled_event_user_remove_event(
            mock_shard, {"guild_scheduled_event_id": "700", "user_id": "100", "guild_id": "1"}
        )
        assert su_add.event_id == 700 and su_rem.user_id == 100


class TestLifetimeMessageReactionShardVoiceStagePollAutoModSoundboardEvents:
    def test_lifetime_and_message_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        assert isinstance(factory.deserialize_starting_event(), lifetime_events.StartingEvent)
        assert isinstance(factory.deserialize_started_event(), lifetime_events.StartedEvent)
        assert isinstance(factory.deserialize_stopping_event(), lifetime_events.StoppingEvent)
        assert isinstance(factory.deserialize_stopped_event(), lifetime_events.StoppedEvent)

        gm = factory.deserialize_message_create_event(mock_shard, _message_payload(gid="1"))
        dm = factory.deserialize_message_create_event(mock_shard, _message_payload(gid=None))
        assert isinstance(gm, message_events.GuildMessageCreateEvent)
        assert isinstance(dm, message_events.DMMessageCreateEvent)

        gmu = factory.deserialize_message_update_event(
            mock_shard, {"id": "500", "channel_id": "10", "guild_id": "1", "content": "edit"}
        )
        dmu = factory.deserialize_message_update_event(mock_shard, {"id": "500", "channel_id": "10", "content": "edit"})
        assert isinstance(gmu, message_events.GuildMessageUpdateEvent)
        assert isinstance(dmu, message_events.DMMessageUpdateEvent)

        gmd = factory.deserialize_message_delete_event(mock_shard, {"id": "500", "channel_id": "10", "guild_id": "1"})
        dmd = factory.deserialize_message_delete_event(mock_shard, {"id": "500", "channel_id": "10"})
        assert isinstance(gmd, message_events.GuildMessageDeleteEvent)
        assert isinstance(dmd, message_events.DMMessageDeleteEvent)

        bulk = factory.deserialize_guild_message_delete_bulk_event(
            mock_shard, {"channel_id": "10", "guild_id": "1", "ids": ["500", "501"]}
        )
        assert snowflakes.Snowflake(500) in bulk.message_ids

    def test_reaction_events(self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock) -> None:
        gr_add = factory.deserialize_message_reaction_add_event(
            mock_shard,
            {
                "channel_id": "10",
                "message_id": "500",
                "guild_id": "1",
                "user_id": "100",
                "member": _member_payload("100"),
                "emoji": {"id": None, "name": "👍"},
                "burst": True,
                "burst_colors": ["#ff00aa"],
            },
        )
        assert isinstance(gr_add, reaction_events.GuildReactionAddEvent)
        assert gr_add.guild_id == 1 and gr_add.user_id == 100 and gr_add.is_burst is True

        dr_add = factory.deserialize_message_reaction_add_event(
            mock_shard,
            {
                "channel_id": "10",
                "message_id": "500",
                "user_id": "100",
                "emoji": {"id": "555", "name": "custom", "animated": True},
            },
        )
        assert isinstance(dr_add, reaction_events.DMReactionAddEvent)
        assert dr_add.emoji_id == 555 and dr_add.is_animated is True

        assert isinstance(
            factory.deserialize_message_reaction_remove_event(
                mock_shard,
                {"channel_id": "10", "message_id": "500", "guild_id": "1", "user_id": "100", "emoji": {"name": "👍"}},
            ),
            reaction_events.GuildReactionDeleteEvent,
        )
        assert isinstance(
            factory.deserialize_message_reaction_remove_event(
                mock_shard,
                {"channel_id": "10", "message_id": "500", "user_id": "100", "emoji": {"name": "👍"}},
            ),
            reaction_events.DMReactionDeleteEvent,
        )
        assert isinstance(
            factory.deserialize_message_reaction_remove_all_event(
                mock_shard, {"channel_id": "10", "message_id": "500", "guild_id": "1"}
            ),
            reaction_events.GuildReactionDeleteAllEvent,
        )
        assert isinstance(
            factory.deserialize_message_reaction_remove_all_event(
                mock_shard, {"channel_id": "10", "message_id": "500"}
            ),
            reaction_events.DMReactionDeleteAllEvent,
        )
        assert isinstance(
            factory.deserialize_message_reaction_remove_emoji_event(
                mock_shard, {"channel_id": "10", "message_id": "500", "guild_id": "1", "emoji": {"name": "👍"}}
            ),
            reaction_events.GuildReactionDeleteEmojiEvent,
        )
        assert isinstance(
            factory.deserialize_message_reaction_remove_emoji_event(
                mock_shard, {"channel_id": "10", "message_id": "500", "emoji": {"name": "👍"}}
            ),
            reaction_events.DMReactionDeleteEmojiEvent,
        )

    def test_shard_user_voice_stage_poll_automod_soundboard_events(
        self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock
    ) -> None:
        assert factory.deserialize_shard_payload_event(mock_shard, {"k": 1}, name="RAW").name == "RAW"
        assert isinstance(factory.deserialize_connected_event(mock_shard), shard_events.ShardConnectedEvent)
        assert isinstance(factory.deserialize_disconnected_event(mock_shard), shard_events.ShardDisconnectedEvent)
        assert isinstance(factory.deserialize_resumed_event(mock_shard), shard_events.ShardResumedEvent)

        ready = factory.deserialize_ready_event(
            mock_shard,
            {
                "v": 10,
                "resume_gateway_url": "wss://gateway.discord.gg",
                "session_id": "sess",
                "user": _own_user_payload(),
                "guilds": [{"id": "1", "unavailable": True}],
                "application": {"id": "999", "flags": int(applications.ApplicationFlags.VERIFIED_FOR_GUILD_PRESENCES)},
            },
        )
        assert ready.my_user.id == 999
        assert ready.unavailable_guilds == [snowflakes.Snowflake(1)]
        assert ready.application_id == 999
        assert ready.application_flags == applications.ApplicationFlags.VERIFIED_FOR_GUILD_PRESENCES

        chunk = factory.deserialize_guild_member_chunk_event(
            mock_shard,
            {
                "guild_id": "1",
                "members": [_member_payload("100")],
                "chunk_index": 0,
                "chunk_count": 1,
                "not_found": ["404"],
                "nonce": "n1",
            },
        )
        assert chunk.members[snowflakes.Snowflake(100)].guild_id == 1
        assert chunk.not_found == [snowflakes.Snowflake(404)]

        ch_info = factory.deserialize_channel_info_event(
            mock_shard,
            {"guild_id": "1", "channels": [{"id": "10", "status": "chilling", "voice_start_time": 1700000000}]},
        )
        assert ch_info.channels[snowflakes.Snowflake(10)].status == "chilling"

        rl_members = factory.deserialize_rate_limited_event(
            mock_shard, {"opcode": 8, "retry_after": 1.5, "meta": {"guild_id": "1", "nonce": "n1"}}
        )
        rl_generic = factory.deserialize_rate_limited_event(mock_shard, {"opcode": 3, "retry_after": 2.0, "meta": {}})
        assert isinstance(rl_members, shard_events.RequestGuildMembersRateLimitedEvent)
        assert type(rl_generic) is shard_events.ShardRateLimitedEvent

        own_upd = factory.deserialize_own_user_update_event(mock_shard, _own_user_payload())
        assert isinstance(own_upd, user_events.OwnUserUpdateEvent) and own_upd.user.id == 999

        vs_upd = factory.deserialize_voice_state_update_event(
            mock_shard, {"guild_id": "1", "channel_id": "10", "user_id": "100", "session_id": "s1"}
        )
        assert isinstance(vs_upd, voice_events.VoiceStateUpdateEvent) and vs_upd.state.session_id == "s1"
        assert (
            factory.deserialize_voice_channel_start_time_update_event(
                mock_shard, {"guild_id": "1", "id": "10", "voice_start_time": 1700000000}
            ).channel_id
            == 10
        )
        assert (
            factory.deserialize_voice_channel_status_update_event(
                mock_shard, {"guild_id": "1", "id": "10", "status": "live"}
            ).status
            == "live"
        )
        vc_eff = factory.deserialize_voice_channel_effect_send_event(
            mock_shard,
            {
                "guild_id": "1",
                "channel_id": "10",
                "user_id": "100",
                "emoji": {"name": "🎉"},
                "animation_type": 0,
                "animation_id": 1,
            },
        )
        assert vc_eff.emoji == emojis.UnicodeEmoji("🎉")

        stage_payload = {
            "id": "800",
            "guild_id": "1",
            "channel_id": "10",
            "topic": "Talk",
            "privacy_level": 2,
            "discoverable_disabled": False,
            "guild_scheduled_event_id": None,
        }
        assert isinstance(
            factory.deserialize_stage_instance_create_event(mock_shard, stage_payload),
            stage_events.StageInstanceCreateEvent,
        )
        assert isinstance(
            factory.deserialize_stage_instance_update_event(mock_shard, stage_payload),
            stage_events.StageInstanceUpdateEvent,
        )
        assert isinstance(
            factory.deserialize_stage_instance_delete_event(mock_shard, stage_payload),
            stage_events.StageInstanceDeleteEvent,
        )

        poll_payload = {"user_id": "100", "channel_id": "10", "message_id": "500", "guild_id": "1", "answer_id": 2}
        assert isinstance(
            factory.deserialize_poll_vote_create_event(mock_shard, poll_payload), poll_events.PollVoteCreateEvent
        )
        assert isinstance(
            factory.deserialize_poll_vote_delete_event(mock_shard, poll_payload), poll_events.PollVoteDeleteEvent
        )

        rule_payload = {
            "id": "900",
            "guild_id": "1",
            "name": "No Spam",
            "creator_id": "100",
            "event_type": 1,
            "trigger_type": 3,
            "trigger_metadata": {},
            "actions": [{"type": 1, "metadata": {}}],
            "enabled": True,
            "exempt_roles": [],
            "exempt_channels": [],
        }
        assert isinstance(
            factory.deserialize_auto_mod_rule_create_event(mock_shard, rule_payload),
            auto_mod_events.AutoModRuleCreateEvent,
        )
        assert isinstance(
            factory.deserialize_auto_mod_rule_update_event(mock_shard, rule_payload),
            auto_mod_events.AutoModRuleUpdateEvent,
        )
        assert isinstance(
            factory.deserialize_auto_mod_rule_delete_event(mock_shard, rule_payload),
            auto_mod_events.AutoModRuleDeleteEvent,
        )
        am_exec = factory.deserialize_auto_mod_action_execution_event(
            mock_shard,
            {
                "guild_id": "1",
                "action": {"type": 1, "metadata": {}},
                "rule_id": "900",
                "rule_trigger_type": 1,
                "user_id": "100",
                "channel_id": "10",
                "message_id": "500",
                "content": "bad",
                "matched_keyword": "bad",
                "matched_content": "bad",
            },
        )
        assert isinstance(am_exec.action, auto_mod.AutoModBlockMessage)

        sb_payload = {"sound_id": "950", "name": "airhorn", "volume": 1.0, "guild_id": "1", "available": True}
        assert isinstance(
            factory.deserialize_soundboard_sound_create_event(mock_shard, sb_payload),
            soundboard_events.SoundboardSoundCreateEvent,
        )
        assert isinstance(
            factory.deserialize_soundboard_sound_update_event(mock_shard, sb_payload),
            soundboard_events.SoundboardSoundUpdateEvent,
        )
        assert isinstance(
            factory.deserialize_soundboard_sound_delete_event(mock_shard, {"guild_id": "1", "sound_id": "950"}),
            soundboard_events.SoundboardSoundDeleteEvent,
        )
        assert isinstance(
            factory.deserialize_soundboard_sounds_update_event(
                mock_shard, {"guild_id": "1", "soundboard_sounds": [sb_payload]}
            ),
            soundboard_events.SoundboardSoundsUpdateEvent,
        )
        assert isinstance(
            factory.deserialize_soundboard_sounds_event(
                mock_shard, {"guild_id": "1", "soundboard_sounds": [sb_payload]}
            ),
            soundboard_events.SoundboardSoundsEvent,
        )

    def test_deserialize_ready_event_without_application(
        self, factory: event_factory_.EventFactoryImpl, mock_shard: mock.Mock
    ) -> None:
        ready = factory.deserialize_ready_event(
            mock_shard,
            {
                "v": 10,
                "resume_gateway_url": "wss://gateway.discord.gg",
                "session_id": "sess",
                "user": _own_user_payload(),
                "guilds": [{"id": "1", "unavailable": True}],
            },
        )

        assert ready.application_id is None
        assert ready.application_flags == applications.ApplicationFlags(0)
