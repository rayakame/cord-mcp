from __future__ import annotations

import inspect
from unittest import mock

import pytest

import cord_mcp.discord as discord
from cord_mcp.discord import auto_mod, channels, components, emojis, guilds, messages, serde, snowflakes
from cord_mcp.discord.api import rest as rest_api
from cord_mcp.discord.api import special_endpoints as api_special_endpoints
from cord_mcp.discord.impl import special_endpoints as impl_special_endpoints


class TestAutoModBlockMemberInteraction:
    def test_exported_and_deserialized(self) -> None:
        assert "AutoModBlockMemberAction" in auto_mod.__all__
        assert discord.AutoModBlockMemberAction is auto_mod.AutoModBlockMemberAction

        action = serde.convert({"type": 4, "metadata": {}}, auto_mod.ConcreteAutoModAction)
        assert isinstance(action, auto_mod.AutoModBlockMemberAction)
        assert action.type is auto_mod.AutoModActionType.BLOCK_MEMBER_INTERACTION


class TestGuildOnboardingNullEmojiAndExports:
    def test_exports(self) -> None:
        for name in (
            "GuildOnboarding",
            "GuildOnboardingMode",
            "GuildOnboardingPrompt",
            "GuildOnboardingPromptOption",
            "GuildOnboardingPromptType",
        ):
            assert name in guilds.__all__
            assert hasattr(discord, name)

        for builder_name in ("GuildOnboardingPromptBuilder", "GuildOnboardingPromptOptionBuilder"):
            assert builder_name in api_special_endpoints.__all__
            assert builder_name in impl_special_endpoints.__all__

    def test_deserialize_onboarding_with_null_and_empty_emoji(self) -> None:
        payload = {
            "guild_id": "100",
            "default_channel_ids": ["200"],
            "enabled": True,
            "mode": 0,
            "prompts": [
                {
                    "id": "300",
                    "type": 0,
                    "title": "Pick roles",
                    "single_select": False,
                    "required": True,
                    "in_onboarding": True,
                    "options": [
                        {
                            "id": "401",
                            "channel_ids": [],
                            "role_ids": ["501"],
                            "title": "Null emoji dict",
                            "description": None,
                            "emoji": {"id": None, "name": None, "animated": False},
                        },
                        {
                            "id": "402",
                            "channel_ids": [],
                            "role_ids": ["502"],
                            "title": "Explicit None emoji",
                            "description": "desc",
                            "emoji": None,
                        },
                        {
                            "id": "403",
                            "channel_ids": ["200"],
                            "role_ids": [],
                            "title": "Unicode emoji",
                            "description": None,
                            "emoji": {"id": None, "name": "\N{WAVING HAND SIGN}", "animated": False},
                        },
                    ],
                }
            ],
        }

        onboarding = serde.convert(payload, guilds.GuildOnboarding)
        opts = onboarding.prompts[0].options
        assert opts[0].emoji is None
        assert opts[1].emoji is None
        assert isinstance(opts[2].emoji, emojis.UnicodeEmoji)
        assert opts[2].emoji.name == "\N{WAVING HAND SIGN}"


class TestThreadMemberAndIterator:
    def test_deserialize_thread_member_with_and_without_member(self) -> None:
        base_payload = {"id": "111", "user_id": "222", "join_timestamp": "2024-01-01T00:00:00+00:00", "flags": 0}
        tm_without = serde.convert(base_payload, channels.ThreadMember)
        assert tm_without.member is None

        with_member_payload = {
            **base_payload,
            "member": {
                "guild_id": "999",
                "user": {
                    "id": "222",
                    "username": "alice",
                    "discriminator": "0",
                    "global_name": "Alice",
                    "avatar": None,
                },
                "roles": ["333"],
                "joined_at": "2023-06-01T00:00:00+00:00",
                "deaf": False,
                "mute": False,
                "flags": 0,
            },
        }
        tm_with = serde.convert(with_member_payload, channels.ThreadMember)
        assert tm_with.member is not None
        assert tm_with.member.id == snowflakes.Snowflake(222)
        assert tm_with.member.guild_id == snowflakes.Snowflake(999)

    @pytest.mark.asyncio
    async def test_thread_members_iterator_default_omits_with_member(self) -> None:
        request_call = mock.AsyncMock(return_value=[])
        it_default = impl_special_endpoints.ThreadMembersIterator(
            request_call=request_call, channel=123, last_id=serde.UNSET
        )
        assert [x async for x in it_default] == []
        _, kwargs = request_call.call_args
        assert dict(kwargs["query"]) == {"limit": "100"}

        request_call.reset_mock()
        it_with = impl_special_endpoints.ThreadMembersIterator(
            request_call=request_call,
            channel=123,
            last_id=serde.UNSET,
            with_member=True,
        )
        assert [x async for x in it_with] == []
        _, kwargs = request_call.call_args
        assert dict(kwargs["query"]) == {"limit": "100", "with_member": "true"}

    def test_join_thread_annotation_uses_guild_thread_channel(self) -> None:
        sig = inspect.signature(rest_api.RESTClient.join_thread)
        assert "GuildThreadChannel" in str(sig.parameters["channel"].annotation)


class TestComponentsV2AndForwardingAndExports:
    def test_deserialize_button_sku_id(self) -> None:
        row_payload = {
            "type": 1,
            "id": 1,
            "components": [{"type": 2, "id": 2, "style": 6, "sku_id": "9876543210", "disabled": True}],
        }
        rows = serde.convert([row_payload], list[components.TopLevelComponentTypesT])
        row = rows[0]
        assert isinstance(row, components.ActionRowComponent)
        btn = row.components[0]
        assert isinstance(btn, components.ButtonComponent)
        assert btn.sku_id == snowflakes.Snowflake(9876543210)
        assert btn.is_disabled is True

    def test_container_builder_add_section_and_add_separator(self) -> None:
        container = impl_special_endpoints.ContainerComponentBuilder()
        button = impl_special_endpoints.LinkButtonBuilder(url="https://example.com", label="Go")
        text = impl_special_endpoints.TextDisplayComponentBuilder(content="Hello world")

        container.add_section([text], accessory=button, id=10)
        container.add_separator()

        payload, attachments = container.build()
        assert attachments == []
        assert payload["components"][0] == {
            "type": components.ComponentType.SECTION,
            "id": 10,
            "components": [{"type": components.ComponentType.TEXT_DISPLAY, "content": "Hello world"}],
            "accessory": {
                "type": components.ComponentType.BUTTON,
                "style": components.ButtonStyle.LINK,
                "disabled": False,
                "url": "https://example.com",
                "label": "Go",
            },
        }
        assert payload["components"][1] == {"type": components.ComponentType.SEPARATOR}

    def test_partial_message_and_event_exports(self) -> None:
        assert "MessageReferenceType" in messages.__all__
        assert "MessageSnapshot" in messages.__all__
        assert discord.MessageReferenceType is messages.MessageReferenceType
        assert discord.MessageSnapshot is messages.MessageSnapshot

        msg = messages.PartialMessage(id=snowflakes.Snowflake(111), channel_id=snowflakes.Snowflake(222))
        assert msg.content is serde.UNSET
        assert msg.author is serde.UNSET

        assert hasattr(discord, "AutoModActionExecutionEvent")
        assert hasattr(discord, "StageInstanceCreateEvent")
        assert hasattr(discord, "SoundboardSoundCreateEvent")
