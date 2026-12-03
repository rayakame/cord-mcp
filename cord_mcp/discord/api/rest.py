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
"""Provides an interface for REST API implementations to follow."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("RESTClient",)

import abc
import datetime
import typing

import msgspec

from cord_mcp.discord import permissions as permissions_
from cord_mcp.discord import scheduled_events, serde, traits
from cord_mcp.discord.internal import deprecation

if typing.TYPE_CHECKING:
    from cord_mcp.discord import (
        applications,
        audit_logs,
        auto_mod,
        colors,
        emojis,
        files,
        guilds,
        invites,
        iterators,
        locales,
        sessions,
        snowflakes,
        soundboard,
        stage_instances,
        templates,
        voices,
        webhooks,
    )
    from cord_mcp.discord import channels as channels_
    from cord_mcp.discord import embeds as embeds_
    from cord_mcp.discord import messages as messages_
    from cord_mcp.discord import stickers as stickers_
    from cord_mcp.discord import users as users_
    from cord_mcp.discord.api import special_endpoints
    from cord_mcp.discord.internal import time


class RESTClient(traits.NetworkSettingsAware, abc.ABC):
    """Interface for functionality that a REST API implementation provides."""

    __slots__ = ()

    @property
    @abc.abstractmethod
    def is_alive(self) -> bool:
        """Whether this component is alive."""

    @property
    @abc.abstractmethod
    def token_type(self) -> str | applications.TokenType | None:
        """Type of token this client is using for most requests.

        If this is [`None`][] then this client will likely only work
        for some endpoints such as public and webhook ones.
        """

    @abc.abstractmethod
    def set_token(self, token: str) -> None:
        """Replace the authentication token used for following requests."""

    @abc.abstractmethod
    async def close(self) -> None:
        """Close the client session."""

    @abc.abstractmethod
    async def fetch_channel(
        self, channel: snowflakes.SnowflakeishOr[channels_.PartialChannel]
    ) -> channels_.PartialChannel:
        """Fetch a channel.

        Parameters
        ----------
        channel
            The channel to fetch. This may be the object or the ID of an
            existing channel.

        Returns
        -------
        cord_mcp.discord.channels.PartialChannel
            The channel. This will be a _derivative_ of
            [`cord_mcp.discord.channels.PartialChannel`][], depending on the type of
            channel you request for.

            This means that you may get one of
            [`cord_mcp.discord.channels.DMChannel`][],
            [`cord_mcp.discord.channels.GroupDMChannel`][],
            [`cord_mcp.discord.channels.GuildTextChannel`][],
            [`cord_mcp.discord.channels.GuildVoiceChannel`][],
            [`cord_mcp.discord.channels.GuildNewsChannel`][].

            Likewise, the [`cord_mcp.discord.channels.GuildChannel`][] can be used to
            determine if a channel is guild-bound, and
            [`cord_mcp.discord.channels.TextableChannel`][] can be used to determine
            if the channel provides textual functionality to the application.

            You can check for these using the [`isinstance`][]
            builtin function.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_channel_member_permissions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        implicit: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> permissions_.Permissions:
        """Fetch the permissions of a member in a channel.

        The result combines the member's roles with the channel overwrites
        that apply to them. Threads use the overwrites of their parent channel.

        Parameters
        ----------
        channel
            The channel to compute the permissions in. This may be the
            object or the ID of an existing guild channel.
        user
            The member to compute the permissions for. This may be the
            object or the ID of an existing user.
        implicit
            Whether to apply implicit permission masking when the member is
            missing [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][], or
            [`cord_mcp.discord.permissions.Permissions.CONNECT`][] in voice and stage
            channels. Defaults to [`True`][] and is never applied to bots.

        Returns
        -------
        cord_mcp.discord.permissions.Permissions
            The computed permissions.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] permission in the channel,
            or [`cord_mcp.discord.permissions.Permissions.CONNECT`][] in voice and stage channels.
        cord_mcp.discord.errors.NotFoundError
            If the channel or the user is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_channel_role_permissions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        implicit: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> permissions_.Permissions:
        """Fetch the permissions a role grants in a channel.

        The result combines the role with `@everyone` and the channel
        overwrites of both. Other roles and member specific overwrites are
        not included. Threads use the overwrites of their parent channel.

        Parameters
        ----------
        channel
            The channel to compute the permissions in. This may be the
            object or the ID of an existing guild channel.
        role
            The role to compute the permissions for. This may be the
            object or the ID of an existing role.
        implicit
            Whether to apply implicit permission masking when the role is
            missing [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][], or
            [`cord_mcp.discord.permissions.Permissions.CONNECT`][] in voice and stage
            channels. Defaults to [`True`][].

        Returns
        -------
        cord_mcp.discord.permissions.Permissions
            The computed permissions.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] permission in the channel,
            or [`cord_mcp.discord.permissions.Permissions.CONNECT`][] in voice and stage channels.
        cord_mcp.discord.errors.NotFoundError
            If the channel or the role is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_channel(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel | channels_.GroupDMChannel],
        /,
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        icon: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        flags: serde.UnsetOr[channels_.ChannelFlag] = msgspec.UNSET,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        bitrate: serde.UnsetOr[int] = msgspec.UNSET,
        video_quality_mode: serde.UnsetOr[channels_.VideoQualityMode | int] = msgspec.UNSET,
        user_limit: serde.UnsetOr[int] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        region: serde.UnsetNoneOr[voices.VoiceRegion | str] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        parent_category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_thread_rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_forum_layout: serde.UnsetOr[channels_.ForumLayoutType | int] = msgspec.UNSET,
        default_sort_order: serde.UnsetOr[channels_.ForumSortOrderType | int] = msgspec.UNSET,
        available_tags: serde.UnsetOr[typing.Sequence[channels_.ForumTag]] = msgspec.UNSET,
        default_reaction_emoji: str | emojis.Emoji | msgspec.UnsetType | snowflakes.Snowflake | None = msgspec.UNSET,
        archived: serde.UnsetOr[bool] = msgspec.UNSET,
        locked: serde.UnsetOr[bool] = msgspec.UNSET,
        invitable: serde.UnsetOr[bool] = msgspec.UNSET,
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        applied_tags: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.ForumTag]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.PartialChannel:
        """Edit a channel.

        Parameters
        ----------
        channel
            The channel to edit. This may be the object or the ID of an
            existing channel.
        name
            If provided, the new name for the channel.
        icon
            If provided, the new icon for the channel. This is only applicable
            to group DM channels. If [`None`][], the icon will be removed.
        flags
            If provided, the new channel flags to use for the channel. This can
            only be used on a forum or media channel to apply [`cord_mcp.discord.channels.ChannelFlag.REQUIRE_TAG`][], or
            on a forum or media thread to apply [`cord_mcp.discord.channels.ChannelFlag.PINNED`][].
        position
            If provided, the new position for the channel.
        topic
            If provided, the new topic for the channel.
        nsfw
            If provided, whether the channel should be marked as NSFW or not.
        bitrate
            If provided, the new bitrate for the channel.
        video_quality_mode
            If provided, the new video quality mode for the channel.
        user_limit
            If provided, the new user limit in the channel.
        rate_limit_per_user
            If provided, the new rate limit per user in the channel.
        region
            If provided, the voice region to set for this channel. Passing
            [`None`][] here will set it to "auto" mode where the used
            region will be decided based on the first person who connects to it
            when it's empty.
        permission_overwrites
            If provided, the new permission overwrites for the channel.
        parent_category
            If provided, the new guild category for the channel.
        default_auto_archive_duration
            If provided, the auto archive duration Discord's end user client
            should default to when creating threads in this channel.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        default_thread_rate_limit_per_user
            If provided, the ratelimit that should be set in threads derived
            from this channel.

            This only applies to forum and media channels.
        default_forum_layout
            If provided, the default forum layout to show in the client.
        default_sort_order
            If provided, the default sort order to show in the client.
        available_tags
            If provided, the new available tags to select from when creating a thread.

            This only applies to forum and media channels.
        default_reaction_emoji
            If provided, the new default reaction emoji for threads created in a forum or media channel.

            This only applies to forum and media channels.
        archived
            If provided, the new archived state for the thread. This only
            applies to threads.
        locked
            If provided, the new locked state for the thread. This only applies
            to threads.

            If it's locked then only people with [`cord_mcp.discord.permissions.Permissions.MANAGE_THREADS`][] can unarchive it.
        invitable
            If provided, the new setting for whether non-moderators can invite
            new members to a private thread. This only applies to threads.
        auto_archive_duration
            If provided, the new auto archive duration for this thread. This
            only applies to threads.

            This should be either 60, 1440, 4320 or 10080 minutes, as of
            writing.
        applied_tags
            If provided, the new tags to apply to the thread. This only applies
            to threads in a forum or media channel.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.PartialChannel
            The edited channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing permissions to edit the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def follow_channel(
        self,
        news_channel: snowflakes.SnowflakeishOr[channels_.GuildNewsChannel],
        target_channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
    ) -> channels_.ChannelFollow:
        """Follow a news channel to send messages to a target channel.

        Parameters
        ----------
        news_channel
            The object or ID of the news channel to follow.
        target_channel
            The object or ID of the channel to target.

        Returns
        -------
        cord_mcp.discord.channels.ChannelFollow
            Information about the new relationship that was made.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If you try to follow a channel that's not a news channel or if the
            target channel has reached it's webhook limit, which is 10 at the
            time of writing.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission in the target
            channel or are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] permission in the origin
            channel.
        cord_mcp.discord.errors.NotFoundError
            If the origin or target channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_channel(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.PartialChannel:
        """Delete a channel in a guild, or close a DM.

        !!! note
            For Public servers, the set 'Rules' or 'Guidelines' channels and the
            'Public Server Updates' channel cannot be deleted.

        Parameters
        ----------
        channel
            The channel to delete. This may be the object or the ID of an
            existing channel.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.PartialChannel
            Object of the channel that was deleted.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def set_voice_channel_status(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel],
        status: str | None,
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Set the status of a voice channel.

        Parameters
        ----------
        channel
            The voice channel to set the status of. This may be the object
            or the ID of an existing channel.
        status
            The new voice channel status (up to 500 characters) or
            [`None`][] to remove it.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If the provided status is longer than 500 characters.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.SET_VOICE_CHANNEL_STATUS`][]
            permission, or the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission
            when not connected to the voice channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_my_voice_state(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> voices.VoiceState:
        """Fetch the current user's voice state.

        Parameters
        ----------
        guild
            The guild to fetch the state from. This may be the object or the ID.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel, message or voice state is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.

        Returns
        -------
        voices.VoiceState
            The current user's voice state.
        """

    @abc.abstractmethod
    async def fetch_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> voices.VoiceState:
        """Fetch the current user's voice state.

        Parameters
        ----------
        guild
            The guild to fetch the state from. This may be the object or the ID.
        user
            The user to fetch the state for. This may be the object or the ID.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel, message or voice state is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.

        Returns
        -------
        voices.VoiceState
            The user's voice state.
        """

    @abc.abstractmethod
    async def edit_my_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        suppress: serde.UnsetOr[bool] = msgspec.UNSET,
        request_to_speak: msgspec.UnsetType | bool | datetime.datetime = msgspec.UNSET,
    ) -> None:
        """Edit the current user's voice state in a stage channel.

        !!! note
            The current user has to have already joined the target stage channel
            before any calls can be made to this endpoint.

        Parameters
        ----------
        guild
            Object or Id of the guild to edit a voice state in.
        channel
            Object or Id of the channel to edit a voice state in.
        suppress
            If specified, whether the user should be allowed to become a speaker
            in the target stage channel with [`True`][] suppressing them from
            becoming one.
        request_to_speak
            Whether to request to speak. This may be one of the following:

            * [`True`][] to indicate that the bot wants to speak.
            * [`False`][] to remove any previously set request to speak.
            * [`datetime.datetime`][] to specify when they want their request to
                speak timestamp to be set to. If a datetime from the past is
                passed then Discord will use the current time instead.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If you try to target a non-staging channel.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MUTE_MEMBERS`][] permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel, message or voice state is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        suppress: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        """Edit an existing voice state in a stage channel.

        !!! note
            The target user must already be present in the stage channel before
            any calls are made to this endpoint.

        Parameters
        ----------
        guild
            Object or ID of the guild to edit a voice state in.
        channel
            Object or ID of the channel to edit a voice state in.
        user
            Object or ID of the user to edit the voice state of.
        suppress
            If defined, whether the user should be allowed to become a speaker
            in the target stage channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If you try to target a non-staging channel.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MUTE_MEMBERS`][] permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel, message or voice state is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @typing.overload
    @abc.abstractmethod
    async def edit_permission_overwrite(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        target: channels_.PermissionOverwrite | users_.PartialUser | guilds.Member | guilds.PartialRole,
        *,
        allow: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        deny: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        # Edit permissions for a target entity
        ...

    @typing.overload
    @abc.abstractmethod
    async def edit_permission_overwrite(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        target: snowflakes.Snowflakeish,
        *,
        target_type: channels_.PermissionOverwriteType | int,
        allow: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        deny: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        # Edit permissions for a given entity ID and type
        ...

    @abc.abstractmethod
    async def edit_permission_overwrite(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        target: snowflakes.Snowflakeish
        | users_.PartialUser
        | guilds.Member
        | guilds.PartialRole
        | channels_.PermissionOverwrite,
        *,
        target_type: serde.UnsetOr[channels_.PermissionOverwriteType | int] = msgspec.UNSET,
        allow: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        deny: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Edit permissions for a specific entity in the given guild channel.

        Parameters
        ----------
        channel
            The channel to edit a permission overwrite in. This may be the
            object, or the ID of an existing channel.
        target
            The channel overwrite to edit. This may be the object or the ID of an
            existing overwrite.
        target_type
            If provided, the type of the target to update. If unset, will attempt to get
            the type from `target`.
        allow
            If provided, the new value of all allowed permissions.
        deny
            If provided, the new value of all disallowed permissions.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        TypeError
            If `target_type` is unset and we were unable to determine the type
            from `target`.
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`MANAGE_PERMISSIONS`][cord_mcp.discord.permissions.Permissions.MANAGE_ROLES]
            permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found or the target is not found if it is
            a role.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_permission_overwrite(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        target: channels_.PermissionOverwrite
        | guilds.PartialRole
        | users_.PartialUser
        | guilds.Member
        | snowflakes.Snowflakeish,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a custom permission for an entity in a given guild channel.

        Parameters
        ----------
        channel
            The channel to delete a permission overwrite in. This may be the
            object, or the ID of an existing channel.
        target
            The channel overwrite to delete.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`MANAGE_PERMISSIONS`][cord_mcp.discord.permissions.Permissions.MANAGE_ROLES]
            permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found or the target is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_channel_invites(
        self, channel: snowflakes.SnowflakeishOr[channels_.GuildChannel]
    ) -> typing.Sequence[invites.InviteWithMetadata]:
        """Fetch all invites pointing to the given guild channel.

        Parameters
        ----------
        channel
            The channel to fetch the invites from. This may be a channel
            object, or the ID of an existing channel.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.invites.InviteWithMetadata]
            The invites pointing to the given guild channel.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found in any guilds you are a member of.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_invite(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        *,
        max_age: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        max_uses: serde.UnsetOr[int] = msgspec.UNSET,
        temporary: serde.UnsetOr[bool] = msgspec.UNSET,
        unique: serde.UnsetOr[bool] = msgspec.UNSET,
        target_type: serde.UnsetOr[invites.TargetType] = msgspec.UNSET,
        target_user: serde.UnsetOr[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        target_application: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.PartialApplication]] = msgspec.UNSET,
        role_ids: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        target_users: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> invites.InviteWithMetadata:
        """Create an invite to the given guild channel.

        Parameters
        ----------
        channel
            The channel to create a invite for. This may be the object
            or the ID of an existing channel.
        max_age
            If provided, the duration of the invite before expiry.
        max_uses
            If provided, the max uses the invite can have.
        temporary
            If provided, whether the invite only grants temporary membership.
        unique
            If provided, whether the invite should be unique.
        target_type
            If provided, the target type of this invite.
        target_user
            If provided, the target user id for this invite. This may be the
            object or the ID of an existing user.

            !!! note
                This is required if `target_type` is [`cord_mcp.discord.invites.TargetType.STREAM`][] and the targeted
                user must be streaming into the channel.
        target_application
            If provided, the target application id for this invite. This may be
            the object or the ID of an existing application.

            !!! note
                This is required if `target_type` is [`cord_mcp.discord.invites.TargetType.EMBEDDED_APPLICATION`][] and
                the targeted application must have the [`cord_mcp.discord.applications.ApplicationFlags.EMBEDDED`][] flag.
        role_ids
            If provided, the roles which will be given to the users that
            accept this invite. These may be the objects or the IDs of
            existing roles.

            !!! note
                This requires the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][]
                permission and roles with higher permissions than the inviter
                cannot be assigned.
        target_users
            If provided, the users which should be allowed to see and accept
            this invite. These may be the objects or the IDs of existing users.
            A maximum of 1000 users can be provided.

            Duplicate users are ignored by Discord.

            !!! note
                To allow more than 1000 users, create the invite without this
                parameter and then use
                [`cord_mcp.discord.api.rest.RESTClient.set_invite_target_users`][].
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.invites.InviteWithMetadata
            The invite to the given guild channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found, or if the target user does not exist,
            if provided.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def trigger_typing(
        self, channel: snowflakes.SnowflakeishOr[channels_.TextableChannel]
    ) -> special_endpoints.TypingIndicator:
        """Trigger typing in a text channel.

        !!! note
            The result of this call can be awaited to trigger typing once, or
            can be used as an async context manager to continually type until the
            context manager is left. Any errors documented below will happen then.

        Examples
        --------
        ```py
        # Trigger typing just once.
        await rest.trigger_typing(channel)

        # Trigger typing repeatedly for 1 minute.
        async with rest.trigger_typing(channel):
            await asyncio.sleep(60)
        ```

        !!! warning
            Sending a message to the channel will cause the typing indicator
            to disappear until it is re-triggered.

        Parameters
        ----------
        channel
            The channel to trigger typing in. This may be the object or
            the ID of an existing channel.

        Returns
        -------
        cord_mcp.discord.api.special_endpoints.TypingIndicator
            A typing indicator to use.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][] in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_pins(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[messages_.PinnedMessage]:
        """Fetch the pinned messages in this text channel.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        channel
            The channel to fetch pins from. This may be the object or
            the ID of an existing channel.
        before
            If provided, fetch pins before this time.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.messages.PinnedMessage]
            An iterator to fetch the pinned messages.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def pin_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Pin an existing message in the given text channel.

        Parameters
        ----------
        channel
            The channel to pin a message in. This may be the object or
            the ID of an existing channel.
        message
            The message to pin. This may be the object or the ID
            of an existing message.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.PIN_MESSAGES`][] in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found, or if the message does not exist in
            the given channel.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def unpin_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Unpin a given message from a given text channel.

        Parameters
        ----------
        channel
            The channel to unpin a message in. This may be the object or
            the ID of an existing channel.
        message
            The message to unpin. This may be the object or the ID of an
            existing message.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.PIN_MESSAGES`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found or the message is not a pinned message
            in the given channel.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_messages(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        after: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        around: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
    ) -> iterators.LazyIterator[messages_.Message]:
        """Browse the message history for a given text channel.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        channel
            The channel to fetch messages in. This may be the object or
            the ID of an existing channel.
        before
            If provided, fetch messages before this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may be any other Discord entity that has an ID. In this case, the
            date the object was first created will be used.
        after
            If provided, fetch messages after this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may be any other Discord entity that has an ID. In this case, the
            date the object was first created will be used.
        around
            If provided, fetch messages around this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may be any other Discord entity that has an ID. In this case, the
            date the object was first created will be used.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.messages.Message]
            An iterator to fetch the messages.

        Raises
        ------
        TypeError
            If you specify more than one of `before`, `after`, `about`.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.READ_MESSAGE_HISTORY`][] in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> messages_.Message:
        """Fetch a specific message in the given text channel.

        Parameters
        ----------
        channel
            The channel to fetch messages in. This may be the object or
            the ID of an existing channel.
        message
            The message to fetch. This may be the object or the ID of an
            existing message.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The requested message.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.READ_MESSAGE_HISTORY`][] in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found or the message is not found in the
            given text channel.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        content: serde.UnsetOr[typing.Any] = msgspec.UNSET,
        *,
        attachment: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        attachments: serde.UnsetOr[typing.Sequence[files.Resourceish]] = msgspec.UNSET,
        component: serde.UnsetOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        poll: serde.UnsetOr[special_endpoints.PollBuilder] = msgspec.UNSET,
        shared_client_theme: serde.UnsetOr[messages_.SharedClientTheme] = msgspec.UNSET,
        sticker: serde.UnsetOr[snowflakes.SnowflakeishOr[stickers_.PartialSticker]] = msgspec.UNSET,
        stickers: serde.UnsetOr[snowflakes.SnowflakeishSequence[stickers_.PartialSticker]] = msgspec.UNSET,
        tts: serde.UnsetOr[bool] = msgspec.UNSET,
        nonce: serde.UnsetOr[str] = msgspec.UNSET,
        reply: serde.UnsetOr[snowflakes.SnowflakeishOr[messages_.PartialMessage]] = msgspec.UNSET,
        reply_must_exist: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        """Create a message in the given channel.

        Parameters
        ----------
        channel
            The channel to create the message in.
        content
            If provided, the message contents. If
            [`msgspec.UNSET`][], then nothing will be sent
            in the content. Any other value here will be cast to a
            [`str`][].

            If this is a [`cord_mcp.discord.embeds.Embed`][] and no `embed` nor `embeds` kwarg
            is provided, then this will instead update the embed. This allows
            for simpler syntax when sending an embed alone.

            Likewise, if this is a [`cord_mcp.discord.files.Resource`][], then the
            content is instead treated as an attachment if no `attachment` and
            no `attachments` kwargs are provided.
        attachment
            If provided, the message attachment. This can be a resource,
            or string of a path on your computer or a URL.

            Attachments can be passed as many different things, to aid in
            convenience.

            - If a [`pathlib.PurePath`][] or [`str`][] to a valid URL, the
                resource at the given URL will be streamed to Discord when
                sending the message. Subclasses of
                [`cord_mcp.discord.files.WebResource`][] such as
                [`cord_mcp.discord.files.URL`][],
                [`cord_mcp.discord.messages.Attachment`][],
                [`cord_mcp.discord.emojis.Emoji`][],
                [`cord_mcp.discord.embeds.EmbedResource`][], etc will also be uploaded this way.
                This will use bit-inception, so only a small percentage of the
                resource will remain in memory at any one time, thus aiding in
                scalability.
            - If a [`cord_mcp.discord.files.Bytes`][] is passed, or a [`str`][]
                that contains a valid data URI is passed, then this is uploaded
                with a randomized file name if not provided.
            - If a [`cord_mcp.discord.files.File`][], [`pathlib.PurePath`][] or
                [`str`][] that is an absolute or relative path to a file
                on your file system is passed, then this resource is uploaded
                as an attachment using non-blocking code internally and streamed
                using bit-inception where possible. This depends on the
                type of [`concurrent.futures.Executor`][] that is being used for
                the application (default is a thread pool which supports this
                behaviour).
        attachments
            If provided, the message attachments. These can be resources, or
            strings consisting of paths on your computer or URLs.
        component
            If provided, builder object of the component to include in this message.
        components
            If provided, a sequence of the component builder objects to include
            in this message.
        embed
            If provided, the message embed.
        embeds
            If provided, the message embeds.
        poll
            If provided, the poll to create.
        shared_client_theme
            If provided, the custom client theme to share through the message.
        sticker
            If provided, the object or ID of a sticker to send on the message.

            As of writing, bots can only send custom stickers from the current guild.
        stickers
            If provided, a sequence of the objects and IDs of up to 3 stickers
            to send on the message.

            As of writing, bots can only send custom stickers from the current guild.
        tts
            If provided, whether the message will be read out by a screen
            reader using Discord's TTS (text-to-speech) system.
        nonce
            An arbitrary identifier to associate with the message. This
            can be used to identify it later in received events. If provided,
            this must be less than 32 bytes. If not provided, then
            a null value is placed on the message instead. All users can
            see this value.
        reply
            If provided, the message to reply to.
        reply_must_exist
            If provided, whether to error if the message being replied to does
            not exist instead of sending as a normal (non-reply) message.

            This will not do anything if not being used with `reply`.
        mentions_everyone
            If provided, whether the message should parse @everyone/@here
            mentions.
        mentions_reply
            If provided, whether to mention the author of the message
            that is being replied to.

            This will not do anything if not being used with `reply`.
        user_mentions
            If provided, and [`True`][], all user mentions will be detected.
            If provided, and [`False`][], all user mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.users.PartialUser`][] derivatives to enforce mentioning
            specific users.
        role_mentions
            If provided, and [`True`][], all role mentions will be detected.
            If provided, and [`False`][], all role mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.guilds.PartialRole`][] derivatives to enforce mentioning
            specific roles.
        flags
            If provided, optional flags to set on the message. If
            [`msgspec.UNSET`][], then nothing is changed.

            Note that some flags may not be able to be set. Currently the only
            flags that can be set are [cord_mcp.discord.messages.MessageFlag.SUPPRESS_NOTIFICATIONS] and
            [cord_mcp.discord.messages.MessageFlag.SUPPRESS_EMBEDS].

        Returns
        -------
        cord_mcp.discord.messages.Message
            The created message.

        Raises
        ------
        ValueError
            If more than 100 unique objects/entities are passed for
            `role_mentions` or `user_mentions` or if both `attachment` and
            `attachments`, `component` and `components` or `embed` and `embeds`
            are specified.
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no attachments or embeds; messages with more than
            2000 characters in them, embeds that exceed one of the many embed
            limits; too many attachments; attachments that are too large;
            invalid image URLs in embeds; if `reply` is not found or not in the
            same channel as `channel`; too many components.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [cord_mcp.discord.permissions.Permissions.SEND_MESSAGES]
            in the channel or the person you are trying to message has the DM's
            disabled.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_voice_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        attachment: files.Resourceish,
        waveform: str,
        duration: float,
        *,
        reply: serde.UnsetOr[snowflakes.SnowflakeishOr[messages_.PartialMessage]] = msgspec.UNSET,
        reply_must_exist: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        """Create a voice message in the given channel.

        Parameters
        ----------
        channel
            The channel to create the message in.
        attachment
            The audio attachment used as source for the voice message.
            This can be a resource, or string of a path on your computer
            or a URL. The Content-Type of the attachment has to start with
            `audio/`.

            Attachments can be passed as many different things, to aid in
            convenience.

            - If a [`pathlib.PurePath`][] or [`str`][] to a valid URL, the
                resource at the given URL will be streamed to Discord when
                sending the message. Subclasses of
                [`cord_mcp.discord.files.WebResource`][] such as
                [`cord_mcp.discord.files.URL`][],
                [`cord_mcp.discord.messages.Attachment`][], etc will also be uploaded this way.
                This will use bit-inception, so only a small percentage of the
                resource will remain in memory at any one time, thus aiding in
                scalability.
            - If a [`cord_mcp.discord.files.Bytes`][] is passed, or a [`str`][]
                that contains a valid data URI is passed, then this is uploaded
                with a randomized file name if not provided.
            - If a [`cord_mcp.discord.files.File`][], [`pathlib.PurePath`][] or
                [`str`][] that is an absolute or relative path to a file
                on your file system is passed, then this resource is uploaded
                as an attachment using non-blocking code internally and streamed
                using bit-inception where possible. This depends on the
                type of [`concurrent.futures.Executor`][] that is being used for
                the application (default is a thread pool which supports this
                behaviour).
        waveform
            The waveform of the entire voice message, with 1 byte
            per datapoint encoded in base64.

            Official clients sample the recording at most once per 100
            milliseconds, but will downsample so that no more than 256
            datapoints are in the waveform.

            !!! note
                Discord states that this is implementation detail and might
                change without notice. You have been warned!
        duration
            The duration of the voice message in seconds. This is intended to be
            a float.
        reply
            If provided, the message to reply to.
        reply_must_exist
            If provided, whether to error if the message being replied to does
            not exist instead of sending as a normal (non-reply) message.

            This will not do anything if not being used with `reply`.
        mentions_reply
            If provided, whether to mention the author of the message
            that is being replied to.

            This will not do anything if not being used with `reply`.
        flags
            If provided, optional flags to set on the message. If
            [`msgspec.UNSET`][], the flags will be set
            to [`cord_mcp.discord.MessageFlag.IS_VOICE_MESSAGE`][], which is
            needed for sending voice messages.


            Note that some flags may not be able to be set. Currently the only
            flags that can be set are [cord_mcp.discord.messages.MessageFlag.SUPPRESS_NOTIFICATIONS].

        Returns
        -------
        cord_mcp.discord.messages.Message
            The created voice message.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no attachments or embeds; messages with more than
            2000 characters in them, embeds that exceed one of the many embed
            limits; too many attachments; attachments that are too large;
            invalid image URLs in embeds; if `reply` is not found or not in the
            same channel as `channel`; too many components.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [cord_mcp.discord.permissions.Permissions.SEND_MESSAGES]
            in the channel or the person you are trying to message has the DM's
            disabled.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def crosspost_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildNewsChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> messages_.Message:
        """Broadcast an announcement message.

        Parameters
        ----------
        channel
            The object or ID of the news channel to crosspost a message in.
        message
            The object or ID of the message to crosspost.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The message object that was crossposted.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If you tried to crosspost a message that has already been broadcast.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you try to crosspost a message by the current user without the
            [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][] permission for the
            target news channel or try to crosspost a message by another user
            without both the [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][]
            and [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][] permissions
            for the target channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def forward_message(
        self,
        channel_to: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        channel_from: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.TextableChannel]] = msgspec.UNSET,
        *,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        """Forward a message.

        Parameters
        ----------
        channel_to
            The object or ID of the channel to forward the message to.
        message
            The object or ID of the message to forward.
        channel_from
            The object or ID of the message's channel of origin.
            This field will be ignored if the message provided
              is of type [`cord_mcp.discord.messages.PartialMessage`][] rather than [`cord_mcp.discord.snowflakes.Snowflakeish`][].

        Returns
        -------
        cord_mcp.discord.messages.Message
            The message object that was forwarded.

        Raises
        ------
        ValueError
            If the message is of type [`cord_mcp.discord.snowflakes.Snowflakeish`][] and `channel_from` was not provided.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you tried to forward a message without the [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][]
              or [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][] permissions.
        cord_mcp.discord.errors.NotFoundError
            If the channel or message was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discords side while handling the request.
        """

    @abc.abstractmethod
    async def edit_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        content: serde.UnsetOr[typing.Any] = msgspec.UNSET,
        *,
        attachment: serde.UnsetNoneOr[files.Resourceish | messages_.Attachment] = msgspec.UNSET,
        attachments: serde.UnsetNoneOr[typing.Sequence[files.Resourceish | messages_.Attachment]] = msgspec.UNSET,
        component: serde.UnsetNoneOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetNoneOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetNoneOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetNoneOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
        flags: serde.UnsetOr[messages_.MessageFlag] = msgspec.UNSET,
        omit_allowed_mentions: bool = False,
    ) -> messages_.Message:
        """Edit an existing message in a given channel.

        !!! warning
            If the message was not sent by your user, the only parameter
            you may provide to this call is the `flags` parameter. Anything
            else will result in a [`cord_mcp.discord.errors.ForbiddenError`][] being raised.

        !!! note
            Mentioning everyone, roles, or users in message edits currently
            will not send a push notification showing a new mention to people
            on Discord. It will still highlight in their chat as if they
            were mentioned, however.

            Also important to note that if you specify a text `content`, `mentions_everyone`,
            `mentions_reply`, `user_mentions`, and `role_mentions` will default
            to [`False`][] as the message will be re-parsed for mentions. This will
            also occur if only one of the four are specified

            This is a limitation of Discord's design. If in doubt, specify all
            four of them each time.

        Parameters
        ----------
        channel
            The channel to create the message in. This may be
            the object or the ID of an existing channel.
        message
            The message to edit. This may be the object or the ID
            of an existing message.
        content
            If provided, the message content to update with. If
            [`msgspec.UNSET`][], then the content will not
            be changed. If [`None`][], then the content will be removed.

            Any other value will be cast to a [`str`][] before sending.

            If this is a [`cord_mcp.discord.embeds.Embed`][] and neither the `embed` or
            `embeds` kwargs are provided or if this is a
            [`cord_mcp.discord.files.Resourceish`][] and neither the
            `attachment` or `attachments` kwargs are provided, the values will
            be overwritten. This allows for simpler syntax when sending an
            embed or an attachment alone.
        attachment
            If provided, the attachment to set on the message. If
            [`msgspec.UNSET`][], the previous attachment, if
            present, is not changed. If this is [`None`][], then the
            attachment is removed, if present. Otherwise, the new attachment
            that was provided will be attached.
        attachments
            If provided, the attachments to set on the message. If
            [`msgspec.UNSET`][], the previous attachments, if
            present, are not changed. If this is [`None`][], then the
            attachments is removed, if present. Otherwise, the new attachments
            that were provided will be attached.
        component
            If provided, builder object of the component to set for this message.
            This component will replace any previously set components and passing
            [`None`][] will remove all components.
        components
            If provided, a sequence of the component builder objects set for
            this message. These components will replace any previously set
            components and passing [`None`][] or an empty sequence will
            remove all components.
        embed
            If provided, the embed to set on the message. If
            [`msgspec.UNSET`][], the previous embed(s) are not changed.
            If this is [`None`][] then any present embeds are removed.
            Otherwise, the new embed that was provided will be used as the
            replacement.
        embeds
            If provided, the embeds to set on the message. If
            [`msgspec.UNSET`][], the previous embed(s) are not changed.
            If this is [`None`][] then any present embeds are removed.
            Otherwise, the new embeds that were provided will be used as the
            replacement.
        mentions_everyone
            If provided, whether the message should parse @everyone/@here
            mentions.
        mentions_reply
            If provided, whether to mention the author of the message
            that is being replied to.

            This will not do anything if not being used with `reply`.
        user_mentions
            If provided, and [`True`][], all user mentions will be detected.
            If not provided or [`False`][], all user mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.users.PartialUser`][] derivatives to enforce mentioning
            specific users.
        role_mentions
            If provided, and [`True`][], all role mentions will be detected.
            If not provided or [`False`][], all role mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.guilds.PartialRole`][] derivatives to enforce mentioning
            specific roles.
        flags
            If provided, optional flags to set on the message. If
            [`msgspec.UNSET`][], then nothing is changed.

            Note that some flags may not be able to be set. Currently the only
            flags that can be set are [`cord_mcp.discord.messages.MessageFlag.NONE`][] and
            [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_EMBEDS`][]. If you
            have [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][] permissions, you
            can use this call to suppress embeds on another user's message.
        omit_allowed_mentions
            If [`True`][], no `allowed_mentions` are sent, and `mentions_everyone`,
            `mentions_reply`, `user_mentions` and `role_mentions` are ignored.
            Pass it with `flags` alone to edit another user's message.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The edited message.

        Raises
        ------
        ValueError
            If both `attachment` and `attachments`, `component` and `components`
            or `embed` and `embeds` are specified.
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no embeds; messages with more than 2000 characters
            in them, embeds that exceed one of the many embed
            limits; invalid image URLs in embeds.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][] in the channel; if you try to
            change the contents of another user's message; or if you try to edit
            the flags on another user's message without the [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][]
            permission.
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a given message in a given channel.

        Parameters
        ----------
        channel
            The channel to delete the message in. This may be
            the object or the ID of an existing channel.
        message
            The message to delete. This may be the object or the ID of
            an existing message.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][], and the message is
            not sent by you.
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_messages(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        messages: snowflakes.SnowflakeishOr[messages_.PartialMessage]
        | typing.Iterable[snowflakes.SnowflakeishOr[messages_.PartialMessage]]
        | typing.AsyncIterable[snowflakes.SnowflakeishOr[messages_.PartialMessage]],
        /,
        *other_messages: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Bulk-delete messages from the channel.

        !!! note
            This API endpoint will only be able to delete 100 messages
            at a time. For anything more than this, multiple requests will
            be executed one-after-the-other, since the rate limits for this
            endpoint do not favour more than one request per bucket.

            If one message is left over from chunking per 100 messages, or
            only one message is passed to this coroutine function, then the
            logic is expected to defer to `delete_message`. The implication
            of this is that the `delete_message` endpoint is rate limited
            by a different bucket with different usage rates.

        !!! warning
            This endpoint is not atomic. If an error occurs midway through
            a bulk delete, you will **not** be able to revert any changes made
            up to this point.

        !!! warning
            Specifying any messages more than 14 days old will cause the call
            to fail, potentially with partial completion.

        Parameters
        ----------
        channel
            The channel to bulk delete the messages in. This may be
            the object or the ID of an existing channel.
        messages
            Either the object/ID of an existing message to delete or an iterable
            (sync or async) of the objects and/or IDs of existing messages to delete.
        *other_messages
            The objects and/or IDs of other existing messages to delete.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

            Discord does not record a reason for single message deletions,
            so a chunk with only one message left is deleted without it.

        Raises
        ------
        cord_mcp.discord.errors.BulkDeleteError
            An error containing the messages successfully deleted, and the
            messages that were not removed. The
            [`BaseException.__cause__`][] of the exception will be the
            original error that terminated this process.
        """

    @abc.abstractmethod
    async def add_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        """Add a reaction emoji to a message in a given channel.

        Parameters
        ----------
        channel
            The channel where the message to add the reaction to is. This
            may be a [`cord_mcp.discord.channels.TextableChannel`][] or the ID of an existing
            channel.
        message
            The message to add a reaction to. This may be the
            object or the ID of an existing message.
        emoji
            Object or name of the emoji to react with.
        emoji_id
            ID of the custom emoji to react with.
            This should only be provided when a custom emoji's name is passed
            for `emoji`.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.ADD_REACTIONS`][] (this is only necessary if you
            are the first person to add the reaction).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_my_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        """Delete a reaction that your application user created.

        Parameters
        ----------
        channel
            The channel where the message to delete the reaction from is.
            This may be the object or the ID of an existing channel.
        message
            The message to delete a reaction from. This may be the
            object or the ID of an existing message.
        emoji
            Object or name of the emoji to remove your reaction for.
        emoji_id
            ID of the custom emoji to remove your reaction for.
            This should only be provided when a custom emoji's name is passed
            for `emoji`.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_all_reactions_for_emoji(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        """Delete all reactions for a single emoji on a given message.

        Parameters
        ----------
        channel
            The channel where the message to delete the reactions from is.
            This may be the object or the ID of an existing channel.
        message
            The message to delete a reactions from. This may be the
            object or the ID of an existing message.
        emoji
            Object or name of the emoji to remove all the reactions for.
        emoji_id
            ID of the custom emoji to remove all the reactions for.
            This should only be provided when a custom emoji's name is passed
            for `emoji`.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        """Delete a reaction from a message.

        If you are looking to delete your own applications reaction, use
        `delete_my_reaction`.

        Parameters
        ----------
        channel
            The channel where the message to delete the reaction from is.
            This may be the object or the ID of an existing channel.
        message
            The message to delete a reaction from. This may be the
            object or the ID of an existing message.
        user
            Object or ID of the user to remove the reaction of.
        emoji
            Object or name of the emoji to react with.
        emoji_id
            ID of the custom emoji to react with.
            This should only be provided when a custom emoji's name is passed
            for `emoji`.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_all_reactions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> None:
        """Delete all reactions from a message.

        Parameters
        ----------
        channel
            The channel where the message to delete all reactions from is.
            This may be the object or the ID of an existing channel.
        message
            The message to delete all reaction from. This may be the
            object or the ID of an existing message.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_MESSAGES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_reactions_for_emoji(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
        reaction_type: serde.UnsetOr[messages_.ReactionType] = msgspec.UNSET,
    ) -> iterators.LazyIterator[users_.User]:
        """Fetch reactions for an emoji from a message.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        channel
            The channel where the message is. This may be the object or
            the ID of an existing channel.
        message
            The message to fetch the reacting users from. This may be the
            object or the ID of an existing message.
        emoji
            Object or name of the emoji to get the reacting users for.
        emoji_id
            ID of the custom emoji to get the reacting users for.
            This should only be provided when a custom emoji's name is passed
            for `emoji`.
        reaction_type
            If provided, the type of reaction to fetch the users for.
            If not provided, this defaults to normal reactions.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.users.User]
            An iterator to fetch the users which reacted with the emoji.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If an invalid unicode emoji is given, or if the given custom emoji
            does not exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel or message is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_webhook(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.WebhookChannelT],
        name: str,
        *,
        avatar: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> webhooks.IncomingWebhook:
        """Create webhook in a channel.

        Parameters
        ----------
        channel
            The channel where the webhook will be created. This may be
            the object or the ID of an existing channel.
        name
            The name for the webhook. This cannot be `clyde`.
        avatar
            If provided, the avatar for the webhook.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.webhooks.IncomingWebhook
            The created webhook.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If `name` doesn't follow the restrictions enforced by discord.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_webhook(
        self,
        webhook: snowflakes.SnowflakeishOr[webhooks.PartialWebhook],
        *,
        token: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> webhooks.PartialWebhook:
        """Fetch an existing webhook.

        Parameters
        ----------
        webhook
            The webhook to fetch. This may be the object or the ID
            of an existing webhook.
        token
            If provided, the webhook token that will be used to fetch
            the webhook instead of the token the client was initialized with.

        Returns
        -------
        cord_mcp.discord.webhooks.PartialWebhook
            The requested webhook.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission when not
            using a token.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_channel_webhooks(
        self, channel: snowflakes.SnowflakeishOr[channels_.WebhookChannelT]
    ) -> typing.Sequence[webhooks.PartialWebhook]:
        """Fetch all channel webhooks.

        Parameters
        ----------
        channel
            The channel to fetch the webhooks for. This may be an instance of any
            of the classes which are valid for [`cord_mcp.discord.channels.WebhookChannelT`][]
            or the ID of an existing channel.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.webhooks.PartialWebhook]
            The fetched webhooks.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_webhooks(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[webhooks.PartialWebhook]:
        """Fetch all guild webhooks.

        Parameters
        ----------
        guild
            The guild to fetch the webhooks for. This may be the object
            or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.webhooks.PartialWebhook]
            The fetched webhooks.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_webhook(
        self,
        webhook: snowflakes.SnowflakeishOr[webhooks.PartialWebhook],
        *,
        token: serde.UnsetOr[str] = msgspec.UNSET,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        avatar: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        channel: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.WebhookChannelT]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> webhooks.PartialWebhook:
        """Edit a webhook.

        Parameters
        ----------
        webhook
            The webhook to edit. This may be the object or the
            ID of an existing webhook.
        token
            If provided, the webhook token that will be used to edit
            the webhook instead of the token the client was initialized with.
        name
            If provided, the new webhook name.
        avatar
            If provided, the new webhook avatar. If [`None`][], will
            remove the webhook avatar.
        channel
            If provided, the text channel to move the webhook to.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.webhooks.PartialWebhook
            The edited webhook.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission when not
            using a token.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_webhook(
        self,
        webhook: snowflakes.SnowflakeishOr[webhooks.PartialWebhook],
        *,
        token: serde.UnsetOr[str] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a webhook.

        Parameters
        ----------
        webhook
            The webhook to delete. This may be the object or the
            ID of an existing webhook.
        token
            If provided, the webhook token that will be used to delete
            the webhook instead of the token the client was initialized with.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_WEBHOOKS`][] permission when not
            using a token.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def execute_webhook_voice_message(
        self,
        # MyPy might not say this but SnowflakeishOr[ExecutableWebhook] isn't valid as ExecutableWebhook isn't Unique
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        attachment: files.Resourceish,
        waveform: str,
        duration: float,
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
        username: serde.UnsetOr[str] = msgspec.UNSET,
        avatar_url: msgspec.UnsetType | str | files.URL = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        """Execute a webhook, by sending a voice message.

        !!! warning
            At the time of writing, `username` and `avatar_url` are ignored for
            interaction webhooks.

            Additionally, [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_EMBEDS`][],
            [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_NOTIFICATIONS`][] and
            [`cord_mcp.discord.messages.MessageFlag.EPHEMERAL`][] are the only flags that
            can be set, with [`cord_mcp.discord.messages.MessageFlag.EPHEMERAL`][] limited to
            interaction webhooks.

        Parameters
        ----------
        webhook
            The webhook to execute. This may be the object
            or the ID of an existing webhook.
        token
            The webhook token.
        attachment
            The audio attachment used as source for the voice message.
            This can be a resource, or string of a path on your computer
            or a URL. The Content-Type of the attachment has to start with
            `audio/`.


            Attachments can be passed as many different things, to aid in
            convenience.

            - If a [`pathlib.PurePath`][] or [`str`][] to a valid URL, the
                resource at the given URL will be streamed to Discord when
                sending the message. Subclasses of
                [`cord_mcp.discord.files.WebResource`][] such as
                [`cord_mcp.discord.files.URL`][],
                [`cord_mcp.discord.messages.Attachment`][],
                [`cord_mcp.discord.emojis.Emoji`][],
                [`cord_mcp.discord.embeds.EmbedResource`][], etc. will also be uploaded this way.
                This will use bit-inception, so only a small percentage of the
                resource will remain in memory at any one time, thus aiding in
                scalability.
            - If a [cord_mcp.discord.files.Bytes] is passed, or a [`str`][]
                that contains a valid data URI is passed, then this is uploaded
                with a randomized file name if not provided.
            - If a [cord_mcp.discord.files.File], [`pathlib.PurePath`][] or
                [`str`][] that is an absolute or relative path to a file
                on your file system is passed, then this resource is uploaded
                as an attachment using non-blocking code internally and streamed
                using bit-inception where possible. This depends on the
                type of [`concurrent.futures.Executor`][] that is being used for
                the application (default is a thread pool which supports this
                behaviour).
        waveform
            The waveform of the entire voice message, with 1 byte
            per datapoint encoded in base64.

            Official clients sample the recording at most once per 100
            milliseconds, but will downsample so that no more than 256
            datapoints are in the waveform.

            !!! note
                Discord states that this is implementation detail and might
                change without notice. You have been warned!
        duration
            The duration of the voice message in seconds. This is intended to be
            a float.
        thread
            If provided then the message will be created in the target thread
            within the webhook's channel, otherwise it will be created in
            the webhook's target channel.

            This is required when trying to create a thread message.
        username
            If provided, the username to override the webhook's username
            for this request.
        avatar_url
            If provided, the url of an image to override the webhook's
            avatar with for this request.
        flags
            The flags to set for this webhook message.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The created message.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no attachments or embeds; messages with more than
            2000 characters in them, embeds that exceed one of the many embed
            limits; too many attachments; attachments that are too large;
            invalid image URLs in embeds; too many components.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def execute_webhook(
        self,
        # MyPy might not say this but SnowflakeishOr[ExecutableWebhook] isn't valid as ExecutableWebhook isn't Unique
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        content: serde.UnsetOr[typing.Any] = msgspec.UNSET,
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
        username: serde.UnsetOr[str] = msgspec.UNSET,
        avatar_url: msgspec.UnsetType | str | files.URL = msgspec.UNSET,
        attachment: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        attachments: serde.UnsetOr[typing.Sequence[files.Resourceish]] = msgspec.UNSET,
        component: serde.UnsetOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        poll: serde.UnsetOr[special_endpoints.PollBuilder] = msgspec.UNSET,
        tts: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        """Execute a webhook.

        !!! warning
            At the time of writing, `username` and `avatar_url` are ignored for
            interaction webhooks.

            Additionally, [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_EMBEDS`][],
            [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_NOTIFICATIONS`][] and
            [`cord_mcp.discord.messages.MessageFlag.EPHEMERAL`][] are the only flags that
            can be set, with [`cord_mcp.discord.messages.MessageFlag.EPHEMERAL`][] limited to
            interaction webhooks.

        Parameters
        ----------
        webhook
            The webhook to execute. This may be the object
            or the ID of an existing webhook.
        token
            The webhook token.
        content
            If provided, the message contents. If
            [`msgspec.UNSET`][], then nothing will be sent
            in the content. Any other value here will be cast to a
            [`str`][].

            If this is a [`cord_mcp.discord.embeds.Embed`][] and no `embed` nor
            no `embeds` kwarg is provided, then this will instead
            update the embed. This allows for simpler syntax when
            sending an embed alone.

            Likewise, if this is a [`cord_mcp.discord.files.Resource`][], then the
            content is instead treated as an attachment if no `attachment` and
            no `attachments` kwargs are provided.
        thread
            If provided then the message will be created in the target thread
            within the webhook's channel, otherwise it will be created in
            the webhook's target channel.

            This is required when trying to create a thread message.
        username
            If provided, the username to override the webhook's username
            for this request.
        avatar_url
            If provided, the url of an image to override the webhook's
            avatar with for this request.
        attachment
            If provided, the message attachment. This can be a resource,
            or string of a path on your computer or a URL.

            Attachments can be passed as many different things, to aid in
            convenience.

            - If a [`pathlib.PurePath`][] or [`str`][] to a valid URL, the
                resource at the given URL will be streamed to Discord when
                sending the message. Subclasses of
                [`cord_mcp.discord.files.WebResource`][] such as
                [`cord_mcp.discord.files.URL`][],
                [`cord_mcp.discord.messages.Attachment`][],
                [`cord_mcp.discord.emojis.Emoji`][],
                [`cord_mcp.discord.embeds.EmbedResource`][], etc. will also be uploaded this way.
                This will use bit-inception, so only a small percentage of the
                resource will remain in memory at any one time, thus aiding in
                scalability.
            - If a [cord_mcp.discord.files.Bytes] is passed, or a [`str`][]
                that contains a valid data URI is passed, then this is uploaded
                with a randomized file name if not provided.
            - If a [cord_mcp.discord.files.File], [`pathlib.PurePath`][] or
                [`str`][] that is an absolute or relative path to a file
                on your file system is passed, then this resource is uploaded
                as an attachment using non-blocking code internally and streamed
                using bit-inception where possible. This depends on the
                type of [`concurrent.futures.Executor`][] that is being used for
                the application (default is a thread pool which supports this
                behaviour).
        attachments
            If provided, the message attachments. These can be resources, or
            strings consisting of paths on your computer or URLs.
        component
            If provided, builder object of the component to include in this message.
        components
            If provided, a sequence of the component builder objects to include
            in this message.
        embed
            If provided, the message embed.
        embeds
            If provided, the message embeds.
        poll
            If provided, the message poll.
        tts
            If provided, whether the message will be read out by a screen
            reader using Discord's TTS (text-to-speech) system.
        mentions_everyone
            If provided, whether the message should parse @everyone/@here
            mentions.
        user_mentions
            If provided, and [`True`][], all user mentions will be detected.
            If provided, and [`False`][], all user mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.users.PartialUser`][] derivatives to enforce mentioning
            specific users.
        role_mentions
            If provided, and [`True`][], all role mentions will be detected.
            If provided, and [`False`][], all role mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.guilds.PartialRole`][] derivatives to enforce mentioning
            specific roles.
        flags
            The flags to set for this webhook message.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The created message.

        Raises
        ------
        ValueError
            If more than 100 unique objects/entities are passed for
            `role_mentions` or `user_mentions` or if both `attachment` and
            `attachments` or `embed` and `embeds` are specified.
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no attachments or embeds; messages with more than
            2000 characters in them, embeds that exceed one of the many embed
            limits; too many attachments; attachments that are too large;
            invalid image URLs in embeds; too many components.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_webhook_message(
        self,
        # MyPy might not say this but SnowflakeishOr[ExecutableWebhook] isn't valid as ExecutableWebhook isn't Unique
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
    ) -> messages_.Message:
        """Fetch an old message sent by the webhook.

        Parameters
        ----------
        webhook
            The webhook to execute. This may be the object
            or the ID of an existing webhook.
        token
            The webhook token.
        message
            The message to fetch. This may be the object or the ID of an
            existing channel.
        thread
            If provided then the message will be fetched from the target thread
            within the webhook's channel, otherwise it will be fetched from
            the webhook's target channel.

            This is required when trying to fetch a thread message.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The requested message.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook is not found or the webhook's message wasn't found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_webhook_message(
        self,
        # MyPy might not say this but SnowflakeishOr[ExecutableWebhook] isn't valid as ExecutableWebhook isn't Unique
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        message: snowflakes.SnowflakeishOr[messages_.Message],
        content: serde.UnsetNoneOr[typing.Any] = msgspec.UNSET,
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
        attachment: serde.UnsetNoneOr[files.Resourceish | messages_.Attachment] = msgspec.UNSET,
        attachments: serde.UnsetNoneOr[typing.Sequence[files.Resourceish | messages_.Attachment]] = msgspec.UNSET,
        component: serde.UnsetNoneOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetNoneOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetNoneOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetNoneOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
    ) -> messages_.Message:
        """Edit a message sent by a webhook.

         !!! note
            Mentioning everyone, roles, or users in message edits currently
            will not send a push notification showing a new mention to people
            on Discord. It will still highlight in their chat as if they
            were mentioned, however.

            Also important to note that if you specify a text `content`, `mentions_everyone`,
            `mentions_reply`, `user_mentions`, and `role_mentions` will default
            to [`False`][] as the message will be re-parsed for mentions. This will
            also occur if only one of the four are specified

            This is a limitation of Discord's design. If in doubt, specify all
            four of them each time.

        Parameters
        ----------
        webhook
            The webhook to execute. This may be the object
            or the ID of an existing webhook.
        token
            The webhook token.
        message
            The message to delete. This may be the object or the ID of
            an existing message.
        content
            If provided, the message content to update with. If
            [`msgspec.UNSET`][], then the content will not
            be changed. If [`None`][], then the content will be removed.

            Any other value will be cast to a [`str`][] before sending.

            If this is a [`cord_mcp.discord.embeds.Embed`][] and neither the
            `embed` or `embeds` kwargs are provided or if this is a
            [`cord_mcp.discord.files.Resourceish`][] and neither the `attachment` or
            `attachments` kwargs are provided, the values will be overwritten.
            This allows for simpler syntax when sending an embed or an
            attachment alone.
        thread
            If provided then the message will be edited in the target thread
            within the webhook's channel, otherwise it will be edited in
            the webhook's target channel.

            This is required when trying to edit a thread message.
        attachment
            If provided, the attachment to set on the message. If
            [`msgspec.UNSET`][], the previous attachment, if
            present, is not changed. If this is [`None`][], then the
            attachment is removed, if present. Otherwise, the new attachment
            that was provided will be attached.
        attachments
            If provided, the attachments to set on the message. If
            [`msgspec.UNSET`][], the previous attachments, if
            present, are not changed. If this is [`None`][], then the
            attachments is removed, if present. Otherwise, the new attachments
            that were provided will be attached.
        component
            If provided, builder object of the component to set for this message.
            This component will replace any previously set components and passing
            [`None`][] will remove all components.
        components
            If provided, a sequence of the component builder objects set for
            this message. These components will replace any previously set
            components and passing [`None`][] or an empty sequence will
            remove all components.
        embed
            If provided, the embed to set on the message. If
            [`msgspec.UNSET`][], the previous embed(s) are not changed.
            If this is [`None`][] then any present embeds are removed.
            Otherwise, the new embed that was provided will be used as the
            replacement.
        embeds
            If provided, the embeds to set on the message. If
            [`msgspec.UNSET`][], the previous embed(s) are not changed.
            If this is [`None`][] then any present embeds are removed.
            Otherwise, the new embeds that were provided will be used as the
            replacement.
        mentions_everyone
            If provided, sanitation for `@everyone` mentions. If
            [`msgspec.UNSET`][], then the previous setting is
            not changed. If [`True`][], then `@everyone`/`@here` mentions
            in the message content will show up as mentioning everyone that can
            view the chat.
        user_mentions
            If provided, and [`True`][], all user mentions will be detected.
            If provided, and [`False`][], all user mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.users.PartialUser`][] derivatives to enforce mentioning
            specific users.
        role_mentions
            If provided, and [`True`][], all role mentions will be detected.
            If provided, and [`False`][], all role mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.guilds.PartialRole`][] derivatives to enforce mentioning
            specific roles.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The edited message.

        Raises
        ------
        ValueError
            If both `attachment` and `attachments`, `component` and `components`
            or `embed` and `embeds` are specified.
        cord_mcp.discord.errors.BadRequestError
            This may be raised in several discrete situations, such as messages
            being empty with no attachments or embeds; messages with more than
            2000 characters in them, embeds that exceed one of the many embed
            limits; too many attachments; attachments that are too large;
            invalid image URLs in embeds; too many components.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook or the message are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_webhook_message(
        self,
        # MyPy might not say this but SnowflakeishOr[ExecutableWebhook] isn't valid as ExecutableWebhook isn't Unique
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        message: snowflakes.SnowflakeishOr[messages_.Message],
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
    ) -> None:
        """Delete a given message in a given channel.

        Parameters
        ----------
        webhook
            The webhook to execute. This may be the object
            or the ID of an existing webhook.
        token
            The webhook token.
        message
            The message to delete. This may be the object or the ID of
            an existing message.
        thread
            If provided then the message will be deleted from the target thread
            within the webhook's channel, otherwise it will be deleted from
            the webhook's target channel.

            This is required when trying to delete a thread message.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the webhook or the message are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_gateway_url(self) -> str:
        """Fetch the gateway url.

        !!! note
            This endpoint does not require any valid authorization.

        Raises
        ------
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_gateway_bot_info(self) -> sessions.GatewayBotInfo:
        """Fetch the gateway info for the bot.

        Returns
        -------
        cord_mcp.discord.sessions.GatewayBotInfo
            The gateway bot information.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_invite(
        self,
        invite: invites.InviteCode | str,
        *,
        with_counts: bool = True,
        scheduled_event: serde.UnsetOr[snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent]] = msgspec.UNSET,
    ) -> invites.Invite:
        """Fetch an existing invite.

        Parameters
        ----------
        invite
            The invite to fetch. This may be an invite object or
            the code of an existing invite.
        with_counts
            Whether the invite should contain the approximate member counts.
        scheduled_event
            The scheduled event to include with the invite, if any.

        Returns
        -------
        cord_mcp.discord.invites.Invite
            The requested invite.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_invite(
        self, invite: invites.InviteCode | str, reason: serde.UnsetOr[str] = msgspec.UNSET
    ) -> invites.Invite:
        """Delete an existing invite.

        Parameters
        ----------
        invite
            The invite to delete. This may be an invite object or
            the code of an existing invite.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.invites.Invite
            Object of the invite that was deleted.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the guild
            the invite is from or if you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][]
            permission in the channel the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_invite_target_user_ids(
        self, invite: invites.InviteCode | str
    ) -> typing.Sequence[snowflakes.Snowflake]:
        """Fetch the IDs of the users which are allowed to see and accept an invite.

        Parameters
        ----------
        invite
            The invite to fetch the target users of. This may be an invite
            object or the code of an existing invite.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.snowflakes.Snowflake]
            The IDs of the users which are allowed to see and accept the invite.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] or
            [`cord_mcp.discord.permissions.Permissions.VIEW_AUDIT_LOG`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def set_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        """Set the users which are allowed to see and accept an invite.

        !!! warning
            This replaces the invite's target users. Any user which is currently
            allowed to see and accept the invite and is not included in `users`
            will no longer be able to. To change individual users instead, see
            [`cord_mcp.discord.api.rest.RESTClient.add_invite_target_user`][] and
            [`cord_mcp.discord.api.rest.RESTClient.remove_invite_target_user`][].

        !!! note
            The passed users are processed asynchronously by Discord. You can
            keep track of the progress with
            [`cord_mcp.discord.api.rest.RESTClient.fetch_invite_target_users_job`][].

        Parameters
        ----------
        invite
            The invite to set the target users of. This may be an invite
            object or the code of an existing invite.
        users
            The users which should be allowed to see and accept the invite.
            These may be the objects or the IDs of existing users.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the passed users is not a valid user.
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def add_invite_target_user(
        self, invite: invites.InviteCode | str, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]
    ) -> None:
        """Add a user to the users which are allowed to see and accept an invite.

        !!! note
            This will fail while the invite's target users are still being
            processed. See
            [`cord_mcp.discord.api.rest.RESTClient.fetch_invite_target_users_job`][].

        Parameters
        ----------
        invite
            The invite to add the target user to. This may be an invite
            object or the code of an existing invite.
        user
            The user which should be allowed to see and accept the invite.
            This may be the object or the ID of an existing user.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If the invite's target users are still being processed.
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite or user is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def remove_invite_target_user(
        self, invite: invites.InviteCode | str, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]
    ) -> None:
        """Remove a user from the users which are allowed to see and accept an invite.

        !!! note
            This will fail while the invite's target users are still being
            processed. See
            [`cord_mcp.discord.api.rest.RESTClient.fetch_invite_target_users_job`][].

        Parameters
        ----------
        invite
            The invite to remove the target user from. This may be an invite
            object or the code of an existing invite.
        user
            The user which should no longer be allowed to see and accept the
            invite. This may be the object or the ID of an existing user.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If the invite's target users are still being processed.
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite or user is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def bulk_add_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        """Add up to 1000 users to the users which are allowed to see and accept an invite.

        This adds to the invite's existing target users. To replace them
        instead, see [`cord_mcp.discord.api.rest.RESTClient.set_invite_target_users`][].

        !!! note
            This will fail while the invite's target users are still being
            processed. See
            [`cord_mcp.discord.api.rest.RESTClient.fetch_invite_target_users_job`][].

        Parameters
        ----------
        invite
            The invite to add the target users to. This may be an invite
            object or the code of an existing invite.
        users
            The users which should be allowed to see and accept the invite.
            These may be the objects or the IDs of existing users. A maximum
            of 1000 users can be added at once.

            Duplicate users are ignored by Discord.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the passed users is not a valid user, if more than 1000
            users are passed or if the invite's target users are still being
            processed.
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def bulk_remove_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        """Remove up to 1000 users from the users which are allowed to see and accept an invite.

        !!! note
            This will fail while the invite's target users are still being
            processed. See
            [`cord_mcp.discord.api.rest.RESTClient.fetch_invite_target_users_job`][].

        Parameters
        ----------
        invite
            The invite to remove the target users from. This may be an invite
            object or the code of an existing invite.
        users
            The users which should no longer be allowed to see and accept the
            invite. These may be the objects or the IDs of existing users. A
            maximum of 1000 users can be removed at once.

            Duplicate users are ignored by Discord.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the passed users is not a valid user, if more than 1000
            users are passed or if the invite's target users are still being
            processed.
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_invite_target_users_job(self, invite: invites.InviteCode | str) -> invites.TargetUsersJob:
        """Fetch the status of the job processing an invite's target users.

        Parameters
        ----------
        invite
            The invite to fetch the target users job of. This may be an invite
            object or the code of an existing invite.

        Returns
        -------
        cord_mcp.discord.invites.TargetUsersJob
            The status of the job processing the invite's target users.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not the inviter and are missing the
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] or
            [`cord_mcp.discord.permissions.Permissions.VIEW_AUDIT_LOG`][] permission in the
            guild the invite is from.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the invite is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_my_user(self) -> users_.OwnUser:
        """Fetch the token's associated user.

        Returns
        -------
        cord_mcp.discord.users.OwnUser
            The token's associated user.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_my_user(
        self,
        *,
        username: serde.UnsetOr[str] = msgspec.UNSET,
        avatar: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        banner: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
    ) -> users_.OwnUser:
        """Edit the token's associated user.

        Parameters
        ----------
        username
            If provided, the new username.
        avatar
            If provided, the new avatar. If [`None`][],
            the avatar will be removed.
        banner
            If provided, the new banner. If [`None`][],
            the banner will be removed.

        Returns
        -------
        cord_mcp.discord.users.OwnUser
            The edited token's associated user.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.

            Discord also returns this on a rate limit:
            <https://github.com/discord/discord-api-docs/issues/1462>
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_my_guilds(
        self,
        *,
        newest_first: bool = False,
        start_at: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[guilds.PartialGuild]] = msgspec.UNSET,
        shard: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> iterators.LazyIterator[applications.OwnGuild]:
        """Fetch the token's associated guilds.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        newest_first
            Whether to fetch the newest first or the oldest first.
        start_at
            If provided, will start at this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may also be a guild object. In this case, the
            date the object was first created will be used.
        shard
            If provided, only the guilds stored in this shard are returned.

            Apps using large bot sharding must provide this, Discord rejects
            their requests without it. Valid values go from `0` to
            `max_concurrency - 1`, which is not the same as the gateway shard ID.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.applications.OwnGuild]
            The token's associated guilds.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def leave_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /) -> None:
        """Leave a guild.

        Parameters
        ----------
        guild
            The guild to leave. This may be the object or
            the ID of an existing guild.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or you own the guild.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_dm_channel(
        self, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member], /
    ) -> channels_.DMChannel:
        """Create a DM channel with a user.

        Parameters
        ----------
        user
            The user to create the DM channel with. This may be the
            object or the ID of an existing user.

        Returns
        -------
        cord_mcp.discord.channels.DMChannel
            The created DM channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If the user is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_group_dm_channel(
        self,
        access_tokens: typing.Sequence[str],
        /,
        *,
        nicknames: serde.UnsetOr[
            typing.Mapping[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member], str]
        ] = msgspec.UNSET,
    ) -> channels_.GroupDMChannel:
        """Create a new group DM channel with multiple users.

        !!! note
            This endpoint is limited to 10 active group DMs and was intended
            to be used with the now-deprecated GameBridge SDK.

        Parameters
        ----------
        access_tokens
            The access tokens of the users to add to the group DM. These
            must have granted your application the `gdm.join` OAuth2 scope.
        nicknames
            If provided, a mapping of the users to their respective nicknames
            within the group DM.

        Returns
        -------
        cord_mcp.discord.channels.GroupDMChannel
            The created group DM channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the access tokens are invalid.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def add_recipient_to_group_dm(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GroupDMChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        access_token: str,
        nickname: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Add a recipient to a group DM using their access token.

        Parameters
        ----------
        channel
            The group DM channel to add the recipient to. This may be the
            object or the ID of an existing channel.
        user
            The user to add to the group DM. This may be the object or the
            ID of an existing user.
        access_token
            The access token of the user to add. This must have granted your
            application the `gdm.join` OAuth2 scope.
        nickname
            If provided, the nickname of the user being added.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If the access token is invalid.
        cord_mcp.discord.errors.NotFoundError
            If the channel or user is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def remove_recipient_from_group_dm(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GroupDMChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> None:
        """Remove a recipient from a group DM.

        Parameters
        ----------
        channel
            The group DM channel to remove the recipient from. This may be
            the object or the ID of an existing channel.
        user
            The user to remove from the group DM. This may be the object or
            the ID of an existing user.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the channel or user is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    # THIS IS AN OAUTH2 FLOW BUT CAN ALSO BE USED BY BOTS
    @abc.abstractmethod
    async def fetch_application(self) -> applications.Application:
        """Fetch the token's associated application.

        !!! warning
            This endpoint can only be used with a Bot token. Using this with a
            Bearer token will result in a [`cord_mcp.discord.errors.UnauthorizedError`][].

        Returns
        -------
        cord_mcp.discord.applications.Application
            The token's associated application.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_application(
        self,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        custom_install_url: serde.UnsetOr[str] = msgspec.UNSET,
        role_connections_verification_url: serde.UnsetOr[str] = msgspec.UNSET,
        install_params: serde.UnsetOr[applications.ApplicationInstallParameters] = msgspec.UNSET,
        integration_types_config: serde.UnsetOr[
            typing.Mapping[applications.ApplicationIntegrationType, applications.ApplicationIntegrationConfiguration]
        ] = msgspec.UNSET,
        flags: serde.UnsetOr[applications.ApplicationFlags] = msgspec.UNSET,
        icon: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        cover_image: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        interactions_endpoint_url: serde.UnsetOr[str] = msgspec.UNSET,
        tags: serde.UnsetOr[typing.Sequence[str]] = msgspec.UNSET,
        event_webhooks_url: serde.UnsetOr[str] = msgspec.UNSET,
        event_webhooks_status: serde.UnsetOr[applications.ApplicationEventWebhookStatus] = msgspec.UNSET,
        event_webhooks_types: serde.UnsetOr[typing.Sequence[applications.ApplicationEventWebhookType]] = msgspec.UNSET,
    ) -> applications.Application:
        """Edit the token's associated application.

        !!! warning
            This endpoint can only be used with a Bot token. Using this with a
            Bearer token will result in a [`cord_mcp.discord.errors.UnauthorizedError`][].

        Parameters
        ----------
        description
            If provided, the new description of the application.
        custom_install_url
            If provided, the new default custom authorization URL of the application.
        role_connections_verification_url
            If provided, the new role connection verification URL of the application.
        install_params
            If provided, the new settings of the application's default in-app
            authorization link.
        integration_types_config
            If provided, the new default scopes and permissions for each
            installation context the application supports.
        flags
            If provided, the new public flags of the application.
            Only the limited intent flags ([`cord_mcp.discord.applications.ApplicationFlags.GUILD_PRESENCES_INTENT`][],
            [`cord_mcp.discord.applications.ApplicationFlags.GUILD_MEMBERS_INTENT`][] and
            [`cord_mcp.discord.applications.ApplicationFlags.MESSAGE_CONTENT_INTENT_LIMITED`][])
            can be updated through the API.
        icon
            If provided, the new icon of the application. If [`None`][], the
            icon will be removed.
        cover_image
            If provided, the new default rich presence invite cover image of
            the application. If [`None`][], the cover image will be removed.
        interactions_endpoint_url
            If provided, the new URL the application receives interactions on.
            Discord validates this URL before applying it by sending a `PING`
            interaction to it, so it must be reachable and respond correctly.
        tags
            If provided, the new tags describing the content and functionality
            of the application. A maximum of 5 tags of up to 20 characters each
            can be set.
        event_webhooks_url
            If provided, the new URL the application receives webhook events on.
        event_webhooks_status
            If provided, the new status of the application's event webhooks:
            [`cord_mcp.discord.applications.ApplicationEventWebhookStatus.ENABLED`][] to enable them or
            [`cord_mcp.discord.applications.ApplicationEventWebhookStatus.DISABLED`][] to disable them.
        event_webhooks_types
            If provided, the new webhook event types the application subscribes to.

        Returns
        -------
        cord_mcp.discord.applications.Application
            The updated application.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_application_role_connection_metadata_records(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication]
    ) -> typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord]:
        """Fetch the application role connection metadata records.

        !!! note
            This requires the token to have the
            [`cord_mcp.discord.applications.OAuth2Scope.ROLE_CONNECTIONS_WRITE`][] scope enabled.

        Parameters
        ----------
        application
            The application to fetch the application role connection metadata records for.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.applications.ApplicationRoleConnectionMetadataRecord]
            The requested application role connection metadata records.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the application is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def set_application_role_connection_metadata_records(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        records: typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord],
    ) -> typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord]:
        """Set the application role connection metadata records.

        !!! note
            This requires the token to have the
            [`cord_mcp.discord.applications.OAuth2Scope.ROLE_CONNECTIONS_WRITE`][] scope enabled.

        Parameters
        ----------
        application
            The application to set the application role connection metadata records for.
        records
            The records to set for the application.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.applications.ApplicationRoleConnectionMetadataRecord]
            The set application role connection metadata records.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If incorrect values are provided for the records.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the application is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_activity_instance(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication], instance_id: str
    ) -> applications.ActivityInstance:
        """Fetch a live activity instance for a given application.

        Parameters
        ----------
        application
            The application to fetch the activity instance for.
        instance_id
            The ID of the activity instance to fetch.

        Returns
        -------
        cord_mcp.discord.applications.ActivityInstance
            The requested activity instance.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the application or activity instance was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_voice_regions(self) -> typing.Sequence[voices.VoiceRegion]:
        """Fetch available voice regions.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.voices.VoiceRegion]
            The available voice regions.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_user(self, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]) -> users_.User:
        """Fetch a user.

        Parameters
        ----------
        user
            The user to fetch. This can be the object
            or the ID of an existing user.

        Returns
        -------
        cord_mcp.discord.users.User
            The requested user.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the user is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_audit_log(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        after: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        user: serde.UnsetOr[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        event_type: serde.UnsetOr[audit_logs.AuditLogEventType | int] = msgspec.UNSET,
    ) -> iterators.LazyIterator[audit_logs.AuditLog]:
        """Fetch pages of the guild's audit log.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        guild
            The guild to fetch the audit logs from. This can be a
            guild object or the ID of an existing guild.
        before
            If provided, filter to only actions before this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may be any other Discord entity that has an ID. In this case, the
            date the object was first created will be used.

            The entries will be returned in descending order (newest first).
        after
            If provided, filter to only actions after this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may be any other Discord entity that has an ID. In this case, the
            date the object was first created will be used.

            The entries will be returned in ascending order (oldest first).
        user
            If provided, the user to filter for.
        event_type
            If provided, the event type to filter for.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.audit_logs.AuditLog]
            The guild's audit log.

        Raises
        ------
        ValueError
            If both `before` and `after` are specified.
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.VIEW_AUDIT_LOG`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> emojis.KnownCustomEmoji:
        """Fetch a guild emoji.

        Parameters
        ----------
        guild
            The guild to fetch the emoji from. This can be a
            guild object or the ID of an existing guild.
        emoji
            The emoji to fetch. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing emoji.

        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The requested emoji.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild or the emoji are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_emojis(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[emojis.KnownCustomEmoji]:
        """Fetch the emojis of a guild.

        Parameters
        ----------
        guild
            The guild to fetch the emojis from. This can be a
            guild object or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.emojis.KnownCustomEmoji]
            The requested emojis.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        image: files.Resourceish,
        *,
        roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> emojis.KnownCustomEmoji:
        """Create an emoji in a guild.

        Parameters
        ----------
        guild
            The guild to create the emoji on. This can be a
            guild object or the ID of an existing guild.
        name
            The name for the emoji.
        image
            The 128x128 image for the emoji. Maximum upload size is 256kb.
            This can be a still or an animated image.
        roles
            If provided, a collection of the roles that will be able to
            use this emoji. This can be a [`cord_mcp.discord.guilds.PartialRole`][] or
            the ID of an existing role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The created emoji.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value or
            if there are no more spaces for the type of emoji in the guild.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> emojis.KnownCustomEmoji:
        """Edit an emoji in a guild.

        Parameters
        ----------
        guild
            The guild to edit the emoji on. This can be a
            guild object or the ID of an existing guild.
        emoji
            The emoji to edit. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing emoji.
        name
            If provided, the new name for the emoji.
        roles
            If provided, the new collection of roles that will be able to
            use this emoji. This can be a [`cord_mcp.discord.guilds.PartialRole`][] or
            the ID of an existing role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The edited emoji.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or the emoji are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete an emoji in a guild.

        Parameters
        ----------
        guild
            The guild to delete the emoji on. This can be a guild object or the
            ID of an existing guild.
        emoji
            The emoji to delete. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing emoji.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or the emoji are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> emojis.KnownCustomEmoji:
        """Fetch an application emoji.

        Parameters
        ----------
        application
            The application to fetch the emoji from. This can be a [`cord_mcp.discord.guilds.PartialApplication`][]
            or the ID of an application.
        emoji
            The emoji to fetch. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing application emoji.


        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The requested application emoji.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the emoji or the application is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        cord_mcp.discord.errors.ForbiddenError
            If you are not allowed to access the emoji from this application.
        """

    @abc.abstractmethod
    async def fetch_application_emojis(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication]
    ) -> typing.Sequence[emojis.KnownCustomEmoji]:
        """Fetch the emojis of an application.

        Parameters
        ----------
        application
            The application to fetch the emojis from. This can be a [`cord_mcp.discord.guilds.PartialApplication`][]
            or the ID of an application.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.emojis.KnownCustomEmoji]
            The requested emojis.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the application is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        cord_mcp.discord.errors.ForbiddenError
            If you are not allowed to access emojis from this application.
        """

    @abc.abstractmethod
    async def create_application_emoji(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication], name: str, image: files.Resourceish
    ) -> emojis.KnownCustomEmoji:
        """Create an application emoji.

        Parameters
        ----------
        application
            The application to create the emoji for. This can be an
            application object or the ID of an existing application.
        name
            The name for the emoji.
        image
            The 128x128 image for the emoji. Maximum upload size is 256kb.
            This can be a still or an animated image.

        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The created emoji.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value or
            if there is no more spaces for the emoji in the application.
        cord_mcp.discord.errors.ForbiddenError
            If you are trying to create an emoji for an application
            that is not yours.
        cord_mcp.discord.errors.NotFoundError
            If the application is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        name: str,
    ) -> emojis.KnownCustomEmoji:
        """Edit an application emoji.

        Parameters
        ----------
        application
            The application to edit the emoji on. This can be a [`cord_mcp.discord.guilds.PartialApplication`][]
            or the ID of an application.
        emoji
            The emoji to edit. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing emoji.
        name
            The new name for the emoji.

        Returns
        -------
        cord_mcp.discord.emojis.KnownCustomEmoji
            The edited emoji.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are trying to edit an emoji for an application
            that is not yours.
        cord_mcp.discord.errors.NotFoundError
            If the application or the emoji are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> None:
        """Delete an application emoji.

        Parameters
        ----------
        application
            The application to delete the emoji from. This can be a [`cord_mcp.discord.guilds.PartialApplication`][]
            or the ID of an application.
        emoji
            The emoji to delete. This can be a [`cord_mcp.discord.emojis.CustomEmoji`][]
            or the ID of an existing emoji.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are trying to edit an emoji for an application
            that is not yours.
        cord_mcp.discord.errors.NotFoundError
            If the application or the emoji are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_available_sticker_packs(self) -> typing.Sequence[stickers_.StickerPack]:
        """Fetch the available sticker packs.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.stickers.StickerPack]
            The available sticker packs.

        Raises
        ------
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_sticker_pack(
        self, sticker_pack: snowflakes.SnowflakeishOr[stickers_.StickerPack]
    ) -> stickers_.StickerPack:
        """Fetch a sticker pack.

        Parameters
        ----------
        sticker_pack
            The sticker pack to fetch. This can be a sticker pack object or the
            ID of an existing sticker pack.

        Returns
        -------
        cord_mcp.discord.stickers.StickerPack
            The requested sticker pack.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the sticker pack is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_sticker(
        self, sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker]
    ) -> stickers_.GuildSticker | stickers_.StandardSticker:
        """Fetch a sticker.

        Parameters
        ----------
        sticker
            The sticker to fetch. This can be a sticker object or the
            ID of an existing sticker.

        Returns
        -------
        typing.Union[cord_mcp.discord.stickers.GuildSticker, cord_mcp.discord.stickers.StandardSticker]
            The requested sticker.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the sticker is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_stickers(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[stickers_.GuildSticker]:
        """Fetch a standard sticker.

        Parameters
        ----------
        guild
            The guild to request stickers for. This can be a guild object or the
            ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.stickers.GuildSticker]
            The requested stickers.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker],
    ) -> stickers_.GuildSticker:
        """Fetch a guild sticker.

        Parameters
        ----------
        guild
            The guild the sticker is in. This can be a guild object or the
            ID of an existing guild.
        sticker
            The sticker to fetch. This can be a sticker object or the
            ID of an existing sticker.

        Returns
        -------
        cord_mcp.discord.stickers.GuildSticker
            The requested sticker.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or the sticker are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        tag: str,
        image: files.Resourceish,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stickers_.GuildSticker:
        """Create a sticker in a guild.

        Parameters
        ----------
        guild
            The guild to create the sticker on. This can be a guild object or the
            ID of an existing guild.
        name
            The name for the sticker.
        tag
            The tag for the sticker.
        image
            The 320x320 image for the sticker. Maximum upload size is 500kb.
            This can be a still PNG, an animated PNG, a Lottie, or a GIF.

            !!! note
                Lottie support is only available for verified and partnered
                servers.
        description
            If provided, the description of the sticker.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.stickers.GuildSticker
            The created sticker.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value or
            if there are no more spaces for the sticker in the guild.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        tag: serde.UnsetOr[str] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stickers_.GuildSticker:
        """Edit a sticker in a guild.

        Parameters
        ----------
        guild
            The guild to edit the sticker on. This can be a guild object or the
            ID of an existing guild.
        sticker
            The sticker to edit. This can be a sticker object or the ID of an
            existing sticker.
        name
            If provided, the new name for the sticker.
        description
            If provided, the new description for the sticker.
        tag
            If provided, the new sticker tag.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.stickers.GuildSticker
            The edited sticker.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or the sticker are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a sticker in a guild.

        Parameters
        ----------
        guild
            The guild to delete the sticker on. This can be a guild object or
            the ID of an existing guild.
        sticker
            The sticker to delete. This can be a sticker object or the ID
            of an existing sticker.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or the sticker are not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.RESTGuild:
        """Fetch a guild.

        Parameters
        ----------
        guild
            The guild to fetch. This can be the object
            or the ID of an existing guild.

        Returns
        -------
        cord_mcp.discord.guilds.RESTGuild
            The requested guild.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_preview(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.GuildPreview:
        """Fetch a guild preview.

        !!! note
            This will only work for guilds you are a part of or are public.

        Parameters
        ----------
        guild
            The guild to fetch the preview of. This can be a
            guild object or the ID of an existing guild.

        Returns
        -------
        cord_mcp.discord.guilds.GuildPreview
            The requested guild preview.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or you are not part of the guild.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_guild(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        verification_level: serde.UnsetOr[guilds.GuildVerificationLevel] = msgspec.UNSET,
        default_message_notifications: serde.UnsetOr[guilds.GuildMessageNotificationsLevel] = msgspec.UNSET,
        explicit_content_filter_level: serde.UnsetOr[guilds.GuildExplicitContentFilterLevel] = msgspec.UNSET,
        afk_channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel]] = msgspec.UNSET,
        afk_timeout: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        icon: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        owner: serde.UnsetOr[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        splash: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        discovery_splash: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        banner: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        system_channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildTextChannel]] = msgspec.UNSET,
        system_channel_flags: serde.UnsetOr[guilds.GuildSystemChannelFlag] = msgspec.UNSET,
        rules_channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildTextChannel]] = msgspec.UNSET,
        public_updates_channel: serde.UnsetNoneOr[
            snowflakes.SnowflakeishOr[channels_.GuildTextChannel]
        ] = msgspec.UNSET,
        safety_alerts_channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildTextChannel]] = msgspec.UNSET,
        preferred_locale: serde.UnsetOr[str | locales.Locale] = msgspec.UNSET,
        features: serde.UnsetOr[typing.Sequence[guilds.GuildFeature]] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        premium_progress_bar_enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.RESTGuild:
        """Edit a guild.

        Parameters
        ----------
        guild
            The guild to edit. This may be the object
            or the ID of an existing guild.
        name
            If provided, the new name for the guild.
        verification_level
            If provided, the new verification level.
        default_message_notifications
            If provided, the new default message notifications level.
        explicit_content_filter_level
            If provided, the new explicit content filter level.
        afk_channel
            If provided, the new afk channel. Requires `afk_timeout` to
            be set to work.
        afk_timeout
            If provided, the new afk timeout.
        icon
            If provided, the new guild icon. Must be a 1024x1024 image or can be
            an animated gif when the guild has the [`cord_mcp.discord.guilds.GuildFeature.ANIMATED_ICON`][] feature.
        owner
            If provided, the new guild owner.

            !!! warning
                You need to be the owner of the server to use this.
        splash
            If provided, the new guild splash. Must be a 16:9 image and the
            guild must have the [`cord_mcp.discord.guilds.GuildFeature.INVITE_SPLASH`][] feature.
        discovery_splash
            If provided, the new guild discovery splash. Must be a 16:9 image
            and the guild must have the [`cord_mcp.discord.guilds.GuildFeature.DISCOVERABLE`][] feature.
        banner
            If provided, the new guild banner. Must be a 16:9 image and the
            guild must have the [`cord_mcp.discord.guilds.GuildFeature.BANNER`][] feature.
        system_channel
            If provided, the new system channel.
        system_channel_flags
            If provided, the new flags controlling which messages are
            suppressed in the system channel.
        rules_channel
            If provided, the new rules channel.
        public_updates_channel
            If provided, the new public updates channel.
        safety_alerts_channel
            If provided, the new channel that Discord sends safety alerts to.
        preferred_locale
            If provided, the new preferred locale.
        features
            If provided, the guild features to be enabled. Features not provided will be disabled.

            .. warning::
                At the time of writing, Discord ignores non-`mutable features
                <https://discord.com/developers/docs/resources/guild#guild-object-mutable-guild-features>`_.
                This behaviour can change in the future. You should refer to the
                aforementioned link for the most up-to-date information, and
                only supply mutable features.
        description
            If provided, the new guild description.
        premium_progress_bar_enabled
            If provided, whether the guild should display its boost progress bar.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.RESTGuild
            The edited guild.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value. Or
            you are missing the
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission or if you tried to
            pass ownership without being the server owner.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def set_guild_incident_actions(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        invites_disabled_until: datetime.datetime | None = None,
        dms_disabled_until: datetime.datetime | None = None,
    ) -> guilds.GuildIncidents:
        """Set the incident actions for a guild.

        !!! warning
            This endpoint will reset any previous security measures if not specified.
            This is a Discord limitation.

        Parameters
        ----------
        guild
            The guild to set the incident actions for. This may be the object
            or the ID of an existing guild.
        invites_disabled_until
            The datetime when invites will be enabled again.

            If [`None`][], invites will be enabled again immediately.

            !!! note
                If [`cord_mcp.discord.guilds.GuildFeature.INVITES_DISABLED`][] is active, this value will be ignored.
        dms_disabled_until
            The datetime when direct messages between non-friend guild
            members will be enabled again.

            If [`None`][], direct messages will be enabled again immediately.

        Returns
        -------
        cord_mcp.discord.guilds.GuildIncidents
            A guild incidents object with the updated incident actions.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you do not have at least one of the following permissions:
            - [`cord_mcp.discord.permissions.Permissions.ADMINISTRATOR`][]
            - [`cord_mcp.discord.permissions.Permissions.KICK_MEMBERS`][]
            - [`cord_mcp.discord.permissions.Permissions.MODERATE_MEMBERS`][]
            - [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][]
            - [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> None:
        """Delete a guild.

        Parameters
        ----------
        guild
            The guild to delete. This may be the object or
            the ID of an existing guild.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not the owner of the guild.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If you own the guild or if you are not in it.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_channels(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[channels_.GuildChannel]:
        """Fetch the channels in a guild.

        !!! warning
            Starting November 16, 2026, Discord will omit any channel the
            application doesn't have permission to view from the response.
            Permission to view a channel is defined by having
            [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] on it or by
            being connected to it if it is a voice channel. Channel
            categories are viewable if any of their child channels are
            viewable.

        Parameters
        ----------
        guild
            The guild to fetch the channels from. This may be the
            object or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.channels.GuildChannel]
            The requested channels.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_text_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildTextChannel:
        """Create a text channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the channel (relative to the
            category, if any).
        topic
            If provided, the channels topic. Maximum 1024 characters.
        nsfw
            If provided, whether to mark the channel as NSFW.
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        permission_overwrites
            If provided, the permission overwrites for the channel.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        default_auto_archive_duration
            If provided, the auto archive duration Discord's end user client
            should default to when creating threads in this channel.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildTextChannel
            The created channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_news_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildNewsChannel:
        """Create a news channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the channel (relative to the
            category, if any).
        topic
            If provided, the channels topic. Maximum 1024 characters.
        nsfw
            If provided, whether to mark the channel as NSFW.
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        permission_overwrites
            If provided, the permission overwrites for the channel.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        default_auto_archive_duration
            If provided, the auto archive duration Discord's end user client
            should default to when creating threads in this channel.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildNewsChannel
            The created channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_forum_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_thread_rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_forum_layout: serde.UnsetOr[channels_.ForumLayoutType | int] = msgspec.UNSET,
        default_sort_order: serde.UnsetOr[channels_.ForumSortOrderType | int] = msgspec.UNSET,
        available_tags: serde.UnsetOr[typing.Sequence[channels_.ForumTag]] = msgspec.UNSET,
        default_reaction_emoji: str | emojis.Emoji | msgspec.UnsetType | snowflakes.Snowflake = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildForumChannel:
        """Create a forum channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the category.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        permission_overwrites
            If provided, the permission overwrites for the category.
        topic
            If provided, the channels topic. Maximum 1024 characters.
        nsfw
            If provided, whether to mark the channel as NSFW.
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        default_auto_archive_duration
            If provided, the auto archive duration Discord's end user client
            should default to when creating threads in this channel.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        default_thread_rate_limit_per_user
            If provided, the ratelimit that should be set in threads created
            from the forum.
        default_forum_layout
            If provided, the default forum layout to show in the client.
        default_sort_order
            If provided, the default sort order to show in the client.
        available_tags
            If provided, the available tags to select from when creating a thread.
        default_reaction_emoji
            If provided, the new default reaction emoji for threads created in a forum channel.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildForumChannel
            The created forum channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_media_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_thread_rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_forum_layout: serde.UnsetOr[channels_.ForumLayoutType | int] = msgspec.UNSET,
        default_sort_order: serde.UnsetOr[channels_.ForumSortOrderType | int] = msgspec.UNSET,
        available_tags: serde.UnsetOr[typing.Sequence[channels_.ForumTag]] = msgspec.UNSET,
        default_reaction_emoji: str | emojis.Emoji | msgspec.UnsetType | snowflakes.Snowflake = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildMediaChannel:
        """Create a media channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the category.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        permission_overwrites
            If provided, the permission overwrites for the category.
        topic
            If provided, the channels topic. Maximum 1024 characters.
        nsfw
            If provided, whether to mark the channel as NSFW.
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        default_auto_archive_duration
            If provided, the auto archive duration Discord's end user client
            should default to when creating threads in this channel.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        default_thread_rate_limit_per_user
            If provided, the ratelimit that should be set in threads created
            from the forum.
        default_forum_layout
            If provided, the default forum layout to show in the client.
        default_sort_order
            If provided, the default sort order to show in the client.
        available_tags
            If provided, the available tags to select from when creating a thread.
        default_reaction_emoji
            If provided, the new default reaction emoji for threads created in the media channel.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildMediaChannel
            The created media channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_voice_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        user_limit: serde.UnsetOr[int] = msgspec.UNSET,
        bitrate: serde.UnsetOr[int] = msgspec.UNSET,
        video_quality_mode: serde.UnsetOr[channels_.VideoQualityMode | int] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        region: serde.UnsetOr[voices.VoiceRegion | str] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildVoiceChannel:
        """Create a voice channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the channel (relative to the
            category, if any).
        user_limit
            If provided, the maximum users in the channel at once.
            Must be between 0 and 99 with 0 meaning no limit.
        bitrate
            If provided, the bitrate for the channel. Must be
            between 8000 and 96000 or 8000 and 128000 for VIP
            servers.
        video_quality_mode
            If provided, the new video quality mode for the channel.
        permission_overwrites
            If provided, the permission overwrites for the channel.
        region
            If provided, the voice region to for this channel. Passing
            [`None`][] here will set it to "auto" mode where the used
            region will be decided based on the first person who connects to it
            when it's empty.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildVoiceChannel
            The created channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_stage_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        user_limit: serde.UnsetOr[int] = msgspec.UNSET,
        bitrate: serde.UnsetOr[int] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        region: serde.UnsetOr[voices.VoiceRegion | str] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildStageChannel:
        """Create a stage channel in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channel's name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the channel (relative to the
            category, if any).
        user_limit
            If provided, the maximum users in the channel at once.
            Must be between 0 and 99 with 0 meaning no limit.
        bitrate
            If provided, the bitrate for the channel. Must be
            between 8000 and 96000 or 8000 and 128000 for VIP
            servers.
        permission_overwrites
            If provided, the permission overwrites for the channel.
        region
            If provided, the voice region to for this channel. Passing
            [`None`][] here will set it to "auto" mode where the used
            region will be decided based on the first person who connects to it
            when it's empty.
        category
            The category to create the channel under. This may be the
            object or the ID of an existing category.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildStageChannel
            The created channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_guild_category(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildCategory:
        """Create a category in a guild.

        Parameters
        ----------
        guild
            The guild to create the channel in. This may be the
            object or the ID of an existing guild.
        name
            The channels name. Must be between 2 and 1000 characters.
        position
            If provided, the position of the category.
        permission_overwrites
            If provided, the permission overwrites for the category.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildCategory
            The created category.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_message_thread(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        name: str,
        /,
        *,
        # While there is a "default archive duration" setting this doesn't seem to effect this context
        # since it always defaults to 1440 minutes if auto_archive_duration is left undefined.
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = datetime.timedelta(days=1),
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildPublicThread | channels_.GuildNewsThread:
        """Create a public or news thread on a message in a guild channel.

        !!! note
            This call may create a public or news thread dependent on the
            target channel's type and cannot create private threads.

        Parameters
        ----------
        channel
            Object or ID of the guild news or text channel to create a public thread in.
        message
            Object or ID of the message to attach the created thread to.
        name
            Name of the thread channel.
        auto_archive_duration
            If provided, how long the thread should remain inactive until it's archived.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        typing.Union[cord_mcp.discord.channels.GuildPublicThread, cord_mcp.discord.channels.GuildNewsThread]
            The created public or news thread channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.CREATE_PUBLIC_THREADS`][] permission or if you
            can't send messages in the target channel.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_thread(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        type: channels_.ChannelType | int,
        name: str,
        /,
        *,
        # While there is a "default archive duration" setting this doesn't seem to effect this context
        # since it always defaults to 1440 minutes if auto_archive_duration is left undefined.
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = datetime.timedelta(days=1),
        invitable: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildThreadChannel:
        """Create a thread in a guild channel.

        !!! warning
            Private and public threads can only be made in guild text channels,
            and news threads can only be made in guild news channels.

        Parameters
        ----------
        channel
            Object or ID of the guild news or text channel to create a thread in.
        type
            The thread type to create.
        name
            Name of the thread channel.
        auto_archive_duration
            If provided, how long the thread should remain inactive until it's archived.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        invitable
            If provided, whether non-moderators should be able to add other non-moderators to the thread.

            This only applies to private threads.
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildThreadChannel
            The created thread channel.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.CREATE_PUBLIC_THREADS`][] permission or if you
            can't send messages in the target channel.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_forum_post(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        name: str,
        /,
        # Message arguments
        content: serde.UnsetOr[typing.Any] = msgspec.UNSET,
        *,
        attachment: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        attachments: serde.UnsetOr[typing.Sequence[files.Resourceish]] = msgspec.UNSET,
        component: serde.UnsetOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        poll: serde.UnsetOr[special_endpoints.PollBuilder] = msgspec.UNSET,
        sticker: serde.UnsetOr[snowflakes.SnowflakeishOr[stickers_.PartialSticker]] = msgspec.UNSET,
        stickers: serde.UnsetOr[snowflakes.SnowflakeishSequence[stickers_.PartialSticker]] = msgspec.UNSET,
        tts: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
        # Channel arguments
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = datetime.timedelta(days=1),
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        tags: serde.UnsetOr[typing.Sequence[snowflakes.Snowflake]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildPublicThread:
        """Create a post in a forum or media channel.

        Parameters
        ----------
        channel
            Object or ID of the forum or media channel to create a post in.
        name
            Name of the post.
        content
            If provided, the message contents. If
            [`msgspec.UNSET`][], then nothing will be sent
            in the content. Any other value here will be cast to a
            [`str`][].

            If this is a [`cord_mcp.discord.embeds.Embed`][] and no `embed` nor `embeds` kwarg
            is provided, then this will instead update the embed. This allows
            for simpler syntax when sending an embed alone.

            Likewise, if this is a [`cord_mcp.discord.files.Resource`][], then the
            content is instead treated as an attachment if no `attachment` and
            no `attachments` kwargs are provided.
        attachment
            If provided, the message attachment. This can be a resource,
            or string of a path on your computer or a URL.

            Attachments can be passed as many different things, to aid in
            convenience.

            - If a [`pathlib.PurePath`][] or [`str`][] to a valid URL, the
                resource at the given URL will be streamed to Discord when
                sending the message. Subclasses of
                [`cord_mcp.discord.files.WebResource`][] such as
                [`cord_mcp.discord.files.URL`][],
                [`cord_mcp.discord.messages.Attachment`][],
                [`cord_mcp.discord.emojis.Emoji`][],
                [`cord_mcp.discord.embeds.EmbedResource`][], etc will also be uploaded this way.
                This will use bit-inception, so only a small percentage of the
                resource will remain in memory at any one time, thus aiding in
                scalability.
            - If a [`cord_mcp.discord.files.Bytes`][] is passed, or a [`str`][]
                that contains a valid data URI is passed, then this is uploaded
                with a randomized file name if not provided.
            - If a [`cord_mcp.discord.files.File`][], [`pathlib.PurePath`][] or
                [`str`][] that is an absolute or relative path to a file
                on your file system is passed, then this resource is uploaded
                as an attachment using non-blocking code internally and streamed
                using bit-inception where possible. This depends on the
                type of [`concurrent.futures.Executor`][] that is being used for
                the application (default is a thread pool which supports this
                behaviour).
        attachments
            If provided, the message attachments. These can be resources, or
            strings consisting of paths on your computer or URLs.
        component
            If provided, builder object of the component to include in this message.
        components
            If provided, a sequence of the component builder objects to include
            in this message.
        embed
            If provided, the message embed.
        embeds
            If provided, the message embeds.
        poll
            If provided, the message poll.
        sticker
            If provided, the object or ID of a sticker to send on the message.

            As of writing, bots can only send custom stickers from the current guild.
        stickers
            If provided, a sequence of the objects and IDs of up to 3 stickers
            to send on the message.

            As of writing, bots can only send custom stickers from the current guild.
        tts
            If provided, whether the message will be read out by a screen
            reader using Discord's TTS (text-to-speech) system.
        mentions_everyone
            If provided, whether the message should parse @everyone/@here
            mentions.
        mentions_reply
            If provided, whether to mention the author of the message
            that is being replied to.

            This will not do anything if not being used with `reply`.
        user_mentions
            If provided, and [`True`][], all user mentions will be detected.
            If provided, and [`False`][], all user mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.users.PartialUser`][] derivatives to enforce mentioning
            specific users.
        role_mentions
            If provided, and [`True`][], all role mentions will be detected.
            If provided, and [`False`][], all role mentions will be ignored
            if appearing in the message body.
            Alternatively this may be a collection of
            [`cord_mcp.discord.snowflakes.Snowflake`][], or
            [`cord_mcp.discord.guilds.PartialRole`][] derivatives to enforce mentioning
            specific roles.
        flags
            If provided, optional flags to set on the message. If
            [`msgspec.UNSET`][], then nothing is changed.

            Note that some flags may not be able to be set. Currently the only
            flags that can be set are [`cord_mcp.discord.messages.MessageFlag.NONE`][] and
            [`cord_mcp.discord.messages.MessageFlag.SUPPRESS_EMBEDS`][].
        auto_archive_duration
            If provided, how long the post should remain inactive until it's archived.

            This should be either 60, 1440, 4320 or 10080 minutes and, as of
            writing, ignores the parent channel's set default_auto_archive_duration
            when passed as [`msgspec.UNSET`][].
        rate_limit_per_user
            If provided, the amount of seconds a user has to wait
            before being able to send another message in the channel.
            Maximum 21600 seconds.
        tags
            If provided, the tags to add to the created post.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.channels.GuildPublicThread
            The created post.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.SEND_MESSAGES`][]
            permission in the channel.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def join_thread(self, channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel], /) -> None:
        """Join a thread channel.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to join.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you cannot join this thread.
        cord_mcp.discord.errors.NotFoundError
            If the thread channel does not exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def add_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
    ) -> None:
        """Add a user to a thread channel.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to add a member to.
        user
            Object or ID of the user to add to the thread.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you cannot add a user to this thread.
        cord_mcp.discord.errors.NotFoundError
            If the thread channel doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def leave_thread(self, channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel], /) -> None:
        """Leave a thread channel.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to leave.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.NotFoundError
            If you're not in the thread or it doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def remove_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
    ) -> None:
        """Remove a user from a thread.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to remove a user from.
        user
            Object or ID of the user to remove from the thread.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you cannot remove this user from the thread.
        cord_mcp.discord.errors.NotFoundError
            If the thread channel or member doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
        *,
        with_member: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> channels_.ThreadMember:
        """Fetch a thread member.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to fetch the member of.
        user
            Object or ID of the user to fetch the thread member of.
        with_member
            Whether to include the guild member object in the response.

        Returns
        -------
        cord_mcp.discord.channels.ThreadMember
            The thread member.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you access the thread.
        cord_mcp.discord.errors.NotFoundError
            If the thread channel or member doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_thread_members(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        /,
        after: serde.UnsetOr[snowflakes.Snowflakeish] = msgspec.UNSET,
        *,
        with_member: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.ThreadMember]:
        """Fetch a thread's members.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        channel
            Object or ID of the thread channel to fetch the members of.
        after
            If provided, fetch thread members after this time.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.channels.ThreadMember]
            An iterator to fetch the thread members.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you access the thread.
        cord_mcp.discord.errors.NotFoundError
            If the thread channel doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_active_threads(
        self, guild: snowflakes.SnowflakeishOr[guilds.Guild], /
    ) -> typing.Sequence[channels_.GuildThreadChannel]:
        """Fetch a guild's active threads.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the active threads of.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.channels.GuildThreadChannel]
            A sequence of the guild's active threads.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you access the guild's active threads.
        cord_mcp.discord.errors.NotFoundError
            If the guild doesn't exist.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_public_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildNewsThread | channels_.GuildPublicThread]:
        """Fetch a channel's public archived threads.

        !!! note
            The exceptions on this endpoint will only be raised once the
            result is awaited or iterated over. Invoking this function
            itself will not raise anything.

        Parameters
        ----------
        channel
            Object or ID of the channel to fetch the archived threads of.
        before
            The date to fetch threads before.

            This is based on the thread's `archive_timestamp` field.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[typing.Union[cord_mcp.discord.channels.GuildNewsChannel, cord_mcp.discord.channels.GuildPublicThread]]
            An iterator to fetch the threads.

            !!! note
                This call is not a coroutine function, it returns a special type of
                lazy iterator that will perform API calls as you iterate across it.
                See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you cannot access the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_private_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildPrivateThread]:
        """Fetch a channel's private archived threads.

        !!! note
            The exceptions on this endpoint will only be raised once the
            result is awaited or iterated over. Invoking this function
            itself will not raise anything.

        Parameters
        ----------
        channel
            Object or ID of the channel to fetch the private archived threads of.
        before
            The date to fetch threads before.

            This is based on the thread's `archive_timestamp` field.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.channels.GuildPrivateThread]
            An iterator to fetch the threads.

            !!! note
                This call is not a coroutine function, it returns a special type of
                lazy iterator that will perform API calls as you iterate across it.
                See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you do not have [`cord_mcp.discord.permissions.Permissions.MANAGE_THREADS`][] in the target channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_joined_private_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[channels_.GuildThreadChannel]] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildPrivateThread]:
        """Fetch the private archived threads you have joined in a channel.

        !!! note
            The exceptions on this endpoint will only be raised once the
            result is awaited or iterated over. Invoking this function
            itself will not raise anything.

        Parameters
        ----------
        channel
            Object or ID of the channel to fetch the private archived threads of.
        before
            If provided, fetch joined threads before this snowflake. If you
            provide a datetime object, it will be transformed into a snowflake.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.channels.GuildPrivateThread]
            An iterator to fetch the threads.

            !!! note
                This call is not a coroutine function, it returns a special type of
                lazy iterator that will perform API calls as you iterate across it.
                See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you cannot access the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def reposition_channels(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        positions: serde.UnsetOr[
            typing.Mapping[int, snowflakes.SnowflakeishOr[channels_.GuildChannel]]
        ] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> special_endpoints.ChannelRepositioner:
        """Return a [`cord_mcp.discord.api.special_endpoints.ChannelRepositioner`][], used to reposition channels in a guild.

        See [`cord_mcp.discord.api.special_endpoints.ChannelRepositioner`][] for more functionality on this endpoint

        Parameters
        ----------
        guild
            The guild to reposition the channels in. This may be the
            object or the ID of an existing guild.
        positions
            A mapping of the new position to the object or the ID of an existing channel,
            relative to their parent category, if any.

            !!! note
                Instead of using the `positions` parameter, you should make
                use of the returned [`cord_mcp.discord.api.special_endpoints.ChannelRepositioner`][].
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_CHANNELS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.

        Returns
        -------
        cord_mcp.discord.api.special_endpoints.ChannelRepositioner
            The channel repositioner.

        """

    @abc.abstractmethod
    async def fetch_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> guilds.Member:
        """Fetch a guild member.

        Parameters
        ----------
        guild
            The guild to get the member from. This may be the
            object or the ID of an existing guild.
        user
            The user to get the member for. This may be the
            object or the ID of an existing user.

        Returns
        -------
        cord_mcp.discord.guilds.Member
            The requested member.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or the user are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_member_permissions(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> permissions_.Permissions:
        """Fetch the guild wide permissions of a member.

        The result combines the member's roles with `@everyone`. Channel
        overwrites are not included, use
        [`cord_mcp.discord.api.rest.RESTClient.fetch_channel_member_permissions`][]
        for those.

        Parameters
        ----------
        guild
            The guild to compute the permissions in. This may be the
            object or the ID of an existing guild.
        user
            The member to compute the permissions for. This may be the
            object or the ID of an existing user.

        Returns
        -------
        cord_mcp.discord.permissions.Permissions
            The computed permissions.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or the user is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_members(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        /,
        *,
        start_at: serde.UnsetOr[
            snowflakes.SearchableSnowflakeishOr[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
    ) -> iterators.LazyIterator[guilds.Member]:
        """Fetch the members from a guild.

        !!! warning
            This endpoint requires the [cord_mcp.discord.intents.Intents.GUILD_MEMBERS] intent
            to be enabled in the dashboard, not necessarily authenticated with it
            if using the gateway. If you don't have the intents you can use
            [`cord_mcp.discord.api.rest.RESTClient.search_members`][] which doesn't require
            any intents.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        guild
            The guild to fetch the members of. This may be the
            object or the ID of an existing guild.
        start_at
            If provided, will start after this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may also be a user object. In this case, the date the object was
            first created will be used.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.guilds.Member]
            An iterator to fetch the members.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_my_member(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.Member:
        """Fetch the Oauth token's associated member in a guild.

        !!! warning
            This endpoint can only be used with a Bearer token. Using this
            with a Bot token will result in a [`cord_mcp.discord.errors.UnauthorizedError`][].

        Returns
        -------
        cord_mcp.discord.guilds.Member
            The associated guild member.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def search_members(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], name: str
    ) -> typing.Sequence[guilds.Member]:
        """Search the members in a guild by nickname and username.

        !!! note
            Unlike [`cord_mcp.discord.api.rest.RESTClient.fetch_members`][] this endpoint isn't paginated and
            therefore will return all the members in one go rather than needing
            to be asynchronously iterated over.

        Parameters
        ----------
        guild
            The object or ID of the guild to search members in.
        name
            The query to match username(s) and nickname(s) against.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.guilds.Member]
            A sequence of the members who matched the provided `name`.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def search_messages(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        content: serde.UnsetOr[str] = msgspec.UNSET,
        limit: serde.UnsetOr[int] = msgspec.UNSET,
        offset: serde.UnsetOr[int] = msgspec.UNSET,
        max_id: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[messages_.PartialMessage]] = msgspec.UNSET,
        min_id: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[messages_.PartialMessage]] = msgspec.UNSET,
        slop: serde.UnsetOr[int] = msgspec.UNSET,
        channels: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.PartialChannel]] = msgspec.UNSET,
        author_types: serde.UnsetOr[typing.Sequence[messages_.MessageSearchAuthorType]] = msgspec.UNSET,
        authors: serde.UnsetOr[snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        mentioned_users: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
        mentioned_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        replied_to_users: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
        replied_to_messages: serde.UnsetOr[snowflakes.SnowflakeishSequence[messages_.PartialMessage]] = msgspec.UNSET,
        pinned: serde.UnsetOr[bool] = msgspec.UNSET,
        has: serde.UnsetOr[typing.Sequence[messages_.MessageSearchHasType]] = msgspec.UNSET,
        embed_types: serde.UnsetOr[typing.Sequence[messages_.MessageSearchEmbedType]] = msgspec.UNSET,
        embed_providers: serde.UnsetOr[typing.Sequence[str]] = msgspec.UNSET,
        link_hostnames: serde.UnsetOr[typing.Sequence[str]] = msgspec.UNSET,
        attachment_filenames: serde.UnsetOr[typing.Sequence[str]] = msgspec.UNSET,
        attachment_extensions: serde.UnsetOr[typing.Sequence[str]] = msgspec.UNSET,
        sort_by: serde.UnsetOr[messages_.MessageSearchSortMode] = msgspec.UNSET,
        sort_order: serde.UnsetOr[messages_.MessageSearchSortOrder] = msgspec.UNSET,
        include_nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        wait_for_index: bool = True,
    ) -> messages_.MessageSearchResult:
        """Search the messages in a guild.

        !!! warning
            This endpoint requires the [`cord_mcp.discord.permissions.Permissions.READ_MESSAGE_HISTORY`][]
            permission and is restricted according to whether the message content
            intent is enabled for your application.

        !!! note
            If the guild is not yet indexed, Discord asks to retry the search
            later. By default this waits for the time Discord asks for and
            retries once, see `wait_for_index`.

        Parameters
        ----------
        guild
            The guild to search the messages in. This may be the object
            or the ID of an existing guild.
        content
            If provided, filter the messages by their content
            (max 1024 characters).
        limit
            If provided, the maximum amount of messages to return (1-25).

            !!! note
                Due to speed optimizations on Discord's side, the search may
                return slightly fewer results than specified here when messages
                have not been accessed for a long time. Do not rely on the
                length of the returned sequence to paginate the results; use
                `offset` and [`cord_mcp.discord.messages.MessageSearchResult.total_results`][]
                instead. Discord also notes that `total_results` may not be
                accurate while messages are actively being created or deleted.
        offset
            If provided, the number to offset the returned messages by
            (max 9975). Together with the maximum `limit` of 25, this means
            Discord only allows retrieving the first 10000 results of a search.
        max_id
            If provided, only return messages before this snowflake. If you
            provide a datetime object, it will be transformed into a snowflake.
            This may be any other Discord entity that has an ID. In this
            case, the date the object was first created will be used.
        min_id
            If provided, only return messages after this snowflake. If you
            provide a datetime object, it will be transformed into a snowflake.
            This may be any other Discord entity that has an ID. In this
            case, the date the object was first created will be used.
        slop
            If provided, the maximum number of words to skip between matching
            tokens in the search content (max 100, defaults to `2`).
        channels
            If provided, filter the messages by the channels they were sent in.
        author_types
            If provided, filter the messages by the type of their author.
        authors
            If provided, filter the messages by their authors.
        mentioned_users
            If provided, filter the messages by the users they mention.
        mentioned_roles
            If provided, filter the messages by the roles they mention.
        mentions_everyone
            If provided, filter the messages by whether they do or do not mention `@everyone`.
        replied_to_users
            If provided, filter the messages by the users they reply to.
        replied_to_messages
            If provided, filter the messages by the messages they reply to.
        pinned
            If provided, filter the messages by whether they are or are not pinned.
        has
            If provided, filter the messages by whether or not they have specific things.
        embed_types
            If provided, filter the messages by their embed types.
        embed_providers
            If provided, filter the messages by their embed providers. This is case-sensitive.
        link_hostnames
            If provided, filter the messages by their link hostnames.
        attachment_filenames
            If provided, filter the messages by their attachment filenames.
        attachment_extensions
            If provided, filter the messages by their attachment extensions.
        sort_by
            If provided, the sorting algorithm to use for the results.
            Defaults to [`cord_mcp.discord.messages.MessageSearchSortMode.TIMESTAMP`][].
        sort_order
            If provided, the direction to sort the results in. Defaults to
            [`cord_mcp.discord.messages.MessageSearchSortOrder.DESCENDING`][]. This is
            not respected when sorting by
            [`cord_mcp.discord.messages.MessageSearchSortMode.RELEVANCE`][].
        include_nsfw
            If provided, whether to include results from age-restricted channels.
        wait_for_index
            Whether to wait for the time Discord asks for and retry once if the
            guild's messages have not yet been indexed. Defaults to [`True`][].

            If [`False`][], a [`cord_mcp.discord.errors.SearchNotIndexedError`][] is raised
            immediately instead.

        Returns
        -------
        cord_mcp.discord.messages.MessageSearchResult
            The result of the search.

        Raises
        ------
        cord_mcp.discord.errors.SearchNotIndexedError
            If the guild's messages have not yet been indexed, either
            immediately if `wait_for_index` is [`False`][] or if they are still
            not indexed after the retry.
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.READ_MESSAGE_HISTORY`][]
            permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        nickname: serde.UnsetNoneOr[str] = msgspec.UNSET,
        roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        mute: serde.UnsetOr[bool] = msgspec.UNSET,
        deaf: serde.UnsetOr[bool] = msgspec.UNSET,
        voice_channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel]] = msgspec.UNSET,
        communication_disabled_until: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.Member:
        """Edit a guild member.

        Parameters
        ----------
        guild
            The guild to edit. This may be the object
            or the ID of an existing guild.
        user
            The user to edit. This may be the object
            or the ID of an existing user.
        nickname
            If provided, the new nick for the member. If [`None`][],
            will remove the members nick.

            Requires the [`cord_mcp.discord.permissions.Permissions.MANAGE_NICKNAMES`][] permission.
        roles
            If provided, the new roles for the member.

            Requires the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        mute
            If provided, the new server mute state for the member.

            Requires the [`cord_mcp.discord.permissions.Permissions.MUTE_MEMBERS`][] permission.
        deaf
            If provided, the new server deaf state for the member.

            Requires the [`cord_mcp.discord.permissions.Permissions.DEAFEN_MEMBERS`][] permission.
        voice_channel
            If provided, [`None`][] or the object or the ID of
            an existing voice channel to move the member to.
            If [`None`][], will disconnect the member from voice.

            Requires the [`cord_mcp.discord.permissions.Permissions.MOVE_MEMBERS`][] permission
            and the [`cord_mcp.discord.permissions.Permissions.CONNECT`][] permission in the
            original voice channel and the target voice channel.

            !!! note
                If the member is not in a voice channel, this will
                take no effect.
        communication_disabled_until
            If provided, the datetime when the timeout (disable communication)
            of the member expires, up to 28 days in the future, or [`None`][]
            to remove the timeout from the member.

            Requires the [`cord_mcp.discord.permissions.Permissions.MODERATE_MEMBERS`][] permission.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.Member
            Object of the member that was updated.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing a permission to do an action.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or the user are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_my_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        nickname: serde.UnsetNoneOr[str] = msgspec.UNSET,
        avatar: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        banner: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        bio: serde.UnsetNoneOr[str] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.Member:
        """Edit the current user's member in a guild.

        Parameters
        ----------
        guild
            The guild to edit the member in. This may be the object
            or the ID of an existing guild.
        nickname
            If provided, the new nickname for the member. If
            [`None`][], will remove the members nickname.

            Requires the [`cord_mcp.discord.permissions.Permissions.CHANGE_NICKNAME`][] permission.
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.
        avatar
            If provided, the new guild specific avatar for the member. If,
            [`None`][], will remove the members avatar.
        banner
            If provided, the new guild specific banner for the member. If,
            [`None`][], will remove the members banner.
        bio
            If provided, the new guild specific bio for the member. If,
            [`None`][], will remove the members bio.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.Member
            Object of the member that was updated.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing a permission to do an action.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def add_role_to_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Add a role to a member.

        Parameters
        ----------
        guild
            The guild where the member is in. This may be the
            object or the ID of an existing guild.
        user
            The user to add the role to. This may be the
            object or the ID of an existing user.
        role
            The role to add. This may be the object or the
            ID of an existing role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild, user or role are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def remove_role_from_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Remove a role from a member.

        Parameters
        ----------
        guild
            The guild where the member is in. This may be the
            object or the ID of an existing guild.
        user
            The user to remove the role from. This may be the
            object or the ID of an existing user.
        role
            The role to remove. This may be the object or the
            ID of an existing role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild, user or role are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def kick_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Kick a member from a guild.

        Parameters
        ----------
        guild
            The guild to kick the member from. This may be the
            object or the ID of an existing guild.
        user
            The user to kick. This may be the object
            or the ID of an existing user.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.KICK_MEMBERS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or user are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def kick_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        """Alias of [`cord_mcp.discord.api.rest.RESTClient.kick_user`][]."""

    @abc.abstractmethod
    async def ban_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Ban the given user from this guild.

        Parameters
        ----------
        guild
            The guild to ban the member from. This may be the
            object or the ID of an existing guild.
        user
            The user to kick. This may be the object
            or the ID of an existing user.
        delete_message_seconds
            If provided, the number of seconds to delete messages for.
            This can be represented as either an int/float between 0 and 604800 (7 days), or
            a [`datetime.timedelta`][] object.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or user are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def ban_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        """Alias of [`cord_mcp.discord.api.rest.RESTClient.ban_user`][]."""

    @abc.abstractmethod
    async def bulk_ban_users(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.BulkBanResponse:
        """Ban up to 200 users from a guild at once.

        Parameters
        ----------
        guild
            The guild to ban the users from. This may be the
            object or the ID of an existing guild.
        users
            The users to ban. These may be the objects or the IDs of
            existing users. A maximum of 200 users can be banned at once.
        delete_message_seconds
            If provided, the number of seconds to delete messages for.
            This can be represented as either an int/float between 0 and 604800 (7 days), or
            a [`datetime.timedelta`][] object.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.BulkBanResponse
            The IDs of the users which were banned and of those which were not.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value, or if
            none of the users could be banned.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][] or
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permissions.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def unban_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Unban a member from a guild.

        Parameters
        ----------
        guild
            The guild to unban the member from. This may be the
            object or the ID of an existing guild.
        user
            The user to unban. This may be the object
            or the ID of an existing user.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or user are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def unban_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        """Alias of [`cord_mcp.discord.api.rest.RESTClient.unban_user`][]."""

    @abc.abstractmethod
    async def fetch_ban(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> guilds.GuildBan:
        """Fetch the guild's ban info for a user.

        Parameters
        ----------
        guild
            The guild to fetch the ban from. This may be the
            object or the ID of an existing guild.
        user
            The user to fetch the ban of. This may be the
            object or the ID of an existing user.

        Returns
        -------
        cord_mcp.discord.guilds.GuildBan
            The requested ban info.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or user are not found or if the user
            is not banned.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_bans(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        /,
        *,
        newest_first: bool = False,
        start_at: serde.UnsetOr[
            snowflakes.SearchableSnowflakeishOr[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
    ) -> iterators.LazyIterator[guilds.GuildBan]:
        """Fetch the bans of a guild.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it.
            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        guild
            The guild to fetch the bans from. This may be the
            object or the ID of an existing guild.
        newest_first
            Whether to fetch the newest first or the oldest first.
        start_at
            If provided, will start at this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may also be a scheduled event object object. In this case, the
            date the object was first created will be used.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.guilds.GuildBan]
            The requested bans.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.BAN_MEMBERS`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_role(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], role: snowflakes.SnowflakeishOr[guilds.PartialRole]
    ) -> guilds.Role:
        """Fetch a single role of a guild.

        Parameters
        ----------
        guild
            The guild to fetch the role from. This may be the
            object or the ID of an existing guild.
        role
            The role to fetch. This may be the object or the
            ID of an existing role.

        Returns
        -------
        cord_mcp.discord.guilds.Role
            The requested role.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or the role is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_role_permissions(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], role: snowflakes.SnowflakeishOr[guilds.PartialRole]
    ) -> permissions_.Permissions:
        """Fetch the guild wide permissions a role grants.

        The result combines the role with `@everyone`. Other roles, member
        specific restrictions and channel overwrites are not included, use
        [`cord_mcp.discord.api.rest.RESTClient.fetch_channel_role_permissions`][] for
        the latter.

        Parameters
        ----------
        guild
            The guild to compute the permissions in. This may be the
            object or the ID of an existing guild.
        role
            The role to compute the permissions for. This may be the
            object or the ID of an existing role.

        Returns
        -------
        cord_mcp.discord.permissions.Permissions
            The computed permissions.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or the role is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_roles(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> typing.Sequence[guilds.Role]:
        """Fetch the roles of a guild.

        Parameters
        ----------
        guild
            The guild to fetch the roles from. This may be the
            object or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.guilds.Role]
            The requested roles.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_role(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        permissions: serde.UnsetOr[permissions_.Permissions] = permissions_.Permissions.NONE,
        color: serde.UnsetOr[colors.Colorish | colors.ColorGradient] = msgspec.UNSET,
        colour: serde.UnsetOr[colors.Colorish | colors.ColorGradient] = msgspec.UNSET,
        hoist: serde.UnsetOr[bool] = msgspec.UNSET,
        icon: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        unicode_emoji: serde.UnsetOr[str] = msgspec.UNSET,
        mentionable: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.Role:
        """Create a role.

        Parameters
        ----------
        guild
            The guild to create the role in. This may be the
            object or the ID of an existing guild.
        name
            If provided, the name for the role.
        permissions
            The permissions to give the role. This will default to setting
            NO permissions if left as the default value. This is in contrast to
            default behaviour on Discord where some random permissions will
            be set by default.
        color
            If provided, the role's color. Passing a
            [`cord_mcp.discord.colors.ColorGradient`][] can be used to give the role a
            gradient or holographic color style instead of a solid color.

            Gradient and holographic styles can only be used if the guild has
            the [`cord_mcp.discord.guilds.GuildFeature.ENHANCED_ROLE_COLORS`][] feature.

            !!! note
                When the gradient's tertiary color is provided, the API
                enforces the role color to be the holographic style, which
                can be built with [`cord_mcp.discord.colors.ColorGradient.holographic`][].
        colour
            An alias for `color`.
        hoist
            If provided, whether to hoist the role.
        icon
            If provided, the role icon. Must be a 64x64 image under 256kb.
        unicode_emoji
            If provided, the standard emoji to set as the role icon.
        mentionable
            If provided, whether to make the role mentionable.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.Role
            The created role.

        Raises
        ------
        TypeError
            If both `color` and `colour` are specified or if both `icon` and
            `unicode_emoji` are specified.
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def reposition_roles(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        positions: typing.Mapping[int, snowflakes.SnowflakeishOr[guilds.PartialRole]],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Reposition the roles in a guild.

        Parameters
        ----------
        guild
            The guild to reposition the roles in. This may be
            the object or the ID of an existing guild.
        positions
            A mapping of the position to the role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_role(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        permissions: serde.UnsetOr[permissions_.Permissions] = msgspec.UNSET,
        color: serde.UnsetOr[colors.Colorish | colors.ColorGradient] = msgspec.UNSET,
        colour: serde.UnsetOr[colors.Colorish | colors.ColorGradient] = msgspec.UNSET,
        hoist: serde.UnsetOr[bool] = msgspec.UNSET,
        icon: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        unicode_emoji: serde.UnsetNoneOr[str] = msgspec.UNSET,
        mentionable: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.Role:
        """Edit a role.

        Parameters
        ----------
        guild
            The guild to edit the role in. This may be the
            object or the ID of an existing guild.
        role
            The role to edit. This may be the object or the
            ID of an existing role.
        name
            If provided, the new name for the role.
        permissions
            If provided, the new permissions for the role.
        color
            If provided, the new color for the role. Passing a
            [`cord_mcp.discord.colors.ColorGradient`][] can be used to give the role a
            gradient or holographic color style instead of a solid color, or
            to remove such a style again by passing a gradient with only a
            primary color.

            Gradient and holographic styles can only be used if the guild has
            the [`cord_mcp.discord.guilds.GuildFeature.ENHANCED_ROLE_COLORS`][] feature.

            !!! note
                When the gradient's tertiary color is provided, the API
                enforces the role color to be the holographic style, which
                can be built with [`cord_mcp.discord.colors.ColorGradient.holographic`][].
        colour
            An alias for `color`.
        hoist
            If provided, whether to hoist the role.
        icon
            If provided, the new role icon. Must be a 64x64 image
            under 256kb.
        unicode_emoji
            If provided, the new unicode emoji to set as the role icon.
        mentionable
            If provided, whether to make the role mentionable.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.Role
            The edited role.

        Raises
        ------
        TypeError
            If both `color` and `colour` are specified or if both `icon` and
            `unicode_emoji` are specified.
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or role are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_role(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a role.

        Parameters
        ----------
        guild
            The guild to delete the role in. This may be the
            object or the ID of an existing guild.
        role
            The role to delete. This may be the object or the
            ID of an existing role.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_ROLES`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or role are not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_role_member_counts(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Mapping[snowflakes.Snowflake, int]:
        """Fetch role member counts.

        Fetch the member counts for each role.

        Parameters
        ----------
        guild
            The guild to fetch the roles from. This may be the
            object or the ID of an existing guild.

        Returns
        -------
        typing.Mapping[cord_mcp.discord.snowflakes.Snowflake, int]
            A mapping of role ID's to their member count.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def estimate_guild_prune_count(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        days: serde.UnsetOr[int] = msgspec.UNSET,
        include_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
    ) -> int:
        """Estimate the guild prune count.

        Parameters
        ----------
        guild
            The guild to estimate the guild prune count for. This may be the object
            or the ID of an existing guild.
        days
            If provided, number of days to count prune for.
        include_roles
            If provided, the role(s) to include. By default, this endpoint will
            not count users with roles. Providing roles using this attribute
            will make members with the specified roles also get included into
            the count.

        Returns
        -------
        int
            The estimated guild prune count.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] and
            [`cord_mcp.discord.permissions.Permissions.KICK_MEMBERS`][] permissions, or the
            [`cord_mcp.discord.permissions.Permissions.ADMINISTRATOR`][] permission if the guild
            has the [`cord_mcp.discord.guilds.GuildFeature.PRUNE_REQUIRES_ADMIN`][] feature.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def begin_guild_prune(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        days: serde.UnsetOr[int] = msgspec.UNSET,
        compute_prune_count: serde.UnsetOr[bool] = msgspec.UNSET,
        include_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> int | None:
        """Begin the guild prune.

        Parameters
        ----------
        guild
            The guild to begin the guild prune in. This may be the object
            or the ID of an existing guild.
        days
            If provided, number of days to count prune for.
        compute_prune_count
            If provided, whether to return the prune count. This is discouraged
            for large guilds.
        include_roles
            If provided, the role(s) to include. By default, this endpoint will
            not count users with roles. Providing roles using this attribute
            will make members with the specified roles also get included into
            the count.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        typing.Optional[int]
            If `compute_prune_count` is not provided or [`True`][], the
            number of members pruned. Else [`None`][].

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] and
            [`cord_mcp.discord.permissions.Permissions.KICK_MEMBERS`][] permissions, or the
            [`cord_mcp.discord.permissions.Permissions.ADMINISTRATOR`][] permission if the guild
            has the [`cord_mcp.discord.guilds.GuildFeature.PRUNE_REQUIRES_ADMIN`][] feature.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_voice_regions(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[voices.VoiceRegion]:
        """Fetch the available voice regions for a guild.

        Parameters
        ----------
        guild
            The guild to fetch the voice regions for. This may be the object
            or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.voices.VoiceRegion]
            The available voice regions for the guild.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_invites(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[invites.InviteWithMetadata] | typing.Sequence[invites.Invite]:
        """Fetch the guild's invites.

        Parameters
        ----------
        guild
            The guild to fetch the invites for. This may be the object
            or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.invites.InviteWithMetadata] | typing.Sequence[cord_mcp.discord.invites.Invite]
            The invites for the guild.

            Will contain the metadata if you have the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            or [`cord_mcp.discord.permissions.Permissions.VIEW_AUDIT_LOG`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_integrations(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[guilds.Integration]:
        """Fetch the guild's integrations.

        Parameters
        ----------
        guild
            The guild to fetch the integrations for. This may be the object
            or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.guilds.Integration]
            The integrations for the guild.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_widget(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.GuildWidget:
        """Fetch a guild's public widget.

        !!! note
            This requires no permissions, but the guild must have its widget enabled.

        Parameters
        ----------
        guild
            The guild to fetch the widget from. This can be the object
            or the ID of an existing guild.

        Returns
        -------
        cord_mcp.discord.guilds.GuildWidget
            The requested guild widget.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If the guild has its widget disabled.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_widget_settings(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> guilds.GuildWidgetSettings:
        """Fetch a guild's widget settings.

        Parameters
        ----------
        guild
            The guild to fetch the widget settings from. This can be the object
            or the ID of an existing guild.

        Returns
        -------
        cord_mcp.discord.guilds.GuildWidgetSettings
            The requested guild widget settings.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    @deprecation.deprecated("Use 'edit_widget_settings' instead.")
    async def edit_widget(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildChannel]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.GuildWidgetSettings:
        """Edit a guild's widget settings.

        !!! deprecated 2.7.0
            Use [`cord_mcp.discord.api.rest.RESTClient.edit_widget_settings`][] instead.

        Parameters
        ----------
        guild
            The guild to edit the widget settings in. This can be the object
            or the ID of an existing guild.
        channel
            If provided, the channel to set the widget to. If [`None`][],
            will not set to any.
        enabled
            If provided, whether to enable the widget.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.GuildWidgetSettings
            The edited guild widget settings.
        """

    @abc.abstractmethod
    async def edit_widget_settings(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildChannel]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.GuildWidgetSettings:
        """Edit a guild's widget settings.

        Parameters
        ----------
        guild
            The guild to edit the widget settings in. This can be the object
            or the ID of an existing guild.
        channel
            If provided, the channel to set the widget to. If [`None`][],
            will not set to any.
        enabled
            If provided, whether to enable the widget.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.GuildWidgetSettings
            The edited guild widget settings.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_welcome_screen(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.WelcomeScreen:
        """Fetch a guild's welcome screen.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the welcome screen for.

        Returns
        -------
        cord_mcp.discord.guilds.WelcomeScreen
            The requested welcome screen.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or the welcome screen has never been set
            for this guild (if the welcome screen has been set for a guild
            before and then disabled you should still be able to fetch it).
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_welcome_screen(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        channels: serde.UnsetNoneOr[typing.Sequence[guilds.WelcomeChannel]] = msgspec.UNSET,
    ) -> guilds.WelcomeScreen:
        """Edit the welcome screen of a community guild.

        Parameters
        ----------
        guild
            ID or object of the guild to edit the welcome screen for.
        description
            If provided, the description to set for the guild's welcome screen.
            This may be [`None`][] to unset the description.
        enabled
            If provided, Whether the guild's welcome screen should be enabled.
        channels
            If provided, a sequence of up to 5 public channels to set in this
            guild's welcome screen. This may be passed as [`None`][] to
            remove all welcome channels

            !!! note
                Custom emojis may only be included in a guild's welcome channels
                if it's boost status is tier 2 or above.

        Returns
        -------
        cord_mcp.discord.guilds.WelcomeScreen
            The edited guild welcome screen.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If more than 5 welcome channels are provided or if a custom emoji
            is included on a welcome channel in a guild that doesn't have tier
            2 of above boost status or if a private channel is included as a
            welcome channel.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][] permission, are not part of
            the guild or the guild doesn't have access to the community welcome
            screen feature.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_onboarding(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> guilds.GuildOnboarding:
        """Fetch a guild's onboarding object.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the onboarding object for.

        Returns
        -------
        cord_mcp.discord.guilds.GuildOnboarding
            The requested onboarding object.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_guild_onboarding(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        default_channel_ids: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.GuildChannel]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        mode: serde.UnsetOr[guilds.GuildOnboardingMode] = msgspec.UNSET,
        prompts: serde.UnsetOr[typing.Sequence[special_endpoints.GuildOnboardingPromptBuilder]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.GuildOnboarding:
        """Edit a guilds onboarding flow.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the onboarding object for.
        default_channel_ids
            Sequence of channel ids that a user get opted into by default.
        enabled
            If the onboarding flow should be enabled in this guild.
        mode
            The onboarding mode for the guild. For further information look at [`cord_mcp.discord.guilds.GuildOnboardingMode`][].
        prompts
            The prompts of the onboarding flow.
            For further information look at [`cord_mcp.discord.api.special_endpoints.GuildOnboardingPromptBuilder`][].
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.guilds.GuildOnboarding
            The requested onboarding object.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_vanity_url(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> invites.VanityURL:
        """Fetch a guild's vanity url.

        Parameters
        ----------
        guild
            The guild to fetch the vanity url from. This can
            be the object or the ID of an existing guild.

        Returns
        -------
        cord_mcp.discord.invites.VanityURL
            The requested invite.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_template(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
    ) -> templates.Template:
        """Create a guild template.

        Parameters
        ----------
        guild
            The guild to create a template from.
        name
            The name to use for the created template.
        description
            The description to set for the template.

        Returns
        -------
        cord_mcp.discord.templates.Template
            The object of the created template.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_template(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], template: str | templates.Template
    ) -> templates.Template:
        """Delete a guild template.

        Parameters
        ----------
        guild
            The guild to delete a template in.
        template
            Object or string code of the template to delete.

        Returns
        -------
        cord_mcp.discord.templates.Template
            The deleted template's object.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_template(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        template: templates.Template | str,
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
    ) -> templates.Template:
        """Modify a guild template.

        Parameters
        ----------
        guild
            The guild to edit a template in.
        template
            Object or string code of the template to modify.
        name
            The name to set for this template.
        description
            The description to set for the template.

        Returns
        -------
        cord_mcp.discord.templates.Template
            The object of the edited template.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_template(self, template: str | templates.Template) -> templates.Template:
        """Fetch a guild template.

        Parameters
        ----------
        template
            The object or string code of the template to fetch.

        Returns
        -------
        cord_mcp.discord.templates.Template
            The object of the found template.

        Raises
        ------
        cord_mcp.discord.errors.NotFoundError
            If the template was not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_templates(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[templates.Template]:
        """Fetch the templates for a guild.

        Parameters
        ----------
        guild
            The object or ID of the guild to get the templates for.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.templates.Template]
            A sequence of the found template objects.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found or are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def sync_guild_template(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], template: str | templates.Template
    ) -> templates.Template:
        """Create a guild template.

        Parameters
        ----------
        guild
            The guild to sync a template in.
        template
            Object or code of the template to sync.

        Returns
        -------
        cord_mcp.discord.templates.Template
            The object of the synced template.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the guild or are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD`][]
            permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild or template is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def build_message_action_row(self) -> special_endpoints.MessageActionRowBuilder:
        """Build a message action row message component for use in message create and REST calls.

        Returns
        -------
        cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder
            The initialised action row builder.
        """

    @abc.abstractmethod
    def build_modal_action_row(self) -> special_endpoints.ModalActionRowBuilder:
        """Build an action row modal component for use in interactions and REST calls.

        Returns
        -------
        cord_mcp.discord.api.special_endpoints.ModalActionRowBuilder
            The initialised action row builder.
        """

    @abc.abstractmethod
    async def fetch_scheduled_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
    ) -> scheduled_events.ScheduledEvent:
        """Fetch a scheduled event.

        Parameters
        ----------
        guild
            The guild the event bellongs to. This may be the object or the
            ID of an existing guild.
        event
            The event to fetch. This may be the object or the
            ID of an existing event.

        Returns
        -------
        cord_mcp.discord.scheduled_events.ScheduledEvent
            The scheduled event.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the permission needed to view this event.

            For `VOICE` and `STAGE_CHANNEL` events, [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][]
            is required in their associated guild to see the event.
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_scheduled_events(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[scheduled_events.ScheduledEvent]:
        """Fetch the scheduled events for a guild.

        !!! note
            `VOICE` and `STAGE_CHANNEL` events are only included if the bot has
            `VOICE` or `STAGE_CHANNEL` permissions in the associated channel.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch scheduled events for.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.scheduled_events.ScheduledEvent]
            Sequence of the scheduled events.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_stage_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        name: str,
        /,
        start_time: datetime.datetime,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        end_time: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
        image: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        privacy_level: int | scheduled_events.EventPrivacyLevel = scheduled_events.EventPrivacyLevel.GUILD_ONLY,
        recurrence_rule: serde.UnsetOr[scheduled_events.ScheduledEventRecurrenceRule] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> scheduled_events.ScheduledStageEvent:
        """Create a scheduled stage event.

        Parameters
        ----------
        guild
            The guild to create the event in.
        channel
            The stage channel to create the event in.
        name
            The name of the event.
        start_time
            When the event is scheduled to start.
        description
            The event's description.
        end_time
            When the event should be scheduled to end.
        image
            The event's display image.
        privacy_level
            The event's privacy level.

            This effects who can view and subscribe to the event.
        recurrence_rule
            If provided, the rule for how often this event should recur.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.scheduled_events.ScheduledStageEvent
            The created scheduled stage event.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing permissions to create the scheduled event.

            You need the following permissions in the target stage channel:
            [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][],
            [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][],
            and [`cord_mcp.discord.permissions.Permissions.CONNECT`][].
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_voice_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        name: str,
        /,
        start_time: datetime.datetime,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        end_time: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
        image: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        privacy_level: int | scheduled_events.EventPrivacyLevel = scheduled_events.EventPrivacyLevel.GUILD_ONLY,
        recurrence_rule: serde.UnsetOr[scheduled_events.ScheduledEventRecurrenceRule] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> scheduled_events.ScheduledVoiceEvent:
        """Create a scheduled voice event.

        Parameters
        ----------
        guild
            The guild to create the event in.
        channel
            The voice channel to create the event in.
        name
            The name of the event.
        start_time
            When the event is scheduled to start.
        description
            The event's description.
        end_time
            When the event should be scheduled to end.
        image
            The event's display image.
        privacy_level
            The event's privacy level.

            This effects who can view and subscribe to the event.
        recurrence_rule
            If provided, the rule for how often this event should recur.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.scheduled_events.ScheduledVoiceEvent
            The created scheduled voice event.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing permissions to create the scheduled event.

            You need the following permissions in the target voice channel:
            [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][],
            [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][],
            and [`cord_mcp.discord.permissions.Permissions.CONNECT`][].
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_external_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        /,
        location: str,
        start_time: datetime.datetime,
        end_time: datetime.datetime,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        image: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        privacy_level: int | scheduled_events.EventPrivacyLevel = scheduled_events.EventPrivacyLevel.GUILD_ONLY,
        recurrence_rule: serde.UnsetOr[scheduled_events.ScheduledEventRecurrenceRule] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> scheduled_events.ScheduledExternalEvent:
        """Create a scheduled external event.

        Parameters
        ----------
        guild
            The guild to create the event in.
        name
            The name of the event.
        location
            The location the event.
        start_time
            When the event is scheduled to start.
        end_time
            When the event is scheduled to end.
        description
            The event's description.
        image
            The event's display image.
        privacy_level
            The event's privacy level.

            This effects who can view and subscribe to the event.
        recurrence_rule
            If provided, the rule for how often this event should recur.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.scheduled_events.ScheduledExternalEvent
            The created scheduled external event.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_scheduled_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.PartialChannel]] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        entity_type: serde.UnsetOr[int | scheduled_events.ScheduledEventType] = msgspec.UNSET,
        image: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        location: serde.UnsetOr[str] = msgspec.UNSET,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        privacy_level: serde.UnsetOr[int | scheduled_events.EventPrivacyLevel] = msgspec.UNSET,
        start_time: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
        end_time: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        status: serde.UnsetOr[int | scheduled_events.ScheduledEventStatus] = msgspec.UNSET,
        recurrence_rule: serde.UnsetNoneOr[scheduled_events.ScheduledEventRecurrenceRule] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> scheduled_events.ScheduledEvent:
        """Edit a scheduled event.

        Parameters
        ----------
        guild
            The guild to edit the event in.
        event
            The scheduled event to edit.
        channel
            The channel a `VOICE` or `STAGE` event should be associated with.
        description
            The event's description.
        entity_type
            The type of entity the event should target.
        image
            The event's display image.
        location
            The location of an `EXTERNAL` event.

            Must be passed when changing an event to `EXTERNAL`.
        name
            The event's name.
        privacy_level
            The event's privacy level.

            This effects who can view and subscribe to the event.
        start_time
            When the event should be scheduled to start.
        end_time
            When the event should be scheduled to end.

            This can only be set to [`None`][] for `STAGE` and `VOICE` events.
            Must be provided when changing an event to `EXTERNAL`.
        status
            The event's new status.

            `SCHEDULED` events can be set to `ACTIVE` and `CANCELED`.
            `ACTIVE` events can only be set to `COMPLETED`.
        recurrence_rule
            If provided, the new rule for how often this event should recur.
            If [`None`][], the recurrence rule will be removed.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.scheduled_events.ScheduledEvent
            The edited scheduled event.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing permissions to edit the scheduled event.

            For `VOICE` and `STAGE_INSTANCE` events, you need the following
            permissions in the event's associated channel: [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][],
            [`cord_mcp.discord.permissions.Permissions.VIEW_CHANNEL`][] and [`cord_mcp.discord.permissions.Permissions.CONNECT`][].

            For `EXTERNAL` events you just need the [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_scheduled_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a scheduled event.

        Parameters
        ----------
        guild
            The guild to delete the event from.
        event
            The scheduled event to delete.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the [`cord_mcp.discord.permissions.Permissions.MANAGE_EVENTS`][] permission.
        cord_mcp.discord.errors.NotFoundError
            If the guild or event is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    def fetch_scheduled_event_users(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
        *,
        newest_first: bool = False,
        start_at: serde.UnsetOr[
            snowflakes.SearchableSnowflakeishOr[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
    ) -> iterators.LazyIterator[scheduled_events.ScheduledEventUser]:
        """Asynchronously iterate over the users who're subscribed to a scheduled event.

        !!! note
            This call is not a coroutine function, it returns a special type of
            lazy iterator that will perform API calls as you iterate across it,
            thus any errors documented below will happen then.

            See [`cord_mcp.discord.iterators`][] for the full API for this iterator type.

        Parameters
        ----------
        guild
            The guild to fetch the scheduled event users from.
        event
            The scheduled event to fetch the subscribed users for.
        newest_first
            Whether to fetch the newest first or the oldest first.
        start_at
            If provided, will start at this snowflake. If you provide
            a datetime object, it will be transformed into a snowflake. This
            may also be a scheduled event object object. In this case, the
            date the object was first created will be used.

        Returns
        -------
        cord_mcp.discord.iterators.LazyIterator[cord_mcp.discord.scheduled_events.ScheduledEventUser]
            The token's associated guilds.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or event was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_stage_instance(
        self, channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel]
    ) -> stage_instances.StageInstance:
        """Fetch the stage instance associated with a guild stage channel.

        Parameters
        ----------
        channel
            The guild stage channel to fetch the stage instance from.

        Returns
        -------
        cord_mcp.discord.stage_instances.StageInstance
            The stage instance associated with the guild stage channel.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the stage instance or channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.RateLimitedError
            Usually, Hikari will handle and retry on hitting
            rate-limits automatically. This includes most bucket-specific
            rate-limits and global rate-limits. In some rare edge cases,
            however, Discord implements other undocumented rules for
            rate-limiting, such as limits per attribute. These cannot be
            detected or handled normally by Hikari due to their undocumented
            nature, and will trigger this exception if they occur.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        topic: str,
        privacy_level: serde.UnsetOr[int | stage_instances.StageInstancePrivacyLevel],
        send_start_notification: serde.UnsetOr[bool] = msgspec.UNSET,
        scheduled_event_id: serde.UnsetOr[snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stage_instances.StageInstance:
        """Create a stage instance in guild stage channel.

        Parameters
        ----------
        channel
            The channel to use for the stage instance creation.
        topic
            The topic for the stage instance.
        privacy_level
            The privacy level for the stage instance.
        send_start_notification
            Whether to send a notification to *all* server members that the stage instance has started.
        scheduled_event_id
            The ID of the scheduled event to associate with the stage instance.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.stage_instances.StageInstance
            The created stage instance.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the interaction or response is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.RateLimitedError
            Usually, Hikari will handle and retry on hitting
            rate-limits automatically. This includes most bucket-specific
            rate-limits and global rate-limits. In some rare edge cases,
            however, Discord implements other undocumented rules for
            rate-limiting, such as limits per attribute. These cannot be
            detected or handled normally by Hikari due to their undocumented
            nature, and will trigger this exception if they occur.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        privacy_level: serde.UnsetOr[int | stage_instances.StageInstancePrivacyLevel] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stage_instances.StageInstance:
        """Edit the stage instance in a guild stage channel.

        Parameters
        ----------
        channel
            The channel that the stage instance is associated with.
        topic
            The topic for the stage instance.
        privacy_level
            The privacy level for the stage instance.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.stage_instances.StageInstance
            The edited stage instance.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token
            or you are not a moderator of the stage instance).
        cord_mcp.discord.errors.NotFoundError
            If the interaction or response is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.RateLimitedError
            Usually, Hikari will handle and retry on hitting
            rate-limits automatically. This includes most bucket-specific
            rate-limits and global rate-limits. In some rare edge cases,
            however, Discord implements other undocumented rules for
            rate-limiting, such as limits per attribute. These cannot be
            detected or handled normally by Hikari due to their undocumented
            nature, and will trigger this exception if they occur.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete the stage instance.

        Parameters
        ----------
        channel
            The guild stage channel to fetch the stage instance from.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the interaction or response is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.RateLimitedError
            Usually, Hikari will handle and retry on hitting
            rate-limits automatically. This includes most bucket-specific
            rate-limits and global rate-limits. In some rare edge cases,
            however, Discord implements other undocumented rules for
            rate-limiting, such as limits per attribute. These cannot be
            detected or handled normally by Hikari due to their undocumented
            nature, and will trigger this exception if they occur.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_poll_voters(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        answer_id: int,
        /,
        *,
        after: serde.UnsetOr[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        limit: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> typing.Sequence[users_.User]:
        """Fetch users that voted for a specific answer.

        Parameters
        ----------
        channel
            The channel the poll is in.
        message
            The message the poll is in.
        answer_id
            The answers id.
        after
            The votes to collect, after this user voted.
        limit
            The amount of votes to collect. Maximum 100, default 25

        Returns
        -------
        typing.Sequence[users.User]
            An sequence of Users.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the entitlement was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def end_poll(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        /,
    ) -> messages_.Message:
        """End a poll.

        Parameters
        ----------
        channel
            The channel the poll is in.
        message
            The message the poll is in.

        Returns
        -------
        cord_mcp.discord.messages.Message
            The message that had its poll ended.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the entitlement was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_auto_mod_rules(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[auto_mod.AutoModRule]:
        """Fetch a guild's auto-moderation rules.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the auto-moderation rules of.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.auto_mod.AutoModRule]
            Sequence of the guild's auto-moderation rules.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the `MANAGE_GUILD` permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        /,
    ) -> auto_mod.AutoModRule:
        """Fetch an auto-moderation rule.

        Parameters
        ----------
        guild
            Object or ID of the guild to fetch the auto-moderation rules of.
        rule
            Object or ID of the auto-moderation rule to fetch.

        Returns
        -------
        cord_mcp.discord.auto_mod.AutoModRule
            The fetched auto-moderation rule.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the `MANAGE_GUILD` permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or rule was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        name: str,
        event_type: auto_mod.AutoModEventType | int,
        trigger: special_endpoints.AutoModTriggerBuilder,
        actions: typing.Sequence[special_endpoints.AutoModActionBuilder],
        enabled: serde.UnsetOr[bool] = True,
        exempt_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        exempt_channels: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.PartialChannel]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> auto_mod.AutoModRule:
        """Create an auto-moderation rule.

        Parameters
        ----------
        guild
            Object or ID of the guild to create the auto-moderation rules in.
        name
            The rule's name.
        event_type
            The type of user content creation event this rule should trigger on.
        trigger
            The trigger builder to create the rule from.
        actions
            Sequence of the actions to execute when this rule is triggered.
        enabled
            Whether this auto-moderation rule should be enabled.
        exempt_channels
            Sequence of up to 50 objects and IDs of channels which are not
            effected by the rule.
        exempt_roles
            Sequence of up to 20 objects and IDs of roles which are not
            effected by the rule.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.auto_mod.AutoModRule
            The created auto-moderation rule.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the `MANAGE_GUILD` permission or if you try to
            set a TIMEOUT action without the `MODERATE_MEMBERS` permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        event_type: serde.UnsetOr[auto_mod.AutoModEventType | int] = msgspec.UNSET,
        trigger: serde.UnsetOr[special_endpoints.AutoModTriggerBuilder] = msgspec.UNSET,
        actions: serde.UnsetOr[typing.Sequence[special_endpoints.AutoModActionBuilder]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        exempt_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        exempt_channels: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.PartialChannel]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> auto_mod.AutoModRule:
        """Edit an auto-moderation rule.

        Parameters
        ----------
        guild
            Object or ID of the guild to edit an auto-moderation rule in.
        rule
            Object or ID of the auto-moderation rule to edit.
        name
            If specified, the rule's new name.
        event_type
            The type of user content creation event this rule should trigger on.
        trigger
            The trigger builder to edit the trigger from.
        actions
            If specified, a sequence of the actions to execute when this rule
            is triggered.
        enabled
            If specified, whether this auto-moderation rule should be enabled.
        exempt_channels
            If specified, a sequence of up to 50 objects and IDs of channels
            which are not effected by the rule.
        exempt_roles
            If specified, a sequence of up to 20 objects and IDs of roles which
            are not effected by the rule.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.auto_mod.AutoModRule
            The created auto-moderation rule.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the `MANAGE_GUILD` permission or if you try to
            set a TIMEOUT action without the `MODERATE_MEMBERS` permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete an auto-moderation rule.

        Parameters
        ----------
        guild
            Object or ID of the guild to delete the auto-moderation rules of.
        rule
            Object or ID of the auto-moderation rule to delete.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing the `MANAGE_GUILD` permission.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.NotFoundError
            If the guild or rule was not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_default_soundboard_sounds(self) -> typing.Sequence[soundboard.SoundboardSound]:
        """Fetch the default soundboard sounds.

        These are the sounds built into Discord that are available to every
        user, regardless of the guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.soundboard.SoundboardSound]
            The default soundboard sounds.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_soundboard_sounds(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[soundboard.SoundboardSound]:
        """Fetch the soundboard sounds of a guild.

        !!! note
            The `user` of the returned sounds is only included if you have
            [`cord_mcp.discord.permissions.Permissions.CREATE_GUILD_EXPRESSIONS`][] or
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.

        Parameters
        ----------
        guild
            The guild to fetch the soundboard sounds of. This can be a guild
            object or the ID of an existing guild.

        Returns
        -------
        typing.Sequence[cord_mcp.discord.soundboard.SoundboardSound]
            The soundboard sounds of the guild.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def fetch_guild_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        /,
    ) -> soundboard.SoundboardSound:
        """Fetch a soundboard sound of a guild.

        !!! note
            The `user` of the returned sound is only included if you have
            [`cord_mcp.discord.permissions.Permissions.CREATE_GUILD_EXPRESSIONS`][] or
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server.

        Parameters
        ----------
        guild
            The guild the sound is in. This can be a guild object or the
            ID of an existing guild.
        sound
            The sound to fetch. This can be a sound object or the ID of an
            existing sound.

        Returns
        -------
        cord_mcp.discord.soundboard.SoundboardSound
            The requested sound.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are not part of the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild or sound is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def create_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        sound: files.Resourceish,
        *,
        volume: serde.UnsetOr[float] = msgspec.UNSET,
        emoji: serde.UnsetOr[str | emojis.Emoji | snowflakes.Snowflake] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> soundboard.SoundboardSound:
        """Create a soundboard sound in a guild.

        Parameters
        ----------
        guild
            The guild to create the sound in. This can be a guild object or the
            ID of an existing guild.
        name
            The name for the sound. Must be between 2 and 32 characters long.
        sound
            The MP3 or Ogg sound file. Maximum upload size is 512kb and the
            maximum duration is 5.2 seconds.
        volume
            If provided, the volume of the sound, from 0 to 1.
        emoji
            If provided, the emoji of the sound. This can be a unicode emoji
            string, a [`cord_mcp.discord.emojis.UnicodeEmoji`][], a custom emoji object or
            the ID of an existing custom emoji.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.soundboard.SoundboardSound
            The created sound.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value or
            if there are no more spaces for the sound in the guild.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.CREATE_GUILD_EXPRESSIONS`][]
            in the server.
        cord_mcp.discord.errors.NotFoundError
            If the guild is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def edit_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        volume: serde.UnsetNoneOr[float] = msgspec.UNSET,
        emoji: serde.UnsetNoneOr[str | emojis.Emoji | snowflakes.Snowflake] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> soundboard.SoundboardSound:
        """Edit a soundboard sound in a guild.

        Parameters
        ----------
        guild
            The guild the sound is in. This can be a guild object or the
            ID of an existing guild.
        sound
            The sound to edit. This can be a sound object or the ID of an
            existing sound.
        name
            If provided, the new name for the sound. Must be between 2 and 32
            characters long.
        volume
            If provided, the new volume of the sound, from 0 to 1.
            If `None`, the volume is reset to the default.
        emoji
            If provided, the new emoji of the sound. This can be a unicode emoji
            string, a [`cord_mcp.discord.emojis.UnicodeEmoji`][], a custom emoji object or
            the ID of an existing custom emoji. If `None`, the emoji is removed.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Returns
        -------
        cord_mcp.discord.soundboard.SoundboardSound
            The edited sound.

        Raises
        ------
        cord_mcp.discord.errors.BadRequestError
            If any of the fields that are passed have an invalid value.
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.CREATE_GUILD_EXPRESSIONS`][]
            or [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server and the sound is your own, or
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            otherwise.
        cord_mcp.discord.errors.NotFoundError
            If the guild or sound is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def delete_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        """Delete a soundboard sound in a guild.

        Parameters
        ----------
        guild
            The guild the sound is in. This can be a guild object or the
            ID of an existing guild.
        sound
            The sound to delete. This can be a sound object or the ID of an
            existing sound.
        reason
            If provided, the reason that will be recorded in the audit logs.
            Maximum of 512 characters.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.CREATE_GUILD_EXPRESSIONS`][]
            or [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            in the server and the sound is your own, or
            [`cord_mcp.discord.permissions.Permissions.MANAGE_GUILD_EXPRESSIONS`][]
            otherwise.
        cord_mcp.discord.errors.NotFoundError
            If the guild or sound is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """

    @abc.abstractmethod
    async def send_soundboard_sound(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel | channels_.GuildStageChannel],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        *,
        source_guild: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.PartialGuild]] = msgspec.UNSET,
    ) -> None:
        """Play a soundboard sound in a voice or stage channel.

        !!! note
            The bot must be connected to the channel and must not be muted,
            deafened or suppressed.

        Parameters
        ----------
        channel
            The voice or stage channel to play the sound in. This can be a
            channel object or the ID of an existing channel.
        sound
            The sound to play. This can be a sound object or the ID of an
            existing sound.
        source_guild
            If provided, the guild the sound is from. This is required for
            sounds of other guilds. This can be a guild object or the ID of an
            existing guild.

        Raises
        ------
        cord_mcp.discord.errors.ForbiddenError
            If you are missing [`cord_mcp.discord.permissions.Permissions.SPEAK`][],
            [`cord_mcp.discord.permissions.Permissions.USE_SOUNDBOARD`][] or, for sounds
            of other guilds, [`cord_mcp.discord.permissions.Permissions.USE_EXTERNAL_SOUNDS`][]
            in the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel or sound is not found.
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """
