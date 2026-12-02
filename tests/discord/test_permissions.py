# Copyright (c) 2020 Nekokatt
# Copyright (c) 2021-present davfsa
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
from __future__ import annotations

import datetime
from unittest import mock

from cord_mcp.discord import channels, colors, guilds, permissions, snowflakes
from cord_mcp.discord.permissions import (
    Permissions,
    calculate_base_permissions,
    calculate_channel_permissions,
    calculate_member_permissions,
)


def _make_role(role_id: int, perms: Permissions, guild_id: int = 100) -> guilds.Role:
    return guilds.Role(
        id=snowflakes.Snowflake(role_id),
        name=f"role-{role_id}",
        color=colors.Color(0),
        colors=mock.Mock(),
        guild_id=snowflakes.Snowflake(guild_id),
        is_hoisted=False,
        icon_hash=None,
        unicode_emoji=None,
        is_managed=False,
        is_mentionable=False,
        permissions=perms,
        position=0,
        bot_id=None,
        integration_id=None,
        is_premium_subscriber_role=False,
        subscription_listing_id=None,
        is_available_for_purchase=False,
        is_guild_linked_role=False,
    )


def _ow(
    target_id: int,
    ow_type: channels.PermissionOverwriteType,
    *,
    allow: Permissions = Permissions.NONE,
    deny: Permissions = Permissions.NONE,
) -> channels.PermissionOverwrite:
    return channels.PermissionOverwrite(id=snowflakes.Snowflake(target_id), type=ow_type, allow=allow, deny=deny)


class TestPermissions:
    def test_all_permissions(self):
        all_perms = permissions.Permissions.all_permissions()

        assert isinstance(all_perms, permissions.Permissions)
        assert all_perms == 8866461766385663


