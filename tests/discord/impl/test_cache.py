"""Comprehensive unit tests for the zero-copy `msgspec.Struct`-backed `CacheImpl`."""

from __future__ import annotations

import datetime

import msgspec

from cord_mcp.discord import (
    channels,
    colors,
    emojis,
    guilds,
    invites,
    locales,
    messages,
    permissions,
    presences,
    serde,
    snowflakes,
    soundboard,
    stickers,
    users,
    voices,
)
from cord_mcp.discord.api import config as config_api
from cord_mcp.discord.impl import cache as cache_impl
from cord_mcp.discord.impl import config as config_impl


def _make_user(uid: int = 100, username: str = "alice") -> users.User:
    return users.User(
        id=snowflakes.Snowflake(uid),
        username=username,
        discriminator="0",
        avatar_hash=None,
    )


def _make_own_user(uid: int = 999, username: str = "bot") -> users.OwnUser:
    return users.OwnUser(
        id=snowflakes.Snowflake(uid),
        username=username,
        discriminator="0",
        avatar_hash=None,
        is_bot=True,
        is_mfa_enabled=True,
    )


def _make_guild(gid: int = 1, name: str = "Guild") -> guilds.GatewayGuild:
    return serde.convert(
        {
            "id": str(gid),
            "name": name,
            "icon": None,
            "owner_id": "100",
            "afk_channel_id": None,
            "afk_timeout": 300,
            "verification_level": 0,
            "default_message_notifications": 0,
            "explicit_content_filter": 0,
            "features": [],
            "mfa_level": 0,
            "system_channel_id": None,
            "system_channel_flags": 0,
            "rules_channel_id": None,
            "preferred_locale": locales.Locale.EN_US,
            "public_updates_channel_id": None,
            "nsfw_level": 0,
            "premium_tier": 0,
        },
        guilds.GatewayGuild,
    )


def _make_channel(cid: int = 10, gid: int = 1, name: str = "general") -> channels.GuildTextChannel:
    return channels.GuildTextChannel(
        id=snowflakes.Snowflake(cid),
        name=name,
        guild_id=snowflakes.Snowflake(gid),
        position=0,
        permission_overwrites={},
        is_nsfw=False,
        parent_id=None,
        rate_limit_per_user=datetime.timedelta(0),
    )


def _make_thread(tid: int = 20, cid: int = 10, gid: int = 1, name: str = "thread") -> channels.GuildPublicThread:
    return serde.convert(
        {
            "id": str(tid),
            "type": 11,
            "guild_id": str(gid),
            "parent_id": str(cid),
            "owner_id": "100",
            "name": name,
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
        },
        channels.GuildPublicThread,
    )


def _make_role(rid: int = 30, gid: int = 1, name: str = "Mod") -> guilds.Role:
    return guilds.Role(
        id=snowflakes.Snowflake(rid),
        guild_id=snowflakes.Snowflake(gid),
        name=name,
        color=colors.Color(0),
        is_hoisted=False,
        position=1,
        permissions=permissions.Permissions.NONE,
        is_managed=False,
        is_mentionable=True,
    )


def _make_member(uid: int = 100, gid: int = 1, nick: str | None = None, username: str = "alice") -> guilds.Member:
    return guilds.Member(
        user=_make_user(uid, username=username),
        guild_id=snowflakes.Snowflake(gid),
        nickname=nick,
        role_ids=(snowflakes.Snowflake(gid),),
        joined_at=datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC),
    )


def _make_message(
    mid: int = 500,
    cid: int = 10,
    gid: int | None = 1,
    uid: int = 100,
    content: str | None = "hello",
    mentions: dict[snowflakes.Snowflake, users.User] | None = None,
) -> messages.Message:
    return messages.Message(
        id=snowflakes.Snowflake(mid),
        channel_id=snowflakes.Snowflake(cid),
        guild_id=snowflakes.Snowflake(gid) if gid is not None else None,
        author=_make_user(uid),
        member=_make_member(uid, gid) if gid is not None else None,
        content=content,
        timestamp=datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC),
        edited_timestamp=None,
        is_tts=False,
        mentions_everyone=False,
        user_mentions=mentions or {},
        role_mention_ids=(),
        channel_mentions={},
        attachments=(),
        embeds=(),
        reactions=(),
        is_pinned=False,
        webhook_id=None,
        type=messages.MessageType.DEFAULT,
        activity=None,
        application=None,
        message_reference=None,
        flags=messages.MessageFlag.NONE,
        stickers=(),
        nonce=None,
        referenced_message=None,
        application_id=None,
        components=(),
        thread=None,
        poll=None,
    )


