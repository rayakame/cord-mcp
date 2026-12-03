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
"""`msgspec`-powered Gateway event factory implementation."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("EventFactoryImpl",)

import types
import typing

import msgspec

from cord_mcp.discord import applications as application_models
from cord_mcp.discord import audit_logs as audit_log_models
from cord_mcp.discord import auto_mod as auto_mod_models
from cord_mcp.discord import channels as channel_models
from cord_mcp.discord import colors, errors, serde, snowflakes
from cord_mcp.discord import emojis as emojis_models
from cord_mcp.discord import guilds as guild_models
from cord_mcp.discord import invites as invite_models
from cord_mcp.discord import messages as messages_models
from cord_mcp.discord import presences as presences_models
from cord_mcp.discord import scheduled_events as scheduled_event_models
from cord_mcp.discord import soundboard as soundboard_models
from cord_mcp.discord import stage_instances as stage_models
from cord_mcp.discord import stickers as sticker_models
from cord_mcp.discord import users as user_models
from cord_mcp.discord import voices as voices_models
from cord_mcp.discord.api import event_factory
from cord_mcp.discord.events import (
    auto_mod_events,
    channel_events,
    guild_events,
    lifetime_events,
    member_events,
    message_events,
    poll_events,
    reaction_events,
    role_events,
    scheduled_events,
    shard_events,
    soundboard_events,
    stage_events,
    typing_events,
    user_events,
    voice_events,
)
from cord_mcp.discord.internal import collections, data_binding, time

if typing.TYPE_CHECKING:
    import datetime

    from cord_mcp.discord.api import shard as gateway_shard

_REQUEST_GUILD_MEMBERS_OPCODE: typing.Final[int] = 8


def _deserialize_emoji(emoji_payload: data_binding.JSONObject) -> emojis_models.Emoji:
    if emoji_payload.get("id") is not None:
        return serde.convert(emoji_payload, emojis_models.CustomEmoji)
    return emojis_models.UnicodeEmoji(emoji_payload["name"])


class EventFactoryImpl(event_factory.EventFactory):
    """Stateless `msgspec`-backed Gateway event factory."""

    __slots__: typing.Sequence[str] = ()

    ##################
    # CHANNEL EVENTS #
    ##################

    @typing.override
    def deserialize_guild_channel_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.GuildChannelCreateEvent:
        channel = serde.convert(payload, channel_models.ConcretePermissibleGuildChannel)
        return channel_events.GuildChannelCreateEvent(shard_id=shard.id, channel=channel)

    @typing.override
    def deserialize_guild_channel_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_channel: channel_models.PermissibleGuildChannel | None = None,
    ) -> channel_events.GuildChannelUpdateEvent:
        channel = serde.convert(payload, channel_models.ConcretePermissibleGuildChannel)
        return channel_events.GuildChannelUpdateEvent(shard_id=shard.id, channel=channel, old_channel=old_channel)

    @typing.override
    def deserialize_guild_channel_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.GuildChannelDeleteEvent:
        channel = serde.convert(payload, channel_models.ConcretePermissibleGuildChannel)
        return channel_events.GuildChannelDeleteEvent(shard_id=shard.id, channel=channel)

    @typing.override
    def deserialize_channel_pins_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.PinsUpdateEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        last_pin_timestamp: datetime.datetime | None = (
            time.iso8601_datetime_string_to_datetime(raw)
            if (raw := payload.get("last_pin_timestamp")) is not None
            else None
        )

        if "guild_id" in payload:
            return channel_events.GuildPinsUpdateEvent(
                shard_id=shard.id,
                channel_id=channel_id,
                guild_id=snowflakes.Snowflake(payload["guild_id"]),
                last_pin_timestamp=last_pin_timestamp,
            )

        return channel_events.DMPinsUpdateEvent(
            shard_id=shard.id, channel_id=channel_id, last_pin_timestamp=last_pin_timestamp
        )

    @typing.override
    def deserialize_guild_thread_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.GuildThreadCreateEvent:
        thread = serde.convert(payload, channel_models.ConcreteThreadChannel)
        return channel_events.GuildThreadCreateEvent(shard_id=shard.id, thread=thread)

    @typing.override
    def deserialize_guild_thread_access_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.GuildThreadAccessEvent:
        thread = serde.convert(payload, channel_models.ConcreteThreadChannel)
        return channel_events.GuildThreadAccessEvent(shard_id=shard.id, thread=thread)

    @typing.override
    def deserialize_guild_thread_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_thread: channel_models.GuildThreadChannel | None = None,
    ) -> channel_events.GuildThreadUpdateEvent:
        thread = serde.convert(payload, channel_models.ConcreteThreadChannel)
        return channel_events.GuildThreadUpdateEvent(shard_id=shard.id, thread=thread, old_thread=old_thread)

    @typing.override
    def deserialize_guild_thread_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.GuildThreadDeleteEvent:
        return channel_events.GuildThreadDeleteEvent(
            shard_id=shard.id,
            thread_id=snowflakes.Snowflake(payload["id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            parent_id=snowflakes.Snowflake(payload["parent_id"]),
            type=channel_models.ChannelType(payload["type"]),
        )

    @typing.override
    def deserialize_thread_members_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.ThreadMembersUpdateEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        thread_id = snowflakes.Snowflake(payload["id"])

        added_members: dict[snowflakes.Snowflake, channel_models.ThreadMember] = {}
        guild_members: dict[snowflakes.Snowflake, guild_models.Member] = {}
        guild_presences: dict[snowflakes.Snowflake, presences_models.MemberPresence] = {}
        if raw_added_members := payload.get("added_members"):
            for member_payload in raw_added_members:
                member = serde.convert({**member_payload, "id": thread_id}, channel_models.ThreadMember)
                added_members[member.user_id] = member
                if guild_member_payload := member_payload.get("member"):
                    guild_members[member.user_id] = serde.convert(
                        {**guild_member_payload, "guild_id": guild_id}, guild_models.Member
                    )
                if presence_payload := member_payload.get("presence"):
                    guild_presences[member.user_id] = serde.convert(
                        {**presence_payload, "guild_id": guild_id}, presences_models.MemberPresence
                    )

        removed_member_ids = (
            [snowflakes.Snowflake(m) for m in raw_removed_members]
            if (raw_removed_members := payload.get("removed_member_ids"))
            else []
        )

        return channel_events.ThreadMembersUpdateEvent(
            shard_id=shard.id,
            thread_id=thread_id,
            guild_id=guild_id,
            added_members=added_members,
            removed_member_ids=removed_member_ids,
            approximate_member_count=payload["member_count"],
            guild_members=guild_members,
            guild_presences=guild_presences,
        )

    @typing.override
    def deserialize_thread_list_sync_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.ThreadListSyncEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        channel_ids = (
            [snowflakes.Snowflake(x) for x in raw_channel_ids]
            if (raw_channel_ids := payload.get("channel_ids"))
            else None
        )

        members = {m.thread_id: m for m in serde.convert(payload["members"], list[channel_models.ThreadMember])}
        threads: dict[snowflakes.Snowflake, channel_models.GuildThreadChannel] = {}
        for thread_payload in payload["threads"]:
            thread = serde.convert({**thread_payload, "guild_id": guild_id}, channel_models.ConcreteThreadChannel)
            if thread.member is None and (member := members.get(thread.id)) is not None:
                thread = msgspec.structs.replace(thread, member=member)
            threads[thread.id] = thread

        return channel_events.ThreadListSyncEvent(
            shard_id=shard.id, guild_id=guild_id, channel_ids=channel_ids, threads=threads
        )

    @typing.override
    def deserialize_webhook_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.WebhookUpdateEvent:
        return channel_events.WebhookUpdateEvent(
            shard_id=shard.id,
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
        )

    @typing.override
    def deserialize_invite_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> channel_events.InviteCreateEvent:
        invite = serde.convert(payload, invite_models.InviteWithMetadata)
        return channel_events.InviteCreateEvent(shard_id=shard.id, invite=invite)

    @typing.override
    def deserialize_invite_delete_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_invite: invite_models.InviteWithMetadata | None = None,
    ) -> channel_events.InviteDeleteEvent:
        if "guild_id" not in payload:
            msg = "Expected guild invite delete, but received unexpected payload"
            raise errors.UnrecognisedEntityError(msg)

        return channel_events.InviteDeleteEvent(
            shard_id=shard.id,
            code=payload["code"],
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            old_invite=old_invite,
        )

    #################
    # TYPING EVENTS #
    #################

    @typing.override
    def deserialize_typing_start_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> typing_events.TypingEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        timestamp = time.unix_epoch_to_datetime(payload["timestamp"], is_millis=False)

        if "guild_id" in payload:
            guild_id = snowflakes.Snowflake(payload["guild_id"])
            member = serde.convert({**payload["member"], "guild_id": guild_id}, guild_models.Member)
            return typing_events.GuildTypingEvent(
                shard_id=shard.id, channel_id=channel_id, guild_id=guild_id, timestamp=timestamp, member=member
            )

        return typing_events.DMTypingEvent(
            shard_id=shard.id,
            channel_id=channel_id,
            user_id=snowflakes.Snowflake(payload["user_id"]),
            timestamp=timestamp,
        )

    ################
    # GUILD EVENTS #
    ################

    @typing.override
    def deserialize_guild_available_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.GuildAvailableEvent:
        gd = guild_models.deserialize_gateway_guild(payload, user_id=shard.get_user_id())
        return guild_events.GuildAvailableEvent(
            shard_id=shard.id,
            guild=gd.guild,
            emojis=gd.emojis,
            roles=gd.roles,
            channels=gd.channels or {},
            members=gd.members or {},
            presences=gd.presences or {},
            stickers=gd.stickers,
            soundboard_sounds=gd.soundboard_sounds,
            threads=gd.threads or {},
            voice_states=gd.voice_states or {},
        )

    @typing.override
    def deserialize_guild_join_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.GuildJoinEvent:
        gd = guild_models.deserialize_gateway_guild(payload, user_id=shard.get_user_id())
        return guild_events.GuildJoinEvent(
            shard_id=shard.id,
            guild=gd.guild,
            emojis=gd.emojis,
            roles=gd.roles,
            channels=gd.channels or {},
            members=gd.members or {},
            presences=gd.presences or {},
            stickers=gd.stickers,
            soundboard_sounds=gd.soundboard_sounds,
            threads=gd.threads or {},
            voice_states=gd.voice_states or {},
        )

    @typing.override
    def deserialize_guild_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_guild: guild_models.GatewayGuild | None = None,
    ) -> guild_events.GuildUpdateEvent:
        gd = guild_models.deserialize_gateway_guild(payload, user_id=shard.get_user_id())
        return guild_events.GuildUpdateEvent(
            shard_id=shard.id,
            guild=gd.guild,
            emojis=gd.emojis,
            roles=gd.roles,
            stickers=gd.stickers,
            old_guild=old_guild,
        )

    @typing.override
    def deserialize_guild_leave_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_guild: guild_models.GatewayGuild | None = None,
    ) -> guild_events.GuildLeaveEvent:
        return guild_events.GuildLeaveEvent(
            shard_id=shard.id, guild_id=snowflakes.Snowflake(payload["id"]), old_guild=old_guild
        )

    @typing.override
    def deserialize_guild_unavailable_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.GuildUnavailableEvent:
        return guild_events.GuildUnavailableEvent(shard_id=shard.id, guild_id=snowflakes.Snowflake(payload["id"]))

    @typing.override
    def deserialize_guild_ban_add_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.BanCreateEvent:
        return guild_events.BanCreateEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            user=serde.convert(payload["user"], user_models.User),
        )

    @typing.override
    def deserialize_guild_ban_remove_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.BanDeleteEvent:
        return guild_events.BanDeleteEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            user=serde.convert(payload["user"], user_models.User),
        )

    @typing.override
    def deserialize_guild_emojis_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_emojis: typing.Sequence[emojis_models.KnownCustomEmoji] | None = None,
    ) -> guild_events.EmojisUpdateEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        emojis = [
            serde.convert({**emoji, "guild_id": guild_id}, emojis_models.KnownCustomEmoji)
            for emoji in payload["emojis"]
        ]
        return guild_events.EmojisUpdateEvent(
            shard_id=shard.id, guild_id=guild_id, emojis=emojis, old_emojis=old_emojis
        )

    @typing.override
    def deserialize_guild_stickers_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_stickers: typing.Sequence[sticker_models.GuildSticker] | None = None,
    ) -> guild_events.StickersUpdateEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        stickers = serde.convert(payload["stickers"], list[sticker_models.GuildSticker])
        return guild_events.StickersUpdateEvent(
            shard_id=shard.id, guild_id=guild_id, stickers=stickers, old_stickers=old_stickers
        )

    @typing.override
    def deserialize_integration_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.IntegrationCreateEvent:
        return guild_events.IntegrationCreateEvent(
            shard_id=shard.id, integration=serde.convert(payload, guild_models.Integration)
        )

    @typing.override
    def deserialize_integration_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.IntegrationDeleteEvent:
        application_id = (
            snowflakes.Snowflake(raw_app_id) if (raw_app_id := payload.get("application_id")) is not None else None
        )
        return guild_events.IntegrationDeleteEvent(
            id=snowflakes.Snowflake(payload["id"]),
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            application_id=application_id,
        )

    @typing.override
    def deserialize_integration_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.IntegrationUpdateEvent:
        return guild_events.IntegrationUpdateEvent(
            shard_id=shard.id, integration=serde.convert(payload, guild_models.Integration)
        )

    @typing.override
    def deserialize_presence_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_presence: presences_models.MemberPresence | None = None,
    ) -> guild_events.PresenceUpdateEvent:
        presence = serde.convert(payload, presences_models.MemberPresence)
        user_payload = payload["user"]
        user = serde.convert(user_payload, user_models.PartialUser) if len(user_payload) > 1 else None
        return guild_events.PresenceUpdateEvent(
            shard_id=shard.id, presence=presence, user=user, old_presence=old_presence
        )

    @typing.override
    def deserialize_audit_log_entry_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> guild_events.AuditLogEntryCreateEvent:
        return guild_events.AuditLogEntryCreateEvent(
            shard_id=shard.id, entry=audit_log_models.deserialize_audit_log_entry(payload)
        )

    #################
    # MEMBER EVENTS #
    #################

    @typing.override
    def deserialize_guild_member_add_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> member_events.MemberCreateEvent:
        return member_events.MemberCreateEvent(shard_id=shard.id, member=serde.convert(payload, guild_models.Member))

    @typing.override
    def deserialize_guild_member_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_member: guild_models.Member | None = None,
    ) -> member_events.MemberUpdateEvent:
        return member_events.MemberUpdateEvent(
            shard_id=shard.id, member=serde.convert(payload, guild_models.Member), old_member=old_member
        )

    @typing.override
    def deserialize_guild_member_remove_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_member: guild_models.Member | None = None,
    ) -> member_events.MemberDeleteEvent:
        return member_events.MemberDeleteEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            user=serde.convert(payload["user"], user_models.User),
            old_member=old_member,
        )

    ###############
    # ROLE EVENTS #
    ###############

    @typing.override
    def deserialize_guild_role_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> role_events.RoleCreateEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        role = serde.convert({**payload["role"], "guild_id": guild_id}, guild_models.Role)
        return role_events.RoleCreateEvent(shard_id=shard.id, role=role)

    @typing.override
    def deserialize_guild_role_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_role: guild_models.Role | None = None,
    ) -> role_events.RoleUpdateEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        role = serde.convert({**payload["role"], "guild_id": guild_id}, guild_models.Role)
        return role_events.RoleUpdateEvent(shard_id=shard.id, role=role, old_role=old_role)

    @typing.override
    def deserialize_guild_role_delete_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_role: guild_models.Role | None = None,
    ) -> role_events.RoleDeleteEvent:
        return role_events.RoleDeleteEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            role_id=snowflakes.Snowflake(payload["role_id"]),
            old_role=old_role,
        )

    ##########################
    # SCHEDULED EVENT EVENTS #
    ##########################

    @typing.override
    def deserialize_scheduled_event_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> scheduled_events.ScheduledEventCreateEvent:
        return scheduled_events.ScheduledEventCreateEvent(
            shard_id=shard.id, event=serde.convert(payload, scheduled_event_models.ConcreteScheduledEvent)
        )

    @typing.override
    def deserialize_scheduled_event_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> scheduled_events.ScheduledEventUpdateEvent:
        return scheduled_events.ScheduledEventUpdateEvent(
            shard_id=shard.id, event=serde.convert(payload, scheduled_event_models.ConcreteScheduledEvent)
        )

    @typing.override
    def deserialize_scheduled_event_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> scheduled_events.ScheduledEventDeleteEvent:
        return scheduled_events.ScheduledEventDeleteEvent(
            shard_id=shard.id, event=serde.convert(payload, scheduled_event_models.ConcreteScheduledEvent)
        )

    @typing.override
    def deserialize_scheduled_event_user_add_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> scheduled_events.ScheduledEventUserAddEvent:
        return scheduled_events.ScheduledEventUserAddEvent(
            shard_id=shard.id,
            event_id=snowflakes.Snowflake(payload["guild_scheduled_event_id"]),
            user_id=snowflakes.Snowflake(payload["user_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
        )

    @typing.override
    def deserialize_scheduled_event_user_remove_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> scheduled_events.ScheduledEventUserRemoveEvent:
        return scheduled_events.ScheduledEventUserRemoveEvent(
            shard_id=shard.id,
            event_id=snowflakes.Snowflake(payload["guild_scheduled_event_id"]),
            user_id=snowflakes.Snowflake(payload["user_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
        )

    ###################
    # LIFETIME EVENTS #
    ###################

    @typing.override
    def deserialize_starting_event(self) -> lifetime_events.StartingEvent:
        return lifetime_events.StartingEvent()

    @typing.override
    def deserialize_started_event(self) -> lifetime_events.StartedEvent:
        return lifetime_events.StartedEvent()

    @typing.override
    def deserialize_stopping_event(self) -> lifetime_events.StoppingEvent:
        return lifetime_events.StoppingEvent()

    @typing.override
    def deserialize_stopped_event(self) -> lifetime_events.StoppedEvent:
        return lifetime_events.StoppedEvent()

    ##################
    # MESSAGE EVENTS #
    ##################

    @typing.override
    def deserialize_message_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> message_events.MessageCreateEvent:
        message = serde.convert(payload, messages_models.Message)
        if message.guild_id is None:
            return message_events.DMMessageCreateEvent(shard_id=shard.id, message=message)
        return message_events.GuildMessageCreateEvent(shard_id=shard.id, message=message)

    @typing.override
    def deserialize_message_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_message: messages_models.PartialMessage | None = None,
    ) -> message_events.MessageUpdateEvent:
        message = serde.convert(payload, messages_models.PartialMessage)
        if message.guild_id is None:
            return message_events.DMMessageUpdateEvent(shard_id=shard.id, message=message, old_message=old_message)
        return message_events.GuildMessageUpdateEvent(shard_id=shard.id, message=message, old_message=old_message)

    @typing.override
    def deserialize_message_delete_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_message: messages_models.Message | None = None,
    ) -> message_events.MessageDeleteEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        message_id = snowflakes.Snowflake(payload["id"])

        if "guild_id" in payload:
            return message_events.GuildMessageDeleteEvent(
                shard_id=shard.id,
                channel_id=channel_id,
                message_id=message_id,
                guild_id=snowflakes.Snowflake(payload["guild_id"]),
                old_message=old_message,
            )

        return message_events.DMMessageDeleteEvent(
            shard_id=shard.id, channel_id=channel_id, message_id=message_id, old_message=old_message
        )

    @typing.override
    def deserialize_guild_message_delete_bulk_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_messages: typing.Mapping[snowflakes.Snowflake, messages_models.Message] | None = None,
    ) -> message_events.GuildBulkMessageDeleteEvent:
        return message_events.GuildBulkMessageDeleteEvent(
            shard_id=shard.id,
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            message_ids=collections.SnowflakeSet(*(snowflakes.Snowflake(message_id) for message_id in payload["ids"])),
            old_messages=old_messages or {},
        )

    ###################
    # REACTION EVENTS #
    ###################

    @typing.override
    def deserialize_message_reaction_add_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> reaction_events.ReactionAddEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        message_id = snowflakes.Snowflake(payload["message_id"])

        emoji_payload = payload["emoji"]
        raw_emoji_id = emoji_payload.get("id")
        emoji_id = snowflakes.Snowflake(raw_emoji_id) if raw_emoji_id else None
        is_animated = emoji_payload.get("animated", False)
        emoji_name = emojis_models.UnicodeEmoji(emoji_payload["name"]) if not emoji_id else emoji_payload["name"]
        is_burst = payload.get("burst", False)
        burst_colors = [colors.Color.from_hex_code(color) for color in payload.get("burst_colors", ())]

        raw_message_author_id = payload.get("message_author_id")
        message_author_id = snowflakes.Snowflake(raw_message_author_id) if raw_message_author_id else None

        if "member" in payload:
            guild_id = snowflakes.Snowflake(payload["guild_id"])
            member = serde.convert({**payload["member"], "guild_id": guild_id}, guild_models.Member)
            return reaction_events.GuildReactionAddEvent(
                shard_id=shard.id,
                member=member,
                channel_id=channel_id,
                message_id=message_id,
                message_author_id=message_author_id,
                emoji_id=emoji_id,
                emoji_name=emoji_name,
                is_animated=is_animated,
                is_burst=is_burst,
                burst_colors=burst_colors,
            )

        return reaction_events.DMReactionAddEvent(
            shard_id=shard.id,
            channel_id=channel_id,
            message_id=message_id,
            message_author_id=message_author_id,
            user_id=snowflakes.Snowflake(payload["user_id"]),
            emoji_id=emoji_id,
            emoji_name=emoji_name,
            is_animated=is_animated,
            is_burst=is_burst,
            burst_colors=burst_colors,
        )

    def _split_reaction_emoji(
        self, emoji_payload: data_binding.JSONObject, /
    ) -> tuple[snowflakes.Snowflake | None, str | emojis_models.UnicodeEmoji | None]:
        if (emoji_id := emoji_payload.get("id")) is not None:
            return snowflakes.Snowflake(emoji_id), emoji_payload["name"]
        return None, emojis_models.UnicodeEmoji(emoji_payload["name"])

    @typing.override
    def deserialize_message_reaction_remove_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> reaction_events.ReactionDeleteEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        message_id = snowflakes.Snowflake(payload["message_id"])
        user_id = snowflakes.Snowflake(payload["user_id"])
        emoji_id, emoji_name = self._split_reaction_emoji(payload["emoji"])
        is_burst = payload.get("burst", False)

        if "guild_id" in payload:
            return reaction_events.GuildReactionDeleteEvent(
                shard_id=shard.id,
                user_id=user_id,
                guild_id=snowflakes.Snowflake(payload["guild_id"]),
                channel_id=channel_id,
                message_id=message_id,
                emoji_id=emoji_id,
                emoji_name=emoji_name,
                is_burst=is_burst,
            )

        return reaction_events.DMReactionDeleteEvent(
            shard_id=shard.id,
            user_id=user_id,
            channel_id=channel_id,
            message_id=message_id,
            emoji_id=emoji_id,
            emoji_name=emoji_name,
            is_burst=is_burst,
        )

    @typing.override
    def deserialize_message_reaction_remove_all_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> reaction_events.ReactionDeleteAllEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        message_id = snowflakes.Snowflake(payload["message_id"])

        if "guild_id" in payload:
            return reaction_events.GuildReactionDeleteAllEvent(
                shard_id=shard.id,
                guild_id=snowflakes.Snowflake(payload["guild_id"]),
                channel_id=channel_id,
                message_id=message_id,
            )

        return reaction_events.DMReactionDeleteAllEvent(shard_id=shard.id, channel_id=channel_id, message_id=message_id)

    @typing.override
    def deserialize_message_reaction_remove_emoji_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> reaction_events.ReactionDeleteEmojiEvent:
        channel_id = snowflakes.Snowflake(payload["channel_id"])
        message_id = snowflakes.Snowflake(payload["message_id"])
        emoji_id, emoji_name = self._split_reaction_emoji(payload["emoji"])

        if "guild_id" in payload:
            return reaction_events.GuildReactionDeleteEmojiEvent(
                shard_id=shard.id,
                emoji_id=emoji_id,
                emoji_name=emoji_name,
                guild_id=snowflakes.Snowflake(payload["guild_id"]),
                channel_id=channel_id,
                message_id=message_id,
            )

        return reaction_events.DMReactionDeleteEmojiEvent(
            shard_id=shard.id,
            emoji_id=emoji_id,
            emoji_name=emoji_name,
            channel_id=channel_id,
            message_id=message_id,
        )

    ################
    # SHARD EVENTS #
    ################

    @typing.override
    def deserialize_shard_payload_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject, *, name: str
    ) -> shard_events.ShardPayloadEvent:
        return shard_events.ShardPayloadEvent(shard_id=shard.id, payload=types.MappingProxyType(payload), name=name)

    @typing.override
    def deserialize_ready_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> shard_events.ShardReadyEvent:
        app_payload = typing.cast("data_binding.JSONObject", payload.get("application") or {})
        raw_flags = typing.cast("int", app_payload.get("flags_new", app_payload.get("flags", 0)))
        return shard_events.ShardReadyEvent(
            shard_id=shard.id,
            actual_gateway_version=int(payload["v"]),
            resume_gateway_url=payload["resume_gateway_url"],
            session_id=payload["session_id"],
            my_user=serde.convert(payload["user"], user_models.OwnUser),
            unavailable_guilds=[snowflakes.Snowflake(guild["id"]) for guild in payload["guilds"]],
            application_id=snowflakes.Snowflake(app_payload["id"]) if "id" in app_payload else None,
            application_flags=application_models.ApplicationFlags(int(raw_flags)),
        )

    @typing.override
    def deserialize_connected_event(self, shard: gateway_shard.GatewayShard) -> shard_events.ShardConnectedEvent:
        return shard_events.ShardConnectedEvent(shard_id=shard.id)

    @typing.override
    def deserialize_disconnected_event(self, shard: gateway_shard.GatewayShard) -> shard_events.ShardDisconnectedEvent:
        return shard_events.ShardDisconnectedEvent(shard_id=shard.id)

    @typing.override
    def deserialize_resumed_event(self, shard: gateway_shard.GatewayShard) -> shard_events.ShardResumedEvent:
        return shard_events.ShardResumedEvent(shard_id=shard.id)

    @typing.override
    def deserialize_guild_member_chunk_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> shard_events.MemberChunkEvent:
        guild_id = snowflakes.Snowflake(payload["guild_id"])
        members = {
            snowflakes.Snowflake(m["user"]["id"]): serde.convert({**m, "guild_id": guild_id}, guild_models.Member)
            for m in payload["members"]
        }
        not_found = [snowflakes.Snowflake(sn) for sn in payload["not_found"]] if "not_found" in payload else []
        presences = (
            {
                snowflakes.Snowflake(p["user"]["id"]): serde.convert(
                    {**p, "guild_id": guild_id}, presences_models.MemberPresence
                )
                for p in presence_payloads
            }
            if (presence_payloads := payload.get("presences"))
            else {}
        )

        return shard_events.MemberChunkEvent(
            shard_id=shard.id,
            guild_id=guild_id,
            members=members,
            chunk_index=int(payload["chunk_index"]),
            chunk_count=int(payload["chunk_count"]),
            not_found=not_found,
            presences=presences,
            nonce=payload.get("nonce"),
        )

    @typing.override
    def deserialize_channel_info_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> shard_events.ChannelInfoEvent:
        channels: dict[snowflakes.Snowflake, shard_events.ChannelInfo] = {}
        for channel_payload in payload["channels"]:
            channel_id = snowflakes.Snowflake(channel_payload["id"])
            raw_start_time = channel_payload.get("voice_start_time")
            channels[channel_id] = shard_events.ChannelInfo(
                channel_id=channel_id,
                status=channel_payload.get("status"),
                voice_start_time=time.unix_epoch_to_datetime(raw_start_time, is_millis=False)
                if raw_start_time is not None
                else None,
            )

        return shard_events.ChannelInfoEvent(
            shard_id=shard.id, guild_id=snowflakes.Snowflake(payload["guild_id"]), channels=channels
        )

    @typing.override
    def deserialize_rate_limited_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> shard_events.ShardRateLimitedEvent:
        opcode = int(payload["opcode"])
        retry_after = float(payload["retry_after"])
        meta = payload["meta"]

        if opcode == _REQUEST_GUILD_MEMBERS_OPCODE:
            return shard_events.RequestGuildMembersRateLimitedEvent(
                shard_id=shard.id,
                opcode=opcode,
                retry_after=retry_after,
                meta=meta,
                guild_id=snowflakes.Snowflake(meta["guild_id"]),
                nonce=meta.get("nonce"),
            )

        return shard_events.ShardRateLimitedEvent(shard_id=shard.id, opcode=opcode, retry_after=retry_after, meta=meta)

    ###############
    # USER EVENTS #
    ###############

    @typing.override
    def deserialize_own_user_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_user: user_models.OwnUser | None = None,
    ) -> user_events.OwnUserUpdateEvent:
        return user_events.OwnUserUpdateEvent(
            shard_id=shard.id, user=serde.convert(payload, user_models.OwnUser), old_user=old_user
        )

    ################
    # VOICE EVENTS #
    ################

    @typing.override
    def deserialize_voice_state_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_state: voices_models.VoiceState | None = None,
    ) -> voice_events.VoiceStateUpdateEvent:
        state = serde.convert(payload, voices_models.VoiceState)
        return voice_events.VoiceStateUpdateEvent(shard_id=shard.id, state=state, old_state=old_state)

    @typing.override
    def deserialize_voice_channel_start_time_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> voice_events.VoiceChannelStartTimeUpdateEvent:
        raw_start_time = payload.get("voice_start_time")
        voice_start_time = (
            time.unix_epoch_to_datetime(raw_start_time, is_millis=False) if raw_start_time is not None else None
        )
        return voice_events.VoiceChannelStartTimeUpdateEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            channel_id=snowflakes.Snowflake(payload["id"]),
            voice_start_time=voice_start_time,
        )

    @typing.override
    def deserialize_voice_channel_status_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> voice_events.VoiceChannelStatusUpdateEvent:
        return voice_events.VoiceChannelStatusUpdateEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            channel_id=snowflakes.Snowflake(payload["id"]),
            status=payload["status"],
        )

    @typing.override
    def deserialize_voice_channel_effect_send_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> voice_events.VoiceChannelEffectSendEvent:
        emoji = _deserialize_emoji(emoji_payload) if (emoji_payload := payload.get("emoji")) else None
        animation_type = (
            voice_events.VoiceChannelEffectAnimationType(raw_animation_type)
            if (raw_animation_type := payload.get("animation_type")) is not None
            else None
        )
        sound_id = snowflakes.Snowflake(raw_sound_id) if (raw_sound_id := payload.get("sound_id")) is not None else None

        return voice_events.VoiceChannelEffectSendEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            user_id=snowflakes.Snowflake(payload["user_id"]),
            emoji=emoji,
            animation_type=animation_type,
            animation_id=payload.get("animation_id"),
            sound_id=sound_id,
            sound_volume=payload.get("sound_volume"),
        )

    #########################
    # STAGE INSTANCE EVENTS #
    #########################

    @typing.override
    def deserialize_stage_instance_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> stage_events.StageInstanceCreateEvent:
        return stage_events.StageInstanceCreateEvent(
            shard_id=shard.id, stage_instance=serde.convert(payload, stage_models.StageInstance)
        )

    @typing.override
    def deserialize_stage_instance_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> stage_events.StageInstanceUpdateEvent:
        return stage_events.StageInstanceUpdateEvent(
            shard_id=shard.id, stage_instance=serde.convert(payload, stage_models.StageInstance)
        )

    @typing.override
    def deserialize_stage_instance_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> stage_events.StageInstanceDeleteEvent:
        return stage_events.StageInstanceDeleteEvent(
            shard_id=shard.id, stage_instance=serde.convert(payload, stage_models.StageInstance)
        )

    ################
    #  POLL EVENTS #
    ################

    @typing.override
    def deserialize_poll_vote_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> poll_events.PollVoteCreateEvent:
        return poll_events.PollVoteCreateEvent(
            shard_id=shard.id,
            user_id=snowflakes.Snowflake(payload["user_id"]),
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            message_id=snowflakes.Snowflake(payload["message_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]) if "guild_id" in payload else None,
            answer_id=payload["answer_id"],
        )

    @typing.override
    def deserialize_poll_vote_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> poll_events.PollVoteDeleteEvent:
        return poll_events.PollVoteDeleteEvent(
            shard_id=shard.id,
            user_id=snowflakes.Snowflake(payload["user_id"]),
            channel_id=snowflakes.Snowflake(payload["channel_id"]),
            message_id=snowflakes.Snowflake(payload["message_id"]),
            guild_id=snowflakes.Snowflake(payload["guild_id"]) if "guild_id" in payload else None,
            answer_id=payload["answer_id"],
        )

    ###################
    # AUTO-MOD EVENTS #
    ###################

    @typing.override
    def deserialize_auto_mod_rule_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> auto_mod_events.AutoModRuleCreateEvent:
        return auto_mod_events.AutoModRuleCreateEvent(
            shard_id=shard.id, rule=serde.convert(payload, auto_mod_models.AutoModRule)
        )

    @typing.override
    def deserialize_auto_mod_rule_update_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> auto_mod_events.AutoModRuleUpdateEvent:
        return auto_mod_events.AutoModRuleUpdateEvent(
            shard_id=shard.id, rule=serde.convert(payload, auto_mod_models.AutoModRule)
        )

    @typing.override
    def deserialize_auto_mod_rule_delete_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> auto_mod_events.AutoModRuleDeleteEvent:
        return auto_mod_events.AutoModRuleDeleteEvent(
            shard_id=shard.id, rule=serde.convert(payload, auto_mod_models.AutoModRule)
        )

    @typing.override
    def deserialize_auto_mod_action_execution_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> auto_mod_events.AutoModActionExecutionEvent:
        channel_id = payload.get("channel_id")
        message_id = payload.get("message_id")
        alert_message_id = payload.get("alert_system_message_id")
        return auto_mod_events.AutoModActionExecutionEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            action=serde.convert(payload["action"], auto_mod_models.ConcreteAutoModAction),
            rule_id=snowflakes.Snowflake(payload["rule_id"]),
            rule_trigger_type=auto_mod_models.AutoModTriggerType(payload["rule_trigger_type"]),
            user_id=snowflakes.Snowflake(payload["user_id"]),
            channel_id=snowflakes.Snowflake(channel_id) if channel_id else None,
            message_id=snowflakes.Snowflake(message_id) if message_id else None,
            alert_system_message_id=snowflakes.Snowflake(alert_message_id) if alert_message_id is not None else None,
            content=payload.get("content") or None,
            matched_keyword=payload["matched_keyword"],
            matched_content=payload.get("matched_content") or None,
        )

    #####################
    # SOUNDBOARD EVENTS #
    #####################

    @typing.override
    def deserialize_soundboard_sound_create_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> soundboard_events.SoundboardSoundCreateEvent:
        return soundboard_events.SoundboardSoundCreateEvent(
            shard_id=shard.id, sound=serde.convert(payload, soundboard_models.SoundboardSound)
        )

    @typing.override
    def deserialize_soundboard_sound_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_sound: soundboard_models.SoundboardSound | None = None,
    ) -> soundboard_events.SoundboardSoundUpdateEvent:
        return soundboard_events.SoundboardSoundUpdateEvent(
            shard_id=shard.id,
            sound=serde.convert(payload, soundboard_models.SoundboardSound),
            old_sound=old_sound,
        )

    @typing.override
    def deserialize_soundboard_sound_delete_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_sound: soundboard_models.SoundboardSound | None = None,
    ) -> soundboard_events.SoundboardSoundDeleteEvent:
        return soundboard_events.SoundboardSoundDeleteEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            sound_id=snowflakes.Snowflake(payload["sound_id"]),
            old_sound=old_sound,
        )

    @typing.override
    def deserialize_soundboard_sounds_update_event(
        self,
        shard: gateway_shard.GatewayShard,
        payload: data_binding.JSONObject,
        *,
        old_sounds: typing.Sequence[soundboard_models.SoundboardSound] | None = None,
    ) -> soundboard_events.SoundboardSoundsUpdateEvent:
        return soundboard_events.SoundboardSoundsUpdateEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            sounds=serde.convert(payload["soundboard_sounds"], list[soundboard_models.SoundboardSound]),
            old_sounds=old_sounds,
        )

    @typing.override
    def deserialize_soundboard_sounds_event(
        self, shard: gateway_shard.GatewayShard, payload: data_binding.JSONObject
    ) -> soundboard_events.SoundboardSoundsEvent:
        return soundboard_events.SoundboardSoundsEvent(
            shard_id=shard.id,
            guild_id=snowflakes.Snowflake(payload["guild_id"]),
            sounds=serde.convert(payload["soundboard_sounds"], list[soundboard_models.SoundboardSound]),
        )
