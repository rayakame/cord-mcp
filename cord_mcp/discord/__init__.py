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
"""A sane Python framework for writing modern Discord bots.

To get started, you will want to initialize an instance of [`cord_mcp.discord.impl.gateway_bot.GatewayBot`][]
for writing a gateway based bot, or [`cord_mcp.discord.impl.rest.RESTApp`][] if you only need to use
the REST API.
"""

from __future__ import annotations

from cord_mcp.discord import api, applications, events, files, impl, serde, snowflakes
from cord_mcp.discord._about import (
    __author__,
    __ci__,
    __copyright__,
    __coverage__,
    __discord_invite__,
    __docs__,
    __email__,
    __git_sha1__,
    __issue_tracker__,
    __license__,
    __maintainer__,
    __url__,
    __version__,
)
from cord_mcp.discord.applications import (
    ActivityInstance,
    ActivityLocation,
    ActivityLocationKind,
    Application,
    ApplicationContextType,
    ApplicationEventWebhookStatus,
    ApplicationEventWebhookType,
    ApplicationFlags,
    ApplicationIntegrationType,
    ApplicationRoleConnectionMetadataRecord,
    ApplicationRoleConnectionMetadataRecordType,
    InviteApplication,
    OAuth2Scope,
    OwnGuild,
    Team,
    TeamMember,
    TeamMembershipState,
    TokenType,
)
from cord_mcp.discord.audit_logs import *
from cord_mcp.discord.auto_mod import *
from cord_mcp.discord.capabilities import *
from cord_mcp.discord.channels import *
from cord_mcp.discord.colors import *
from cord_mcp.discord.colours import *
from cord_mcp.discord.components import *
from cord_mcp.discord.embeds import *
from cord_mcp.discord.emojis import *
from cord_mcp.discord.errors import *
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
from cord_mcp.discord.files import URL, Bytes, File, LazyByteIteratorish, Pathish, Rawish, Resourceish
from cord_mcp.discord.guilds import *
from cord_mcp.discord.impl import GatewayBot, RESTApp
from cord_mcp.discord.intents import *
from cord_mcp.discord.invites import *
from cord_mcp.discord.iterators import *
from cord_mcp.discord.locales import *
from cord_mcp.discord.messages import *
from cord_mcp.discord.permissions import *
from cord_mcp.discord.polls import *
from cord_mcp.discord.presences import *
from cord_mcp.discord.scheduled_events import *
from cord_mcp.discord.serde import UNSET, UnsetNoneOr, UnsetOr, UnsetType
from cord_mcp.discord.sessions import *
from cord_mcp.discord.snowflakes import (
    SearchableSnowflakeish,
    SearchableSnowflakeishOr,
    Snowflake,
    Snowflakeish,
    SnowflakeishOr,
    SnowflakeishSequence,
    Unique,
)
from cord_mcp.discord.soundboard import *
from cord_mcp.discord.stage_instances import *
from cord_mcp.discord.stickers import *
from cord_mcp.discord.templates import *
from cord_mcp.discord.traits import *
from cord_mcp.discord.users import *
from cord_mcp.discord.voices import *
from cord_mcp.discord.webhooks import *
