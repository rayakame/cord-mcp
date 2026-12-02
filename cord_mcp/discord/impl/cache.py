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
"""Zero-copy in-memory cache implementation storing frozen `msgspec.Struct` entities."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("CacheImpl",)

import logging
import typing

import msgspec

from cord_mcp.discord import channels as channels_
from cord_mcp.discord import messages, snowflakes
from cord_mcp.discord.api import cache
from cord_mcp.discord.api import config as config_api
from cord_mcp.discord.impl import config as config_impl
from cord_mcp.discord.internal import cache as cache_utility
from cord_mcp.discord.internal import collections

if typing.TYPE_CHECKING:
    from cord_mcp.discord import emojis, guilds, invites, presences, soundboard, stickers, users, voices

_LOGGER: typing.Final[logging.Logger] = logging.getLogger("cord_mcp.discord.cache")

_SKIP_PARTIAL_MESSAGE_FIELDS: typing.Final[frozenset[str]] = frozenset(
    {"id", "channel_id", "guild_id", "legacy_stickers"}
)


def _merge_partial_message(cached: messages.Message, partial: messages.PartialMessage) -> messages.Message:
    updates: dict[str, typing.Any] = {"channel_id": partial.channel_id}
    if partial.guild_id is not None:
        updates["guild_id"] = partial.guild_id

    for field_name in messages.PartialMessage.__struct_fields__:
        if field_name in _SKIP_PARTIAL_MESSAGE_FIELDS:
            continue
        value = getattr(partial, field_name)
        if value is not msgspec.UNSET:
            updates[field_name] = value

    return msgspec.structs.replace(cached, **updates)


def _invite_users(invite: invites.InviteWithMetadata) -> dict[snowflakes.Snowflake, users.User]:
    result: dict[snowflakes.Snowflake, users.User] = {}
    if invite.inviter is not None:
        result[invite.inviter.id] = invite.inviter
    if invite.target_user is not None:
        result[invite.target_user.id] = invite.target_user
    return result


def _message_users(message: messages.Message) -> dict[snowflakes.Snowflake, users.User]:
    result: dict[snowflakes.Snowflake, users.User] = {message.author.id: message.author}
    if message.member is not None:
        result[message.member.user.id] = message.member.user
    for user_id, user in message.user_mentions.items():
        result[user_id] = user
    return result


class CacheImpl(cache.MutableCache):
    """In-memory cache implementation backed directly by frozen `msgspec.Struct` models.

    Parameters
    ----------
    settings
        The cache settings to use. Defaults to `CacheSettings()`.
    """

    __slots__: typing.Sequence[str] = (
        "_dm_channel_entries",
        "_emoji_entries",
        "_guild_channel_entries",
        "_guild_entries",
        "_guild_thread_entries",
        "_invite_entries",
        "_me",
        "_message_entries",
        "_role_entries",
        "_settings",
        "_soundboard_sound_entries",
        "_sticker_entries",
        "_user_entries",
        "_user_ref_counts",
    )

    _me: users.OwnUser | None
    _dm_channel_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, snowflakes.Snowflake]
    _emoji_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, emojis.KnownCustomEmoji]
    _guild_channel_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, channels_.PermissibleGuildChannel]
    _guild_thread_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, channels_.GuildThreadChannel]
    _guild_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, cache_utility.GuildRecord]
    _invite_entries: collections.ExtendedMutableMapping[str, invites.InviteWithMetadata]
    _role_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, guilds.Role]
    _soundboard_sound_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, soundboard.SoundboardSound]
    _sticker_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, stickers.GuildSticker]
    _user_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, users.User]
    _user_ref_counts: dict[snowflakes.Snowflake, int]
    _message_entries: collections.ExtendedMutableMapping[snowflakes.Snowflake, messages.Message]

    def __init__(self, settings: config_impl.CacheSettings | None = None) -> None:
        self._settings = settings if settings is not None else config_impl.CacheSettings()
        self._create_cache()

    @property
    @typing.override
    def settings(self) -> config_impl.CacheSettings:
        return self._settings

    def _create_cache(self) -> None:
        self._me = None
        self._dm_channel_entries = collections.LimitedCapacityCacheMap(limit=self._settings.max_dm_channel_ids)
        self._emoji_entries = collections.FreezableDict()
        self._guild_channel_entries = collections.FreezableDict()
        self._guild_thread_entries = collections.FreezableDict()
        self._guild_entries = collections.FreezableDict()
        self._invite_entries = collections.FreezableDict()
        self._role_entries = collections.FreezableDict()
        self._soundboard_sound_entries = collections.FreezableDict()
        self._sticker_entries = collections.FreezableDict()
        self._user_entries = collections.FreezableDict()
        self._user_ref_counts = {}
        self._message_entries = collections.LimitedCapacityCacheMap(
            limit=self._settings.max_messages, on_expire=self._on_message_expire
        )

    def _is_cache_enabled_for(self, required_flag: config_api.CacheComponents) -> bool:
        return (self._settings.components & required_flag) == required_flag

    def _retain_user(self, user: users.User) -> None:
        self._user_entries[user.id] = user
        self._user_ref_counts[user.id] = self._user_ref_counts.get(user.id, 0) + 1

    def _release_user(self, user_id: snowflakes.Snowflake) -> None:
        remaining = self._user_ref_counts.get(user_id, 0) - 1
        if remaining <= 0:
            self._user_ref_counts.pop(user_id, None)
            self._user_entries.pop(user_id, None)
            self._dm_channel_entries.pop(user_id, None)
        else:
            self._user_ref_counts[user_id] = remaining

    def _remove_guild_record_if_empty(
        self, guild_id: snowflakes.Snowflake, record: cache_utility.GuildRecord, /
    ) -> None:
        if guild_id in self._guild_entries and record.empty():
            del self._guild_entries[guild_id]

    def _get_or_create_guild_record(self, guild_id: snowflakes.Snowflake) -> cache_utility.GuildRecord:
        if guild_id not in self._guild_entries:
            self._guild_entries[guild_id] = cache_utility.GuildRecord()
        return self._guild_entries[guild_id]

    @typing.override
    def clear(self) -> None:
        if self._settings.components == config_api.CacheComponents.NONE:
            return
        self._create_cache()

    # =========================================================================
    # DM Channel IDs
    # =========================================================================

    @typing.override
    def clear_dm_channel_ids(self) -> cache.CacheView[snowflakes.Snowflake, snowflakes.Snowflake]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.DM_CHANNEL_IDS):
            return cache_utility.EmptyCacheView()

        result = self._dm_channel_entries
        self._dm_channel_entries = collections.LimitedCapacityCacheMap(limit=self._settings.max_dm_channel_ids)
        return cache_utility.CacheMappingView(result)

    @typing.override
    def delete_dm_channel_id(
        self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /
    ) -> snowflakes.Snowflake | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.DM_CHANNEL_IDS):
            return None

        return self._dm_channel_entries.pop(snowflakes.Snowflake(user), None)

    @typing.override
    def get_dm_channel_id(
        self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /
    ) -> snowflakes.Snowflake | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.DM_CHANNEL_IDS):
            return None

        return self._dm_channel_entries.get(snowflakes.Snowflake(user))

    @typing.override
    def get_dm_channel_ids_view(self) -> cache.CacheView[snowflakes.Snowflake, snowflakes.Snowflake]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.DM_CHANNEL_IDS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._dm_channel_entries.freeze())

    @typing.override
    def set_dm_channel_id(
        self,
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.DM_CHANNEL_IDS):
            return

        self._dm_channel_entries[snowflakes.Snowflake(user)] = snowflakes.Snowflake(channel)

    # =========================================================================
    # Emojis
    # =========================================================================

    @typing.override
    def clear_emojis(self) -> cache.CacheView[snowflakes.Snowflake, emojis.KnownCustomEmoji]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return cache_utility.EmptyCacheView()

        cached_emojis = self._emoji_entries
        self._emoji_entries = collections.FreezableDict()

        for emoji in cached_emojis.values():
            if emoji.user is not None:
                self._release_user(emoji.user.id)

        for guild_id, guild_record in self._guild_entries.freeze().items():
            guild_record.emojis = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_emojis)

    @typing.override
    def clear_emojis_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, emojis.KnownCustomEmoji]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.emojis:
            return cache_utility.EmptyCacheView()

        cached_emojis = {emoji_id: self._emoji_entries.pop(emoji_id) for emoji_id in guild_record.emojis}
        guild_record.emojis = None
        self._remove_guild_record_if_empty(guild_id, guild_record)

        for emoji in cached_emojis.values():
            if emoji.user is not None:
                self._release_user(emoji.user.id)

        return cache_utility.CacheMappingView(cached_emojis)

    @typing.override
    def delete_emoji(self, emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji], /) -> emojis.KnownCustomEmoji | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return None

        emoji_id = snowflakes.Snowflake(emoji)
        cached_emoji = self._emoji_entries.pop(emoji_id, None)
        if cached_emoji is None:
            return None

        if cached_emoji.user is not None:
            self._release_user(cached_emoji.user.id)

        if cached_emoji.guild_id is not None:
            guild_record = self._guild_entries.get(cached_emoji.guild_id)
            if guild_record and guild_record.emojis:
                guild_record.emojis.discard(emoji_id)
                if not guild_record.emojis:
                    guild_record.emojis = None
                    self._remove_guild_record_if_empty(cached_emoji.guild_id, guild_record)

        return cached_emoji

    @typing.override
    def get_emoji(self, emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji], /) -> emojis.KnownCustomEmoji | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return None

        return self._emoji_entries.get(snowflakes.Snowflake(emoji))

    @typing.override
    def get_emojis_view(self) -> cache.CacheView[snowflakes.Snowflake, emojis.KnownCustomEmoji]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._emoji_entries.freeze())

    @typing.override
    def get_emojis_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, emojis.KnownCustomEmoji]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.emojis:
            return cache_utility.EmptyCacheView()

        cached_emojis = {emoji_id: self._emoji_entries[emoji_id] for emoji_id in guild_record.emojis}
        return cache_utility.CacheMappingView(cached_emojis)

    @typing.override
    def set_emoji(self, emoji: emojis.KnownCustomEmoji, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return

        if not emoji.guild_id:
            msg = "Cannot cache an emoji without a guild ID."
            raise ValueError(msg)

        previous = self._emoji_entries.get(emoji.id)
        if emoji.user is not None:
            self._retain_user(emoji.user)
        if previous is not None and previous.user is not None:
            self._release_user(previous.user.id)

        self._emoji_entries[emoji.id] = emoji
        guild_record = self._get_or_create_guild_record(emoji.guild_id)
        if guild_record.emojis is None:
            guild_record.emojis = collections.SnowflakeSet()
        guild_record.emojis.add(emoji.id)

    @typing.override
    def update_emoji(
        self, emoji: emojis.KnownCustomEmoji, /
    ) -> tuple[emojis.KnownCustomEmoji | None, emojis.KnownCustomEmoji | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.EMOJIS):
            return None, None

        if not emoji.guild_id:
            msg = "Emoji must have a guild ID to be cached."
            raise ValueError(msg)

        cached_emoji = self.get_emoji(emoji.id)
        self.set_emoji(emoji)
        return cached_emoji, self.get_emoji(emoji.id)

    # =========================================================================
    # Stickers
    # =========================================================================

    @typing.override
    def clear_stickers(self) -> cache.CacheView[snowflakes.Snowflake, stickers.GuildSticker]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return cache_utility.EmptyCacheView()

        cached_stickers = self._sticker_entries
        self._sticker_entries = collections.FreezableDict()

        for sticker in cached_stickers.values():
            if sticker.user is not None:
                self._release_user(sticker.user.id)

        for guild_id, guild_record in self._guild_entries.freeze().items():
            guild_record.stickers = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_stickers)

    @typing.override
    def clear_stickers_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, stickers.GuildSticker]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.stickers:
            return cache_utility.EmptyCacheView()

        cached_stickers = {sticker_id: self._sticker_entries.pop(sticker_id) for sticker_id in guild_record.stickers}
        guild_record.stickers = None
        self._remove_guild_record_if_empty(guild_id, guild_record)

        for sticker in cached_stickers.values():
            if sticker.user is not None:
                self._release_user(sticker.user.id)

        return cache_utility.CacheMappingView(cached_stickers)

    @typing.override
    def get_sticker(self, sticker: snowflakes.SnowflakeishOr[stickers.GuildSticker], /) -> stickers.GuildSticker | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return None

        return self._sticker_entries.get(snowflakes.Snowflake(sticker))

    @typing.override
    def get_stickers_view(self) -> cache.CacheView[snowflakes.Snowflake, stickers.GuildSticker]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._sticker_entries.freeze())

    @typing.override
    def get_stickers_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, stickers.GuildSticker]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.stickers:
            return cache_utility.EmptyCacheView()

        cached_stickers = {sticker_id: self._sticker_entries[sticker_id] for sticker_id in guild_record.stickers}
        return cache_utility.CacheMappingView(cached_stickers)

    @typing.override
    def delete_sticker(
        self, sticker: snowflakes.SnowflakeishOr[stickers.GuildSticker], /
    ) -> stickers.GuildSticker | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return None

        sticker_id = snowflakes.Snowflake(sticker)
        cached_sticker = self._sticker_entries.pop(sticker_id, None)
        if cached_sticker is None:
            return None

        if cached_sticker.user is not None:
            self._release_user(cached_sticker.user.id)

        guild_record = self._guild_entries.get(cached_sticker.guild_id)
        if guild_record and guild_record.stickers:
            guild_record.stickers.discard(sticker_id)
            if not guild_record.stickers:
                guild_record.stickers = None
                self._remove_guild_record_if_empty(cached_sticker.guild_id, guild_record)

        return cached_sticker

    @typing.override
    def set_sticker(self, sticker: stickers.GuildSticker, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_STICKERS):
            return

        previous = self._sticker_entries.get(sticker.id)
        if sticker.user is not None:
            self._retain_user(sticker.user)
        if previous is not None and previous.user is not None:
            self._release_user(previous.user.id)

        self._sticker_entries[sticker.id] = sticker
        guild_record = self._get_or_create_guild_record(sticker.guild_id)
        if guild_record.stickers is None:
            guild_record.stickers = collections.SnowflakeSet()
        guild_record.stickers.add(sticker.id)

    # =========================================================================
    # Soundboard Sounds
    # =========================================================================

    @typing.override
    def clear_soundboard_sounds(self) -> cache.CacheView[snowflakes.Snowflake, soundboard.SoundboardSound]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return cache_utility.EmptyCacheView()

        cached_sounds = self._soundboard_sound_entries
        self._soundboard_sound_entries = collections.FreezableDict()

        for sound in cached_sounds.values():
            if sound.user is not None:
                self._release_user(sound.user.id)

        for guild_id, guild_record in self._guild_entries.freeze().items():
            guild_record.soundboard_sounds = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_sounds)

    @typing.override
    def clear_soundboard_sounds_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, soundboard.SoundboardSound]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.soundboard_sounds:
            return cache_utility.EmptyCacheView()

        cached_sounds = {
            sound_id: self._soundboard_sound_entries.pop(sound_id) for sound_id in guild_record.soundboard_sounds
        }
        guild_record.soundboard_sounds = None
        self._remove_guild_record_if_empty(guild_id, guild_record)

        for sound in cached_sounds.values():
            if sound.user is not None:
                self._release_user(sound.user.id)

        return cache_utility.CacheMappingView(cached_sounds)

    @typing.override
    def get_soundboard_sound(
        self, sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound], /
    ) -> soundboard.SoundboardSound | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return None

        return self._soundboard_sound_entries.get(snowflakes.Snowflake(sound))

    @typing.override
    def get_soundboard_sounds_view(self) -> cache.CacheView[snowflakes.Snowflake, soundboard.SoundboardSound]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._soundboard_sound_entries.freeze())

    @typing.override
    def get_soundboard_sounds_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, soundboard.SoundboardSound]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.soundboard_sounds:
            return cache_utility.EmptyCacheView()

        cached_sounds = {
            sound_id: self._soundboard_sound_entries[sound_id] for sound_id in guild_record.soundboard_sounds
        }
        return cache_utility.CacheMappingView(cached_sounds)

    @typing.override
    def delete_soundboard_sound(
        self, sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound], /
    ) -> soundboard.SoundboardSound | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS):
            return None

        sound_id = snowflakes.Snowflake(sound)
        cached_sound = self._soundboard_sound_entries.pop(sound_id, None)
        if cached_sound is None:
            return None

        if cached_sound.user is not None:
            self._release_user(cached_sound.user.id)

        if cached_sound.guild_id is not None:
            guild_record = self._guild_entries.get(cached_sound.guild_id)
            if guild_record and guild_record.soundboard_sounds:
                guild_record.soundboard_sounds.discard(sound_id)
                if not guild_record.soundboard_sounds:
                    guild_record.soundboard_sounds = None
                    self._remove_guild_record_if_empty(cached_sound.guild_id, guild_record)

        return cached_sound

    @typing.override
    def set_soundboard_sound(self, sound: soundboard.SoundboardSound, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_SOUNDBOARD_SOUNDS) or sound.guild_id is None:
            return

        previous = self._soundboard_sound_entries.get(sound.id)
        if sound.user is not None:
            self._retain_user(sound.user)
        if previous is not None and previous.user is not None:
            self._release_user(previous.user.id)

        self._soundboard_sound_entries[sound.id] = sound
        guild_record = self._get_or_create_guild_record(sound.guild_id)
        if guild_record.soundboard_sounds is None:
            guild_record.soundboard_sounds = collections.SnowflakeSet()
        guild_record.soundboard_sounds.add(sound.id)

    # =========================================================================
    # Guilds
    # =========================================================================

    @typing.override
    def clear_guilds(self) -> cache.CacheView[snowflakes.Snowflake, guilds.GatewayGuild]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return cache_utility.EmptyCacheView()

        cached_guilds: dict[snowflakes.Snowflake, guilds.GatewayGuild] = {}

        for guild_id, guild_record in self._guild_entries.freeze().items():
            if guild_record.guild:
                cached_guilds[guild_id] = guild_record.guild
                guild_record.guild = None
                guild_record.is_available = None
                self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_guilds) if cached_guilds else cache_utility.EmptyCacheView()

    @typing.override
    def delete_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /) -> guilds.GatewayGuild | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return None

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record:
            return None

        cached_guild = guild_record.guild
        if cached_guild:
            guild_record.guild = None
            guild_record.is_available = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cached_guild

    def _get_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /, *, availability: bool
    ) -> guilds.GatewayGuild | None:
        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.guild or guild_record.is_available is not availability:
            return None
        return guild_record.guild

    @typing.override
    def get_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /) -> guilds.GatewayGuild | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return None

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        return guild_record.guild if guild_record and guild_record.guild else None

    @typing.override
    def get_available_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> guilds.GatewayGuild | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return None
        return self._get_guild(guild, availability=True)

    @typing.override
    def get_unavailable_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> guilds.GatewayGuild | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return None
        return self._get_guild(guild, availability=False)

    def _get_guilds_view(self, *, availability: bool) -> cache.CacheView[snowflakes.Snowflake, guilds.GatewayGuild]:
        results = {
            sf: guild_record.guild
            for sf, guild_record in self._guild_entries.items()
            if guild_record.guild and guild_record.is_available is availability
        }
        return cache_utility.CacheMappingView(results) if results else cache_utility.EmptyCacheView()

    @typing.override
    def get_guilds_view(self) -> cache.CacheView[snowflakes.Snowflake, guilds.GatewayGuild]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(
            {guild_id: record.guild for guild_id, record in self._guild_entries.items() if record.guild}
        )

    @typing.override
    def get_available_guilds_view(self) -> cache.CacheView[snowflakes.Snowflake, guilds.GatewayGuild]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return cache_utility.EmptyCacheView()
        return self._get_guilds_view(availability=True)

    @typing.override
    def get_unavailable_guilds_view(self) -> cache.CacheView[snowflakes.Snowflake, guilds.GatewayGuild]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return cache_utility.EmptyCacheView()
        return self._get_guilds_view(availability=False)

    @typing.override
    def set_guild(self, guild: guilds.GatewayGuild, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return

        guild_record = self._get_or_create_guild_record(guild.id)
        guild_record.guild = guild
        guild_record.is_available = True

    @typing.override
    def set_guild_availability(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], is_available: bool, /
    ) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if guild_record and guild_record.guild:
            guild_record.is_available = is_available

    @typing.override
    def update_guild(
        self, guild: guilds.GatewayGuild, /
    ) -> tuple[guilds.GatewayGuild | None, guilds.GatewayGuild | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILDS):
            return None, None

        cached_guild = self.get_guild(guild.id)
        if cached_guild is not None:
            guild = msgspec.structs.replace(
                guild,
                member_count=cached_guild.member_count if guild.member_count is None else guild.member_count,
                joined_at=cached_guild.joined_at if guild.joined_at is None else guild.joined_at,
                is_large=cached_guild.is_large if guild.is_large is None else guild.is_large,
            )

        self.set_guild(guild)
        return cached_guild, self.get_guild(guild.id)

    # =========================================================================
    # Threads
    # =========================================================================

    @typing.override
    def clear_threads(self) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        cached_threads = self._guild_thread_entries
        self._guild_thread_entries = collections.FreezableDict()

        for guild_id, guild_record in self._guild_entries.freeze().items():
            if guild_record.threads:
                guild_record.threads = None
                self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_threads)

    @typing.override
    def clear_threads_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.threads:
            return cache_utility.EmptyCacheView()

        cached_threads = {sf: self._guild_thread_entries.pop(sf) for sf in guild_record.threads}
        guild_record.threads = None
        self._remove_guild_record_if_empty(guild_id, guild_record)
        return cache_utility.CacheMappingView(cached_threads)

    @typing.override
    def clear_threads_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        channel_id = snowflakes.Snowflake(channel)
        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.threads:
            return cache_utility.EmptyCacheView()

        threads: dict[snowflakes.Snowflake, channels_.GuildThreadChannel] = {}
        for thread_id in tuple(guild_record.threads):
            thread = self._guild_thread_entries[thread_id]
            if thread.parent_id == channel_id:
                threads[thread_id] = self._guild_thread_entries.pop(thread_id)
                guild_record.threads.remove(thread_id)

        if not guild_record.threads:
            guild_record.threads = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(threads)

    @typing.override
    def delete_thread(
        self, thread: snowflakes.SnowflakeishOr[channels_.PartialChannel], /
    ) -> channels_.GuildThreadChannel | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return None

        thread_id = snowflakes.Snowflake(thread)
        cached_thread = self._guild_thread_entries.pop(thread_id, None)
        if not cached_thread:
            return None

        guild_record = self._guild_entries.get(cached_thread.guild_id)
        if guild_record and guild_record.threads:
            guild_record.threads.discard(thread_id)
            if not guild_record.threads:
                guild_record.threads = None
                self._remove_guild_record_if_empty(cached_thread.guild_id, guild_record)

        return cached_thread

    @typing.override
    def get_thread(
        self, thread: snowflakes.SnowflakeishOr[channels_.PartialChannel], /
    ) -> channels_.GuildThreadChannel | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return None

        return self._guild_thread_entries.get(snowflakes.Snowflake(thread))

    @typing.override
    def get_threads_view(self) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._guild_thread_entries.freeze())

    @typing.override
    def get_threads_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.threads:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView({sf: self._guild_thread_entries[sf] for sf in guild_record.threads})

    @typing.override
    def get_threads_view_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.GuildThreadChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return cache_utility.EmptyCacheView()

        record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not record or not record.threads:
            return cache_utility.EmptyCacheView()

        threads = map(self._guild_thread_entries.__getitem__, record.threads)
        channel_id = snowflakes.Snowflake(channel)
        return cache_utility.CacheMappingView(
            {thread.id: thread for thread in threads if thread.parent_id == channel_id}
        )

    @typing.override
    def set_thread(self, channel: channels_.GuildThreadChannel, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return

        self._guild_thread_entries[channel.id] = channel
        guild_record = self._get_or_create_guild_record(channel.guild_id)
        if guild_record.threads is None:
            guild_record.threads = collections.SnowflakeSet()
        guild_record.threads.add(channel.id)

    @typing.override
    def update_thread(
        self, channel: channels_.GuildThreadChannel, /
    ) -> tuple[channels_.GuildThreadChannel | None, channels_.GuildThreadChannel | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_THREADS):
            return None, None

        cached_thread = self.get_thread(channel.id)
        self.set_thread(channel)
        return cached_thread, self.get_thread(channel.id)

    # =========================================================================
    # Guild Channels
    # =========================================================================

    @typing.override
    def clear_guild_channels(self) -> cache.CacheView[snowflakes.Snowflake, channels_.PermissibleGuildChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return cache_utility.EmptyCacheView()

        cached_channels = self._guild_channel_entries
        self._guild_channel_entries = collections.FreezableDict()

        for guild_id, guild_record in self._guild_entries.freeze().items():
            if guild_record.channels:
                guild_record.channels = None
                self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_channels)

    @typing.override
    def clear_guild_channels_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.PermissibleGuildChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.channels:
            return cache_utility.EmptyCacheView()

        cached_channels = {sf: self._guild_channel_entries.pop(sf) for sf in guild_record.channels}
        guild_record.channels = None
        self._remove_guild_record_if_empty(guild_id, guild_record)
        return cache_utility.CacheMappingView(cached_channels)

    @typing.override
    def delete_guild_channel(
        self, channel: snowflakes.SnowflakeishOr[channels_.PartialChannel], /
    ) -> channels_.PermissibleGuildChannel | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return None

        channel_id = snowflakes.Snowflake(channel)
        cached_channel = self._guild_channel_entries.pop(channel_id, None)
        if not cached_channel:
            return None

        guild_record = self._guild_entries.get(cached_channel.guild_id)
        if guild_record and guild_record.channels:
            guild_record.channels.discard(channel_id)
            if not guild_record.channels:
                guild_record.channels = None
                self._remove_guild_record_if_empty(cached_channel.guild_id, guild_record)

        return cached_channel

    @typing.override
    def get_guild_channel(
        self, channel: snowflakes.SnowflakeishOr[channels_.PartialChannel], /
    ) -> channels_.PermissibleGuildChannel | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return None

        return self._guild_channel_entries.get(snowflakes.Snowflake(channel))

    @typing.override
    def get_guild_channels_view(self) -> cache.CacheView[snowflakes.Snowflake, channels_.PermissibleGuildChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._guild_channel_entries.freeze())

    @typing.override
    def get_guild_channels_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, channels_.PermissibleGuildChannel]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.channels:
            return cache_utility.EmptyCacheView()

        cached_channels = {sf: self._guild_channel_entries[sf] for sf in guild_record.channels}

        def sorter(args: tuple[snowflakes.Snowflake, channels_.PermissibleGuildChannel]) -> tuple[int, int, int]:
            channel = args[1]
            if isinstance(channel, channels_.GuildCategory):
                return channel.position, -1, 0

            parent = cached_channels.get(channel.parent_id) if channel.parent_id is not None else None
            parent_position = -1 if parent is None else parent.position

            if not isinstance(channel, channels_.GuildVoiceChannel):
                return parent_position, 0, channel.position

            return parent_position, 1, channel.position

        cached_channels = dict(sorted(cached_channels.items(), key=sorter))
        return cache_utility.CacheMappingView(cached_channels)

    @typing.override
    def set_guild_channel(self, channel: channels_.PermissibleGuildChannel, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return

        self._guild_channel_entries[channel.id] = channel
        guild_record = self._get_or_create_guild_record(channel.guild_id)
        if guild_record.channels is None:
            guild_record.channels = collections.SnowflakeSet()
        guild_record.channels.add(channel.id)

    @typing.override
    def update_guild_channel(
        self, channel: channels_.PermissibleGuildChannel, /
    ) -> tuple[channels_.PermissibleGuildChannel | None, channels_.PermissibleGuildChannel | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.GUILD_CHANNELS):
            return None, None

        cached_channel = self.get_guild_channel(channel.id)
        self.set_guild_channel(channel)
        return cached_channel, self.get_guild_channel(channel.id)

    # =========================================================================
    # Invites
    # =========================================================================

    def _release_invite_users(self, invite: invites.InviteWithMetadata) -> None:
        for user_id in _invite_users(invite):
            self._release_user(user_id)

    @typing.override
    def clear_invites(self) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        cached_invites = self._invite_entries
        self._invite_entries = collections.FreezableDict()

        for invite in cached_invites.values():
            self._release_invite_users(invite)

        for guild_id, guild_record in self._guild_entries.freeze().items():
            if guild_record.invites:
                guild_record.invites = None
                self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_invites)

    @typing.override
    def clear_invites_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.invites:
            return cache_utility.EmptyCacheView()

        cached_invites = {invite_code: self._invite_entries.pop(invite_code) for invite_code in guild_record.invites}
        guild_record.invites = None
        self._remove_guild_record_if_empty(guild_id, guild_record)

        for invite in cached_invites.values():
            self._release_invite_users(invite)

        return cache_utility.CacheMappingView(cached_invites)

    @typing.override
    def clear_invites_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        channel_id = snowflakes.Snowflake(channel)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.invites:
            return cache_utility.EmptyCacheView()

        cached_invites: dict[str, invites.InviteWithMetadata] = {}

        for code in tuple(guild_record.invites):
            invite = self._invite_entries[code]
            if invite.channel_id != channel_id:
                continue

            cached_invites[code] = self._invite_entries.pop(code)
            guild_record.invites.remove(code)
            self._release_invite_users(invite)

        if not guild_record.invites:
            guild_record.invites = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_invites)

    @typing.override
    def delete_invite(self, code: invites.InviteCode | str, /) -> invites.InviteWithMetadata | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return None

        code_str = code if isinstance(code, str) else code.code
        cached_invite = self._invite_entries.pop(code_str, None)
        if cached_invite is None:
            return None

        self._release_invite_users(cached_invite)

        if cached_invite.guild_id is not None:
            guild_record = self._guild_entries.get(cached_invite.guild_id)
            if guild_record and guild_record.invites and code_str in guild_record.invites:
                guild_record.invites.remove(code_str)
                if not guild_record.invites:
                    guild_record.invites = None
                    self._remove_guild_record_if_empty(cached_invite.guild_id, guild_record)

        return cached_invite

    @typing.override
    def get_invite(self, code: invites.InviteCode | str, /) -> invites.InviteWithMetadata | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return None

        code_str = code if isinstance(code, str) else code.code
        return self._invite_entries.get(code_str)

    @typing.override
    def get_invites_view(self) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._invite_entries.freeze())

    @typing.override
    def get_invites_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        guild_entry = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_entry or not guild_entry.invites:
            return cache_utility.EmptyCacheView()

        cached_invites = {code: self._invite_entries[code] for code in guild_entry.invites}
        return cache_utility.CacheMappingView(cached_invites)

    @typing.override
    def get_invites_view_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[str, invites.InviteWithMetadata]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        channel_id = snowflakes.Snowflake(channel)
        guild_entry = self._guild_entries.get(guild_id)
        if not guild_entry or not guild_entry.invites:
            return cache_utility.EmptyCacheView()

        cached_invites = {
            invite.code: invite
            for invite in map(self._invite_entries.get, guild_entry.invites)
            if invite and invite.channel_id == channel_id
        }
        return cache_utility.CacheMappingView(cached_invites)

    @typing.override
    def set_invite(self, invite: invites.InviteWithMetadata, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return

        previous = self._invite_entries.get(invite.code)
        for user in _invite_users(invite).values():
            self._retain_user(user)
        if previous is not None:
            self._release_invite_users(previous)

        self._invite_entries[invite.code] = invite
        if invite.guild_id:
            guild_entry = self._get_or_create_guild_record(invite.guild_id)
            if guild_entry.invites is None:
                guild_entry.invites = []
            if invite.code not in guild_entry.invites:
                guild_entry.invites.append(invite.code)

    @typing.override
    def update_invite(
        self, invite: invites.InviteWithMetadata, /
    ) -> tuple[invites.InviteWithMetadata | None, invites.InviteWithMetadata | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.INVITES):
            return None, None

        cached_invite = self.get_invite(invite.code)
        self.set_invite(invite)
        return cached_invite, self.get_invite(invite.code)

    # =========================================================================
    # Me (OwnUser)
    # =========================================================================

    @typing.override
    def delete_me(self) -> users.OwnUser | None:
        cached_user = self._me
        self._me = None
        return cached_user

    @typing.override
    def get_me(self) -> users.OwnUser | None:
        return self._me

    @typing.override
    def set_me(self, user: users.OwnUser, /) -> None:
        if self._is_cache_enabled_for(config_api.CacheComponents.ME):
            _LOGGER.debug("setting my user to %s", user)
            self._me = user

    @typing.override
    def update_me(self, user: users.OwnUser, /) -> tuple[users.OwnUser | None, users.OwnUser | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ME):
            return None, None

        cached_user = self.get_me()
        self.set_me(user)
        return cached_user, self.get_me()

    # =========================================================================
    # Members
    # =========================================================================

    @typing.override
    def clear_members(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, guilds.Member]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return cache_utility.EmptyCacheView()

        views = ((guild_id, self.clear_members_for_guild(guild_id)) for guild_id in self._guild_entries.freeze())
        return cache_utility.Cache3DMappingView({guild_id: view for guild_id, view in views if view})

    @typing.override
    def clear_members_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, guilds.Member]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.members:
            return cache_utility.EmptyCacheView()

        cached_members = guild_record.members
        guild_record.members = None
        for member in cached_members.values():
            self._release_user(member.user.id)

        self._remove_guild_record_if_empty(guild_id, guild_record)
        return cache_utility.CacheMappingView(cached_members)

    @typing.override
    def delete_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> guilds.Member | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return None

        guild_id = snowflakes.Snowflake(guild)
        user_id = snowflakes.Snowflake(user)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.members:
            return None

        cached_member = guild_record.members.pop(user_id, None)
        if cached_member is None:
            return None

        self._release_user(cached_member.user.id)

        if not guild_record.members:
            guild_record.members = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cached_member

    @typing.override
    def get_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> guilds.Member | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return None

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.members:
            return None

        return guild_record.members.get(snowflakes.Snowflake(user))

    @typing.override
    def get_members_view(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, guilds.Member]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return cache_utility.EmptyCacheView()

        views: dict[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, guilds.Member]] = {
            guild_id: cache_utility.CacheMappingView(record.members.freeze())
            for guild_id, record in self._guild_entries.items()
            if record.members
        }
        return cache_utility.Cache3DMappingView(views)

    @typing.override
    def get_members_view_for_guild(
        self, guild_id: snowflakes.Snowflakeish, /
    ) -> cache.CacheView[snowflakes.Snowflake, guilds.Member]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild_id))
        if not guild_record or not guild_record.members:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(guild_record.members.freeze())

    @typing.override
    def set_member(self, member: guilds.Member, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return

        guild_record = self._get_or_create_guild_record(member.guild_id)
        if guild_record.members is None:
            guild_record.members = collections.FreezableDict()

        previous = guild_record.members.get(member.id)
        self._retain_user(member.user)
        if previous is not None:
            self._release_user(previous.user.id)

        guild_record.members[member.id] = member

    @typing.override
    def update_member(self, member: guilds.Member, /) -> tuple[guilds.Member | None, guilds.Member | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MEMBERS):
            return None, None

        cached_member = self.get_member(member.guild_id, member.id)
        self.set_member(member)
        return cached_member, self.get_member(member.guild_id, member.id)

    # =========================================================================
    # Presences
    # =========================================================================

    @typing.override
    def clear_presences(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, presences.MemberPresence]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return cache_utility.EmptyCacheView()

        views = ((guild_id, self.clear_presences_for_guild(guild_id)) for guild_id in self._guild_entries.freeze())
        return cache_utility.Cache3DMappingView({guild_id: view for guild_id, view in views if view})

    @typing.override
    def clear_presences_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, presences.MemberPresence]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.presences:
            return cache_utility.EmptyCacheView()

        cached_presences = guild_record.presences
        guild_record.presences = None
        self._remove_guild_record_if_empty(guild_id, guild_record)
        return cache_utility.CacheMappingView(cached_presences)

    @typing.override
    def delete_presence(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> presences.MemberPresence | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return None

        guild_id = snowflakes.Snowflake(guild)
        user_id = snowflakes.Snowflake(user)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.presences:
            return None

        cached_presence = guild_record.presences.pop(user_id, None)
        if cached_presence is None:
            return None

        if not guild_record.presences:
            guild_record.presences = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cached_presence

    @typing.override
    def get_presence(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> presences.MemberPresence | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return None

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.presences:
            return None

        return guild_record.presences.get(snowflakes.Snowflake(user))

    @typing.override
    def get_presences_view(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, presences.MemberPresence]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return cache_utility.EmptyCacheView()

        views: dict[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, presences.MemberPresence]] = {
            guild_id: cache_utility.CacheMappingView(guild_record.presences.freeze())
            for guild_id, guild_record in self._guild_entries.items()
            if guild_record.presences
        }
        return cache_utility.Cache3DMappingView(views)

    @typing.override
    def get_presences_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, presences.MemberPresence]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.presences:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(guild_record.presences.freeze())

    @typing.override
    def set_presence(self, presence: presences.MemberPresence, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return

        guild_record = self._get_or_create_guild_record(presence.guild_id)
        if guild_record.presences is None:
            guild_record.presences = collections.FreezableDict()

        guild_record.presences[presence.user_id] = presence

    @typing.override
    def update_presence(
        self, presence: presences.MemberPresence, /
    ) -> tuple[presences.MemberPresence | None, presences.MemberPresence | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.PRESENCES):
            return None, None

        cached_presence = self.get_presence(presence.guild_id, presence.user_id)
        self.set_presence(presence)
        return cached_presence, self.get_presence(presence.guild_id, presence.user_id)

    # =========================================================================
    # Roles
    # =========================================================================

    @typing.override
    def clear_roles(self) -> cache.CacheView[snowflakes.Snowflake, guilds.Role]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES) or not self._role_entries:
            return cache_utility.EmptyCacheView()

        roles = self._role_entries
        self._role_entries = collections.FreezableDict()

        for guild_id, guild_record in self._guild_entries.freeze().items():
            if guild_record.roles:
                guild_record.roles = None
                self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(roles)

    @typing.override
    def clear_roles_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, guilds.Role]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.roles:
            return cache_utility.EmptyCacheView()

        view = cache_utility.CacheMappingView(
            {role_id: self._role_entries.pop(role_id) for role_id in guild_record.roles}
        )
        guild_record.roles = None
        self._remove_guild_record_if_empty(guild_id, guild_record)
        return view

    @typing.override
    def delete_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> guilds.Role | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return None

        role_id = snowflakes.Snowflake(role)
        cached_role = self._role_entries.pop(role_id, None)
        if not cached_role:
            return None

        guild_record = self._guild_entries.get(cached_role.guild_id)
        if guild_record and guild_record.roles:
            guild_record.roles.discard(role_id)
            if not guild_record.roles:
                guild_record.roles = None
                self._remove_guild_record_if_empty(cached_role.guild_id, guild_record)

        return cached_role

    @typing.override
    def get_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> guilds.Role | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return None

        return self._role_entries.get(snowflakes.Snowflake(role))

    @typing.override
    def get_roles_view(self) -> cache.CacheView[snowflakes.Snowflake, guilds.Role]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._role_entries.freeze())

    @typing.override
    def get_roles_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, guilds.Role]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.roles:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView({role_id: self._role_entries[role_id] for role_id in guild_record.roles})

    @typing.override
    def set_role(self, role: guilds.Role, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return

        self._role_entries[role.id] = role
        guild_record = self._get_or_create_guild_record(role.guild_id)
        if guild_record.roles is None:
            guild_record.roles = collections.SnowflakeSet()
        guild_record.roles.add(role.id)

    @typing.override
    def update_role(self, role: guilds.Role, /) -> tuple[guilds.Role | None, guilds.Role | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.ROLES):
            return None, None

        cached_role = self.get_role(role.id)
        self.set_role(role)
        return cached_role, self.get_role(role.id)

    # =========================================================================
    # Users
    # =========================================================================

    @typing.override
    def get_user(self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /) -> users.User | None:
        return self._user_entries.get(snowflakes.Snowflake(user))

    @typing.override
    def get_users_view(self) -> cache.CacheView[snowflakes.Snowflake, users.User]:
        if not self._user_entries:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._user_entries.freeze())

    # =========================================================================
    # Voice States
    # =========================================================================

    @typing.override
    def clear_voice_states(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, voices.VoiceState]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        views = ((guild_id, self.clear_voice_states_for_guild(guild_id)) for guild_id in self._guild_entries.freeze())
        return cache_utility.Cache3DMappingView({guild_id: view for guild_id, view in views if view})

    @typing.override
    def clear_voice_states_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[snowflakes.Snowflake, voices.VoiceState]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        channel_id = snowflakes.Snowflake(channel)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.voice_states:
            return cache_utility.EmptyCacheView()

        cached_voice_states: dict[snowflakes.Snowflake, voices.VoiceState] = {}
        for user_id, voice_state in tuple(guild_record.voice_states.items()):
            if voice_state.channel_id == channel_id:
                cached_voice_states[user_id] = guild_record.voice_states.pop(user_id)
                if voice_state.member is not None:
                    self._release_user(voice_state.member.user.id)

        if not guild_record.voice_states:
            guild_record.voice_states = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cache_utility.CacheMappingView(cached_voice_states)

    @typing.override
    def clear_voice_states_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, voices.VoiceState]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.voice_states:
            return cache_utility.EmptyCacheView()

        cached_voice_states = guild_record.voice_states
        guild_record.voice_states = None

        for voice_state in cached_voice_states.values():
            if voice_state.member is not None:
                self._release_user(voice_state.member.user.id)

        self._remove_guild_record_if_empty(guild_id, guild_record)
        return cache_utility.CacheMappingView(cached_voice_states)

    @typing.override
    def delete_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> voices.VoiceState | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return None

        guild_id = snowflakes.Snowflake(guild)
        user_id = snowflakes.Snowflake(user)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.voice_states:
            return None

        cached_voice_state = guild_record.voice_states.pop(user_id, None)
        if cached_voice_state is None:
            return None

        if cached_voice_state.member is not None:
            self._release_user(cached_voice_state.member.user.id)

        if not guild_record.voice_states:
            guild_record.voice_states = None
            self._remove_guild_record_if_empty(guild_id, guild_record)

        return cached_voice_state

    @typing.override
    def get_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member],
        /,
    ) -> voices.VoiceState | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return None

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.voice_states:
            return None

        return guild_record.voice_states.get(snowflakes.Snowflake(user))

    @typing.override
    def get_voice_states_view(
        self,
    ) -> cache.CacheView[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, voices.VoiceState]]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        views: dict[snowflakes.Snowflake, cache.CacheView[snowflakes.Snowflake, voices.VoiceState]] = {
            guild_id: cache_utility.CacheMappingView(guild_record.voice_states.freeze())
            for guild_id, guild_record in self._guild_entries.items()
            if guild_record.voice_states
        }
        return cache_utility.Cache3DMappingView(views)

    @typing.override
    def get_voice_states_view_for_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        /,
    ) -> cache.CacheView[snowflakes.Snowflake, voices.VoiceState]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        guild_id = snowflakes.Snowflake(guild)
        channel_id = snowflakes.Snowflake(channel)
        guild_record = self._guild_entries.get(guild_id)
        if not guild_record or not guild_record.voice_states:
            return cache_utility.EmptyCacheView()

        cached_voice_states = {
            user_id: voice_state
            for user_id, voice_state in guild_record.voice_states.items()
            if voice_state.channel_id == channel_id
        }
        return cache_utility.CacheMappingView(cached_voice_states)

    @typing.override
    def get_voice_states_view_for_guild(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> cache.CacheView[snowflakes.Snowflake, voices.VoiceState]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return cache_utility.EmptyCacheView()

        guild_record = self._guild_entries.get(snowflakes.Snowflake(guild))
        if not guild_record or not guild_record.voice_states:
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(guild_record.voice_states.freeze())

    @typing.override
    def set_voice_state(self, voice_state: voices.VoiceState, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return

        guild_record = self._get_or_create_guild_record(voice_state.guild_id)
        if guild_record.voice_states is None:
            guild_record.voice_states = collections.FreezableDict()

        previous = guild_record.voice_states.get(voice_state.user_id)
        if voice_state.member is not None:
            self._retain_user(voice_state.member.user)
        if previous is not None and previous.member is not None:
            self._release_user(previous.member.user.id)

        guild_record.voice_states[voice_state.user_id] = voice_state

    @typing.override
    def update_voice_state(
        self, voice_state: voices.VoiceState, /
    ) -> tuple[voices.VoiceState | None, voices.VoiceState | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.VOICE_STATES):
            return None, None

        cached_voice_state = self.get_voice_state(voice_state.guild_id, voice_state.user_id)
        self.set_voice_state(voice_state)
        return cached_voice_state, self.get_voice_state(voice_state.guild_id, voice_state.user_id)

    # =========================================================================
    # Messages
    # =========================================================================

    def _release_message_users(self, message: messages.Message) -> None:
        for user_id in _message_users(message):
            self._release_user(user_id)

    def _on_message_expire(self, message: messages.Message, /) -> None:
        self._release_message_users(message)

    @typing.override
    def clear_messages(self) -> cache.CacheView[snowflakes.Snowflake, messages.Message]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES) or not self._message_entries:
            return cache_utility.EmptyCacheView()

        cached_messages = self._message_entries.freeze()
        self._message_entries.clear()

        for message in cached_messages.values():
            self._release_message_users(message)

        return cache_utility.CacheMappingView(cached_messages)

    @typing.override
    def delete_message(self, message: snowflakes.SnowflakeishOr[messages.PartialMessage], /) -> messages.Message | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES):
            return None

        cached_message = self._message_entries.pop(snowflakes.Snowflake(message), None)
        if cached_message is None:
            return None

        self._release_message_users(cached_message)
        return cached_message

    @typing.override
    def get_message(self, message: snowflakes.SnowflakeishOr[messages.PartialMessage], /) -> messages.Message | None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES):
            return None

        return self._message_entries.get(snowflakes.Snowflake(message))

    @typing.override
    def get_messages_view(self) -> cache.CacheView[snowflakes.Snowflake, messages.Message]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES):
            return cache_utility.EmptyCacheView()

        return cache_utility.CacheMappingView(self._message_entries.freeze())

    @typing.override
    def set_message(self, message: messages.Message, /) -> None:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES):
            return

        previous = self._message_entries.get(message.id)
        for user in _message_users(message).values():
            self._retain_user(user)
        if previous is not None:
            self._release_message_users(previous)

        self._message_entries[message.id] = message

    @typing.override
    def update_message(
        self, message: messages.PartialMessage | messages.Message, /
    ) -> tuple[messages.Message | None, messages.Message | None]:
        if not self._is_cache_enabled_for(config_api.CacheComponents.MESSAGES):
            return None, None

        cached_message = self.get_message(message.id)
        if isinstance(message, messages.Message):
            self.set_message(message)
        elif cached_message is not None:
            self.set_message(_merge_partial_message(cached_message, message))

        return cached_message, self.get_message(message.id)
