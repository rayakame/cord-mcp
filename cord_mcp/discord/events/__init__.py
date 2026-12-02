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
"""Events that can be fired by Hikari's gateway implementation."""

from __future__ import annotations

from cord_mcp.discord.events.auto_mod_events import *
from cord_mcp.discord.events.base_events import Event, ExceptionEvent
from cord_mcp.discord.events.channel_events import *
from cord_mcp.discord.events.guild_events import *
from cord_mcp.discord.events.lifetime_events import *
from cord_mcp.discord.events.member_events import *
from cord_mcp.discord.events.message_events import *
from cord_mcp.discord.events.poll_events import *
from cord_mcp.discord.events.reaction_events import *
from cord_mcp.discord.events.role_events import *
from cord_mcp.discord.events.scheduled_events import *
from cord_mcp.discord.events.shard_events import *
from cord_mcp.discord.events.soundboard_events import *
from cord_mcp.discord.events.stage_events import *
from cord_mcp.discord.events.typing_events import *
from cord_mcp.discord.events.user_events import *
from cord_mcp.discord.events.voice_events import *