class TestEffectivePermissionsCalculator:
    def test_owner_gets_all_base_and_channel_permissions(self):
        roles = {snowflakes.Snowflake(100): _make_role(100, Permissions.NONE)}
        overwrites = {
            snowflakes.Snowflake(100): _ow(
                100, channels.PermissionOverwriteType.ROLE, deny=Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES
            )
        }

        assert (
            calculate_base_permissions(999, (), guild_id=100, owner_id=999, roles=roles)
            == Permissions.all_permissions()
        )
        assert (
            calculate_channel_permissions(
                999,
                (),
                guild_id=100,
                owner_id=999,
                roles=roles,
                permission_overwrites=overwrites,
                channel_type=channels.ChannelType.GUILD_TEXT,
                communication_disabled_until=datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1),
            )
            == Permissions.all_permissions()
        )

    def test_administrator_grants_all_permissions_and_bypasses_overwrites_and_timeout(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(100, Permissions.VIEW_CHANNEL),
            snowflakes.Snowflake(200): _make_role(200, Permissions.ADMINISTRATOR),
        }
        overwrites = {
            snowflakes.Snowflake(100): _ow(100, channels.PermissionOverwriteType.ROLE, deny=Permissions.VIEW_CHANNEL),
            snowflakes.Snowflake(555): _ow(555, channels.PermissionOverwriteType.MEMBER, deny=Permissions.VIEW_CHANNEL),
        }

        assert (
            calculate_base_permissions(555, [200], guild_id=100, owner_id=999, roles=roles)
            == Permissions.all_permissions()
        )
        assert (
            calculate_channel_permissions(
                555,
                [200],
                guild_id=100,
                owner_id=999,
                roles=roles,
                permission_overwrites=overwrites,
                channel_type=channels.ChannelType.GUILD_TEXT,
                communication_disabled_until=datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1),
            )
            == Permissions.all_permissions()
        )

    def test_role_overwrite_aggregation_allow_beats_deny_regardless_of_order(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(100, Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES),
            snowflakes.Snowflake(201): _make_role(201, Permissions.NONE),
            snowflakes.Snowflake(202): _make_role(202, Permissions.NONE),
        }
        overwrites = {
            snowflakes.Snowflake(201): _ow(201, channels.PermissionOverwriteType.ROLE, allow=Permissions.SEND_MESSAGES),
            snowflakes.Snowflake(202): _ow(202, channels.PermissionOverwriteType.ROLE, deny=Permissions.SEND_MESSAGES),
        }

        perms_a = calculate_channel_permissions(
            555,
            [201, 202],
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites=overwrites,
            channel_type=channels.ChannelType.GUILD_TEXT,
        )
        perms_b = calculate_channel_permissions(
            555,
            [202, 201],
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites=overwrites,
            channel_type=channels.ChannelType.GUILD_TEXT,
        )

        assert perms_a == perms_b
        assert perms_a & Permissions.SEND_MESSAGES

    def test_everyone_then_role_then_member_overwrite_hierarchy(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(
                100, Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES | Permissions.ADD_REACTIONS
            ),
            snowflakes.Snowflake(201): _make_role(201, Permissions.NONE),
        }
        overwrites = {
            snowflakes.Snowflake(100): _ow(
                100, channels.PermissionOverwriteType.ROLE, deny=Permissions.SEND_MESSAGES | Permissions.ADD_REACTIONS
            ),
            snowflakes.Snowflake(201): _ow(
                201, channels.PermissionOverwriteType.ROLE, allow=Permissions.SEND_MESSAGES | Permissions.ADD_REACTIONS
            ),
            snowflakes.Snowflake(555): _ow(
                555,
                channels.PermissionOverwriteType.MEMBER,
                deny=Permissions.ADD_REACTIONS,
                allow=Permissions.EMBED_LINKS,
            ),
        }

        perms = calculate_channel_permissions(
            555,
            [201],
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites=overwrites,
            channel_type=channels.ChannelType.GUILD_TEXT,
        )
        assert perms & Permissions.SEND_MESSAGES
        assert perms & Permissions.EMBED_LINKS
        assert not (perms & Permissions.ADD_REACTIONS)

    def test_missing_view_channel_returns_none_unless_apply_implicit_false(self):
        roles = {snowflakes.Snowflake(100): _make_role(100, Permissions.SEND_MESSAGES | Permissions.EMBED_LINKS)}

        assert (
            calculate_channel_permissions(
                555,
                (),
                guild_id=100,
                owner_id=999,
                roles=roles,
                permission_overwrites={},
                channel_type=channels.ChannelType.GUILD_TEXT,
            )
            == Permissions.NONE
        )
        raw = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_TEXT,
            apply_implicit=False,
        )
        assert raw == (Permissions.SEND_MESSAGES | Permissions.EMBED_LINKS)

    def test_voice_channel_missing_connect_masks_voice_permissions(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(
                100,
                Permissions.VIEW_CHANNEL
                | Permissions.SPEAK
                | Permissions.STREAM
                | Permissions.USE_VOICE_ACTIVITY
                | Permissions.MUTE_MEMBERS
                | Permissions.SEND_VOICE_MESSAGES
                | Permissions.READ_MESSAGE_HISTORY,
            )
        }

        perms = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_VOICE,
        )
        assert perms == (Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY)

    def test_text_channel_missing_send_messages_masks_dependent_permissions(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(
                100,
                Permissions.VIEW_CHANNEL
                | Permissions.READ_MESSAGE_HISTORY
                | Permissions.SEND_TTS_MESSAGES
                | Permissions.MENTION_ROLES
                | Permissions.EMBED_LINKS
                | Permissions.ATTACH_FILES
                | Permissions.SEND_POLLS
                | Permissions.SEND_VOICE_MESSAGES,
            )
        }

        perms = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_TEXT,
        )
        assert perms == (Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY)

    def test_locked_thread_masks_send_messages_in_threads_without_manage_threads(self):
        base = (
            Permissions.VIEW_CHANNEL
            | Permissions.SEND_MESSAGES_IN_THREADS
            | Permissions.EMBED_LINKS
            | Permissions.SEND_POLLS
            | Permissions.SEND_VOICE_MESSAGES
            | Permissions.ADD_REACTIONS
        )
        roles = {snowflakes.Snowflake(100): _make_role(100, base)}

        locked_perms = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_PUBLIC_THREAD,
            is_thread=True,
            is_thread_locked=True,
        )
        assert not (locked_perms & Permissions.SEND_MESSAGES_IN_THREADS)
        assert not (locked_perms & Permissions.EMBED_LINKS)
        assert not (locked_perms & Permissions.SEND_POLLS)
        assert not (locked_perms & Permissions.SEND_VOICE_MESSAGES)
        assert locked_perms & Permissions.ADD_REACTIONS

        mod_roles = {snowflakes.Snowflake(100): _make_role(100, base | Permissions.MANAGE_THREADS)}
        mod_perms = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=mod_roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_PUBLIC_THREAD,
            is_thread=True,
            is_thread_locked=True,
        )
        assert mod_perms & Permissions.SEND_MESSAGES_IN_THREADS
        assert mod_perms & Permissions.EMBED_LINKS
        assert mod_perms & Permissions.SEND_POLLS

    def test_active_timeout_masks_to_view_and_read_history(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(
                100,
                Permissions.VIEW_CHANNEL
                | Permissions.READ_MESSAGE_HISTORY
                | Permissions.SEND_MESSAGES
                | Permissions.ADD_REACTIONS,
            )
        }
        future = datetime.datetime.now(datetime.UTC) + datetime.timedelta(minutes=30)
        past = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=30)

        timed_out = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_TEXT,
            communication_disabled_until=future,
        )
        assert timed_out == (Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY)

        expired = calculate_channel_permissions(
            555,
            (),
            guild_id=100,
            owner_id=999,
            roles=roles,
            permission_overwrites={},
            channel_type=channels.ChannelType.GUILD_TEXT,
            communication_disabled_until=past,
        )
        assert expired & Permissions.SEND_MESSAGES

    def test_calculate_member_permissions_with_thread_and_parent_channel(self):
        roles = {
            snowflakes.Snowflake(100): _make_role(100, Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES_IN_THREADS)
        }
        member = mock.Mock(spec=guilds.Member)
        member.id = snowflakes.Snowflake(555)
        member.role_ids = [snowflakes.Snowflake(100)]
        member.raw_communication_disabled_until = None

        parent = mock.Mock(spec=channels.GuildTextChannel)
        parent.permission_overwrites = {
            snowflakes.Snowflake(555): _ow(
                555, channels.PermissionOverwriteType.MEMBER, deny=Permissions.SEND_MESSAGES_IN_THREADS
            )
        }

        thread = mock.Mock(spec=channels.GuildPublicThread)
        thread.parent_id = snowflakes.Snowflake(777)
        thread.type = channels.ChannelType.GUILD_PUBLIC_THREAD
        thread.is_locked = False

        guild = mock.Mock(spec=guilds.GatewayGuild)
        guild.id = snowflakes.Snowflake(100)
        guild.owner_id = snowflakes.Snowflake(999)
        perms = calculate_member_permissions(member, guild, thread, roles=roles, parent_channel=parent)
        assert perms == Permissions.VIEW_CHANNEL