class TestCacheCoreAndDisabled:
    def test_default_settings_and_clear(self) -> None:
        cache = cache_impl.CacheImpl()
        assert isinstance(cache.settings, config_impl.CacheSettings)

        cache.set_me(_make_own_user())
        cache.set_dm_channel_id(100, 200)
        assert cache.get_me() is not None
        assert cache.get_dm_channel_id(100) == 200

        cache.clear()
        assert cache.get_me() is None
        assert cache.get_dm_channel_id(100) is None

    def test_disabled_components_are_noops(self) -> None:
        cache = cache_impl.CacheImpl(config_impl.CacheSettings(components=config_api.CacheComponents.NONE))
        cache.set_me(_make_own_user())
        cache.set_dm_channel_id(100, 200)
        cache.set_guild(_make_guild())
        cache.set_guild_channel(_make_channel())
        cache.set_thread(_make_thread())
        cache.set_role(_make_role())
        cache.set_member(_make_member())
        cache.set_message(_make_message())

        assert cache.get_me() is None
        assert cache.get_dm_channel_id(100) is None
        assert cache.get_guild(1) is None
        assert cache.get_guild_channel(10) is None
        assert cache.get_thread(20) is None
        assert cache.get_role(30) is None
        assert cache.get_member(1, 100) is None
        assert cache.get_message(500) is None
        assert len(cache.get_guilds_view()) == 0


class TestMeAndDMChannels:
    def test_me_lifecycle(self) -> None:
        cache = cache_impl.CacheImpl()
        u1 = _make_own_user(999, "bot1")
        u2 = _make_own_user(999, "bot2")

        assert cache.update_me(u1) == (None, u1)
        assert cache.get_me() == u1
        assert cache.update_me(u2) == (u1, u2)
        assert cache.delete_me() == u2
        assert cache.get_me() is None

    def test_dm_channel_ids_lifecycle(self) -> None:
        cache = cache_impl.CacheImpl(config_impl.CacheSettings(max_dm_channel_ids=2))
        cache.set_dm_channel_id(1, 11)
        cache.set_dm_channel_id(2, 22)
        cache.set_dm_channel_id(3, 33)

        assert cache.get_dm_channel_id(1) is None
        assert dict(cache.get_dm_channel_ids_view()) == {2: 22, 3: 33}
        assert cache.delete_dm_channel_id(2) == 22
        cleared = cache.clear_dm_channel_ids()
        assert dict(cleared) == {3: 33}
        assert len(cache.get_dm_channel_ids_view()) == 0


