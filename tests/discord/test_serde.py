"""Comprehensive unit tests for `cord_mcp.discord.serde` and `msgspec` model decoding."""

from __future__ import annotations

import datetime

import msgspec
import pytest

from cord_mcp.discord import (
    applications,
    audit_logs,
    auto_mod,
    channels,
    colors,
    components,
    embeds,
    files,
    guilds,
    messages,
    permissions,
    scheduled_events,
    serde,
    snowflakes,
    templates,
    webhooks,
)


class _SampleTriState(msgspec.Struct, frozen=True, kw_only=True):
    required: snowflakes.Snowflake
    optional: str | None = None
    tri: serde.UnsetNoneOr[str] = msgspec.UNSET
    sec: serde.SecondsDelta | None = None
    mins: serde.MinutesDelta | None = None
    ms: serde.MillisecondsDelta | None = None
    days: serde.DaysDelta | None = None
    ts_sec: serde.UnixSecondsDatetime | None = None
    ts_ms: serde.UnixMillisDatetime | None = None
    hex_data: serde.HexBytes | None = None
    tags: serde.CommaTags = ()
    roles_map: serde.IdMap[guilds.PartialRole] = msgspec.field(default_factory=serde.empty_dict)


class TestUnsetHelpers:
    def test_unset_identity_and_counts(self) -> None:
        assert serde.UNSET is msgspec.UNSET
        assert serde.any_unset(1, "a", serde.UNSET) is True
        assert serde.any_unset(1, None, "a") is False
        assert serde.all_unset(serde.UNSET, msgspec.UNSET) is True
        assert serde.all_unset(serde.UNSET, None) is False
        assert serde.count_unset(1, serde.UNSET, None, serde.UNSET) == 2


class TestSerdePrimitives:
    def test_decode_and_encode_roundtrip(self) -> None:
        raw = (
            b'{"required":"123456789","sec":30,"mins":2,"ms":1500,"days":3,'
            b'"ts_sec":1700000000,"ts_ms":1700000000500,"hex_data":"deadbeef",'
            b'"tags":"alpha, beta , ,gamma","roles_map":[{"id":"10","name":"mod"}]}'
        )
        decoded = serde.decode(raw, _SampleTriState)

        assert isinstance(decoded.required, snowflakes.Snowflake)
        assert decoded.required == 123456789
        assert decoded.optional is None
        assert decoded.tri is serde.UNSET
        assert decoded.sec == datetime.timedelta(seconds=30)
        assert decoded.mins == datetime.timedelta(minutes=2)
        assert decoded.ms == datetime.timedelta(milliseconds=1500)
        assert decoded.days == datetime.timedelta(days=3)
        assert decoded.ts_sec == datetime.datetime.fromtimestamp(1700000000, tz=datetime.UTC)
        assert decoded.ts_ms == datetime.datetime.fromtimestamp(1700000000.5, tz=datetime.UTC)
        assert decoded.hex_data == b"\xde\xad\xbe\xef"
        assert decoded.tags == ("alpha", "beta", "gamma")
        assert list(decoded.roles_map) == [snowflakes.Snowflake(10)]
        assert decoded.roles_map[snowflakes.Snowflake(10)].name == "mod"

        encoded_bytes = serde.encode({"id": snowflakes.Snowflake(42), "color": colors.Color(0xFF00AA)})
        encoded_str = serde.encode_str({"url": files.URL("https://example.com/a.png")})
        assert msgspec.json.decode(encoded_bytes) == {"id": "42", "color": 0xFF00AA}
        assert msgspec.json.decode(encoded_str) == {"url": "https://example.com/a.png"}

        builtins_val = serde.to_builtins(decoded)
        assert isinstance(builtins_val, dict)
        assert "tri" not in builtins_val

    def test_id_map_accepts_list_tuple_and_dict(self) -> None:
        from_tuple = serde.convert(({"id": "1", "name": "a"},), serde.IdMap[guilds.PartialRole])
        from_dict = serde.convert({"2": {"id": "2", "name": "b"}}, serde.IdMap[guilds.PartialRole])
        assert from_tuple[snowflakes.Snowflake(1)].name == "a"
        assert from_dict[snowflakes.Snowflake(2)].name == "b"

    def test_snowflake_and_color_reject_bool(self) -> None:
        with pytest.raises(msgspec.ValidationError):
            serde.convert(True, snowflakes.Snowflake)
        with pytest.raises(msgspec.ValidationError):
            serde.convert(False, colors.Color)


