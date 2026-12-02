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

from unittest import mock

import pytest

from cord_mcp.discord import guilds, presences
from cord_mcp.discord.events import guild_events


class TestGuildAvailableEvent:
    @pytest.fixture
    def event(self):
        return guild_events.GuildAvailableEvent(
            shard_id=0,
            guild=mock.Mock(guilds.Guild),
            emojis={},
            stickers={},
            soundboard_sounds={},
            roles={},
            channels={},
            members={},
            presences={},
            voice_states={},
            threads={},
        )

    def test_guild_id_property(self, event):
        event.guild.id = 123
        assert event.guild_id == 123


class TestGuildUpdateEvent:
    @pytest.fixture
    def event(self):
        return guild_events.GuildUpdateEvent(
            shard_id=0,
            guild=mock.Mock(guilds.Guild),
            old_guild=mock.Mock(guilds.Guild),
            emojis={},
            stickers={},
            roles={},
        )

    def test_guild_id_property(self, event):
        event.guild.id = 123
        assert event.guild_id == 123

    def test_old_guild_id_property(self, event):
        event.old_guild.id = 123
        assert event.old_guild.id == 123


class TestPresenceUpdateEvent:
    @pytest.fixture
    def event(self):
        return guild_events.PresenceUpdateEvent(
            shard_id=0,
            presence=mock.Mock(presences.MemberPresence),
            old_presence=mock.Mock(presences.MemberPresence),
            user=mock.Mock(),
        )

    def test_user_id_property(self, event):
        event.presence.user_id = 123
        assert event.user_id == 123

    def test_guild_id_property(self, event):
        event.presence.guild_id = 123
        assert event.guild_id == 123

    def test_old_presence(self, event):
        event.old_presence.id = 123
        event.old_presence.guild_id = 456

        assert event.old_presence.id == 123
        assert event.old_presence.guild_id == 456


class TestAuditLogEntryCreateEvent:
    @pytest.fixture
    def event(self):
        return guild_events.AuditLogEntryCreateEvent(shard_id=0, entry=mock.Mock())

    def test_guild_id_property(self, event):
        assert event.guild_id is event.entry.guild_id