class TestGuildsChannelsThreadsRoles:
    def test_guild_availability_and_crud(self) -> None:
        cache = cache_impl.CacheImpl()
        g1 = _make_guild(1, "One")
        g1_updated = _make_guild(1, "OneUpdated")

        cache.set_guild(g1)
        assert cache.get_guild(1) == g1
        assert cache.get_available_guild(1) == g1
        assert cache.get_unavailable_guild(1) is None
        assert dict(cache.get_available_guilds_view()) == {1: g1}

        cache.set_guild_availability(1, False)
        assert cache.get_available_guild(1) is None
        assert cache.get_unavailable_guild(1) == g1
        assert dict(cache.get_unavailable_guilds_view()) == {1: g1}

        old, new = cache.update_guild(g1_updated)
        assert (old, new) == (g1, g1_updated)
        assert cache.delete_guild(1) == g1_updated
        assert cache.get_guild(1) is None

    def test_guild_channels_threads_and_roles(self) -> None:
        cache = cache_impl.CacheImpl()
        ch1 = _make_channel(10, 1, "gen")
        ch2 = _make_channel(10, 1, "general")
        cache.set_guild_channel(ch1)
        assert cache.get_guild_channel(10) == ch1
        assert dict(cache.get_guild_channels_view_for_guild(1)) == {10: ch1}
        assert cache.update_guild_channel(ch2) == (ch1, ch2)
        assert dict(cache.clear_guild_channels_for_guild(1)) == {10: ch2}
        assert cache.get_guild_channel(10) is None

        th1 = _make_thread(20, 10, 1, "t1")
        th2 = _make_thread(20, 10, 1, "t2")
        cache.set_thread(th1)
        assert cache.get_thread(20) == th1
        assert dict(cache.get_threads_view_for_guild(1)) == {20: th1}
        assert dict(cache.get_threads_view_for_channel(1, 10)) == {20: th1}
        assert cache.update_thread(th2) == (th1, th2)
        assert dict(cache.clear_threads_for_channel(1, 10)) == {20: th2}
        assert cache.get_thread(20) is None

        r1 = _make_role(30, 1, "Mod")
        r2 = _make_role(30, 1, "Admin")
        cache.set_role(r1)
        assert cache.get_role(30) == r1
        assert dict(cache.get_roles_view_for_guild(1)) == {30: r1}
        assert cache.update_role(r2) == (r1, r2)
        assert cache.delete_role(30) == r2
        assert cache.get_role(30) is None


class TestEmojisStickersSoundboardInvitesAndUserRefcounting:
    def test_emoji_sticker_soundboard_and_user_gc(self) -> None:
        cache = cache_impl.CacheImpl()
        creator = _make_user(100, "creator")
        cache.set_dm_channel_id(100, 777)

        emoji = emojis.KnownCustomEmoji(
            id=snowflakes.Snowflake(400),
            name="party",
            is_animated=False,
            guild_id=snowflakes.Snowflake(1),
            user=creator,
        )
        sticker = stickers.GuildSticker(
            id=snowflakes.Snowflake(401),
            name="wave",
            description=None,
            tag="wave",
            format_type=stickers.StickerFormatType.PNG,
            is_available=True,
            guild_id=snowflakes.Snowflake(1),
            user=creator,
        )
        sound = soundboard.SoundboardSound(
            id=snowflakes.Snowflake(402),
            name="horn",
            guild_id=snowflakes.Snowflake(1),
            user=creator,
        )

        cache.set_emoji(emoji)
        cache.set_sticker(sticker)
        cache.set_soundboard_sound(sound)
        assert cache.get_user(100) == creator
        assert dict(cache.get_emojis_view_for_guild(1)) == {400: emoji}
        assert dict(cache.get_stickers_view_for_guild(1)) == {401: sticker}
        assert dict(cache.get_soundboard_sounds_view_for_guild(1)) == {402: sound}

        # Deleting 2 of 3 holders keeps user alive
        assert cache.delete_emoji(400) == emoji
        assert cache.delete_sticker(401) == sticker
        assert cache.get_user(100) == creator
        assert cache.get_dm_channel_id(100) == 777

        # Releasing final holder garbage-collects user and associated DM channel entry
        assert cache.delete_soundboard_sound(402) == sound
        assert cache.get_user(100) is None
        assert cache.get_dm_channel_id(100) is None

    def test_invites_crud_and_channel_clearing(self) -> None:
        cache = cache_impl.CacheImpl()
        inviter = _make_user(101, "inviter")
        inv = invites.InviteWithMetadata(
            code="abc",
            guild=None,
            guild_id=snowflakes.Snowflake(1),
            channel=None,
            channel_id=snowflakes.Snowflake(10),
            inviter=inviter,
            target_type=None,
            target_user=None,
            target_application=None,
            approximate_member_count=None,
            approximate_active_member_count=None,
            expires_at=None,
            uses=0,
            max_uses=10,
            max_age=None,
            is_temporary=False,
            created_at=datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC),
        )
        inv2 = msgspec.structs.replace(inv, uses=5)

        cache.set_invite(inv)
        assert cache.get_invite("abc") == inv
        assert cache.get_user(101) == inviter
        assert dict(cache.get_invites_view_for_guild(1)) == {"abc": inv}
        assert dict(cache.get_invites_view_for_channel(1, 10)) == {"abc": inv}
        assert cache.update_invite(inv2) == (inv, inv2)
        assert dict(cache.clear_invites_for_channel(1, 10)) == {"abc": inv2}
        assert cache.get_invite("abc") is None
        assert cache.get_user(101) is None