class TestTaggedUnionsAndEntities:
    def test_concrete_channel_tagged_union(self) -> None:
        text_ch = serde.convert(
            {
                "id": "100",
                "type": 0,
                "guild_id": "1",
                "name": "general",
                "position": 0,
                "permission_overwrites": [{"id": "1", "type": 0, "allow": "1024", "deny": "0"}],
                "nsfw": False,
                "parent_id": None,
                "rate_limit_per_user": 5,
            },
            channels.ConcreteChannel,
        )
        assert isinstance(text_ch, channels.GuildTextChannel)
        assert text_ch.rate_limit_per_user == datetime.timedelta(seconds=5)
        assert text_ch.permission_overwrites[snowflakes.Snowflake(1)].allow == permissions.Permissions.VIEW_CHANNEL

        dm_ch = serde.convert(
            {
                "id": "200",
                "type": 1,
                "last_message_id": None,
                "recipients": [{"id": "99", "username": "alice", "discriminator": "0", "avatar": None}],
            },
            channels.ConcreteChannel,
        )
        assert isinstance(dm_ch, channels.DMChannel)
        assert dm_ch.recipient.username == "alice"

    def test_webhooks_components_automod_scheduled_events_interactions(self) -> None:
        wh = serde.convert(
            {"id": "50", "type": 1, "name": "Hook", "avatar": None, "channel_id": "100", "token": "sec"},
            webhooks.ConcreteWebhook,
        )
        assert isinstance(wh, webhooks.IncomingWebhook)
        assert wh.type is webhooks.WebhookType.INCOMING

        row = serde.convert(
            {
                "type": 1,
                "components": [{"type": 2, "style": 1, "label": "Click", "custom_id": "btn_1"}],
            },
            components.TopLevelComponentTypesT,
        )
        assert isinstance(row, components.ActionRowComponent)
        assert isinstance(row.components[0], components.ButtonComponent)

        action = serde.convert(
            {"type": 1, "metadata": {"custom_message": "Blocked"}},
            auto_mod.ConcreteAutoModAction,
        )
        assert isinstance(action, auto_mod.AutoModBlockMessage)

        ev = serde.convert(
            {
                "id": "700",
                "guild_id": "1",
                "name": "Conf",
                "scheduled_start_time": "2026-05-01T12:00:00+00:00",
                "scheduled_end_time": "2026-05-01T13:00:00+00:00",
                "privacy_level": 2,
                "status": 1,
                "entity_type": 3,
                "entity_metadata": {"location": "Berlin"},
            },
            scheduled_events.ConcreteScheduledEvent,
        )
        assert isinstance(ev, scheduled_events.ScheduledExternalEvent)
        assert ev.location == "Berlin"

        meta = serde.convert(
            {
                "id": "800",
                "type": 2,
                "user": {"id": "99", "username": "alice", "discriminator": "0", "avatar": None},
                "authorizing_integration_owners": {"0": "1"},
            },
            messages.ConcreteInteractionMetadata,
        )
        assert isinstance(meta, messages.CommandInteractionMetadata)
        assert meta.authorizing_integration_owners[applications.ApplicationIntegrationType.GUILD_INSTALL] == 1

    def test_partial_message_tri_state_and_role_tags(self) -> None:
        pm_unset = serde.convert({"id": "555", "channel_id": "100", "guild_id": "1"}, messages.PartialMessage)
        assert pm_unset.content is serde.UNSET
        assert pm_unset.edited_timestamp is serde.UNSET
        assert pm_unset.embeds is serde.UNSET
        assert pm_unset.member is serde.UNSET

        pm_set = serde.convert(
            {"id": "555", "channel_id": "100", "content": "", "edited_timestamp": None},
            messages.PartialMessage,
        )
        assert pm_set.content is None
        assert pm_set.edited_timestamp is None
        assert pm_set.member is None

        role = serde.convert(
            {
                "id": "33",
                "name": "Booster",
                "color": 0,
                "hoist": True,
                "position": 1,
                "permissions": "8",
                "managed": True,
                "mentionable": False,
                "tags": {"premium_subscriber": None, "guild_connections": None},
            },
            guilds.Role,
        )
        assert role.is_premium_subscriber_role is True
        assert role.is_guild_linked_role is True

    def test_gateway_guild_audit_log_template_and_embed_helpers(self) -> None:
        gw = guilds.deserialize_gateway_guild(
            {
                "id": "1",
                "name": "Server",
                "icon": None,
                "owner_id": "99",
                "afk_channel_id": None,
                "afk_timeout": 300,
                "verification_level": 1,
                "default_message_notifications": 0,
                "explicit_content_filter": 0,
                "roles": [
                    {
                        "id": "1",
                        "name": "@everyone",
                        "color": 0,
                        "hoist": False,
                        "position": 0,
                        "permissions": "0",
                        "managed": False,
                        "mentionable": False,
                    }
                ],
                "emojis": [{"id": "501", "name": "party", "animated": False}],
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
                "channels": [
                    {
                        "id": "10",
                        "type": 0,
                        "name": "chat",
                        "position": 0,
                        "permission_overwrites": [],
                    }
                ],
                "members": [
                    {
                        "user": {"id": "99", "username": "alice", "discriminator": "0", "avatar": None},
                        "roles": [],
                        "joined_at": "2024-01-01T00:00:00+00:00",
                        "deaf": False,
                        "mute": False,
                    }
                ],
            },
            user_id=snowflakes.Snowflake(99),
        )
        assert gw.guild.id == 1
        assert gw.roles[snowflakes.Snowflake(1)].guild_id == 1
        assert gw.emojis[snowflakes.Snowflake(501)].guild_id == 1
        assert gw.channels is not None and gw.channels[snowflakes.Snowflake(10)].guild_id == 1
        assert gw.members is not None and snowflakes.Snowflake(1) in gw.members[snowflakes.Snowflake(99)].role_ids

        log = audit_logs.deserialize_audit_log(
            {
                "audit_log_entries": [
                    {
                        "id": "900",
                        "action_type": 20,
                        "target_id": "99",
                        "user_id": "100",
                        "changes": [{"key": "nick", "old_value": "a", "new_value": "b"}],
                    }
                ],
                "users": [{"id": "99", "username": "alice", "discriminator": "0", "avatar": None}],
            },
            guild_id=snowflakes.Snowflake(1),
        )
        assert len(log) == 1
        assert log[0].id == 900
        assert log.entries[snowflakes.Snowflake(900)].changes[0].new_value == "b"
        assert log.users[snowflakes.Snowflake(99)].username == "alice"

        tmpl = templates.deserialize_template(
            {
                "code": "abc123",
                "name": "Starter",
                "description": None,
                "usage_count": 3,
                "creator_id": "99",
                "creator": {"id": "99", "username": "alice", "discriminator": "0", "avatar": None},
                "created_at": "2024-01-01T00:00:00+00:00",
                "updated_at": "2024-01-02T00:00:00+00:00",
                "source_guild_id": "1",
                "serialized_source_guild": {
                    "name": "Template Guild",
                    "description": None,
                    "verification_level": 0,
                    "default_message_notifications": 0,
                    "explicit_content_filter": 0,
                    "preferred_locale": "en-US",
                    "afk_timeout": 60,
                    "roles": [],
                    "channels": [],
                    "afk_channel_id": None,
                    "system_channel_id": None,
                    "system_channel_flags": 0,
                    "icon_hash": None,
                },
                "is_dirty": False,
            }
        )
        assert tmpl.code == "abc123"
        assert tmpl.source_guild.id == 1

        embed = embeds.Embed(title="Hello", description="World", color=0x123456)
        embed.add_field(name="F1", value="V1", inline=True)
        payload, attachments = embeds.serialize_embed(embed)
        assert payload["title"] == "Hello"
        assert payload["color"] == 0x123456
        assert payload["fields"] == [{"name": "F1", "value": "V1", "inline": True}]
        assert attachments == []