class TestMembersPresencesVoiceStatesAndMessages:
    def test_members_crud_and_views(self) -> None:
        full_cache = cache_impl.CacheImpl()
        m1 = _make_member(100, 1, nick="a")
        m2 = _make_member(100, 1, nick="b")
        full_cache.set_member(m1)
        assert full_cache.update_member(m2) == (m1, m2)
        assert dict(full_cache.get_members_view_for_guild(1)) == {100: m2}
        assert dict(full_cache.get_members_view()[snowflakes.Snowflake(1)]) == {100: m2}
        assert full_cache.delete_member(1, 100) == m2
        assert full_cache.get_user(100) is None

    def test_presences_and_voice_states(self) -> None:
        cache = cache_impl.CacheImpl()
        p1 = presences.MemberPresence(
            user_id=snowflakes.Snowflake(100),
            guild_id=snowflakes.Snowflake(1),
            visible_status=presences.Status.ONLINE,
            activities=(),
            client_status=presences.ClientStatus(),
        )
        p2 = msgspec.structs.replace(p1, visible_status=presences.Status.IDLE)
        cache.set_presence(p1)
        assert cache.get_presence(1, 100) == p1
        assert cache.update_presence(p2) == (p1, p2)
        assert dict(cache.get_presences_view_for_guild(1)) == {100: p2}
        assert cache.delete_presence(1, 100) == p2

        vs1 = voices.VoiceState(
            user_id=snowflakes.Snowflake(100),
            guild_id=snowflakes.Snowflake(1),
            channel_id=snowflakes.Snowflake(10),
            session_id="sess1",
        )
        vs2 = msgspec.structs.replace(vs1, is_self_muted=True)
        cache.set_voice_state(vs1)
        assert cache.get_voice_state(1, 100) == vs1
        assert dict(cache.get_voice_states_view_for_channel(1, 10)) == {100: vs1}
        assert cache.update_voice_state(vs2) == (vs1, vs2)
        assert cache.delete_voice_state(1, 100) == vs2
        assert cache.get_voice_state(1, 100) is None

    def test_messages_partial_merge_and_lru_eviction(self) -> None:
        cache = cache_impl.CacheImpl(config_impl.CacheSettings(max_messages=2))
        mentioned = _make_user(200, "bob")
        msg1 = _make_message(500, 10, 1, 100, content="original", mentions={snowflakes.Snowflake(200): mentioned})
        cache.set_message(msg1)
        assert cache.get_message(500) == msg1
        assert cache.get_user(200) == mentioned

        partial_edit = serde.convert(
            {
                "id": "500",
                "channel_id": "10",
                "content": "edited!",
                "edited_timestamp": "2025-01-02T00:00:00+00:00",
            },
            messages.PartialMessage,
        )
        old, updated = cache.update_message(partial_edit)
        assert old == msg1
        assert updated is not None
        assert updated.content == "edited!"
        assert updated.edited_timestamp == datetime.datetime(2025, 1, 2, tzinfo=datetime.UTC)
        # Author and guild_id preserved despite being UNSET/None on partial edit!
        assert updated.author == msg1.author
        assert updated.guild_id == 1

        # Push 2 more messages to trigger LRU eviction of msg 500
        cache.set_message(_make_message(501, 10, 1, 101, content="m2"))
        cache.set_message(_make_message(502, 10, 1, 102, content="m3"))
        assert cache.get_message(500) is None
        assert cache.get_user(200) is None
        assert cache.get_user(100) is None
        assert list(cache.get_messages_view()) == [501, 502]
