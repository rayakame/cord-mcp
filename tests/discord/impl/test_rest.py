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

import asyncio
import base64
import contextlib
import copy
import datetime
import http
import inspect
import re
import typing
from unittest import mock

import aiohttp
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
    emojis,
    errors,
    files,
    guilds,
    invites,
    iterators,
    permissions,
    scheduled_events,
    serde,
    sessions,
    snowflakes,
    soundboard,
    stage_instances,
    stickers,
    templates,
    urls,
    users,
    voices,
    webhooks,
)
from cord_mcp.discord import messages as message_models
from cord_mcp.discord.api import rest as rest_api
from cord_mcp.discord.impl import buckets, config, rate_limits, rest, special_endpoints
from cord_mcp.discord.internal import data_binding, deprecation, mentions, net, routes, time
from tests.discord import hikari_test_helpers

#############################
# ClientCredentialsStrategy #
#############################


###########
# RESTApp #
###########


class TestRESTApp:
    @pytest.fixture
    def rest_app(self):
        return hikari_test_helpers.mock_class_namespace(rest.RESTApp, slots_=False)(
            executor=None,
            http_settings=mock.Mock(spec_set=config.HTTPSettings),
            max_rate_limit=float("inf"),
            max_retries=0,
            proxy_settings=mock.Mock(spec_set=config.ProxySettings),
            url="https://some.url",
        )

    def test_executor_property(self, rest_app):
        mock_executor = object()
        rest_app._executor = mock_executor
        assert rest_app.executor is mock_executor

    def test_http_settings_property(self, rest_app):
        mock_http_settings = object()
        rest_app._http_settings = mock_http_settings
        assert rest_app.http_settings is mock_http_settings

    def test_proxy_settings(self, rest_app):
        mock_proxy_settings = object()
        rest_app._proxy_settings = mock_proxy_settings
        assert rest_app.proxy_settings is mock_proxy_settings

    def test_acquire(self, rest_app):
        rest_app._client_session = object()
        rest_app._bucket_manager = object()
        stack = contextlib.ExitStack()
        mock_client = stack.enter_context(mock.patch.object(rest, "RESTClientImpl"))

        with stack:
            rest_app.acquire(token="token", token_type="Type")

        mock_client.assert_called_once_with(
            cache=None,
            executor=rest_app._executor,
            http_settings=rest_app._http_settings,
            max_concurrent_requests=None,
            max_rate_limit=float("inf"),
            max_rate_limit_explicit=True,
            max_retries=0,
            min_request_interval=None,
            proxy_settings=rest_app._proxy_settings,
            user_safe_defaults=None,
            dumps=rest_app._dumps,
            loads=rest_app._loads,
            token="token",
            token_type="Type",
            rest_url=rest_app._url,
            bucket_manager=rest_app._bucket_manager,
            bucket_manager_owner=False,
            client_session=rest_app._client_session,
            client_session_owner=False,
        )

    def test_acquire_defaults_to_bearer_for_a_string_token(self, rest_app):
        rest_app._client_session = object()
        rest_app._bucket_manager = object()
        stack = contextlib.ExitStack()
        mock_client = stack.enter_context(mock.patch.object(rest, "RESTClientImpl"))

        with stack:
            rest_app.acquire(token="token")

        mock_client.assert_called_once_with(
            cache=None,
            executor=rest_app._executor,
            http_settings=rest_app._http_settings,
            max_concurrent_requests=None,
            max_rate_limit=float("inf"),
            max_rate_limit_explicit=True,
            max_retries=0,
            min_request_interval=None,
            proxy_settings=rest_app._proxy_settings,
            user_safe_defaults=None,
            dumps=rest_app._dumps,
            loads=rest_app._loads,
            token="token",
            token_type=applications.TokenType.BEARER,
            rest_url=rest_app._url,
            bucket_manager=rest_app._bucket_manager,
            bucket_manager_owner=False,
            client_session=rest_app._client_session,
            client_session_owner=False,
        )


##################
# RESTClientImpl #
##################


@pytest.fixture(scope="module")
def rest_client_class():
    return hikari_test_helpers.mock_class_namespace(rest.RESTClientImpl, slots_=False)


@pytest.fixture
def mock_cache():
    return mock.Mock()


@pytest.fixture
def rest_client(rest_client_class, mock_cache):
    obj = rest_client_class(
        cache=mock_cache,
        http_settings=mock.Mock(spec=config.HTTPSettings),
        max_rate_limit=float("inf"),
        proxy_settings=mock.Mock(spec=config.ProxySettings),
        token="some_token",
        token_type="tYpe",
        max_retries=0,
        rest_url="https://some.where/api/v3",
        executor=object(),
        bucket_manager=mock.Mock(
            acquire_bucket=mock.Mock(return_value=hikari_test_helpers.AsyncContextManagerMock()),
            acquire_authentication=mock.AsyncMock(),
            acquire_global=mock.AsyncMock(),
        ),
        client_session=mock.Mock(request=ClientSessionRequestMock()),
    )
    obj._close_event = object()
    return obj


@pytest.fixture
def file_resource():
    class Stream:
        def __init__(self, data):
            self.open = False
            self.data = data

        async def data_uri(self):
            if not self.open:
                raise RuntimeError("Tried to read off a closed stream")

            return self.data

        async def __aenter__(self):
            self.open = True
            return self

        async def __aexit__(self, exc_type, exc, exc_tb) -> None:
            self.open = False

    class FileResource(files.Resource):
        filename = None
        url = None

        def __init__(self, stream_data):
            self._stream = Stream(data=stream_data)

        def stream(self, executor):
            return self._stream

    return FileResource


@pytest.fixture
def file_resource_patch(file_resource):
    resource = file_resource("some data")
    with mock.patch.object(files, "ensure_resource", return_value=resource):
        yield resource


class _StubModel(snowflakes.Unique, frozen=False, dict=True):
    pass


def StubModel(id: int = 0) -> _StubModel:
    return _StubModel(id=snowflakes.Snowflake(id))


class _SerdeSpy:
    """Routes `serde.convert` and serializer helper calls in `RESTClientImpl` to per-domain `Mock` spies."""

    def __init__(self) -> None:
        self._mocks: dict[str, mock.Mock] = {}

    def __getattr__(self, name: str) -> mock.Mock:
        m = self._mocks.get(name)
        if m is None:
            m = mock.Mock(name=name)
            self._mocks[name] = m
        return m


_TYPE_TO_SPY_ATTR: dict[object, str] = {
    applications.ActivityInstance: "deserialize_activity_instance",
    applications.Application: "deserialize_application",
    applications.ApplicationRoleConnectionMetadataRecord: "deserialize_role_connection_metadata_record",
    auto_mod.AutoModRule: "deserialize_auto_mod_rule",
    channels.ChannelFollow: "deserialize_channel_follow",
    channels.ConcreteChannel: "deserialize_channel",
    channels.ConcreteGuildChannel: "deserialize_channel",
    channels.ConcreteThreadChannel: "deserialize_guild_thread",
    channels.DMChannel: "deserialize_dm",
    channels.GroupDMChannel: "deserialize_group_dm",
    channels.GuildCategory: "deserialize_guild_category",
    channels.GuildForumChannel: "deserialize_guild_forum_channel",
    channels.GuildMediaChannel: "deserialize_guild_media_channel",
    channels.GuildNewsChannel: "deserialize_guild_news_channel",
    channels.GuildNewsThread | channels.GuildPublicThread: "deserialize_guild_thread",
    channels.GuildPrivateThread: "deserialize_guild_private_thread",
    channels.GuildPublicThread: "deserialize_guild_public_thread",
    channels.GuildStageChannel: "deserialize_guild_stage_channel",
    channels.GuildTextChannel: "deserialize_guild_text_channel",
    channels.GuildVoiceChannel: "deserialize_guild_voice_channel",
    channels.ThreadMember: "deserialize_thread_member",
    emojis.KnownCustomEmoji: "deserialize_known_custom_emoji",
    guilds.BulkBanResponse: "deserialize_bulk_ban_response",
    guilds.GuildBan: "deserialize_guild_member_ban",
    guilds.GuildIncidents: "deserialize_guild_incidents",
    guilds.GuildOnboarding: "deserialize_guild_onboarding",
    guilds.GuildPreview: "deserialize_guild_preview",
    guilds.GuildWidget: "deserialize_guild_widget",
    guilds.GuildWidgetSettings: "deserialize_guild_widget_settings",
    guilds.Integration: "deserialize_integration",
    guilds.Member: "deserialize_member",
    guilds.RESTGuild: "deserialize_rest_guild",
    guilds.Role: "deserialize_role",
    guilds.WelcomeScreen: "deserialize_welcome_screen",
    invites.Invite: "deserialize_invite",
    invites.InviteWithMetadata: "deserialize_invite_with_metadata",
    invites.TargetUsersJob: "deserialize_target_users_job",
    invites.VanityURL: "deserialize_vanity_url",
    message_models.Message: "deserialize_message",
    message_models.MessageSearchResult: "deserialize_message_search_result",
    scheduled_events.ConcreteScheduledEvent: "deserialize_scheduled_event",
    scheduled_events.ScheduledExternalEvent: "deserialize_scheduled_external_event",
    scheduled_events.ScheduledStageEvent: "deserialize_scheduled_stage_event",
    scheduled_events.ScheduledVoiceEvent: "deserialize_scheduled_voice_event",
    sessions.GatewayBotInfo: "deserialize_gateway_bot_info",
    soundboard.SoundboardSound: "deserialize_soundboard_sound",
    stage_instances.StageInstance: "deserialize_stage_instance",
    stickers.GuildSticker: "deserialize_guild_sticker",
    stickers.StandardSticker: "deserialize_standard_sticker",
    stickers.StickerPack: "deserialize_sticker_pack",
    users.OwnUser: "deserialize_my_user",
    users.User: "deserialize_user",
    voices.VoiceRegion: "deserialize_voice_region",
    voices.VoiceState: "deserialize_voice_state",
    webhooks.ConcreteWebhook: "deserialize_webhook",
    webhooks.IncomingWebhook: "deserialize_incoming_webhook",
}


@pytest.fixture
def serde_spy():
    spy = _SerdeSpy()
    real_replace = msgspec.structs.replace

    def fake_convert(obj, tp, *, strict=True):
        if typing.get_origin(tp) is list:
            (inner_tp,) = typing.get_args(tp)
            attr = _TYPE_TO_SPY_ATTR[inner_tp]
            fn = getattr(spy, attr)
            return [fn(item) for item in obj]
        attr = _TYPE_TO_SPY_ATTR[tp]
        return getattr(spy, attr)(obj)

    def fake_replace(struct, /, **changes):
        if isinstance(struct, msgspec.Struct) and not isinstance(struct, _StubModel):
            return real_replace(struct, **changes)
        return struct

    with (
        mock.patch.object(serde, "convert", side_effect=fake_convert),
        mock.patch.object(templates, "deserialize_template", side_effect=lambda x: spy.deserialize_template(x)),
        mock.patch.object(embeds, "serialize_embed", side_effect=lambda x: spy.serialize_embed(x)),
        mock.patch.object(
            rest, "_serialize_permission_overwrite", side_effect=lambda x: spy.serialize_permission_overwrite(x)
        ),
        mock.patch.object(rest, "_serialize_forum_tag", side_effect=lambda x: spy.serialize_forum_tag(x)),
        mock.patch.object(rest, "_serialize_welcome_channel", side_effect=lambda x: spy.serialize_welcome_channel(x)),
        mock.patch.object(
            rest, "_serialize_shared_client_theme", side_effect=lambda x: spy.serialize_shared_client_theme(x)
        ),
        mock.patch.object(msgspec.structs, "replace", side_effect=fake_replace),
    ):
        yield spy


class RequestContextManagerMock:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *args):
        return None


class ClientSessionRequestMock(mock.Mock):
    """Mock of `aiohttp.ClientSession.request`.

    `request` returns an async context manager which yields the response,
    so the configured return value gets wrapped into one accordingly.
    """

    __slots__ = ()

    def __call__(self, *args, **kwargs):
        return RequestContextManagerMock(super().__call__(*args, **kwargs))


class CopyingClientSessionRequestMock(ClientSessionRequestMock):
    __slots__ = ()

    def __call__(self, *args, **kwargs):
        args = (copy.copy(arg) for arg in args)
        kwargs = {copy.copy(key): copy.copy(value) for key, value in kwargs.items()}
        return super().__call__(*args, **kwargs)


class TestParseRetryAfter:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("1.5", 1.5),
            ("0", 0.0),
            ("-1", None),
            ("-0.5", None),
            ("nan", None),
            ("inf", None),
            ("", None),
            (None, None),
            ("Wed, 21 Oct 2015 07:28:00 GMT", None),
            (10**400, None),
        ],
    )
    def test_parse_retry_after(self, raw, expected):
        assert rest._parse_retry_after(raw) == expected


class TestIsUsedUpBucket:
    @pytest.mark.parametrize(
        ("headers", "expected"),
        [
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "0", "X-RateLimit-Bucket": "abc"}, True),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "0"}, True),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "-1"}, True),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "1"}, False),
            ({"X-RateLimit-Scope": "user"}, False),
            ({"X-RateLimit-Scope": "shared", "X-RateLimit-Remaining": "0"}, False),
            ({"X-RateLimit-Scope": "global", "X-RateLimit-Remaining": "0"}, False),
            ({"X-RateLimit-Remaining": "0"}, False),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "abc"}, False),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "abc", "X-RateLimit-Bucket": "abc"}, False),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": "0.0"}, False),
            ({"X-RateLimit-Scope": "user", "X-RateLimit-Remaining": ""}, False),
        ],
    )
    def test_is_used_up_bucket(self, headers, expected):
        assert rest._is_used_up_bucket(headers) is expected


class TestStringifyHttpMessage:
    def test_when_body_is_str(self, rest_client):
        headers = {"HEADER1": "value1", "HEADER2": "value2", "Authorization": "this will never see the light of day"}

        returned = rest._stringify_http_message(headers, None)

        assert returned == "    HEADER1: value1\n    HEADER2: value2\n    Authorization: **REDACTED TOKEN**"

    def test_when_body_is_not_None(self, rest_client):
        headers = {"HEADER1": "value1", "HEADER2": "value2", "Authorization": "this will never see the light of day"}

        returned = rest._stringify_http_message(headers, bytes("hello :)", "ascii"))

        assert returned == (
            "    HEADER1: value1\n    HEADER2: value2\n    Authorization: **REDACTED TOKEN**\n\n    hello :)"
        )

    def test_when_body_is_not_utf8(self, rest_client):
        returned = rest._stringify_http_message({}, b"\xffok")

        assert returned == "\n\n    \ufffdok"


class TestTransformEmojiToUrlFormat:
    @pytest.mark.parametrize(
        ("emoji", "expected_return"),
        [
            (emojis.CustomEmoji(id=123, name="rooYay", is_animated=False), "rooYay:123"),
            ("\N{OK HAND SIGN}", "\N{OK HAND SIGN}"),
            (emojis.UnicodeEmoji("\N{OK HAND SIGN}"), "\N{OK HAND SIGN}"),
        ],
    )
    def test_expected(self, rest_client, emoji, expected_return):
        assert rest._transform_emoji_to_url_format(emoji, serde.UNSET) == expected_return

    def test_with_id(self, rest_client):
        assert rest._transform_emoji_to_url_format("rooYay", 123) == "rooYay:123"

    @pytest.mark.parametrize(
        "emoji", [emojis.CustomEmoji(id=123, name="rooYay", is_animated=False), emojis.UnicodeEmoji("\N{OK HAND SIGN}")]
    )
    def test_when_id_passed_with_emoji_object(self, rest_client, emoji):
        with pytest.raises(ValueError, match="emoji_id shouldn't be passed when an Emoji object is passed for emoji"):
            rest._transform_emoji_to_url_format(emoji, 123)


class TestGuessSoundMimetype:
    def test_for_ogg(self):
        assert rest._guess_sound_mimetype(b"OggS\x00\x02rest") == "audio/ogg"

    def test_for_id3_tagged_mp3(self):
        assert rest._guess_sound_mimetype(b"ID3\x04\x00rest") == "audio/mpeg"

    @pytest.mark.parametrize("second_byte", [0xE0, 0xFB, 0xF3, 0xFF])
    def test_for_mpeg_frame_sync(self, second_byte):
        assert rest._guess_sound_mimetype(bytes([0xFF, second_byte, 0x90, 0x00])) == "audio/mpeg"

    @pytest.mark.parametrize("data", [b"RIFF\x00\x00\x00\x00WAVE", b"\xff\x1f\x00", b"\x00\xfb\x90", b"junk"])
    def test_for_unknown_data(self, data):
        assert rest._guess_sound_mimetype(data) is None

    @pytest.mark.parametrize("data", [b"", b"\xff", b"I", b"Og"])
    def test_for_data_that_is_too_short(self, data):
        assert rest._guess_sound_mimetype(data) is None


class TestBuildTargetUsersFile:
    def test_expected(self):
        resource = rest._build_target_users_file([StubModel(123), 456, "789"])

        assert resource.filename == "target_users.csv"
        assert resource.mimetype == "text/csv"
        assert resource.data == b"123\r\n456\r\n789\r\n"

    def test_when_no_users(self):
        assert rest._build_target_users_file([]).data == b""


class TestParseTargetUsersFile:
    def test_expected(self):
        result = rest._parse_target_users_file(b"user_id\r\n123\r\n456\r\n")

        assert result == [123, 456]
        assert all(isinstance(user_id, snowflakes.Snowflake) for user_id in result)

    def test_when_byte_order_mark(self):
        assert rest._parse_target_users_file(b"\xef\xbb\xbfuser_id\r\n123\r\n") == [123]

    def test_when_only_header(self):
        assert rest._parse_target_users_file(b"user_id\r\n") == []

    def test_when_empty(self):
        assert rest._parse_target_users_file(b"") == []


class TestSerializeRecurrenceRule:
    def test_with_all_settable_fields(self):
        rule = scheduled_events.ScheduledEventRecurrenceRule(
            start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
            frequency=scheduled_events.ScheduledEventRecurrenceFrequency.WEEKLY,
            interval=2,
            by_weekday=[scheduled_events.ScheduledEventRecurrenceWeekday.WEDNESDAY],
            by_n_weekday=[
                scheduled_events.ScheduledEventRecurrenceNWeekday(
                    n=4, day=scheduled_events.ScheduledEventRecurrenceWeekday.FRIDAY
                )
            ],
            by_month=[scheduled_events.ScheduledEventRecurrenceMonth.JULY],
            by_month_day=[24],
        )

        assert rest._serialize_recurrence_rule(rule) == {
            "start": "2001-01-01T00:00:00+00:00",
            "frequency": 2,
            "interval": 2,
            "by_weekday": [2],
            "by_n_weekday": [{"n": 4, "day": 4}],
            "by_month": [7],
            "by_month_day": [24],
        }

    def test_with_minimal_fields(self):
        rule = scheduled_events.ScheduledEventRecurrenceRule(
            start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
            frequency=scheduled_events.ScheduledEventRecurrenceFrequency.DAILY,
        )

        assert rest._serialize_recurrence_rule(rule) == {
            "start": "2001-01-01T00:00:00+00:00",
            "frequency": 3,
            "interval": 1,
            "by_weekday": None,
            "by_n_weekday": None,
            "by_month": None,
            "by_month_day": None,
        }

    def test_ignores_fields_which_can_not_be_set_externally(self):
        rule = scheduled_events.ScheduledEventRecurrenceRule(
            start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
            frequency=scheduled_events.ScheduledEventRecurrenceFrequency.DAILY,
            end=datetime.datetime(2002, 1, 1, tzinfo=datetime.UTC),
            by_year_day=[180],
            count=10,
        )

        result = rest._serialize_recurrence_rule(rule)

        assert "end" not in result
        assert "by_year_day" not in result
        assert "count" not in result


# Pre-existing on main: the abstract follow_channel has no `reason`.
_KNOWN_SIGNATURE_DRIFT = frozenset({"follow_channel"})


@pytest.mark.parametrize(
    "name",
    sorted(
        name
        for name, _ in inspect.getmembers(rest_api.RESTClient, predicate=inspect.isfunction)
        if not name.startswith("_") and name not in _KNOWN_SIGNATURE_DRIFT
    ),
)
def test_impl_parameters_match_abstract_api(name):
    abstract = inspect.signature(getattr(rest_api.RESTClient, name)).parameters
    implemented = inspect.signature(getattr(rest.RESTClientImpl, name)).parameters

    assert list(implemented) == list(abstract)


@pytest.mark.usefixtures("serde_spy")
class TestRESTClientImpl:
    @pytest.mark.parametrize("token_type", ["Bot", "User"])
    def test_bucket_key_is_shared_by_tokens_of_one_account(self, token_type):
        def client(token):
            return rest.RESTClientImpl(
                cache=None,
                executor=None,
                http_settings=config.HTTPSettings(),
                proxy_settings=config.ProxySettings(),
                token=token,
                token_type=token_type,
                rest_url=None,
            )

        account = base64.b64encode(b"111111111111111111").decode()
        other = base64.b64encode(b"222222222222222222").decode()

        old, rotated = client(f"{account}.AAAAAA.old"), client(f"{account}.BBBBBB.rotated")

        assert old._bucket_auth_key == rotated._bucket_auth_key
        assert client(f"{other}.AAAAAA.old")._bucket_auth_key != old._bucket_auth_key

    def test__init__when_token_is_None_sets_token_to_None(self):
        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token=None,
            token_type=None,
            rest_url=None,
            executor=None,
        )
        assert obj._token is None
        assert obj._token_type is None

    def test__init__when_token_and_token_type_is_not_None_generates_token_with_type(self):
        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token="some_token",
            token_type="tYpe",
            rest_url=None,
            executor=None,
        )
        assert obj._token == "Type some_token"
        assert obj._token_type == "Type"

    def test__init__when_token_type_is_USER_sends_raw_token(self):
        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token="some_token",
            token_type="user",
            rest_url=None,
            executor=None,
        )
        assert obj._token == "some_token"
        assert obj._token_type is applications.TokenType.USER
        assert obj._max_concurrent_requests == 2
        assert obj._min_request_interval == 0.1

        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token="some_token",
            token_type="user",
            rest_url=None,
            executor=None,
            user_safe_defaults=False,
        )
        assert obj._max_concurrent_requests is None
        assert obj._min_request_interval is None

        bearer = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token="some_token",
            token_type="bearer",
            rest_url=None,
            executor=None,
        )
        assert bearer._max_concurrent_requests == 2
        assert bearer._min_request_interval == 0.1

    def test__init__when_token_provided_as_string_without_type(self):
        with pytest.raises(ValueError, match="Token type required when a str is passed for `token`"):
            rest.RESTClientImpl(
                cache=None,
                http_settings=mock.Mock(),
                max_rate_limit=float("inf"),
                proxy_settings=mock.Mock(),
                token="some_token",
                token_type=None,
                rest_url=None,
                executor=None,
            )

    def test__init__when_rest_url_is_None_generates_url_using_default_url(self):
        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token=None,
            token_type=None,
            rest_url=None,
            executor=None,
        )
        assert obj._rest_url == urls.REST_API_URL

    def test__init__when_rest_url_is_not_None_generates_url_using_given_url(self):
        obj = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=float("inf"),
            proxy_settings=mock.Mock(),
            token=None,
            token_type=None,
            rest_url="https://some.where/api/v2",
            executor=None,
        )
        assert obj._rest_url == "https://some.where/api/v2"

    def test___enter__(self, rest_client):
        # ruff gets annoyed if we use "with" here so here's a hacky alternative
        with pytest.raises(TypeError, match=" is async-only, did you mean 'async with'?"):
            rest_client.__enter__()

    def test___exit__(self, rest_client):
        try:
            rest_client.__exit__(None, None, None)
        except AttributeError as exc:
            pytest.fail(exc)

    @pytest.mark.parametrize(("attributes", "expected_result"), [(None, False), (object(), True)])
    def test_is_alive_property(self, rest_client, attributes, expected_result):
        rest_client._close_event = attributes

        assert rest_client.is_alive is expected_result

    def test_http_settings_property(self, rest_client):
        mock_http_settings = object()
        rest_client._http_settings = mock_http_settings
        assert rest_client.http_settings is mock_http_settings

    def test_proxy_settings_property(self, rest_client):
        mock_proxy_settings = object()
        rest_client._proxy_settings = mock_proxy_settings
        assert rest_client.proxy_settings is mock_proxy_settings

    def test_token_type_property(self, rest_client):
        mock_type = object()
        rest_client._token_type = mock_type
        assert rest_client.token_type is mock_type

    @pytest.mark.parametrize("client_session_owner", [True, False])
    @pytest.mark.parametrize("bucket_manager_owner", [True, False])
    @pytest.mark.asyncio
    async def test_close(self, rest_client, client_session_owner, bucket_manager_owner):
        rest_client._close_event = mock_close_event = mock.Mock()
        rest_client._client_session.close = client_close = mock.AsyncMock()
        rest_client._bucket_manager.close = bucket_close = mock.AsyncMock()
        rest_client._client_session_owner = client_session_owner
        rest_client._bucket_manager_owner = bucket_manager_owner

        await rest_client.close()

        mock_close_event.set.assert_called_once_with()
        assert rest_client._close_event is None

        if client_session_owner:
            client_close.assert_awaited_once_with()
            assert rest_client._client_session is None
        else:
            client_close.assert_not_called()
            assert rest_client._client_session is not None

        if bucket_manager_owner:
            bucket_close.assert_awaited_once_with()
        else:
            rest_client._bucket_manager.assert_not_called()

    @pytest.mark.parametrize("client_session_owner", [True, False])
    @pytest.mark.parametrize("bucket_manager_owner", [True, False])
    @pytest.mark.asyncio  # Function needs to be executed in a running loop
    async def test_start(self, rest_client, client_session_owner, bucket_manager_owner):
        rest_client._client_session = None
        rest_client._close_event = None
        rest_client._bucket_manager = mock.Mock()
        rest_client._client_session_owner = client_session_owner
        rest_client._bucket_manager_owner = bucket_manager_owner

        with mock.patch.object(net, "create_client_session") as create_client_session:
            with mock.patch.object(net, "create_tcp_connector") as create_tcp_connector:
                with mock.patch.object(asyncio, "Event") as event:
                    rest_client.start()

        assert rest_client._close_event is event.return_value

        if client_session_owner:
            create_tcp_connector.assert_called_once_with(rest_client._http_settings)
            create_client_session.assert_called_once_with(
                connector=create_tcp_connector.return_value,
                connector_owner=True,
                http_settings=rest_client._http_settings,
                raise_for_status=False,
                trust_env=rest_client._proxy_settings.trust_env,
            )
            assert rest_client._client_session is create_client_session.return_value
        else:
            assert rest_client._client_session is None

        if bucket_manager_owner:
            rest_client._bucket_manager.start.assert_called_once_with()
        else:
            rest_client._bucket_manager.start.assert_not_called()

    def test_start_when_active(self, rest_client):
        rest_client._close_event = object()

        with pytest.raises(errors.ComponentStateConflictError):
            rest_client.start()

    #######################
    # Non-async endpoints #
    #######################

    def test_trigger_typing(self, rest_client):
        channel = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "TypingIndicator", return_value=stub_iterator) as typing_indicator:
            assert rest_client.trigger_typing(channel) == stub_iterator

            typing_indicator.assert_called_once_with(
                request_call=rest_client._request, channel=channel, rest_close_event=rest_client._close_event
            )

    @pytest.mark.parametrize(
        "before",
        [datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC), StubModel(735757641938108416)],
    )
    def test_fetch_messages_with_before(self, rest_client, before):
        channel = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "MessageIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_messages(channel, before=before) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                direction="before",
                first_id="735757641938108416",
            )

    @pytest.mark.parametrize(
        "after", [datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC), StubModel(735757641938108416)]
    )
    def test_fetch_messages_with_after(self, rest_client, after):
        channel = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "MessageIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_messages(channel, after=after) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                direction="after",
                first_id="735757641938108416",
            )

    @pytest.mark.parametrize(
        "around",
        [datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC), StubModel(735757641938108416)],
    )
    def test_fetch_messages_with_around(self, rest_client, around):
        channel = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "MessageIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_messages(channel, around=around) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                direction="around",
                first_id="735757641938108416",
            )

    def test_fetch_messages_with_default(self, rest_client):
        channel = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "MessageIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_messages(channel) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                direction="before",
                first_id=serde.UNSET,
            )

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"before": 1234, "after": 1234},
            {"after": 1234, "around": 1234},
            {"before": 1234, "around": 1234},
            {"before": 1234, "after": 1234, "around": 1234},
        ],
    )
    def test_fetch_messages_when_more_than_one_kwarg_passed(self, rest_client, kwargs):
        with pytest.raises(TypeError):
            rest_client.fetch_messages(StubModel(123), **kwargs)

    def test_fetch_reactions_for_emoji(self, rest_client):
        channel = StubModel(123)
        message = StubModel(456)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "ReactorIterator", return_value=stub_iterator) as iterator:
            with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
                assert rest_client.fetch_reactions_for_emoji(channel, message, "<:rooYay:123>") == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                message=message,
                emoji="rooYay:123",
                reaction_type=serde.UNSET,
            )

    def test_fetch_reactions_for_emoji_with_reaction_type(self, rest_client):
        channel = StubModel(123)
        message = StubModel(456)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "ReactorIterator", return_value=stub_iterator) as iterator:
            with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
                assert (
                    rest_client.fetch_reactions_for_emoji(
                        channel, message, "<:rooYay:123>", reaction_type=message_models.ReactionType.BURST
                    )
                    == stub_iterator
                )

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                message=message,
                emoji="rooYay:123",
                reaction_type=message_models.ReactionType.BURST,
            )

    def test_fetch_pins_with_before(self, rest_client):
        channel = StubModel(123)
        time = datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "PinnedMessageIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_pins(channel, before=time) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                first_id=time.isoformat(),
            )

    def test_fetch_my_guilds_when_start_at_is_undefined(self, rest_client):
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "OwnGuildIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_my_guilds() == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                newest_first=False,
                first_id="0",
                shard=serde.UNSET,
            )

    def test_fetch_my_guilds_with_shard(self, rest_client):
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "OwnGuildIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_my_guilds(shard=3) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                newest_first=False,
                first_id="0",
                shard=3,
            )

    def test_fetch_my_guilds_when_start_at_is_datetime(self, rest_client):
        stub_iterator = mock.Mock()
        datetime_obj = datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC)

        with mock.patch.object(special_endpoints, "OwnGuildIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_my_guilds(start_at=datetime_obj) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                newest_first=False,
                first_id="735757641938108416",
                shard=serde.UNSET,
            )

    def test_fetch_my_guilds_when_start_at_is_else(self, rest_client):
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "OwnGuildIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_my_guilds(newest_first=True, start_at=StubModel(123)) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                newest_first=True,
                first_id="123",
                shard=serde.UNSET,
            )

    def test_fetch_audit_log_when_before_is_undefined(self, rest_client):
        guild = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "AuditLogIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_audit_log(guild) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                before=serde.UNSET,
                after=serde.UNSET,
                user=serde.UNSET,
                action_type=serde.UNSET,
            )

    def test_fetch_audit_log_when_before_datetime(self, rest_client):
        guild = StubModel(123)
        user = StubModel(456)
        stub_iterator = mock.Mock()
        datetime_obj = datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC)

        with mock.patch.object(special_endpoints, "AuditLogIterator", return_value=stub_iterator) as iterator:
            returned = rest_client.fetch_audit_log(
                guild, user=user, before=datetime_obj, event_type=audit_logs.AuditLogEventType.GUILD_UPDATE
            )
            assert returned is stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                before="735757641938108416",
                after=serde.UNSET,
                user=user,
                action_type=audit_logs.AuditLogEventType.GUILD_UPDATE,
            )

    def test_fetch_audit_log_when_before_is_else(self, rest_client):
        guild = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "AuditLogIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_audit_log(guild, before=StubModel(456)) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                before="456",
                after=serde.UNSET,
                user=serde.UNSET,
                action_type=serde.UNSET,
            )

    def test_fetch_audit_log_when_after_datetime(self, rest_client):
        guild = StubModel(123)
        stub_iterator = mock.Mock()
        datetime_obj = datetime.datetime(2020, 7, 23, 7, 18, 11, 554023, tzinfo=datetime.UTC)

        with mock.patch.object(special_endpoints, "AuditLogIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_audit_log(guild, after=datetime_obj) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                before=serde.UNSET,
                after="735757641938108416",
                user=serde.UNSET,
                action_type=serde.UNSET,
            )

    def test_fetch_audit_log_when_after_is_else(self, rest_client):
        guild = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "AuditLogIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_audit_log(guild, after=StubModel(456)) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                before=serde.UNSET,
                after="456",
                user=serde.UNSET,
                action_type=serde.UNSET,
            )

    def test_fetch_audit_log_when_before_and_after_specified(self, rest_client):
        with pytest.raises(ValueError, match=r"Can not specify 'before' and 'after' together."):
            rest_client.fetch_audit_log(StubModel(123), before=StubModel(456), after=StubModel(789))

    def test_fetch_public_archived_threads(self, rest_client: rest.RESTClientImpl):
        mock_datetime = time.utc_datetime()
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_public_archived_threads(StubModel(54123123), before=mock_datetime)

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_public_thread,
            request_call=rest_client._request,
            route=routes.GET_PUBLIC_ARCHIVED_THREADS.compile(channel=54123123),
            before=mock_datetime.isoformat(),
            before_is_timestamp=True,
        )

    def test_fetch_public_archived_threads_when_before_not_specified(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_public_archived_threads(StubModel(432234))

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_public_thread,
            request_call=rest_client._request,
            route=routes.GET_PUBLIC_ARCHIVED_THREADS.compile(channel=432234),
            before=serde.UNSET,
            before_is_timestamp=True,
        )

    def test_fetch_private_archived_threads(self, rest_client: rest.RESTClientImpl):
        mock_datetime = time.utc_datetime()
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_private_archived_threads(StubModel(432234432), before=mock_datetime)

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_private_thread,
            request_call=rest_client._request,
            route=routes.GET_PRIVATE_ARCHIVED_THREADS.compile(channel=432234432),
            before=mock_datetime.isoformat(),
            before_is_timestamp=True,
        )

    def test_fetch_private_archived_threads_when_before_not_specified(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_private_archived_threads(StubModel(543345543))

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_private_thread,
            request_call=rest_client._request,
            route=routes.GET_PRIVATE_ARCHIVED_THREADS.compile(channel=543345543),
            before=serde.UNSET,
            before_is_timestamp=True,
        )

    @pytest.mark.parametrize(
        "before", [datetime.datetime(2022, 2, 28, 10, 58, 30, 987193, tzinfo=datetime.UTC), 947809989634818048]
    )
    def test_fetch_joined_private_archived_threads(
        self, rest_client: rest.RESTClientImpl, before: datetime.datetime | snowflakes.Snowflake
    ):
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_joined_private_archived_threads(StubModel(543123), before=before)

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_private_thread,
            request_call=rest_client._request,
            route=routes.GET_JOINED_PRIVATE_ARCHIVED_THREADS.compile(channel=543123),
            before="947809989634818048",
            before_is_timestamp=False,
        )

    def test_fetch_joined_private_archived_threads_when_before_not_specified(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildThreadIterator") as iterator:
            result = rest_client.fetch_joined_private_archived_threads(StubModel(323232))

        assert result is iterator.return_value
        iterator.assert_called_once_with(
            deserialize=rest_client._deserialize_private_thread,
            request_call=rest_client._request,
            route=routes.GET_JOINED_PRIVATE_ARCHIVED_THREADS.compile(channel=323232),
            before=serde.UNSET,
            before_is_timestamp=False,
        )

    def test_fetch_members(self, rest_client):
        guild = StubModel(123)
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "MemberIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_members(guild) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                guild=guild,
                first_id=serde.UNSET,
            )

    def test_fetch_members_when_start_at(self, rest_client):
        guild = StubModel(123)

        with mock.patch.object(special_endpoints, "MemberIterator") as iterator_cls:
            iterator = rest_client.fetch_members(guild, start_at=StubModel(65652342134))

        iterator_cls.assert_called_once_with(
            request_call=rest_client._request,
            guild=guild,
            first_id="65652342134",
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_members_when_datetime_for_start_at(self, rest_client):
        guild = StubModel(123)
        start_at = datetime.datetime(2022, 3, 6, 12, 1, 58, 415625, tzinfo=datetime.UTC)

        with mock.patch.object(special_endpoints, "MemberIterator") as iterator_cls:
            iterator = rest_client.fetch_members(guild, start_at=start_at)

        iterator_cls.assert_called_once_with(
            request_call=rest_client._request,
            guild=guild,
            first_id="950000286338908160",
        )
        assert iterator is iterator_cls.return_value

    def test_kick_member(self, rest_client):
        mock_kick_user = mock.Mock()
        rest_client.kick_user = mock_kick_user

        result = rest_client.kick_member(123, 5423, reason="oewkwkwk")

        assert result is mock_kick_user.return_value
        mock_kick_user.assert_called_once_with(123, 5423, reason="oewkwkwk")

    def test_ban_member(self, rest_client):
        mock_ban_user = mock.Mock()
        rest_client.ban_user = mock_ban_user

        result = rest_client.ban_member(43123, 54123, delete_message_seconds=518400, reason="wowowowo")

        assert result is mock_ban_user.return_value
        mock_ban_user.assert_called_once_with(43123, 54123, delete_message_seconds=518400, reason="wowowowo")

    def test_unban_member(self, rest_client):
        mock_unban_user = mock.Mock()
        rest_client.unban_user = mock_unban_user

        reason = rest_client.unban_member(123, 321, reason="ayaya")

        assert reason is mock_unban_user.return_value
        mock_unban_user.assert_called_once_with(123, 321, reason="ayaya")

    def test_fetch_bans(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildBanIterator") as iterator_cls:
            iterator = rest_client.fetch_bans(187, newest_first=True, start_at=StubModel(65652342134))

        iterator_cls.assert_called_once_with(rest_client._request, 187, newest_first=True, first_id="65652342134")
        assert iterator is iterator_cls.return_value

    def test_fetch_bans_when_datetime_for_start_at(self, rest_client: rest.RESTClientImpl):
        start_at = datetime.datetime(2022, 3, 6, 12, 1, 58, 415625, tzinfo=datetime.UTC)
        with mock.patch.object(special_endpoints, "GuildBanIterator") as iterator_cls:
            iterator = rest_client.fetch_bans(9000, newest_first=True, start_at=start_at)

        iterator_cls.assert_called_once_with(
            rest_client._request, 9000, newest_first=True, first_id="950000286338908160"
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_bans_when_start_at_undefined(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildBanIterator") as iterator_cls:
            iterator = rest_client.fetch_bans(8844)

        iterator_cls.assert_called_once_with(
            rest_client._request,
            8844,
            newest_first=False,
            first_id=str(snowflakes.Snowflake.min()),
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_bans_when_start_at_undefined_and_newest_first(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "GuildBanIterator") as iterator_cls:
            iterator = rest_client.fetch_bans(3848, newest_first=True)

        iterator_cls.assert_called_once_with(
            rest_client._request,
            3848,
            newest_first=True,
            first_id=str(snowflakes.Snowflake.max()),
        )
        assert iterator is iterator_cls.return_value

    def test_build_message_action_row(self, rest_client):
        with mock.patch.object(special_endpoints, "MessageActionRowBuilder") as action_row_builder:
            assert rest_client.build_message_action_row() is action_row_builder.return_value

        action_row_builder.assert_called_once_with()

    def test_build_modal_action_row(self, rest_client):
        with mock.patch.object(special_endpoints, "ModalActionRowBuilder") as action_row_builder:
            assert rest_client.build_modal_action_row() is action_row_builder.return_value

        action_row_builder.assert_called_once_with()

    def test__build_message_payload_with_undefined_args(self, rest_client):
        with mock.patch.object(
            mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1}
        ) as generate_allowed_mentions:
            body, form = rest_client._build_message_payload()

        assert body == {"allowed_mentions": {"allowed_mentions": 1}}
        assert form is None

        generate_allowed_mentions.assert_called_once_with(serde.UNSET, serde.UNSET, serde.UNSET, serde.UNSET)

    @pytest.mark.parametrize("args", [("embeds", "components", "attachments"), ("embed", "component", "attachment")])
    def test__build_message_payload_with_None_args(self, rest_client, args):
        kwargs = {}
        for arg in args:
            kwargs[arg] = None

        with mock.patch.object(
            mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1}
        ) as generate_allowed_mentions:
            body, form = rest_client._build_message_payload(**kwargs)

        assert body == {"embeds": [], "components": [], "attachments": [], "allowed_mentions": {"allowed_mentions": 1}}
        assert form is None

        generate_allowed_mentions.assert_called_once_with(serde.UNSET, serde.UNSET, serde.UNSET, serde.UNSET)

    def test__build_message_payload_with_edit_and_all_mentions_undefined(self, rest_client):
        with mock.patch.object(mentions, "generate_allowed_mentions") as generate_allowed_mentions:
            body, form = rest_client._build_message_payload(edit=True)

        assert body == {"allowed_mentions": generate_allowed_mentions.return_value}
        assert form is None

        generate_allowed_mentions.assert_called_once_with(serde.UNSET, serde.UNSET, serde.UNSET, serde.UNSET)

    def test__build_message_payload_embed_content_syntactic_sugar(self, rest_client, serde_spy):
        embed = mock.Mock(embeds.Embed)

        stack = contextlib.ExitStack()
        generate_allowed_mentions = stack.enter_context(
            mock.patch.object(mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1})
        )
        serde_spy.serialize_embed.return_value = ({"embed": 1}, [])

        with stack:
            body, form = rest_client._build_message_payload(content=embed)

        # Returned
        assert body == {"embeds": [{"embed": 1}], "allowed_mentions": {"allowed_mentions": 1}}
        assert form is None

        # Embeds
        serde_spy.serialize_embed.assert_called_once_with(embed)

        # Generate allowed mentions
        generate_allowed_mentions.assert_called_once_with(serde.UNSET, serde.UNSET, serde.UNSET, serde.UNSET)

    def test__build_message_payload_attachment_content_syntactic_sugar(self, rest_client):
        attachment = mock.Mock(files.Resource)
        resource_attachment = mock.Mock(filename="attachment.png")

        stack = contextlib.ExitStack()
        ensure_resource = stack.enter_context(
            mock.patch.object(files, "ensure_resource", return_value=resource_attachment)
        )
        generate_allowed_mentions = stack.enter_context(
            mock.patch.object(mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1})
        )
        url_encoded_form = stack.enter_context(mock.patch.object(data_binding, "URLEncodedFormBuilder"))

        with stack:
            body, form = rest_client._build_message_payload(content=attachment)

        # Returned
        assert body == {
            "allowed_mentions": {"allowed_mentions": 1},
            "attachments": [{"id": 0, "filename": "attachment.png"}],
        }
        assert form is url_encoded_form.return_value

        # Attachments
        ensure_resource.assert_called_once_with(attachment)

        # Generate allowed mentions
        generate_allowed_mentions.assert_called_once_with(serde.UNSET, serde.UNSET, serde.UNSET, serde.UNSET)

        # Form builder
        url_encoded_form.assert_called_once_with()
        url_encoded_form.return_value.add_resource.assert_called_once_with("files[0]", resource_attachment)

    def test__build_message_payload_with_singular_args(self, rest_client, serde_spy):
        attachment = object()
        resource_attachment1 = mock.Mock(filename="attachment.png")
        resource_attachment2 = mock.Mock(filename="attachment2.png")
        component = mock.Mock(build=mock.Mock(return_value=({"component": 1}, ())))
        embed = object()
        embed_attachment = object()
        mentions_everyone = object()
        mentions_reply = object()
        user_mentions = object()
        role_mentions = object()

        stack = contextlib.ExitStack()
        ensure_resource = stack.enter_context(
            mock.patch.object(files, "ensure_resource", side_effect=[resource_attachment1, resource_attachment2])
        )
        generate_allowed_mentions = stack.enter_context(
            mock.patch.object(mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1})
        )
        url_encoded_form = stack.enter_context(mock.patch.object(data_binding, "URLEncodedFormBuilder"))
        serde_spy.serialize_embed.return_value = ({"embed": 1}, [embed_attachment])

        with stack:
            body, form = rest_client._build_message_payload(
                content=987654321,
                attachment=attachment,
                component=component,
                embed=embed,
                sticker=StubModel(5412123),
                flags=120,
                tts=True,
                mentions_everyone=mentions_everyone,
                mentions_reply=mentions_reply,
                user_mentions=user_mentions,
                role_mentions=role_mentions,
            )

        # Returned
        assert body == {
            "content": "987654321",
            "tts": True,
            "flags": 120,
            "sticker_ids": ["5412123"],
            "embeds": [{"embed": 1}],
            "components": [{"component": 1}],
            "attachments": [{"id": 0, "filename": "attachment.png"}, {"id": 1, "filename": "attachment2.png"}],
            "allowed_mentions": {"allowed_mentions": 1},
        }
        assert form is url_encoded_form.return_value

        # Attachments
        assert ensure_resource.call_count == 2
        ensure_resource.assert_has_calls([mock.call(attachment), mock.call(embed_attachment)])

        # Embeds
        serde_spy.serialize_embed.assert_called_once_with(embed)

        # Components
        component.build.assert_called_once_with()

        # Generate allowed mentions
        generate_allowed_mentions.assert_called_once_with(
            mentions_everyone, mentions_reply, user_mentions, role_mentions
        )

        # Form builder
        url_encoded_form.assert_called_once_with()
        assert url_encoded_form.return_value.add_resource.call_count == 2
        url_encoded_form.return_value.add_resource.assert_has_calls(
            [mock.call("files[0]", resource_attachment1), mock.call("files[1]", resource_attachment2)]
        )

    def test__build_message_payload_with_shared_client_theme(self, rest_client, serde_spy):
        theme = object()
        serde_spy.serialize_shared_client_theme.return_value = {"theme": 1}

        body, form = rest_client._build_message_payload(shared_client_theme=theme)

        assert body["shared_client_theme"] == {"theme": 1}
        assert form is None
        serde_spy.serialize_shared_client_theme.assert_called_once_with(theme)

    def test__build_message_payload_with_plural_args(self, rest_client, serde_spy):
        attachment1 = object()
        attachment2 = mock.Mock(message_models.Attachment, id=123, filename="attachment123.png")
        resource_attachment1 = mock.Mock(filename="attachment.png")
        resource_attachment2 = mock.Mock(filename="attachment2.png")
        resource_attachment3 = mock.Mock(filename="attachment3.png")
        resource_attachment4 = mock.Mock(filename="attachment4.png")
        resource_attachment5 = mock.Mock(filename="attachment5.png")
        resource_attachment6 = mock.Mock(filename="attachment6.png")
        component1 = mock.Mock(build=mock.Mock(return_value=({"component": 1}, ())))
        component2 = mock.Mock(build=mock.Mock(return_value=({"component": 2}, ())))
        embed1 = object()
        embed2 = object()
        embed_attachment1 = object()
        embed_attachment2 = object()
        embed_attachment3 = object()
        embed_attachment4 = object()
        mentions_everyone = object()
        mentions_reply = object()
        user_mentions = object()
        role_mentions = object()

        stack = contextlib.ExitStack()
        ensure_resource = stack.enter_context(
            mock.patch.object(
                files,
                "ensure_resource",
                side_effect=[
                    resource_attachment1,
                    resource_attachment2,
                    resource_attachment3,
                    resource_attachment4,
                    resource_attachment5,
                    resource_attachment6,
                ],
            )
        )
        generate_allowed_mentions = stack.enter_context(
            mock.patch.object(mentions, "generate_allowed_mentions", return_value={"allowed_mentions": 1})
        )
        url_encoded_form = stack.enter_context(mock.patch.object(data_binding, "URLEncodedFormBuilder"))
        serde_spy.serialize_embed.side_effect = [
            ({"embed": 1}, [embed_attachment1, embed_attachment2]),
            ({"embed": 2}, [embed_attachment3, embed_attachment4]),
        ]

        with stack:
            body, form = rest_client._build_message_payload(
                content=987654321,
                attachments=[attachment1, attachment2],
                components=[component1, component2],
                embeds=[embed1, embed2],
                stickers=[54612123, StubModel(123321)],
                flags=120,
                tts=True,
                mentions_everyone=mentions_everyone,
                mentions_reply=mentions_reply,
                user_mentions=user_mentions,
                role_mentions=role_mentions,
            )

        # Returned
        assert body == {
            "content": "987654321",
            "tts": True,
            "flags": 120,
            "embeds": [{"embed": 1}, {"embed": 2}],
            "components": [{"component": 1}, {"component": 2}],
            "sticker_ids": ["54612123", "123321"],
            "attachments": [
                {"id": 0, "filename": "attachment.png"},
                {"id": 1, "filename": "attachment2.png"},
                {"id": 2, "filename": "attachment3.png"},
                {"id": 3, "filename": "attachment4.png"},
                {"id": 4, "filename": "attachment5.png"},
                {"id": 5, "filename": "attachment6.png"},
            ],
            "allowed_mentions": {"allowed_mentions": 1},
        }
        assert form is url_encoded_form.return_value

        # Attachments
        assert ensure_resource.call_count == 6
        ensure_resource.assert_has_calls(
            [
                mock.call(attachment1),
                mock.call(attachment2),
                mock.call(embed_attachment1),
                mock.call(embed_attachment2),
                mock.call(embed_attachment3),
                mock.call(embed_attachment4),
            ]
        )

        # Embeds
        assert serde_spy.serialize_embed.call_count == 2
        serde_spy.serialize_embed.assert_has_calls([mock.call(embed1), mock.call(embed2)])

        # Components
        component1.build.assert_called_once_with()
        component2.build.assert_called_once_with()

        # Generate allowed mentions
        generate_allowed_mentions.assert_called_once_with(
            mentions_everyone, mentions_reply, user_mentions, role_mentions
        )

        # Form builder
        url_encoded_form.assert_called_once_with()
        assert url_encoded_form.return_value.add_resource.call_count == 6
        url_encoded_form.return_value.add_resource.assert_has_calls(
            [
                mock.call("files[0]", resource_attachment1),
                mock.call("files[1]", resource_attachment2),
                mock.call("files[2]", resource_attachment3),
                mock.call("files[3]", resource_attachment4),
                mock.call("files[4]", resource_attachment5),
                mock.call("files[5]", resource_attachment6),
            ]
        )

    def test__build_message_payload_with_edit_and_attachment_object_passed(self, rest_client, serde_spy):
        attachment1 = object()
        attachment2 = mock.Mock(message_models.Attachment, id=123, filename="attachment123.png")
        resource_attachment1 = mock.Mock(filename="attachment.png")
        resource_attachment2 = mock.Mock(filename="attachment2.png")
        resource_attachment3 = mock.Mock(filename="attachment3.png")
        resource_attachment4 = mock.Mock(filename="attachment4.png")
        resource_attachment5 = mock.Mock(filename="attachment5.png")
        component1 = mock.Mock(build=mock.Mock(return_value=({"component": 1}, ())))
        component2 = mock.Mock(build=mock.Mock(return_value=({"component": 2}, ())))
        embed1 = object()
        embed2 = object()
        embed_attachment1 = object()
        embed_attachment2 = object()
        embed_attachment3 = object()
        embed_attachment4 = object()

        stack = contextlib.ExitStack()
        ensure_resource = stack.enter_context(
            mock.patch.object(
                files,
                "ensure_resource",
                side_effect=[
                    resource_attachment1,
                    resource_attachment2,
                    resource_attachment3,
                    resource_attachment4,
                    resource_attachment5,
                ],
            )
        )
        url_encoded_form = stack.enter_context(mock.patch.object(data_binding, "URLEncodedFormBuilder"))
        serde_spy.serialize_embed.side_effect = [
            ({"embed": 1}, [embed_attachment1, embed_attachment2]),
            ({"embed": 2}, [embed_attachment3, embed_attachment4]),
        ]

        with stack:
            body, form = rest_client._build_message_payload(
                content=987654321,
                attachments=[attachment1, attachment2],
                components=[component1, component2],
                embeds=[embed1, embed2],
                flags=120,
                tts=True,
                mentions_everyone=None,
                mentions_reply=None,
                user_mentions=None,
                role_mentions=None,
                include_allowed_mentions=True,
                edit=True,
            )

        # Returned
        assert body == {
            "content": "987654321",
            "tts": True,
            "flags": 120,
            "embeds": [{"embed": 1}, {"embed": 2}],
            "components": [{"component": 1}, {"component": 2}],
            "attachments": [
                {"id": 0, "filename": "attachment.png"},
                {"id": 123, "filename": "attachment123.png"},
                {"id": 1, "filename": "attachment2.png"},
                {"id": 2, "filename": "attachment3.png"},
                {"id": 3, "filename": "attachment4.png"},
                {"id": 4, "filename": "attachment5.png"},
            ],
            "allowed_mentions": {"parse": []},
        }
        assert form is url_encoded_form.return_value

        # Attachments
        assert ensure_resource.call_count == 5
        ensure_resource.assert_has_calls(
            [
                mock.call(attachment1),
                mock.call(embed_attachment1),
                mock.call(embed_attachment2),
                mock.call(embed_attachment3),
                mock.call(embed_attachment4),
            ]
        )

        # Form builder
        url_encoded_form.assert_called_once_with()
        assert url_encoded_form.return_value.add_resource.call_count == 5
        url_encoded_form.return_value.add_resource.assert_has_calls(
            [
                mock.call("files[0]", resource_attachment1),
                mock.call("files[1]", resource_attachment2),
                mock.call("files[2]", resource_attachment3),
                mock.call("files[3]", resource_attachment4),
                mock.call("files[4]", resource_attachment5),
            ]
        )

    def test__build_message_payload_with_duplicated_resources(self, rest_client, serde_spy):
        attachment1 = mock.Mock()
        attachment2 = mock.Mock(message_models.Attachment, id=123, filename="attachment123.png")
        component_attachment = mock.Mock(filename="component.png")
        component_attachment2 = mock.Mock(filename="component2.png")
        component1 = mock.Mock(
            build=mock.Mock(return_value=({"component": 1}, (component_attachment, component_attachment)))
        )
        component2 = mock.Mock(
            build=mock.Mock(return_value=({"component": 2}, (component_attachment2, component_attachment2)))
        )
        embed1 = mock.Mock()
        embed2 = mock.Mock()
        embed_attachment1 = mock.Mock()
        embed_attachment2 = mock.Mock()
        resource_attachment1 = mock.Mock(filename="attachment.png")
        resource_attachment2 = mock.Mock(filename="attachment2.png")
        resource_attachment3 = mock.Mock(filename="attachment3.png")
        resource_attachment4 = mock.Mock(filename="attachment4.png")
        resource_attachment5 = mock.Mock(filename="attachment5.png")
        resource_attachment6 = mock.Mock(filename="attachment6.png")

        serde_spy.serialize_embed.side_effect = [
            ({"embed": 1}, [embed_attachment1, embed_attachment2]),
            ({"embed": 2}, [embed_attachment2, embed_attachment1]),
        ]

        with (
            mock.patch.object(
                files,
                "ensure_resource",
                side_effect=[
                    resource_attachment1,
                    resource_attachment2,
                    resource_attachment3,
                    resource_attachment4,
                    resource_attachment5,
                    resource_attachment6,
                ],
            ) as ensure_resource,
            mock.patch.object(data_binding, "URLEncodedFormBuilder") as url_encoded_form,
        ):
            body, form = rest_client._build_message_payload(
                content=987654321,
                attachments=[attachment1, attachment1, attachment2],
                components=[component1, component2],
                embeds=[embed1, embed2],
                flags=120,
                tts=True,
                mentions_everyone=None,
                mentions_reply=None,
                user_mentions=None,
                role_mentions=None,
                include_allowed_mentions=True,
                edit=True,
            )

        # Returned
        assert body == {
            "content": "987654321",
            "tts": True,
            "flags": 120,
            "embeds": [{"embed": 1}, {"embed": 2}],
            "components": [{"component": 1}, {"component": 2}],
            "attachments": [
                {"id": 0, "filename": "attachment.png"},
                {"id": 1, "filename": "attachment2.png"},
                {"id": 123, "filename": "attachment123.png"},
                {"id": 2, "filename": "attachment3.png"},
                {"id": 3, "filename": "attachment4.png"},
                {"id": 4, "filename": "attachment5.png"},
                {"id": 5, "filename": "attachment6.png"},
            ],
            "allowed_mentions": {"parse": []},
        }
        assert form is url_encoded_form.return_value

        # Attachments
        assert ensure_resource.call_count == 6
        ensure_resource.assert_has_calls(
            [
                mock.call(attachment1),
                mock.call(attachment1),
                mock.call(component_attachment),
                mock.call(component_attachment2),
                mock.call(embed_attachment1),
                mock.call(embed_attachment2),
            ]
        )

        # Form builder
        url_encoded_form.assert_called_once_with()
        assert url_encoded_form.return_value.add_resource.call_count == 6
        url_encoded_form.return_value.add_resource.assert_has_calls(
            [
                mock.call("files[0]", resource_attachment1),
                mock.call("files[1]", resource_attachment2),
                mock.call("files[2]", resource_attachment3),
                mock.call("files[3]", resource_attachment4),
                mock.call("files[4]", resource_attachment5),
                mock.call("files[5]", resource_attachment6),
            ]
        )

    @pytest.mark.parametrize(
        ("singular_arg", "plural_arg"),
        [("attachment", "attachments"), ("component", "components"), ("embed", "embeds"), ("sticker", "stickers")],
    )
    def test__build_message_payload_when_both_single_and_plural_args_passed(
        self, rest_client, singular_arg, plural_arg
    ):
        with pytest.raises(
            ValueError, match=rf"You may only specify one of '{singular_arg}' or '{plural_arg}', not both"
        ):
            rest_client._build_message_payload(**{singular_arg: object(), plural_arg: object()})

    def test_build_voice_message_payload(self, rest_client):
        body, form_builder = rest_client._build_voice_message_payload(
            attachment=mock.Mock(message_models.Attachment, id=123, filename="attachment123.png"),
            waveform="AAAA",
            duration=3,
            flags=120,
            reply=123,
            reply_must_exist=True,
        )
        assert body == {
            "flags": 8312,
            "allowed_mentions": {"parse": []},
            "message_reference": {"message_id": "123", "fail_if_not_exists": True},
            "attachments": [{"duration_secs": 3, "waveform": "AAAA", "id": 0, "filename": "attachment123.png"}],
        }

    def test_build_voice_message_payload_with_mentions_reply(self, rest_client):
        body, form_builder = rest_client._build_voice_message_payload(
            attachment=mock.Mock(message_models.Attachment, id=123, filename="attachment123.png"),
            waveform="AAAA",
            duration=3,
            flags=120,
            mentions_reply=True,
        )
        assert body == {
            "flags": 8312,
            "allowed_mentions": {"parse": [], "replied_user": True},
            "attachments": [{"duration_secs": 3, "waveform": "AAAA", "id": 0, "filename": "attachment123.png"}],
        }

    @pytest.mark.parametrize(
        "type",
        (
            components.ComponentType.ACTION_ROW,
            components.ComponentType.BUTTON,
            components.ComponentType.TEXT_SELECT_MENU,
            components.ComponentType.USER_SELECT_MENU,
            components.ComponentType.ROLE_SELECT_MENU,
            components.ComponentType.MENTIONABLE_SELECT_MENU,
            components.ComponentType.CHANNEL_SELECT_MENU,
        ),
    )
    def test__build_message_payload_with_singular_components_v1(self, rest_client, type):
        component = mock.Mock(type=type, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(component=component)

        assert payload.get("flags") is None

    @pytest.mark.parametrize(
        "type",
        (
            components.ComponentType.SECTION,
            components.ComponentType.TEXT_DISPLAY,
            components.ComponentType.THUMBNAIL,
            components.ComponentType.MEDIA_GALLERY,
            components.ComponentType.FILE,
            components.ComponentType.SEPARATOR,
            components.ComponentType.CONTAINER,
        ),
    )
    def test__build_message_payload_with_singular_components_v2(self, rest_client, type):
        component = mock.Mock(type=type, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(component=component)

        assert payload.get("flags") is message_models.MessageFlag.IS_COMPONENTS_V2

    @pytest.mark.parametrize(
        "type",
        (
            components.ComponentType.ACTION_ROW,
            components.ComponentType.BUTTON,
            components.ComponentType.TEXT_SELECT_MENU,
            components.ComponentType.USER_SELECT_MENU,
            components.ComponentType.ROLE_SELECT_MENU,
            components.ComponentType.MENTIONABLE_SELECT_MENU,
            components.ComponentType.CHANNEL_SELECT_MENU,
        ),
    )
    def test__build_message_payload_with_multiple_components_v1(self, rest_client, type):
        component = mock.Mock(type=type, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(component=component)

        assert payload.get("flags") is None

    @pytest.mark.parametrize(
        "type",
        (
            components.ComponentType.SECTION,
            components.ComponentType.TEXT_DISPLAY,
            components.ComponentType.THUMBNAIL,
            components.ComponentType.MEDIA_GALLERY,
            components.ComponentType.FILE,
            components.ComponentType.SEPARATOR,
            components.ComponentType.CONTAINER,
        ),
    )
    def test__build_message_payload_with_multiple_components_v2(self, rest_client, type):
        component = mock.Mock(type=type, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(components=[component])

        assert payload.get("flags") is message_models.MessageFlag.IS_COMPONENTS_V2

    def test__build_message_payload_with_mixed_components(self, rest_client):
        component_1 = mock.Mock(type=components.ComponentType.ACTION_ROW, build=mock.Mock(return_value=({}, ())))
        component_2 = mock.Mock(type=components.ComponentType.CONTAINER, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(components=[component_1, component_2])

        assert payload.get("flags") is message_models.MessageFlag.IS_COMPONENTS_V2

    def test__build_message_payload_with_components_v2_and_flags(self, rest_client):
        component_1 = mock.Mock(type=components.ComponentType.ACTION_ROW, build=mock.Mock(return_value=({}, ())))
        component_2 = mock.Mock(type=components.ComponentType.CONTAINER, build=mock.Mock(return_value=({}, ())))

        payload, _ = rest_client._build_message_payload(
            components=[component_1, component_2], flags=message_models.MessageFlag.EPHEMERAL
        )

        assert (
            payload.get("flags") is message_models.MessageFlag.IS_COMPONENTS_V2 | message_models.MessageFlag.EPHEMERAL
        )

    def test_fetch_scheduled_event_users(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "ScheduledEventUserIterator") as iterator_cls:
            iterator = rest_client.fetch_scheduled_event_users(
                33432234, 6666655555, newest_first=True, start_at=StubModel(65652342134)
            )

        iterator_cls.assert_called_once_with(
            rest_client._request,
            33432234,
            6666655555,
            first_id="65652342134",
            newest_first=True,
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_scheduled_event_users_when_datetime_for_start_at(self, rest_client: rest.RESTClientImpl):
        start_at = datetime.datetime(2022, 3, 6, 12, 1, 58, 415625, tzinfo=datetime.UTC)
        with mock.patch.object(special_endpoints, "ScheduledEventUserIterator") as iterator_cls:
            iterator = rest_client.fetch_scheduled_event_users(54123, 656324, newest_first=True, start_at=start_at)

        iterator_cls.assert_called_once_with(
            rest_client._request,
            54123,
            656324,
            newest_first=True,
            first_id="950000286338908160",
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_scheduled_event_users_when_start_at_undefined(self, rest_client: rest.RESTClientImpl):
        with mock.patch.object(special_endpoints, "ScheduledEventUserIterator") as iterator_cls:
            iterator = rest_client.fetch_scheduled_event_users(54563245, 123321123)

        iterator_cls.assert_called_once_with(
            rest_client._request,
            54563245,
            123321123,
            newest_first=False,
            first_id=str(snowflakes.Snowflake.min()),
        )
        assert iterator is iterator_cls.return_value

    def test_fetch_scheduled_event_users_when_start_at_undefined_and_newest_first(
        self, rest_client: rest.RESTClientImpl
    ):
        with mock.patch.object(special_endpoints, "ScheduledEventUserIterator") as iterator_cls:
            iterator = rest_client.fetch_scheduled_event_users(6423, 65456234, newest_first=True)

        iterator_cls.assert_called_once_with(
            rest_client._request,
            6423,
            65456234,
            newest_first=True,
            first_id=str(snowflakes.Snowflake.max()),
        )
        assert iterator is iterator_cls.return_value


@pytest.mark.asyncio
@pytest.mark.usefixtures("serde_spy")
class TestRESTClientImplAsync:
    @pytest.fixture
    def exit_exception(self):
        class ExitException(Exception): ...

        return ExitException

    async def test___aenter__and__aexit__(self, rest_client):
        rest_client.close = mock.AsyncMock()
        rest_client.start = mock.Mock()

        async with rest_client as client:
            assert client is rest_client
            rest_client.start.assert_called_once()
            rest_client.close.assert_not_called()

        rest_client.close.assert_awaited_once_with()

    @hikari_test_helpers.timeout()
    async def test_request_errors_if_both_json_and_form_builder_passed(self, rest_client):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        with pytest.raises(ValueError, match="Can only provide one of 'json' or 'form_builder', not both"):
            await rest_client._request(route, json=object(), form_builder=object())

    @hikari_test_helpers.timeout()
    async def test_request_builds_json_when_passed(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = None

        with mock.patch.object(data_binding, "JSONPayload") as json_payload:
            with pytest.raises(exit_exception):
                await rest_client._request(route, json={"some": "data"})

        json_payload.assert_called_once_with({"some": "data"}, dumps=rest_client._dumps)
        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["data"] is json_payload.return_value

    @hikari_test_helpers.timeout()
    async def test_request_when_redirects_are_disabled(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = None
        rest_client._http_settings.max_redirects = None

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["allow_redirects"] is False
        assert isinstance(kwargs["max_redirects"], int)

    @hikari_test_helpers.timeout()
    async def test_request_when_redirects_are_enabled(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = None
        rest_client._http_settings.max_redirects = 5

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["allow_redirects"] is True
        assert kwargs["max_redirects"] == 5

    @hikari_test_helpers.timeout()
    async def test_request_builds_form_when_passed(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = None
        mock_form = mock.AsyncMock()
        mock_stack = mock.AsyncMock()
        mock_stack.__aenter__ = mock_stack

        async def enter_async_context(context_manager):
            return await context_manager.__aenter__()

        mock_stack.enter_async_context.side_effect = enter_async_context

        with mock.patch.object(contextlib, "AsyncExitStack", return_value=mock_stack) as exit_stack:
            with pytest.raises(exit_exception):
                await rest_client._request(route, form_builder=mock_form)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        mock_form.build.assert_awaited_once_with(exit_stack.return_value, executor=rest_client._executor)
        assert kwargs["data"] is mock_form.build.return_value

    @hikari_test_helpers.timeout()
    async def test_request_url_encodes_reason_header(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception

        with pytest.raises(exit_exception):
            await rest_client._request(route, reason="光のenergyが　大地に降りそそぐ")

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._X_AUDIT_LOG_REASON_HEADER] == (
            "%E5%85%89%E3%81%AEenergy%E3%81%8C%E3%80%80%E5%A4%"
            "A7%E5%9C%B0%E3%81%AB%E9%99%8D%E3%82%8A%E3%81%9D%E3%81%9D%E3%81%90"
        )

    @hikari_test_helpers.timeout()
    async def test_request_when__token_is_None(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = None

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert rest._AUTHORIZATION_HEADER not in kwargs["headers"]

    @hikari_test_helpers.timeout()
    async def test_request_when__token_is_not_None(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = "token"

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._AUTHORIZATION_HEADER] == "token"

    async def test_user_clients_get_distinct_bucket_keys(self):
        def _client(token: str):
            return rest.RESTClientImpl(
                cache=None,
                http_settings=mock.Mock(),
                max_rate_limit=float("inf"),
                proxy_settings=mock.Mock(),
                token=token,
                token_type="user",
                rest_url=None,
                executor=None,
            )

        first = _client("first-token")
        second = _client("second-token")

        assert first._bucket_auth_key != second._bucket_auth_key
        first._token_type = applications.TokenType.BOT
        second._token_type = applications.TokenType.BOT
        assert first._bucket_auth_key != second._bucket_auth_key

    async def test_apply_safe_defaults_keeps_explicit_max_rate_limit(self):
        client = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=10.0,
            proxy_settings=mock.Mock(),
            token="token",
            token_type="user",
            rest_url=None,
            executor=None,
        )

        client.apply_safe_defaults()

        assert client._bucket_manager.max_rate_limit == 10.0

    async def test_pace_request_rechecks_after_late_wakeup(self, rest_client, monkeypatch):
        route = routes.Route("GET", "/something").compile()
        rest_client._min_request_interval = 0.05
        rest_client._last_request_at = 100.0
        sleep = mock.AsyncMock()
        loop = mock.Mock(time=mock.Mock(side_effect=[100.0, 100.06]))
        monkeypatch.setattr(asyncio, "sleep", sleep)
        monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)

        await rest_client._pace_request(route)

        sleep.assert_awaited_once()
        assert rest_client._last_request_at == 100.06
        assert rest_client._bucket_manager.acquire_global.await_args_list == [mock.call(route), mock.call(route)]

    async def test_pace_request_without_interval_only_waits_for_pause(self, rest_client):
        route = routes.Route("GET", "/something").compile()
        rest_client._min_request_interval = None

        await rest_client._pace_request(route)

        rest_client._bucket_manager.acquire_global.assert_awaited_once_with(route)
        assert rest_client._last_request_at == 0.0

    async def test_apply_safe_defaults_after_start_keeps_concurrency_disabled(self, rest_client):
        rest_client._max_concurrent_requests = -1
        rest_client._request_semaphore = None

        rest_client.apply_safe_defaults()

        assert rest_client._request_semaphore is None

    async def test_apply_safe_defaults_after_start_creates_semaphore(self, rest_client):
        rest_client._max_concurrent_requests = None
        rest_client._request_semaphore = None

        rest_client.apply_safe_defaults()

        assert isinstance(rest_client._request_semaphore, asyncio.Semaphore)

    async def test_apply_safe_defaults_raises_max_rate_limit_of_existing_buckets(self):
        client = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            proxy_settings=mock.Mock(),
            token="token",
            token_type="user",
            user_safe_defaults=False,
            rest_url=None,
            executor=None,
        )
        client._bucket_manager._gc_task = mock.Mock()
        route = routes.Route("GET", "/something/{channel}").compile(channel=1)
        bucket = client._bucket_manager.acquire_bucket(route, "auth")
        assert isinstance(bucket, buckets.RESTBucket)
        assert bucket._max_rate_limit == 300.0

        client.apply_safe_defaults()

        assert bucket._max_rate_limit == 900.0

    async def test_apply_safe_defaults_leaves_shared_manager_alone(self):
        manager = buckets.RESTBucketManager(300.0)
        client = rest.RESTClientImpl(
            cache=None,
            http_settings=mock.Mock(),
            max_rate_limit=None,
            proxy_settings=mock.Mock(),
            token="token",
            token_type="user",
            rest_url=None,
            executor=None,
            bucket_manager=manager,
            bucket_manager_owner=False,
        )

        client.apply_safe_defaults()

        assert manager.max_rate_limit == 300.0

    async def test_start_creates_semaphore_when_limited(self, rest_client):
        rest_client._close_event = None
        rest_client._max_concurrent_requests = 2
        rest_client._client_session = mock.Mock()
        rest_client._client_session_owner = False
        rest_client._bucket_manager = mock.Mock()
        rest_client._bucket_manager_owner = False

        rest_client.start()

        assert isinstance(rest_client._request_semaphore, asyncio.Semaphore)
        await rest_client.close()

    async def test__request_slot_paces_requests(self, rest_client, monkeypatch):
        rest_client._min_request_interval = 0.05
        rest_client._last_request_at = 100.0
        sleep = mock.AsyncMock()
        loop = mock.Mock(time=mock.Mock(side_effect=[100.0, 100.06]))
        monkeypatch.setattr(asyncio, "sleep", sleep)
        monkeypatch.setattr(asyncio, "get_running_loop", lambda: loop)

        async with rest_client._request_slot(routes.Route("GET", "/something").compile()) as session:
            assert session is rest_client._client_session

        sleep.assert_awaited_once()
        assert sleep.await_args.args[0] == pytest.approx(0.05)
        assert rest_client._last_request_at == 100.06

    async def test__request_slot_raises_when_closed_while_waiting(self, rest_client):
        rest_client._request_semaphore = semaphore = asyncio.Semaphore(1)
        await semaphore.acquire()

        async def enter() -> None:
            async with rest_client._request_slot(routes.Route("GET", "/something").compile()):
                pytest.fail("entered the slot of a closed client")

        waiting = asyncio.create_task(enter())
        await asyncio.sleep(0)
        rest_client._close_event = None
        rest_client._client_session = None
        semaphore.release()

        with pytest.raises(errors.ComponentStateConflictError):
            await waiting
        assert not semaphore.locked()

    async def test__request_slot_limits_concurrency(self, rest_client):
        rest_client._request_semaphore = asyncio.Semaphore(1)
        active = 0
        peak = 0

        async def worker() -> None:
            nonlocal active, peak
            async with rest_client._request_slot(routes.Route("GET", "/something").compile()):
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0.01)
                active -= 1

        await asyncio.gather(worker(), worker(), worker())

        assert peak == 1

    async def test_update_token_updates_internal_headers(self, rest_client):
        rest_client._token_type = applications.TokenType.BOT
        rest_client.set_token("fresh")
        assert rest_client._token == "Bot fresh"

        rest_client._token_type = applications.TokenType.USER
        rest_client.set_token("fresh")
        assert rest_client._token == "fresh"

    @hikari_test_helpers.timeout()
    async def test_request_retries_after_rate_limit(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.NO_CONTENT
            reason = "no content"
            content_type = "application/json"
            headers: dict[str, str] = {}
            real_url = "https://some.url"

            async def read(self) -> bytes:
                return b""

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(side_effect=[0.0, None])
        rest_client._max_retries = 2

        assert await rest_client._request(route) is None
        assert rest_client._parse_ratelimits.await_count == 2

    @hikari_test_helpers.timeout()
    async def test_request_raises_after_too_many_rate_limits(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            reason = "too many requests"
            content_type = "application/json"
            headers: dict[str, str] = {}
            real_url = "https://some.url"

            async def read(self) -> bytes:
                return b"{}"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=0.0)
        rest_client._max_retries = 1

        with pytest.raises(errors.HTTPResponseError):
            await rest_client._request(route)

    @pytest.mark.parametrize("semaphore", [None, 1])
    async def test_request_does_not_resubmit_after_body_timeout(self, rest_client, semaphore):
        class StubResponse:
            status = http.HTTPStatus.OK
            reason = "ok"
            content_type = "application/json"
            headers: dict[str, str] = {}
            real_url = "https://some.url"

            async def read(self) -> bytes:
                raise TimeoutError

        route = routes.Route("POST", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)
        rest_client._max_retries = 2
        rest_client._request_semaphore = None if semaphore is None else asyncio.Semaphore(semaphore)

        with pytest.raises(TimeoutError):
            await rest_client._request(route)

        assert rest_client._client_session.request.call_count == 1

    @hikari_test_helpers.timeout()
    async def test_request_counts_rate_limit_and_server_error_retries_separately(self, rest_client):
        class StubResponse:
            reason = "reason"
            content_type = "application/json"
            headers: dict[str, str] = {}
            real_url = "https://some.url"

            def __init__(self, status: int) -> None:
                self.status = status

            async def read(self) -> bytes:
                return b'{"ok": true}'

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = [StubResponse(status) for status in (500, 500, 429, 429, 200)]
        rest_client._parse_ratelimits = mock.AsyncMock(side_effect=[None, None, 0.0, 0.0, None])
        rest_client._max_retries = 2

        with mock.patch.object(asyncio, "sleep"):
            assert await rest_client._request(route) == {"ok": True}

        assert rest_client._client_session.request.call_count == 5

    @hikari_test_helpers.timeout()
    async def test_request_reads_client_token_at_dispatch(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._token_type = applications.TokenType.BOT
        rest_client.set_token("old")
        rest_client._client_session.request.side_effect = exit_exception

        async def rotate(*args: object) -> None:
            rest_client.set_token("new")

        rest_client._bucket_manager.acquire_global.side_effect = rotate

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._AUTHORIZATION_HEADER] == "Bot new"

    @hikari_test_helpers.timeout()
    async def test_request_keeps_bucket_key_across_token_rotation(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token_type = applications.TokenType.BOT
        rest_client._bucket_auth_key = "token:original"

        for token in ("first", "second"):
            rest_client.set_token(token)
            with pytest.raises(exit_exception):
                await rest_client._request(route)

        assert rest_client._bucket_manager.acquire_bucket.call_args_list == [mock.call(route, "token:original")] * 2

    @hikari_test_helpers.timeout()
    async def test_request_when_user_token_sets_browser_headers(
        self, rest_client, exit_exception, monkeypatch, tmp_path
    ):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = "token"
        rest_client._token_type = applications.TokenType.USER
        monkeypatch.setenv("CORD_MCP_CLIENT_PROPERTIES_OFFLINE", "1")
        monkeypatch.setattr(rest.client_properties_impl, "_cached", None)
        monkeypatch.setattr(rest.client_properties_impl, "_data_dir", tmp_path)

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert "Chrome/" in kwargs["headers"][rest._USER_AGENT_HEADER]
        assert kwargs["headers"]["X-Super-Properties"]
        assert kwargs["headers"]["X-Discord-Locale"] == "en-US"
        assert kwargs["headers"]["X-Installation-ID"]
        assert kwargs["headers"]["Sec-CH-UA"].startswith('"Chromium"')
        assert kwargs["headers"]["Sec-CH-UA-Platform"] == '"Windows"'

    @hikari_test_helpers.timeout()
    async def test_request_sends_bot_prefix_for_bot_tokens(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token_type = applications.TokenType.BOT
        rest_client.set_token("token")

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._AUTHORIZATION_HEADER] == "Bot token"

    @hikari_test_helpers.timeout()
    async def test_request_sends_raw_token_for_user_tokens(self, rest_client, exit_exception, monkeypatch, tmp_path):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token_type = applications.TokenType.USER
        rest_client.set_token("token")
        monkeypatch.setattr(rest.client_properties_impl, "_cached", None)
        monkeypatch.setattr(rest.client_properties_impl, "_data_dir", tmp_path)

        with pytest.raises(exit_exception):
            await rest_client._request(route)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._AUTHORIZATION_HEADER] == "token"

    @hikari_test_helpers.timeout()
    async def test_request_when_no_auth_passed(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = "token"

        with pytest.raises(exit_exception):
            await rest_client._request(route, auth=None)

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert rest._AUTHORIZATION_HEADER not in kwargs["headers"]
        rest_client._bucket_manager.acquire_bucket.assert_called_once_with(route, None)
        rest_client._bucket_manager.acquire_bucket.return_value.assert_used_once()

    @hikari_test_helpers.timeout()
    async def test_request_when_auth_passed(self, rest_client, exit_exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.side_effect = exit_exception
        rest_client._token = "token"

        with pytest.raises(exit_exception):
            await rest_client._request(route, auth="ooga booga")

        _, kwargs = rest_client._client_session.request.call_args_list[0]
        assert kwargs["headers"][rest._AUTHORIZATION_HEADER] == "ooga booga"
        rest_client._bucket_manager.acquire_bucket.assert_called_once_with(route, "ooga booga")
        rest_client._bucket_manager.acquire_bucket.return_value.assert_used_once()

    @hikari_test_helpers.timeout()
    async def test_request_when_response_is_NO_CONTENT(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.NO_CONTENT
            reason = "cause why not"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        assert (await rest_client._request(route)) is None

    @hikari_test_helpers.timeout()
    async def test_request_when_response_is_APPLICATION_JSON(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.OK
            content_type = rest._APPLICATION_JSON
            reason = "cause why not"
            headers = {"HEADER": "value"}

            async def read(self):
                return '{"something": null}'

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        assert (await rest_client._request(route)) == {"something": None}

    @hikari_test_helpers.timeout()
    @pytest.mark.parametrize("content_type", ["text/csv", rest._APPLICATION_JSON])
    async def test_request_when_json_is_not_expected(self, rest_client, content_type):
        class StubResponse:
            status = http.HTTPStatus.OK
            reason = "cause why not"
            headers = {"HEADER": "value"}

            def __init__(self, content_type):
                self.content_type = content_type

            async def read(self):
                return b"user_id\r\n123\r\n"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse(content_type)
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        assert (await rest_client._request(route, expect_json=False)) == b"user_id\r\n123\r\n"

    @hikari_test_helpers.timeout()
    async def test_request_when_response_is_not_JSON(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.IM_USED
            content_type = "text/html"
            reason = "cause why not"
            real_url = "https://some.url"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        with pytest.raises(errors.HTTPError):
            await rest_client._request(route)

    @hikari_test_helpers.timeout()
    async def test_request_when_response_unhandled_status(self, rest_client, exit_exception):
        class StubResponse:
            status = http.HTTPStatus.NOT_IMPLEMENTED
            content_type = "text/html"
            reason = "cause why not"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()

        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        with mock.patch.object(net, "generate_error_response", return_value=exit_exception):
            with pytest.raises(exit_exception):
                await rest_client._request(route)

    @hikari_test_helpers.timeout()
    async def test_request_when_status_in_retry_codes_will_retry_until_exhausted(self, rest_client, exit_exception):
        class StubResponse:
            status = http.HTTPStatus.INTERNAL_SERVER_ERROR

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._max_retries = 3
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        stack = contextlib.ExitStack()
        stack.enter_context(pytest.raises(exit_exception))
        exponential_backoff = stack.enter_context(
            mock.patch.object(
                rate_limits,
                "ExponentialBackOff",
                return_value=mock.Mock(__next__=mock.Mock(side_effect=[1, 2, 3, 4, 5])),
            )
        )
        asyncio_sleep = stack.enter_context(mock.patch.object(asyncio, "sleep"))
        generate_error_response = stack.enter_context(
            mock.patch.object(net, "generate_error_response", return_value=exit_exception)
        )

        with stack:
            await rest_client._request(route)

        assert exponential_backoff.return_value.__next__.call_count == 3
        exponential_backoff.assert_called_once_with(maximum=16)
        asyncio_sleep.assert_has_awaits([mock.call(1), mock.call(2), mock.call(3)])
        generate_error_response.assert_called_once_with(rest_client._client_session.request.return_value)

    @hikari_test_helpers.timeout()
    @pytest.mark.parametrize("exception", [TimeoutError, aiohttp.ClientConnectionError])
    async def test_request_when_connection_error_will_retry_until_exhausted(self, rest_client, exception):
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        mock_session = mock.AsyncMock(request=ClientSessionRequestMock(side_effect=exception))
        rest_client._max_retries = 3
        rest_client._parse_ratelimits = mock.AsyncMock()
        rest_client._client_session = mock_session

        stack = contextlib.ExitStack()
        stack.enter_context(pytest.raises(errors.HTTPError))
        exponential_backoff = stack.enter_context(
            mock.patch.object(
                rate_limits,
                "ExponentialBackOff",
                return_value=mock.Mock(__next__=mock.Mock(side_effect=[1, 2, 3, 4, 5])),
            )
        )
        asyncio_sleep = stack.enter_context(mock.patch.object(asyncio, "sleep"))

        with stack:
            await rest_client._request(route)

        assert exponential_backoff.return_value.__next__.call_count == 3
        exponential_backoff.assert_called_once_with(maximum=16)
        asyncio_sleep.assert_has_awaits([mock.call(1), mock.call(2), mock.call(3)])

    @pytest.mark.parametrize("enabled", [True, False])
    @hikari_test_helpers.timeout()
    async def test_request_logger(self, rest_client, enabled):
        class StubResponse:
            status = http.HTTPStatus.NO_CONTENT
            headers = {}
            reason = "cause why not"

            async def read(self):
                return None

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        rest_client._client_session.request.return_value = StubResponse()
        rest_client._parse_ratelimits = mock.AsyncMock(return_value=None)

        with mock.patch.object(rest, "_LOGGER", new=mock.Mock(isEnabledFor=mock.Mock(return_value=enabled))) as logger:
            await rest_client._request(route)

        if enabled:
            assert logger.log.call_count == 2
        else:
            assert logger.log.call_count == 0

    async def test__parse_ratelimits_when_bucket_provided_updates_rate_limits(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.OK
            headers = {
                rest._X_RATELIMIT_BUCKET_HEADER: "bucket_header",
                rest._X_RATELIMIT_LIMIT_HEADER: "123456789",
                rest._X_RATELIMIT_REMAINING_HEADER: "987654321",
                rest._X_RATELIMIT_RESET_AFTER_HEADER: "12.2",
                rest._X_RATELIMIT_RESET_HEADER: "12123123.2",
            }

        response = StubResponse()
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        assert await rest_client._parse_ratelimits(route, "auth", response) is None

        rest_client._bucket_manager.update_rate_limits.assert_called_once_with(
            compiled_route=route,
            bucket_header="bucket_header",
            authentication="auth",
            remaining_header=987654321,
            limit_header=123456789,
            reset_after=12.2,
            reset_at=12123123.2,
        )

    async def test__parse_ratelimits_marks_a_route_that_unexpectedly_has_a_bucket(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.OK
            headers = {
                rest._X_RATELIMIT_BUCKET_HEADER: "bucket_header",
                rest._X_RATELIMIT_LIMIT_HEADER: "5",
                rest._X_RATELIMIT_REMAINING_HEADER: "4",
                rest._X_RATELIMIT_RESET_AFTER_HEADER: "1",
                rest._X_RATELIMIT_RESET_HEADER: "12123123.2",
            }

        route = routes.Route("GET", "/something/{channel}/somewhere", has_ratelimits=False)

        await rest_client._parse_ratelimits(route.compile(channel=123), "auth", StubResponse())

        assert route.has_ratelimits is True

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            (rest._X_RATELIMIT_REMAINING_HEADER, "0.0"),
            (rest._X_RATELIMIT_LIMIT_HEADER, "five"),
            (rest._X_RATELIMIT_RESET_HEADER, "inf"),
            (rest._X_RATELIMIT_RESET_AFTER_HEADER, "nan"),
            (rest._X_RATELIMIT_RESET_AFTER_HEADER, "-1"),
        ],
    )
    async def test__parse_ratelimits_ignores_malformed_bucket_headers(self, rest_client, name, value):
        class StubResponse:
            status = http.HTTPStatus.OK
            headers = {
                rest._X_RATELIMIT_BUCKET_HEADER: "bucket_header",
                rest._X_RATELIMIT_LIMIT_HEADER: "5",
                rest._X_RATELIMIT_REMAINING_HEADER: "4",
                rest._X_RATELIMIT_RESET_AFTER_HEADER: "1",
                rest._X_RATELIMIT_RESET_HEADER: "12123123.2",
                name: value,
            }

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        assert await rest_client._parse_ratelimits(route, "auth", StubResponse()) is None

        rest_client._bucket_manager.update_rate_limits.assert_not_called()

    async def test__parse_ratelimits_when_not_ratelimited(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.OK
            headers = {}

            json = mock.AsyncMock()

        response = StubResponse()
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        await rest_client._parse_ratelimits(route, "auth", response)

        response.json.assert_not_called()

    async def test__parse_ratelimits_when_ratelimited(self, rest_client, exit_exception):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {}

            async def read(self):
                raise exit_exception

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        with pytest.raises(exit_exception):
            await rest_client._parse_ratelimits(route, "auth", StubResponse())

    async def test__parse_ratelimits_when_unexpected_content_type(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = "text/html"
            headers = {}
            real_url = "https://some.url"

            async def read(self):
                return "this is not json :)"

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        with pytest.raises(errors.HTTPResponseError):
            await rest_client._parse_ratelimits(route, "auth", StubResponse())

        rest_client._bucket_manager.throttle.assert_not_called()

    @pytest.mark.parametrize(
        ("content_type", "body"), [("text/html", "error code: 1015"), (rest._APPLICATION_JSON, '{"message": "no"}')]
    )
    async def test__parse_ratelimits_when_cloudflare_429_pauses_all_requests(self, rest_client, content_type, body):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            headers = {"Retry-After": "7"}
            real_url = "https://some.url"

            def __init__(self) -> None:
                self.content_type = content_type

            async def read(self):
                return body

        rest_client._bucket_manager.max_rate_limit = 300
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        with pytest.raises(errors.HTTPResponseError) as exc_info:
            await rest_client._parse_ratelimits(route, "auth", StubResponse())

        assert exc_info.value.status == http.HTTPStatus.TOO_MANY_REQUESTS
        rest_client._bucket_manager.throttle.assert_called_once_with(7.0)

    @pytest.mark.parametrize("retry_after", ["-3", "0", "soon"])
    async def test__parse_ratelimits_when_cloudflare_429_has_unusable_retry_after(self, rest_client, retry_after):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = "text/html"
            headers = {"Retry-After": retry_after}
            real_url = "https://some.url"

            async def read(self):
                return "error code: 1015"

        rest_client._bucket_manager.max_rate_limit = 300
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        with pytest.raises(errors.HTTPResponseError):
            await rest_client._parse_ratelimits(route, "auth", StubResponse())

        rest_client._bucket_manager.throttle.assert_not_called()

    async def test__parse_ratelimits_when_user_scope_without_bucket_waits_retry_after(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {rest._X_RATELIMIT_SCOPE_HEADER: "user", rest._X_RATELIMIT_REMAINING_HEADER: "0"}
            real_url = "https://some.url"

            async def read(self):
                return '{"retry_after": 1.5, "global": false}'

        rest_client._bucket_manager.max_rate_limit = 300
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        assert await rest_client._parse_ratelimits(route, "auth", StubResponse()) == 1.5

    async def test__parse_ratelimits_when_global_ratelimit(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {}
            real_url = "https://some.url"

            async def read(self):
                return '{"global": true, "retry_after": "2"}'

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        assert (await rest_client._parse_ratelimits(route, "auth", StubResponse())) == 0

        rest_client._bucket_manager.throttle.assert_called_once_with(2.0)

    @pytest.mark.parametrize("remaining", ["0", "-1"])
    async def test__parse_ratelimits_when_remaining_header_under_or_equal_to_0(self, rest_client, remaining):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {
                rest._X_RATELIMIT_SCOPE_HEADER: "user",
                rest._X_RATELIMIT_REMAINING_HEADER: remaining,
                rest._X_RATELIMIT_BUCKET_HEADER: "bucket",
            }
            real_url = "https://some.url"

            async def read(self):
                return '{"retry_after": "2", "global": false}'

        rest_client._bucket_manager.max_rate_limit = 300
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        assert await rest_client._parse_ratelimits(route, "some auth", StubResponse()) == 2.0

    async def test__parse_ratelimits_when_user_scope_bucket_retry_after_is_too_long(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {
                rest._X_RATELIMIT_SCOPE_HEADER: "user",
                rest._X_RATELIMIT_REMAINING_HEADER: "0",
                rest._X_RATELIMIT_BUCKET_HEADER: "bucket",
            }
            real_url = "https://some.url"

            async def read(self):
                return '{"retry_after": 4, "global": false}'

        rest_client._bucket_manager.max_rate_limit = 3
        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)

        with pytest.raises(errors.RateLimitTooLongError) as exc_info:
            await rest_client._parse_ratelimits(route, "some auth", StubResponse())

        assert exc_info.value.retry_after == 4.0

    async def test__parse_ratelimits_when_retry_after_is_not_too_long(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {}
            real_url = "https://some.url"

            async def read(self):
                return '{"retry_after": "0.002"}'

        rest_client._bucket_manager.max_rate_limit = 10

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        assert await rest_client._parse_ratelimits(route, "some auth", StubResponse()) == 0.002

    async def test__parse_ratelimits_when_retry_after_is_too_long(self, rest_client):
        class StubResponse:
            status = http.HTTPStatus.TOO_MANY_REQUESTS
            content_type = rest._APPLICATION_JSON
            headers = {}
            real_url = "https://some.url"

            async def read(self):
                return '{"retry_after": "4"}'

        rest_client._bucket_manager.max_rate_limit = 3

        route = routes.Route("GET", "/something/{channel}/somewhere").compile(channel=123)
        with pytest.raises(errors.RateLimitTooLongError):
            await rest_client._parse_ratelimits(route, "auth", StubResponse())

    #############
    # Endpoints #
    #############

    async def test_fetch_channel(self, rest_client, serde_spy):
        expected_route = routes.GET_CHANNEL.compile(channel=123)
        mock_object = mock.Mock()
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "NO"})

        assert await rest_client.fetch_channel(StubModel(123)) == mock_object
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)

    async def test_fetch_channel_member_permissions(self, rest_client):
        expected_route = routes.GET_CHANNEL_MEMBER_PERMISSIONS.compile(channel=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "2048"})

        result = await rest_client.fetch_channel_member_permissions(StubModel(123), StubModel(456))

        assert result == permissions.Permissions.SEND_MESSAGES
        rest_client._request.assert_awaited_once_with(expected_route, query={})

    async def test_fetch_channel_member_permissions_with_implicit(self, rest_client):
        expected_route = routes.GET_CHANNEL_MEMBER_PERMISSIONS.compile(channel=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "2048"})

        result = await rest_client.fetch_channel_member_permissions(StubModel(123), StubModel(456), implicit=False)

        assert result == permissions.Permissions.SEND_MESSAGES
        rest_client._request.assert_awaited_once_with(expected_route, query={"implicit": "false"})

    async def test_fetch_channel_role_permissions(self, rest_client):
        expected_route = routes.GET_CHANNEL_ROLE_PERMISSIONS.compile(channel=123, role=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "2048"})

        result = await rest_client.fetch_channel_role_permissions(StubModel(123), StubModel(456))

        assert result == permissions.Permissions.SEND_MESSAGES
        rest_client._request.assert_awaited_once_with(expected_route, query={})

    async def test_fetch_channel_role_permissions_with_implicit(self, rest_client):
        expected_route = routes.GET_CHANNEL_ROLE_PERMISSIONS.compile(channel=123, role=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "2048"})

        result = await rest_client.fetch_channel_role_permissions(StubModel(123), StubModel(456), implicit=True)

        assert result == permissions.Permissions.SEND_MESSAGES
        rest_client._request.assert_awaited_once_with(expected_route, query={"implicit": "true"})

    async def test_fetch_channel_with_dm_channel_when_cacheful(self, rest_client, mock_cache, serde_spy):
        expected_route = routes.GET_CHANNEL.compile(channel=123)
        mock_object = mock.Mock(spec=channels.DMChannel, type=channels.ChannelType.DM)
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "NO"})

        assert await rest_client.fetch_channel(StubModel(123)) == mock_object
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)
        mock_cache.set_dm_channel_id.assert_called_once_with(mock_object.recipient.id, mock_object.id)

    async def test_fetch_channel_with_dm_channel_when_cacheless(self, rest_client, mock_cache, serde_spy):
        expected_route = routes.GET_CHANNEL.compile(channel=123)
        mock_object = mock.Mock(spec=channels.DMChannel, type=channels.ChannelType.DM)
        rest_client._cache = None
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "NO"})

        assert await rest_client.fetch_channel(StubModel(123)) == mock_object
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)
        mock_cache.set_dm_channel_id.assert_not_called()

    @pytest.mark.parametrize(
        ("emoji", "expected_emoji_id", "expected_emoji_name"),
        [(123, 123, None), ("emoji", None, "emoji"), (None, None, None)],
    )
    @pytest.mark.parametrize(
        ("auto_archive_duration", "default_auto_archive_duration"),
        [(12322, 445123), (datetime.timedelta(minutes=12322), datetime.timedelta(minutes=445123)), (12322.0, 445123.1)],
    )
    async def test_edit_channel(
        self,
        rest_client,
        auto_archive_duration,
        default_auto_archive_duration,
        emoji,
        expected_emoji_id,
        expected_emoji_name,
        serde_spy,
    ):
        expected_route = routes.PATCH_CHANNEL.compile(channel=123)
        mock_object = mock.Mock()
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "GO"})
        serde_spy.serialize_permission_overwrite = mock.Mock(
            return_value={"type": "member", "allow": 1024, "deny": 8192, "id": "1235431"}
        )
        serde_spy.serialize_forum_tag = mock.Mock(
            return_value={"id": 0, "name": "testing", "moderated": True, "emoji_id": None, "emoji_name": None}
        )
        expected_json = {
            "name": "new name",
            "position": 1,
            "rtc_region": "ostrich-city",
            "topic": "new topic",
            "nsfw": True,
            "bitrate": 10,
            "video_quality_mode": 2,
            "user_limit": 100,
            "rate_limit_per_user": 30,
            "parent_id": "1234",
            "permission_overwrites": [{"type": "member", "allow": 1024, "deny": 8192, "id": "1235431"}],
            "default_auto_archive_duration": 445123,
            "default_thread_rate_limit_per_user": 40,
            "default_forum_layout": 1,
            "default_sort_order": 0,
            "default_reaction_emoji": {"emoji_id": expected_emoji_id, "emoji_name": expected_emoji_name},
            "available_tags": [{"id": 0, "name": "testing", "moderated": True, "emoji_id": None, "emoji_name": None}],
            "archived": True,
            "locked": False,
            "invitable": True,
            "auto_archive_duration": 12322,
            "flags": 12,
            "applied_tags": ["0"],
        }

        result = await rest_client.edit_channel(
            StubModel(123),
            name="new name",
            position=1,
            topic="new topic",
            nsfw=True,
            bitrate=10,
            video_quality_mode=channels.VideoQualityMode.FULL,
            user_limit=100,
            rate_limit_per_user=30,
            permission_overwrites=[
                channels.PermissionOverwrite(
                    type=channels.PermissionOverwriteType.MEMBER,
                    allow=permissions.Permissions.VIEW_CHANNEL,
                    deny=permissions.Permissions.MANAGE_MESSAGES,
                    id=1235431,
                )
            ],
            parent_category=StubModel(1234),
            region="ostrich-city",
            reason="some reason :)",
            default_auto_archive_duration=default_auto_archive_duration,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[channels.ForumTag(name="testing", moderated=True)],
            default_reaction_emoji=emoji,
            archived=True,
            locked=False,
            invitable=True,
            auto_archive_duration=auto_archive_duration,
            flags=12,
            applied_tags=[StubModel(0)],
        )

        assert result == mock_object
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="some reason :)")
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)

    async def test_edit_channel_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_CHANNEL.compile(channel=123)
        mock_object = mock.Mock()
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "no"})

        assert await rest_client.edit_channel(StubModel(123)) == mock_object
        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)

    async def test_edit_channel_with_icon(self, rest_client, file_resource_patch, serde_spy):
        expected_route = routes.PATCH_CHANNEL.compile(channel=123)
        mock_object = mock.Mock()
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "yes"})

        assert await rest_client.edit_channel(StubModel(123), icon="somefile.png") == mock_object

        rest_client._request.assert_awaited_once_with(expected_route, json={"icon": "some data"}, reason=serde.UNSET)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)

    async def test_edit_channel_with_null_icon(self, rest_client, serde_spy):
        expected_route = routes.PATCH_CHANNEL.compile(channel=123)
        mock_object = mock.Mock()
        serde_spy.deserialize_channel = mock.Mock(return_value=mock_object)
        rest_client._request = mock.AsyncMock(return_value={"payload": "yes"})

        assert await rest_client.edit_channel(StubModel(123), icon=None) == mock_object

        rest_client._request.assert_awaited_once_with(expected_route, json={"icon": None}, reason=serde.UNSET)
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)

    async def test_set_voice_channel_status(self, rest_client):
        expected_route = routes.PUT_CHANNEL_VOICE_STATUS.compile(channel=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.set_voice_channel_status(StubModel(123), "very cool status", reason="because")

        rest_client._request.assert_awaited_once_with(
            expected_route, json={"status": "very cool status"}, reason="because"
        )

    async def test_set_voice_channel_status_with_null_status(self, rest_client):
        expected_route = routes.PUT_CHANNEL_VOICE_STATUS.compile(channel=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.set_voice_channel_status(StubModel(123), None)

        rest_client._request.assert_awaited_once_with(expected_route, json={"status": None}, reason=serde.UNSET)

    async def test_delete_channel(self, rest_client, serde_spy):
        expected_route = routes.DELETE_CHANNEL.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "NNNNN"})

        result = await rest_client.delete_channel(StubModel(123), reason="some reason :)")

        assert result is serde_spy.deserialize_channel.return_value
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, reason="some reason :)")

    async def test_delete_channel_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.DELETE_CHANNEL.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "NNNNN"})

        result = await rest_client.delete_channel(StubModel(123))

        assert result is serde_spy.deserialize_channel.return_value
        serde_spy.deserialize_channel.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, reason=serde.UNSET)

    async def test_edit_my_voice_state_when_requesting_to_speak(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_MY_GUILD_VOICE_STATE.compile(guild=5421)
        mock_datetime = mock.Mock(isoformat=mock.Mock(return_value="blamblamblam"))

        with mock.patch.object(time, "utc_datetime", return_value=mock_datetime):
            result = await rest_client.edit_my_voice_state(
                StubModel(5421), StubModel(999), suppress=True, request_to_speak=True
            )

            time.utc_datetime.assert_called_once()
            mock_datetime.isoformat.assert_called_once()

        assert result is None
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"channel_id": "999", "suppress": True, "request_to_speak_timestamp": "blamblamblam"}
        )

    async def test_edit_my_voice_state_when_revoking_speak_request(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_MY_GUILD_VOICE_STATE.compile(guild=5421)

        result = await rest_client.edit_my_voice_state(
            StubModel(5421), StubModel(999), suppress=True, request_to_speak=False
        )

        assert result is None
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"channel_id": "999", "suppress": True, "request_to_speak_timestamp": None}
        )

    async def test_fetch_my_voice_state(self, rest_client, serde_spy):
        expected_route = routes.GET_MY_GUILD_VOICE_STATE.compile(guild=5454)

        expected_json = {
            "guild_id": "5454",
            "channel_id": "3940568093485",
            "user_id": "237890809345627",
            "member": {
                "nick": "foobarbaz",
                "roles": ["11111", "22222", "33333", "44444"],
                "joined_at": "2015-04-26T06:26:56.936000+00:00",
                "premium_since": "2019-05-17T06:26:56.936000+00:00",
                "avatar": "estrogen",
                "deaf": False,
                "mute": True,
                "pending": False,
                "communication_disabled_until": "2021-10-18T06:26:56.936000+00:00",
            },
            "session_id": "39405894b9058guhfguh43t9g",
            "deaf": False,
            "mute": True,
            "self_deaf": False,
            "self_mute": True,
            "self_stream": False,
            "self_video": True,
            "suppress": False,
            "request_to_speak_timestamp": "2021-04-17T10:11:19.970105+00:00",
        }

        rest_client._request = mock.AsyncMock(return_value=expected_json)

        await rest_client.fetch_my_voice_state(StubModel(5454))

        serde_spy.deserialize_voice_state.assert_called_once_with(expected_json)
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_voice_state(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_VOICE_STATE.compile(guild=5454, user=1234567890)

        expected_json = {
            "guild_id": "5454",
            "channel_id": "3940568093485",
            "user_id": "1234567890",
            "member": {
                "nick": "foobarbaz",
                "roles": ["11111", "22222", "33333", "44444"],
                "joined_at": "2015-04-26T06:26:56.936000+00:00",
                "premium_since": "2019-05-17T06:26:56.936000+00:00",
                "avatar": "estrogen",
                "deaf": False,
                "mute": True,
                "pending": False,
                "communication_disabled_until": "2021-10-18T06:26:56.936000+00:00",
            },
            "session_id": "39405894b9058guhfguh43t9g",
            "deaf": False,
            "mute": True,
            "self_deaf": False,
            "self_mute": True,
            "self_stream": False,
            "self_video": True,
            "suppress": False,
            "request_to_speak_timestamp": "2021-04-17T10:11:19.970105+00:00",
        }

        rest_client._request = mock.AsyncMock(return_value=expected_json)

        await rest_client.fetch_voice_state(StubModel(5454), StubModel(1234567890))

        serde_spy.deserialize_voice_state.assert_called_once_with(expected_json)
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_edit_my_voice_state_when_providing_datetime_for_request_to_speak(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_MY_GUILD_VOICE_STATE.compile(guild=5421)
        mock_datetime = mock.Mock(spec=datetime.datetime, isoformat=mock.Mock(return_value="blamblamblam2"))

        result = await rest_client.edit_my_voice_state(
            StubModel(5421), StubModel(999), suppress=True, request_to_speak=mock_datetime
        )

        assert result is None
        mock_datetime.isoformat.assert_called_once()
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"channel_id": "999", "suppress": True, "request_to_speak_timestamp": "blamblamblam2"}
        )

    async def test_edit_my_voice_state_without_optional_fields(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_MY_GUILD_VOICE_STATE.compile(guild=5421)

        result = await rest_client.edit_my_voice_state(StubModel(5421), StubModel(999))

        assert result is None
        rest_client._request.assert_awaited_once_with(expected_route, json={"channel_id": "999"})

    async def test_edit_voice_state(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_GUILD_VOICE_STATE.compile(guild=543123, user=32123)

        result = await rest_client.edit_voice_state(StubModel(543123), StubModel(321), StubModel(32123), suppress=True)

        assert result is None
        rest_client._request.assert_awaited_once_with(expected_route, json={"channel_id": "321", "suppress": True})

    async def test_edit_voice_state_without_optional_arguments(self, rest_client):
        rest_client._request = mock.AsyncMock()
        expected_route = routes.PATCH_GUILD_VOICE_STATE.compile(guild=543123, user=32123)

        result = await rest_client.edit_voice_state(StubModel(543123), StubModel(321), StubModel(32123))

        assert result is None
        rest_client._request.assert_awaited_once_with(expected_route, json={"channel_id": "321"})

    async def test_edit_permission_overwrite(self, rest_client):
        target = StubModel(456)
        expected_route = routes.PUT_CHANNEL_PERMISSIONS.compile(channel=123, overwrite=456)
        rest_client._request = mock.AsyncMock()
        expected_json = {"type": 1, "allow": 4, "deny": 1}

        await rest_client.edit_permission_overwrite(
            StubModel(123),
            target,
            target_type=channels.PermissionOverwriteType.MEMBER,
            allow=permissions.Permissions.BAN_MEMBERS,
            deny=permissions.Permissions.CREATE_INSTANT_INVITE,
            reason="cause why not :)",
        )
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="cause why not :)")

    @pytest.mark.parametrize(
        ("target", "expected_type"),
        [
            (mock.Mock(users.UserImpl, id=456), channels.PermissionOverwriteType.MEMBER),
            (mock.Mock(guilds.Role, id=456), channels.PermissionOverwriteType.ROLE),
            (
                mock.Mock(channels.PermissionOverwrite, id=456, type=channels.PermissionOverwriteType.MEMBER),
                channels.PermissionOverwriteType.MEMBER,
            ),
        ],
    )
    async def test_edit_permission_overwrite_when_target_undefined(self, rest_client, target, expected_type):
        expected_route = routes.PUT_CHANNEL_PERMISSIONS.compile(channel=123, overwrite=456)
        rest_client._request = mock.AsyncMock()
        expected_json = {"type": expected_type}

        await rest_client.edit_permission_overwrite(StubModel(123), target)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_edit_permission_overwrite_when_cant_determine_target_type(self, rest_client):
        with pytest.raises(TypeError):
            await rest_client.edit_permission_overwrite(StubModel(123), StubModel(123))

    async def test_delete_permission_overwrite(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_PERMISSIONS.compile(channel=123, overwrite=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_permission_overwrite(StubModel(123), StubModel(456), reason="testing")
        rest_client._request.assert_awaited_once_with(expected_route, reason="testing")

    async def test_fetch_channel_invites(self, rest_client, serde_spy):
        invite1 = StubModel(456)
        invite2 = StubModel(789)
        expected_route = routes.GET_CHANNEL_INVITES.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_invite_with_metadata = mock.Mock(side_effect=[invite1, invite2])

        assert await rest_client.fetch_channel_invites(StubModel(123)) == [invite1, invite2]
        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_invite_with_metadata.call_count == 2
        serde_spy.deserialize_invite_with_metadata.assert_has_calls(
            [mock.call({"id": "456"}), mock.call({"id": "789"})]
        )

    async def test_create_invite(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_INVITES.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"ID": "NOOOOOOOOPOOOOOOOI!"})
        expected_json = {
            "max_age": 60,
            "max_uses": 4,
            "temporary": True,
            "unique": True,
            "target_type": invites.TargetType.STREAM,
            "target_user_id": "456",
            "target_application_id": "789",
            "role_ids": ["135", "246"],
        }

        result = await rest_client.create_invite(
            StubModel(123),
            max_age=datetime.timedelta(minutes=1),
            max_uses=4,
            temporary=True,
            unique=True,
            target_type=invites.TargetType.STREAM,
            target_user=StubModel(456),
            target_application=StubModel(789),
            role_ids=[StubModel(135), StubModel(246)],
            reason="cause why not :)",
        )

        assert result is serde_spy.deserialize_invite_with_metadata.return_value
        serde_spy.deserialize_invite_with_metadata.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="cause why not :)")

    async def test_create_invite_with_target_users(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_INVITES.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"ID": "NOOOOOOOOPOOOOOOOI!"})

        result = await rest_client.create_invite(
            StubModel(123), unique=True, target_users=[StubModel(456), StubModel(789)], reason="cause why not :)"
        )

        assert result is serde_spy.deserialize_invite_with_metadata.return_value
        serde_spy.deserialize_invite_with_metadata.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"unique": True, "target_user_ids": ["456", "789"]}, reason="cause why not :)"
        )

    async def test_create_invite_with_target_users_and_role_ids(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_INVITES.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"ID": "NOOOOOOOOPOOOOOOOI!"})

        result = await rest_client.create_invite(
            StubModel(123),
            unique=True,
            role_ids=[StubModel(135), StubModel(246)],
            target_users=[StubModel(456), StubModel(789)],
            reason="cause why not :)",
        )

        assert result is serde_spy.deserialize_invite_with_metadata.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"unique": True, "role_ids": ["135", "246"], "target_user_ids": ["456", "789"]},
            reason="cause why not :)",
        )

    async def test_pin_message(self, rest_client):
        expected_route = routes.PUT_CHANNEL_PINS.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.pin_message(StubModel(123), StubModel(456))
        rest_client._request.assert_awaited_once_with(expected_route, reason=serde.UNSET)

    async def test_pin_message_with_reason(self, rest_client):
        expected_route = routes.PUT_CHANNEL_PINS.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.pin_message(StubModel(123), StubModel(456), reason="audit pin")
        rest_client._request.assert_awaited_once_with(expected_route, reason="audit pin")

    async def test_unpin_message(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_PIN.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.unpin_message(StubModel(123), StubModel(456))
        rest_client._request.assert_awaited_once_with(expected_route, reason=serde.UNSET)

    async def test_unpin_message_with_reason(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_PIN.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.unpin_message(StubModel(123), StubModel(456), reason="audit unpin")
        rest_client._request.assert_awaited_once_with(expected_route, reason="audit unpin")

    async def test_fetch_message(self, rest_client, serde_spy):
        message_obj = mock.Mock()
        expected_route = routes.GET_CHANNEL_MESSAGE.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_message = mock.Mock(return_value=message_obj)

        assert await rest_client.fetch_message(StubModel(123), StubModel(456)) is message_obj
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_message.assert_called_once_with({"id": "456"})

    async def test_create_message_when_form(self, rest_client: rest.RESTClientImpl, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        poll_obj = object()
        theme_obj = object()
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=123456789)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.create_message(
            StubModel(123456789),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            shared_client_theme=theme_obj,
            sticker=54234,
            stickers=[564123, 431123],
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            nonce="noncing",
            reply=StubModel(987654321),
            reply_must_exist=False,
            flags=54123,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            nonce="noncing",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            shared_client_theme=theme_obj,
            sticker=54234,
            stickers=[564123, 431123],
            tts=True,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=54123,
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json",
            b'{"testing":"ensure_in_test","message_reference":{"message_id":"987654321","fail_if_not_exists":false}}',
            content_type="application/json",
        )
        rest_client._request.assert_awaited_once_with(expected_route, form_builder=mock_form)
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_create_message_when_no_form(self, rest_client, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=123456789)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.create_message(
            StubModel(123456789),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            sticker=543345,
            stickers=[123321, 6572345],
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            nonce="noncing",
            reply=StubModel(987654321),
            reply_must_exist=False,
            flags=6643,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            nonce="noncing",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=serde.UNSET,
            shared_client_theme=serde.UNSET,
            sticker=543345,
            stickers=[123321, 6572345],
            tts=True,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=6643,
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "testing": "ensure_in_test",
                "message_reference": {"message_id": "987654321", "fail_if_not_exists": False},
            },
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_create_voice_message(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=123456789)
        attachment_obj = object()
        reply_obj = StubModel(987654321)
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})
        rest_client._build_voice_message_payload = mock.Mock(return_value=(mock_body, mock_form))

        returned = await rest_client.create_voice_message(
            StubModel(123456789),
            attachment=attachment_obj,
            waveform="AAA",
            duration=3,
            reply=reply_obj,
            mentions_reply=True,
            reply_must_exist=False,
            flags=54123,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_voice_message_payload.assert_called_once_with(
            attachment=attachment_obj,
            mentions_reply=True,
            flags=54123,
            waveform="AAA",
            duration=3,
            reply=reply_obj,
            reply_must_exist=False,
        )

        rest_client._request.assert_awaited_once_with(expected_route, form_builder=mock_form)
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_forward_message_id(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"message_id": 1239})
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=1234)
        m = await rest_client.forward_message(channel_to=1234, message=123, channel_from=12345)
        assert m is serde_spy.deserialize_message.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "message_reference": {
                    "message_id": "123",
                    "channel_id": "12345",
                    "type": message_models.MessageReferenceType.FORWARD,
                }
            },
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 1239})

    async def test_forward_message_with_flags(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"message_id": 1239})
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=1234)
        m = await rest_client.forward_message(
            channel_to=1234, message=123, channel_from=12345, flags=message_models.MessageFlag.SUPPRESS_NOTIFICATIONS
        )
        assert m is serde_spy.deserialize_message.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "message_reference": {
                    "message_id": "123",
                    "channel_id": "12345",
                    "type": message_models.MessageReferenceType.FORWARD,
                },
                "flags": message_models.MessageFlag.SUPPRESS_NOTIFICATIONS,
            },
        )

    async def test_forward_partial_message(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"message_id": 1239})
        expected_route = routes.POST_CHANNEL_MESSAGES.compile(channel=1234)
        m = mock.Mock(
            spec=message_models.PartialMessage,
            id=snowflakes.Snowflake(123),
            channel_id=snowflakes.Snowflake(12345),
            __int__=lambda self: int(self.id),
        )
        res = await rest_client.forward_message(channel_to=1234, message=m, channel_from=69)
        assert res is serde_spy.deserialize_message.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "message_reference": {
                    "message_id": "123",
                    "channel_id": "12345",
                    "type": message_models.MessageReferenceType.FORWARD,
                }
            },
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 1239})

    async def test_forward_fails_with_no_channel(self, rest_client):
        rest_client._request = mock.AsyncMock(return_value={"message_id": 1239})
        with pytest.raises(ValueError) as excinfo:
            await rest_client.forward_message(channel_to=1234, message=123)
        assert "The message's channel of origin was not provided and could not be obtained from the message." in str(
            excinfo.value
        )

    async def test_create_voice_message_no_flags(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})
        returned = await rest_client.create_voice_message(
            StubModel(123456789), attachment=object(), waveform="AAA", duration=3
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._request.assert_awaited_once()

    async def test_crosspost_message(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_CROSSPOST.compile(channel=444432, message=12353234)
        mock_message = object()
        serde_spy.deserialize_message = mock.Mock(return_value=mock_message)
        rest_client._request = mock.AsyncMock(return_value={"id": "93939383883", "content": "foobar"})

        result = await rest_client.crosspost_message(StubModel(444432), StubModel(12353234))

        assert result is mock_message
        serde_spy.deserialize_message.assert_called_once_with({"id": "93939383883", "content": "foobar"})
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_edit_message_when_form(self, rest_client, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_CHANNEL_MESSAGE.compile(channel=123456789, message=987654321)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_message(
            StubModel(123456789),
            StubModel(987654321),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=120,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            flags=120,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            include_allowed_mentions=True,
            edit=True,
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json", b'{"testing":"ensure_in_test"}', content_type="application/json"
        )
        rest_client._request.assert_awaited_once_with(expected_route, form_builder=mock_form)
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_edit_message_when_no_form(self, rest_client, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_CHANNEL_MESSAGE.compile(channel=123456789, message=987654321)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_message(
            StubModel(123456789),
            StubModel(987654321),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=120,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            flags=120,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            include_allowed_mentions=True,
            edit=True,
        )
        rest_client._request.assert_awaited_once_with(expected_route, json={"testing": "ensure_in_test"})
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_follow_channel(self, rest_client, serde_spy):
        expected_route = routes.POST_CHANNEL_FOLLOWERS.compile(channel=3333)
        rest_client._request = mock.AsyncMock(return_value={"channel_id": "929292", "webhook_id": "929383838"})

        result = await rest_client.follow_channel(StubModel(3333), StubModel(606060), reason="get followed")

        assert result is serde_spy.deserialize_channel_follow.return_value
        serde_spy.deserialize_channel_follow.assert_called_once_with(
            {"channel_id": "929292", "webhook_id": "929383838"}
        )
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"webhook_channel_id": "606060"}, reason="get followed"
        )

    async def test_delete_message(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_MESSAGE.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_message(StubModel(123), StubModel(456))
        rest_client._request.assert_awaited_once_with(expected_route, reason=serde.UNSET)

    async def test_delete_message_with_reason(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_MESSAGE.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_message(StubModel(123), StubModel(456), reason="spam")
        rest_client._request.assert_awaited_once_with(expected_route, reason="spam")

    async def test_delete_messages(self, rest_client):
        messages = [StubModel(i) for i in range(200)]
        expected_route = routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=123)
        expected_json1 = {"messages": [str(i) for i in range(100)]}
        expected_json2 = {"messages": [str(i) for i in range(100, 200)]}

        rest_client._request = mock.AsyncMock()

        await rest_client.delete_messages(StubModel(123), *messages, reason="broke laws")

        rest_client._request.assert_has_awaits(
            [
                mock.call(expected_route, json=expected_json1, reason="broke laws"),
                mock.call(expected_route, json=expected_json2, reason="broke laws"),
            ]
        )

    async def test_delete_messages_when_one_message_left_in_chunk_and_delete_message_raises_message_not_found(
        self, rest_client
    ):
        channel = StubModel(123)
        messages = [StubModel(i) for i in range(101)]
        message = messages[-1]
        expected_json = {"messages": [str(i) for i in range(100)]}

        rest_client._request = mock.AsyncMock()
        rest_client.delete_message = mock.AsyncMock(
            side_effect=errors.NotFoundError(url="", headers={}, raw_body="", code=10008)
        )

        await rest_client.delete_messages(channel, *messages, reason="broke laws")

        rest_client._request.assert_awaited_once_with(
            routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel), json=expected_json, reason="broke laws"
        )
        rest_client.delete_message.assert_awaited_once_with(channel, message)

    async def test_delete_messages_when_one_message_left_in_chunk_and_delete_message_raises_channel_not_found(
        self, rest_client
    ):
        channel = StubModel(123)
        messages = [StubModel(i) for i in range(101)]
        message = messages[-1]
        expected_json = {"messages": [str(i) for i in range(100)]}

        rest_client._request = mock.AsyncMock()
        mock_not_found = errors.NotFoundError(url="", headers={}, raw_body="", code=10003)
        rest_client.delete_message = mock.AsyncMock(side_effect=mock_not_found)

        with pytest.raises(errors.BulkDeleteError) as exc_info:
            await rest_client.delete_messages(channel, *messages, reason="broke laws")

        assert exc_info.value.__cause__ is mock_not_found

        rest_client._request.assert_awaited_once_with(
            routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel), json=expected_json, reason="broke laws"
        )
        rest_client.delete_message.assert_awaited_once_with(channel, message)

    async def test_delete_messages_when_one_message_left_in_chunk(self, rest_client):
        channel = StubModel(123)
        messages = [StubModel(i) for i in range(101)]
        message = messages[-1]
        expected_json = {"messages": [str(i) for i in range(100)]}

        rest_client._request = mock.AsyncMock()

        await rest_client.delete_messages(channel, *messages, reason="broke laws")

        rest_client._request.assert_has_awaits(
            [
                mock.call(
                    routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel),
                    json=expected_json,
                    reason="broke laws",
                ),
                mock.call(routes.DELETE_CHANNEL_MESSAGE.compile(channel=channel, message=message), reason=serde.UNSET),
            ]
        )

    async def test_delete_messages_when_exception(self, rest_client):
        channel = StubModel(123)
        messages = [StubModel(i) for i in range(101)]

        rest_client._request = mock.AsyncMock(side_effect=Exception)

        with pytest.raises(errors.BulkDeleteError):
            await rest_client.delete_messages(channel, *messages)

    async def test_delete_messages_with_iterable(self, rest_client):
        channel = StubModel(54123)
        messages = (StubModel(i) for i in range(101))

        rest_client._request = mock.AsyncMock()

        await rest_client.delete_messages(channel, messages, StubModel(444), StubModel(6523), reason="broke laws")

        rest_client._request.assert_has_awaits(
            [
                mock.call(
                    routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel),
                    json={"messages": [str(i) for i in range(100)]},
                    reason="broke laws",
                ),
                mock.call(
                    routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel),
                    json={"messages": ["100", "444", "6523"]},
                    reason="broke laws",
                ),
            ]
        )

    async def test_delete_messages_with_async_iterable(self, rest_client):
        channel = StubModel(54123)
        iterator = iterators.FlatLazyIterator(StubModel(i) for i in range(103))

        rest_client._request = mock.AsyncMock()

        await rest_client.delete_messages(channel, iterator, reason="broke laws")

        rest_client._request.assert_has_awaits(
            [
                mock.call(
                    routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel),
                    json={"messages": [str(i) for i in range(100)]},
                    reason="broke laws",
                ),
                mock.call(
                    routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel),
                    json={"messages": ["100", "101", "102"]},
                    reason="broke laws",
                ),
            ]
        )

    async def test_delete_messages_with_async_iterable_and_args(self, rest_client):
        with pytest.raises(TypeError, match=re.escape("Cannot use *args with an async iterable.")):
            await rest_client.delete_messages(54123, iterators.FlatLazyIterator(()), 1, 2)

    async def test_add_reaction(self, rest_client):
        expected_route = routes.PUT_MY_REACTION.compile(emoji="rooYay:123", channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
            await rest_client.add_reaction(StubModel(123), StubModel(456), "<:rooYay:123>")

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_delete_my_reaction(self, rest_client):
        expected_route = routes.DELETE_MY_REACTION.compile(emoji="rooYay:123", channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
            await rest_client.delete_my_reaction(StubModel(123), StubModel(456), "<:rooYay:123>")

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_delete_all_reactions_for_emoji(self, rest_client):
        expected_route = routes.DELETE_REACTION_EMOJI.compile(emoji="rooYay:123", channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
            await rest_client.delete_all_reactions_for_emoji(StubModel(123), StubModel(456), "<:rooYay:123>")

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_delete_reaction(self, rest_client):
        expected_route = routes.DELETE_REACTION_USER.compile(emoji="rooYay:123", channel=123, message=456, user=789)
        rest_client._request = mock.AsyncMock()

        with mock.patch.object(rest, "_transform_emoji_to_url_format", return_value="rooYay:123"):
            await rest_client.delete_reaction(StubModel(123), StubModel(456), StubModel(789), "<:rooYay:123>")

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_delete_all_reactions(self, rest_client):
        expected_route = routes.DELETE_ALL_REACTIONS.compile(channel=123, message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_all_reactions(StubModel(123), StubModel(456))
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_create_webhook(self, rest_client, file_resource_patch, serde_spy):
        webhook = StubModel(456)
        expected_route = routes.POST_CHANNEL_WEBHOOKS.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        expected_json = {"name": "test webhook", "avatar": "some data"}
        serde_spy.deserialize_incoming_webhook = mock.Mock(return_value=webhook)

        returned = await rest_client.create_webhook(
            StubModel(123), "test webhook", avatar="someavatar.png", reason="why not"
        )
        assert returned is webhook

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="why not")
        serde_spy.deserialize_incoming_webhook.assert_called_once_with({"id": "456"})

    async def test_create_webhook_without_optionals(self, rest_client, serde_spy):
        webhook = StubModel(456)
        expected_route = routes.POST_CHANNEL_WEBHOOKS.compile(channel=123)
        expected_json = {"name": "test webhook"}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_incoming_webhook = mock.Mock(return_value=webhook)

        assert await rest_client.create_webhook(StubModel(123), "test webhook") is webhook
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)
        serde_spy.deserialize_incoming_webhook.assert_called_once_with({"id": "456"})

    async def test_fetch_webhook(self, rest_client, serde_spy):
        webhook = StubModel(123)
        expected_route = routes.GET_WEBHOOK_WITH_TOKEN.compile(webhook=123, token="token")
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_webhook = mock.Mock(return_value=webhook)

        assert await rest_client.fetch_webhook(StubModel(123), token="token") is webhook
        rest_client._request.assert_awaited_once_with(expected_route, auth=None)
        serde_spy.deserialize_webhook.assert_called_once_with({"id": "456"})

    async def test_fetch_webhook_without_token(self, rest_client, serde_spy):
        webhook = StubModel(123)
        expected_route = routes.GET_WEBHOOK.compile(webhook=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_webhook = mock.Mock(return_value=webhook)

        assert await rest_client.fetch_webhook(StubModel(123)) is webhook
        rest_client._request.assert_awaited_once_with(expected_route, auth=serde.UNSET)
        serde_spy.deserialize_webhook.assert_called_once_with({"id": "456"})

    async def test_fetch_channel_webhooks(self, rest_client, serde_spy):
        webhook1 = StubModel(456)
        webhook2 = StubModel(789)
        expected_route = routes.GET_CHANNEL_WEBHOOKS.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_webhook = mock.Mock(side_effect=[webhook1, webhook2])

        assert await rest_client.fetch_channel_webhooks(StubModel(123)) == [webhook1, webhook2]
        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_webhook.call_count == 2
        serde_spy.deserialize_webhook.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_channel_webhooks_ignores_unrecognised_webhook_type(self, rest_client, serde_spy):
        webhook1 = StubModel(456)
        expected_route = routes.GET_CHANNEL_WEBHOOKS.compile(channel=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_webhook = mock.Mock(side_effect=[errors.UnrecognisedEntityError("yeet"), webhook1])

        assert await rest_client.fetch_channel_webhooks(StubModel(123)) == [webhook1]
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_webhook.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_guild_webhooks(self, rest_client, serde_spy):
        webhook1 = StubModel(456)
        webhook2 = StubModel(789)
        expected_route = routes.GET_GUILD_WEBHOOKS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_webhook = mock.Mock(side_effect=[webhook1, webhook2])

        assert await rest_client.fetch_guild_webhooks(StubModel(123)) == [webhook1, webhook2]
        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_webhook.call_count == 2
        serde_spy.deserialize_webhook.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_guild_webhooks_ignores_unrecognised_webhook_types(self, rest_client, serde_spy):
        webhook1 = StubModel(456)
        expected_route = routes.GET_GUILD_WEBHOOKS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_webhook = mock.Mock(side_effect=[errors.UnrecognisedEntityError("meow meow"), webhook1])

        assert await rest_client.fetch_guild_webhooks(StubModel(123)) == [webhook1]
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_webhook.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_edit_webhook(self, rest_client, serde_spy):
        webhook = StubModel(456)
        expected_route = routes.PATCH_WEBHOOK_WITH_TOKEN.compile(webhook=123, token="token")
        expected_json = {"name": "some other name", "channel_id": "789", "avatar": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_webhook = mock.Mock(return_value=webhook)

        returned = await rest_client.edit_webhook(
            StubModel(123),
            token="token",
            name="some other name",
            avatar=None,
            channel=StubModel(789),
            reason="some smart reason to do this",
        )
        assert returned is webhook

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="some smart reason to do this", auth=None
        )
        serde_spy.deserialize_webhook.assert_called_once_with({"id": "456"})

    async def test_edit_webhook_without_token(self, rest_client, serde_spy):
        webhook = StubModel(456)
        expected_route = routes.PATCH_WEBHOOK.compile(webhook=123)
        expected_json = {}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_webhook = mock.Mock(return_value=webhook)

        returned = await rest_client.edit_webhook(StubModel(123))
        assert returned is webhook

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason=serde.UNSET, auth=serde.UNSET
        )
        serde_spy.deserialize_webhook.assert_called_once_with({"id": "456"})

    async def test_edit_webhook_when_avatar_is_file(self, rest_client, file_resource_patch, serde_spy):
        webhook = StubModel(456)
        expected_route = routes.PATCH_WEBHOOK.compile(webhook=123)
        expected_json = {"avatar": "some data"}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_webhook = mock.Mock(return_value=webhook)

        assert await rest_client.edit_webhook(StubModel(123), avatar="someavatar.png") is webhook

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason=serde.UNSET, auth=serde.UNSET
        )
        serde_spy.deserialize_webhook.assert_called_once_with({"id": "456"})

    async def test_delete_webhook(self, rest_client):
        expected_route = routes.DELETE_WEBHOOK_WITH_TOKEN.compile(webhook=123, token="token")
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        await rest_client.delete_webhook(StubModel(123), token="token", reason="testing")
        rest_client._request.assert_awaited_once_with(expected_route, auth=None, reason="testing")

    async def test_delete_webhook_without_token(self, rest_client):
        expected_route = routes.DELETE_WEBHOOK.compile(webhook=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        await rest_client.delete_webhook(StubModel(123))
        rest_client._request.assert_awaited_once_with(expected_route, auth=serde.UNSET, reason=serde.UNSET)

    @pytest.mark.parametrize(
        ("webhook", "avatar_url"),
        [
            (mock.Mock(webhooks.ExecutableWebhook, webhook_id=432), files.URL("https://website.com/davfsa_logo")),
            (432, "https://website.com/davfsa_logo"),
        ],
    )
    async def test_execute_webhook_when_form(self, rest_client, webhook, avatar_url, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        poll_obj = object()
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=432, token="hi, im a token")
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.execute_webhook(
            webhook,
            "hi, im a token",
            username="davfsa",
            avatar_url=avatar_url,
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=120,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            tts=True,
            flags=120,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json",
            b'{"testing":"ensure_in_test","username":"davfsa","avatar_url":"https://website.com/davfsa_logo"}',
            content_type="application/json",
        )
        rest_client._request.assert_awaited_once_with(
            expected_route, form_builder=mock_form, query={"wait": "true", "with_components": "true"}, auth=None
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_execute_webhook_when_form_and_thread(self, rest_client, serde_spy):
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=432, token="hi, im a token")
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.execute_webhook(
            432, "hi, im a token", content="new content", thread=StubModel(1234543123)
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=serde.UNSET,
            attachments=serde.UNSET,
            component=serde.UNSET,
            components=serde.UNSET,
            embed=serde.UNSET,
            embeds=serde.UNSET,
            poll=serde.UNSET,
            tts=serde.UNSET,
            flags=serde.UNSET,
            mentions_everyone=serde.UNSET,
            user_mentions=serde.UNSET,
            role_mentions=serde.UNSET,
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json", b'{"testing":"ensure_in_test"}', content_type="application/json"
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            form_builder=mock_form,
            query={"wait": "true", "with_components": "true", "thread_id": "1234543123"},
            auth=None,
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_execute_webhook_when_no_form(self, rest_client, serde_spy):
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=432, token="hi, im a token")
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.execute_webhook(
            432, "hi, im a token", content="new content", thread=StubModel(2134312123)
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=serde.UNSET,
            attachments=serde.UNSET,
            component=serde.UNSET,
            components=serde.UNSET,
            embed=serde.UNSET,
            embeds=serde.UNSET,
            poll=serde.UNSET,
            tts=serde.UNSET,
            flags=serde.UNSET,
            mentions_everyone=serde.UNSET,
            user_mentions=serde.UNSET,
            role_mentions=serde.UNSET,
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"testing": "ensure_in_test"},
            query={"wait": "true", "with_components": "true", "thread_id": "2134312123"},
            auth=None,
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_execute_webhook_when_thread_and_no_form(self, rest_client, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        poll_obj = object()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=432, token="hi, im a token")
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.execute_webhook(
            432,
            "hi, im a token",
            username="davfsa",
            avatar_url="https://website.com/davfsa_logo",
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=120,
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            tts=True,
            flags=120,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"testing": "ensure_in_test", "username": "davfsa", "avatar_url": "https://website.com/davfsa_logo"},
            query={"wait": "true", "with_components": "true"},
            auth=None,
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_execute_webhook_voice_message(self, rest_client):
        webhook = 432
        token = "some token"
        expected_route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=webhook, token=token)
        attachment_obj = object()
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})
        rest_client._build_voice_message_payload = mock.Mock(return_value=(mock_body, mock_form))

        await rest_client.execute_webhook_voice_message(
            webhook=webhook, token=token, attachment=attachment_obj, waveform="AAA", duration=3
        )

        rest_client._build_voice_message_payload.assert_called_once_with(
            attachment=attachment_obj, waveform="AAA", duration=3, flags=serde.UNSET
        )

        rest_client._request.assert_awaited_once_with(
            expected_route, form_builder=mock_form, query={"wait": "true"}, auth=None
        )

    @pytest.mark.parametrize("webhook", [mock.Mock(webhooks.ExecutableWebhook, webhook_id=432), 432])
    async def test_fetch_webhook_message(self, rest_client, webhook, serde_spy):
        message_obj = object()
        expected_route = routes.GET_WEBHOOK_MESSAGE.compile(webhook=432, token="hi, im a token", message=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_message = mock.Mock(return_value=message_obj)

        assert await rest_client.fetch_webhook_message(webhook, "hi, im a token", StubModel(456)) is message_obj

        rest_client._request.assert_awaited_once_with(expected_route, auth=None, query={})
        serde_spy.deserialize_message.assert_called_once_with({"id": "456"})

    async def test_fetch_webhook_message_when_thread(self, rest_client, serde_spy):
        message_obj = object()
        expected_route = routes.GET_WEBHOOK_MESSAGE.compile(webhook=43234312, token="hi, im a token", message=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_message = mock.Mock(return_value=message_obj)

        result = await rest_client.fetch_webhook_message(
            43234312, "hi, im a token", StubModel(456), thread=StubModel(54123123)
        )

        assert result is message_obj
        rest_client._request.assert_awaited_once_with(expected_route, auth=None, query={"thread_id": "54123123"})
        serde_spy.deserialize_message.assert_called_once_with({"id": "456"})

    @pytest.mark.parametrize("webhook", [mock.Mock(webhooks.ExecutableWebhook, webhook_id=432), 432])
    async def test_edit_webhook_message_when_form(self, rest_client, webhook, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_WEBHOOK_MESSAGE.compile(webhook=432, token="hi, im a token", message=456)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_webhook_message(
            webhook,
            "hi, im a token",
            StubModel(456),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            edit=True,
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json", b'{"testing":"ensure_in_test"}', content_type="application/json"
        )
        rest_client._request.assert_awaited_once_with(
            expected_route, form_builder=mock_form, query={"with_components": "true"}, auth=None
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_edit_webhook_message_when_form_and_thread(self, rest_client, serde_spy):
        mock_form = mock.Mock()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_WEBHOOK_MESSAGE.compile(webhook=12354123, token="hi, im a token", message=456)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_webhook_message(
            12354123, "hi, im a token", StubModel(456), content="new content", thread=StubModel(123543123)
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=serde.UNSET,
            attachments=serde.UNSET,
            component=serde.UNSET,
            components=serde.UNSET,
            embed=serde.UNSET,
            embeds=serde.UNSET,
            mentions_everyone=serde.UNSET,
            user_mentions=serde.UNSET,
            role_mentions=serde.UNSET,
            edit=True,
        )
        mock_form.add_field.assert_called_once_with(
            "payload_json", b'{"testing":"ensure_in_test"}', content_type="application/json"
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            form_builder=mock_form,
            query={"with_components": "true", "thread_id": "123543123"},
            auth=None,
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_edit_webhook_message_when_no_form(self, rest_client: rest_api.RESTClient, serde_spy):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_WEBHOOK_MESSAGE.compile(webhook=432, token="hi, im a token", message=456)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_webhook_message(
            432,
            "hi, im a token",
            StubModel(456),
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            edit=True,
        )
        rest_client._request.assert_awaited_once_with(
            expected_route, json={"testing": "ensure_in_test"}, query={"with_components": "true"}, auth=None
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    async def test_edit_webhook_message_when_thread_and_no_form(self, rest_client: rest_api.RESTClient, serde_spy):
        mock_body = data_binding.JSONObjectBuilder()
        mock_body.put("testing", "ensure_in_test")
        expected_route = routes.PATCH_WEBHOOK_MESSAGE.compile(webhook=432, token="hi, im a token", message=456)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"message_id": 123})

        returned = await rest_client.edit_webhook_message(
            432, "hi, im a token", StubModel(456), content="new content", thread=StubModel(2346523432)
        )
        assert returned is serde_spy.deserialize_message.return_value

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=serde.UNSET,
            attachments=serde.UNSET,
            component=serde.UNSET,
            components=serde.UNSET,
            embed=serde.UNSET,
            embeds=serde.UNSET,
            mentions_everyone=serde.UNSET,
            user_mentions=serde.UNSET,
            role_mentions=serde.UNSET,
            edit=True,
        )
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"testing": "ensure_in_test"},
            query={"with_components": "true", "thread_id": "2346523432"},
            auth=None,
        )
        serde_spy.deserialize_message.assert_called_once_with({"message_id": 123})

    @pytest.mark.parametrize("webhook", [mock.Mock(webhooks.ExecutableWebhook, webhook_id=123), 123])
    async def test_delete_webhook_message(self, rest_client, webhook):
        expected_route = routes.DELETE_WEBHOOK_MESSAGE.compile(webhook=123, token="token", message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_webhook_message(webhook, "token", StubModel(456))

        rest_client._request.assert_awaited_once_with(expected_route, auth=None, query={})

    async def test_delete_webhook_message_when_thread(self, rest_client):
        expected_route = routes.DELETE_WEBHOOK_MESSAGE.compile(webhook=123, token="token", message=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_webhook_message(123, "token", StubModel(456), thread=StubModel(432123))

        rest_client._request.assert_awaited_once_with(expected_route, auth=None, query={"thread_id": "432123"})

    async def test_fetch_gateway_url(self, rest_client):
        expected_route = routes.GET_GATEWAY.compile()
        rest_client._request = mock.AsyncMock(return_value={"url": "wss://some.url"})

        assert await rest_client.fetch_gateway_url() == "wss://some.url"

        rest_client._request.assert_awaited_once_with(expected_route, auth=None)

    async def test_fetch_gateway_bot(self, rest_client, serde_spy):
        bot = StubModel(123)
        expected_route = routes.GET_GATEWAY_BOT.compile()
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_gateway_bot_info = mock.Mock(return_value=bot)

        assert await rest_client.fetch_gateway_bot_info() is bot

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_gateway_bot_info.assert_called_once_with({"id": "123"})

    async def test_fetch_invite(self, rest_client, serde_spy):
        return_invite = StubModel()
        input_invite = StubModel()
        input_invite.code = "Jx4cNGG"
        expected_route = routes.GET_INVITE.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock(return_value={"code": "Jx4cNGG"})
        serde_spy.deserialize_invite = mock.Mock(return_value=return_invite)

        assert await rest_client.fetch_invite(input_invite, with_counts=True) == return_invite
        rest_client._request.assert_awaited_once_with(expected_route, query={"with_counts": "true"})
        serde_spy.deserialize_invite.assert_called_once_with({"code": "Jx4cNGG"})

    async def test_fetch_invite_with_scheduled_event(self, rest_client, serde_spy):
        expected_route = routes.GET_INVITE.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock(return_value={"code": "Jx4cNGG"})

        result = await rest_client.fetch_invite("Jx4cNGG", with_counts=False, scheduled_event=StubModel(9494949))

        assert result is serde_spy.deserialize_invite.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route, query={"with_counts": "false", "guild_scheduled_event_id": "9494949"}
        )

    async def test_delete_invite(self, rest_client, serde_spy):
        input_invite = StubModel()
        input_invite.code = "Jx4cNGG"
        expected_route = routes.DELETE_INVITE.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock(return_value={"ok": "NO"})

        result = await rest_client.delete_invite(input_invite, reason="testing")

        assert result is serde_spy.deserialize_invite.return_value

        serde_spy.deserialize_invite.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, reason="testing")

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_fetch_invite_target_user_ids(self, rest_client, input_invite):
        expected_route = routes.GET_INVITE_TARGET_USERS.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock(return_value=b"user_id\r\n123\r\n456\r\n")

        result = await rest_client.fetch_invite_target_user_ids(input_invite)

        assert result == [123, 456]
        rest_client._request.assert_awaited_once_with(expected_route, expect_json=False)

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_set_invite_target_users(self, rest_client, input_invite):
        expected_route = routes.PUT_INVITE_TARGET_USERS.compile(invite_code="Jx4cNGG")
        mock_resource = mock.Mock()
        mock_url_encoded_form = mock.Mock()
        rest_client._request = mock.AsyncMock()

        with (
            mock.patch.object(data_binding, "URLEncodedFormBuilder", return_value=mock_url_encoded_form),
            mock.patch.object(rest, "_build_target_users_file", return_value=mock_resource) as build_target_users_file,
        ):
            await rest_client.set_invite_target_users(input_invite, [StubModel(123), StubModel(456)])

        build_target_users_file.assert_called_once_with([StubModel(123), StubModel(456)])
        mock_url_encoded_form.add_resource.assert_called_once_with("target_users_file", mock_resource)
        rest_client._request.assert_awaited_once_with(expected_route, form_builder=mock_url_encoded_form)

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_add_invite_target_user(self, rest_client, input_invite):
        expected_route = routes.PUT_INVITE_TARGET_USER.compile(invite_code="Jx4cNGG", user=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.add_invite_target_user(input_invite, StubModel(123))

        rest_client._request.assert_awaited_once_with(expected_route)

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_remove_invite_target_user(self, rest_client, input_invite):
        expected_route = routes.DELETE_INVITE_TARGET_USER.compile(invite_code="Jx4cNGG", user=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.remove_invite_target_user(input_invite, StubModel(123))

        rest_client._request.assert_awaited_once_with(expected_route)

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_bulk_add_invite_target_users(self, rest_client, input_invite):
        expected_route = routes.POST_INVITE_TARGET_USERS_BULK_ADD.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock()

        await rest_client.bulk_add_invite_target_users(input_invite, [StubModel(123), StubModel(456)])

        rest_client._request.assert_awaited_once_with(expected_route, json={"user_ids": ["123", "456"]})

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_bulk_remove_invite_target_users(self, rest_client, input_invite):
        expected_route = routes.POST_INVITE_TARGET_USERS_BULK_DELETE.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock()

        await rest_client.bulk_remove_invite_target_users(input_invite, [StubModel(123), StubModel(456)])

        rest_client._request.assert_awaited_once_with(expected_route, json={"user_ids": ["123", "456"]})

    @pytest.mark.parametrize("input_invite", [mock.Mock(code="Jx4cNGG"), "Jx4cNGG"])
    async def test_fetch_invite_target_users_job(self, rest_client, input_invite, serde_spy):
        expected_route = routes.GET_INVITE_TARGET_USERS_JOB_STATUS.compile(invite_code="Jx4cNGG")
        rest_client._request = mock.AsyncMock(return_value={"status": 1})

        result = await rest_client.fetch_invite_target_users_job(input_invite)

        assert result is serde_spy.deserialize_target_users_job.return_value
        serde_spy.deserialize_target_users_job.assert_called_once_with({"status": 1})
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_my_user(self, rest_client, serde_spy):
        user = StubModel(123)
        expected_route = routes.GET_MY_USER.compile()
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.fetch_my_user() is user

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_edit_my_user(self, rest_client, serde_spy):
        user = StubModel(123)
        expected_route = routes.PATCH_MY_USER.compile()
        expected_json = {"username": "new username"}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.edit_my_user(username="new username") is user

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_edit_my_user_when_avatar_is_None(self, rest_client, serde_spy):
        user = StubModel(123)
        expected_route = routes.PATCH_MY_USER.compile()
        expected_json = {"username": "new username", "avatar": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.edit_my_user(username="new username", avatar=None) is user

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_edit_my_user_when_avatar_is_file(self, rest_client, file_resource_patch, serde_spy):
        user = StubModel(123)
        expected_route = routes.PATCH_MY_USER.compile()
        expected_json = {"username": "new username", "avatar": "some data"}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.edit_my_user(username="new username", avatar="someavatar.png") is user

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_edit_my_user_when_banner_is_None(self, rest_client, serde_spy):
        user = StubModel(123)
        expected_route = routes.PATCH_MY_USER.compile()
        expected_json = {"username": "new username", "banner": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.edit_my_user(username="new username", banner=None) is user

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_edit_my_user_when_banner_is_file(self, rest_client, file_resource_patch, serde_spy):
        user = StubModel(123)
        expected_route = routes.PATCH_MY_USER.compile()
        expected_json = {"username": "new username", "banner": "some data"}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_my_user = mock.Mock(return_value=user)

        assert await rest_client.edit_my_user(username="new username", banner="somebanner.png") is user

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_my_user.assert_called_once_with({"id": "123"})

    async def test_leave_guild(self, rest_client):
        expected_route = routes.DELETE_MY_GUILD.compile(guild=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.leave_guild(StubModel(123))

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_create_dm_channel(self, rest_client, mock_cache, serde_spy):
        dm_channel = StubModel(43234)
        user = StubModel(123)
        expected_route = routes.POST_MY_CHANNELS.compile()
        expected_json = {"recipient_id": "123"}
        rest_client._request = mock.AsyncMock(return_value={"id": "43234"})
        serde_spy.deserialize_dm = mock.Mock(return_value=dm_channel)

        assert await rest_client.create_dm_channel(user) == dm_channel

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_dm.assert_called_once_with({"id": "43234"})
        mock_cache.set_dm_channel_id.assert_called_once_with(user, dm_channel.id)

    async def test_create_dm_channel_when_cacheless(self, rest_client, mock_cache, serde_spy):
        rest_client._cache = None
        dm_channel = StubModel(43234)
        expected_route = routes.POST_MY_CHANNELS.compile()
        expected_json = {"recipient_id": "123"}
        rest_client._request = mock.AsyncMock(return_value={"id": "43234"})
        serde_spy.deserialize_dm = mock.Mock(return_value=dm_channel)

        assert await rest_client.create_dm_channel(StubModel(123)) == dm_channel

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_dm.assert_called_once_with({"id": "43234"})
        mock_cache.set_dm_channel_id.assert_not_called()

    async def test_create_group_dm_channel(self, rest_client, serde_spy):
        group_dm = StubModel(4444)
        expected_route = routes.POST_MY_CHANNELS.compile()
        expected_json = {"access_tokens": ["token1", "token2"], "nicks": {"123": "nick1", "456": "nick2"}}
        rest_client._request = mock.AsyncMock(return_value={"id": "4444"})
        serde_spy.deserialize_group_dm = mock.Mock(return_value=group_dm)

        result = await rest_client.create_group_dm_channel(
            ["token1", "token2"], nicknames={StubModel(123): "nick1", 456: "nick2"}
        )

        assert result == group_dm
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_group_dm.assert_called_once_with({"id": "4444"})

    async def test_create_group_dm_channel_without_nicknames(self, rest_client, serde_spy):
        group_dm = StubModel(4444)
        expected_route = routes.POST_MY_CHANNELS.compile()
        expected_json = {"access_tokens": ["token1"]}
        rest_client._request = mock.AsyncMock(return_value={"id": "4444"})
        serde_spy.deserialize_group_dm = mock.Mock(return_value=group_dm)

        result = await rest_client.create_group_dm_channel(["token1"])

        assert result == group_dm
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_group_dm.assert_called_once_with({"id": "4444"})

    async def test_add_recipient_to_group_dm(self, rest_client):
        expected_route = routes.PUT_CHANNEL_RECIPIENT.compile(channel=45411, user=123)
        expected_json = {"access_token": "token", "nick": "cool nickname"}
        rest_client._request = mock.AsyncMock()

        await rest_client.add_recipient_to_group_dm(
            StubModel(45411), StubModel(123), access_token="token", nickname="cool nickname"
        )

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)

    async def test_add_recipient_to_group_dm_without_nickname(self, rest_client):
        expected_route = routes.PUT_CHANNEL_RECIPIENT.compile(channel=45411, user=123)
        expected_json = {"access_token": "token"}
        rest_client._request = mock.AsyncMock()

        await rest_client.add_recipient_to_group_dm(StubModel(45411), StubModel(123), access_token="token")

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)

    async def test_remove_recipient_from_group_dm(self, rest_client):
        expected_route = routes.DELETE_CHANNEL_RECIPIENT.compile(channel=45411, user=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.remove_recipient_from_group_dm(StubModel(45411), StubModel(123))

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_application(self, rest_client, serde_spy):
        application = StubModel(123)
        expected_route = routes.GET_MY_APPLICATION.compile()
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_application = mock.Mock(return_value=application)

        assert await rest_client.fetch_application() is application

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_application.assert_called_once_with({"id": "123"})

    async def test_edit_application(self, rest_client, file_resource_patch, serde_spy):
        application = StubModel(123)
        expected_route = routes.PATCH_MY_APPLICATION.compile()
        expected_json = {
            "description": "new description",
            "custom_install_url": "https://example.com/install",
            "role_connections_verification_url": "https://example.com/verify",
            "flags": applications.ApplicationFlags.GUILD_MEMBERS_INTENT,
            "interactions_endpoint_url": "https://example.com/interactions",
            "tags": ["shiny", "tags"],
            "event_webhooks_url": "https://example.com/events",
            "event_webhooks_status": applications.ApplicationEventWebhookStatus.ENABLED,
            "event_webhooks_types": ["APPLICATION_AUTHORIZED"],
            "install_params": {"scopes": ["applications.commands", "bot"], "permissions": 8},
            "integration_types_config": {
                "0": {"oauth2_install_params": {"scopes": ["bot"], "permissions": 8}},
                "1": {},
            },
            "icon": "some data",
            "cover_image": "some data",
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_application = mock.Mock(return_value=application)

        result = await rest_client.edit_application(
            description="new description",
            custom_install_url="https://example.com/install",
            role_connections_verification_url="https://example.com/verify",
            install_params=applications.ApplicationInstallParameters(
                scopes=[applications.OAuth2Scope.APPLICATIONS_COMMANDS, applications.OAuth2Scope.BOT],
                permissions=permissions.Permissions.ADMINISTRATOR,
            ),
            integration_types_config={
                applications.ApplicationIntegrationType.GUILD_INSTALL: applications.ApplicationIntegrationConfiguration(
                    oauth2_install_parameters=applications.OAuth2InstallParameters(
                        scopes=[applications.OAuth2Scope.BOT], permissions=permissions.Permissions.ADMINISTRATOR
                    )
                ),
                applications.ApplicationIntegrationType.USER_INSTALL: applications.ApplicationIntegrationConfiguration(
                    oauth2_install_parameters=None
                ),
            },
            flags=applications.ApplicationFlags.GUILD_MEMBERS_INTENT,
            icon="someicon.png",
            cover_image="somecover.png",
            interactions_endpoint_url="https://example.com/interactions",
            tags=["shiny", "tags"],
            event_webhooks_url="https://example.com/events",
            event_webhooks_status=applications.ApplicationEventWebhookStatus.ENABLED,
            event_webhooks_types=[applications.ApplicationEventWebhookType.APPLICATION_AUTHORIZED],
        )

        assert result is application
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_application.assert_called_once_with({"id": "123"})

    async def test_edit_application_when_images_are_None(self, rest_client, serde_spy):
        application = StubModel(123)
        expected_route = routes.PATCH_MY_APPLICATION.compile()
        expected_json = {"icon": None, "cover_image": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_application = mock.Mock(return_value=application)

        assert await rest_client.edit_application(icon=None, cover_image=None) is application

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_application.assert_called_once_with({"id": "123"})

    async def test_edit_application_without_optionals(self, rest_client, serde_spy):
        application = StubModel(123)
        expected_route = routes.PATCH_MY_APPLICATION.compile()
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_application = mock.Mock(return_value=application)

        assert await rest_client.edit_application() is application

        rest_client._request.assert_awaited_once_with(expected_route, json={})
        serde_spy.deserialize_application.assert_called_once_with({"id": "123"})

    async def test_fetch_activity_instance(self, rest_client, serde_spy):
        expected_route = routes.GET_APPLICATION_ACTIVITY_INSTANCE.compile(
            application=123, instance="i-1276580072400224306-gc-912952092627435520-912954213460484116"
        )
        mock_payload = {"instance_id": "i-1276580072400224306-gc-912952092627435520-912954213460484116"}
        rest_client._request = mock.AsyncMock(return_value=mock_payload)

        result = await rest_client.fetch_activity_instance(
            StubModel(123), "i-1276580072400224306-gc-912952092627435520-912954213460484116"
        )

        assert result is serde_spy.deserialize_activity_instance.return_value
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_activity_instance.assert_called_once_with(mock_payload)

    async def test_fetch_voice_regions(self, rest_client, serde_spy):
        voice_region1 = StubModel(123)
        voice_region2 = StubModel(456)
        expected_route = routes.GET_VOICE_REGIONS.compile()
        rest_client._request = mock.AsyncMock(return_value=[{"id": "123"}, {"id": "456"}])
        serde_spy.deserialize_voice_region = mock.Mock(side_effect=[voice_region1, voice_region2])

        assert await rest_client.fetch_voice_regions() == [voice_region1, voice_region2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_voice_region.call_count == 2
        serde_spy.deserialize_voice_region.assert_has_calls([mock.call({"id": "123"}), mock.call({"id": "456"})])

    async def test_fetch_user(self, rest_client, serde_spy):
        user = StubModel(456)
        expected_route = routes.GET_USER.compile(user=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_user = mock.Mock(return_value=user)

        assert await rest_client.fetch_user(StubModel(123)) is user

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_user.assert_called_once_with({"id": "456"})

    async def test_fetch_emoji(self, rest_client, serde_spy):
        emoji = StubModel(456)
        expected_route = routes.GET_GUILD_EMOJI.compile(emoji=456, guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        assert await rest_client.fetch_emoji(StubModel(123), StubModel(456)) is emoji

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_fetch_guild_emojis(self, rest_client, serde_spy):
        emoji1 = StubModel(456)
        emoji2 = StubModel(789)
        expected_route = routes.GET_GUILD_EMOJIS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_known_custom_emoji = mock.Mock(side_effect=[emoji1, emoji2])

        assert await rest_client.fetch_guild_emojis(StubModel(123)) == [emoji1, emoji2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_known_custom_emoji.call_count == 2
        serde_spy.deserialize_known_custom_emoji.assert_has_calls(
            [mock.call({"id": "456", "guild_id": 123}), mock.call({"id": "789", "guild_id": 123})]
        )

    async def test_create_emoji(self, rest_client, file_resource_patch, serde_spy):
        emoji = StubModel(234)
        expected_route = routes.POST_GUILD_EMOJIS.compile(guild=123)
        expected_json = {"name": "rooYay", "image": "some data", "roles": ["456", "789"]}
        rest_client._request = mock.AsyncMock(return_value={"id": "234"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        returned = await rest_client.create_emoji(
            StubModel(123), "rooYay", "rooYay.png", roles=[StubModel(456), StubModel(789)], reason="cause rooYay"
        )
        assert returned is emoji

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="cause rooYay")
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "234", "guild_id": 123})

    async def test_edit_emoji(self, rest_client, serde_spy):
        emoji = StubModel(234)
        expected_route = routes.PATCH_GUILD_EMOJI.compile(guild=123, emoji=456)
        expected_json = {"name": "rooYay2", "roles": ["789", "987"]}
        rest_client._request = mock.AsyncMock(return_value={"id": "234"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        returned = await rest_client.edit_emoji(
            StubModel(123),
            StubModel(456),
            name="rooYay2",
            roles=[StubModel(789), StubModel(987)],
            reason="Because we have got the power",
        )
        assert returned is emoji

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="Because we have got the power"
        )
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "234", "guild_id": 123})

    async def test_delete_emoji(self, rest_client):
        expected_route = routes.DELETE_GUILD_EMOJI.compile(guild=123, emoji=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_emoji(StubModel(123), StubModel(456), reason="testing")

        rest_client._request.assert_awaited_once_with(expected_route, reason="testing")

    async def test_fetch_application_emoji(self, rest_client, serde_spy):
        emoji = StubModel(456)
        expected_route = routes.GET_APPLICATION_EMOJI.compile(emoji=456, application=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        assert await rest_client.fetch_application_emoji(StubModel(123), StubModel(456)) is emoji

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "456"})

    async def test_fetch_application_emojis(self, rest_client, serde_spy):
        emoji1 = StubModel(456)
        emoji2 = StubModel(789)
        expected_route = routes.GET_APPLICATION_EMOJIS.compile(application=123)
        rest_client._request = mock.AsyncMock(return_value={"items": [{"id": "456"}, {"id": "789"}]})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(side_effect=[emoji1, emoji2])

        assert await rest_client.fetch_application_emojis(StubModel(123)) == [emoji1, emoji2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_known_custom_emoji.call_count == 2
        serde_spy.deserialize_known_custom_emoji.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_create_application_emoji(self, rest_client, file_resource_patch, serde_spy):
        emoji = StubModel(234)
        expected_route = routes.POST_APPLICATION_EMOJIS.compile(application=123)
        expected_json = {"name": "rooYay", "image": "some data"}
        rest_client._request = mock.AsyncMock(return_value={"id": "234"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        returned = await rest_client.create_application_emoji(StubModel(123), "rooYay", "rooYay.png")
        assert returned is emoji

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "234"})

    async def test_edit_application_emoji(self, rest_client, serde_spy):
        emoji = StubModel(234)
        expected_route = routes.PATCH_APPLICATION_EMOJI.compile(application=123, emoji=456)
        expected_json = {"name": "rooYay2"}
        rest_client._request = mock.AsyncMock(return_value={"id": "234"})
        serde_spy.deserialize_known_custom_emoji = mock.Mock(return_value=emoji)

        returned = await rest_client.edit_application_emoji(StubModel(123), StubModel(456), name="rooYay2")
        assert returned is emoji

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)
        serde_spy.deserialize_known_custom_emoji.assert_called_once_with({"id": "234"})

    async def test_delete_application_emoji(self, rest_client):
        expected_route = routes.DELETE_APPLICATION_EMOJI.compile(application=123, emoji=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_application_emoji(StubModel(123), StubModel(456))

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_sticker_packs(self, rest_client, serde_spy):
        pack1 = object()
        pack2 = object()
        pack3 = object()
        expected_route = routes.GET_STICKER_PACKS.compile()
        rest_client._request = mock.AsyncMock(
            return_value={"sticker_packs": [{"id": "123"}, {"id": "456"}, {"id": "789"}]}
        )
        serde_spy.deserialize_sticker_pack = mock.Mock(side_effect=[pack1, pack2, pack3])

        assert await rest_client.fetch_available_sticker_packs() == [pack1, pack2, pack3]

        rest_client._request.assert_awaited_once_with(expected_route, auth=None)
        serde_spy.deserialize_sticker_pack.assert_has_calls(
            [mock.call({"id": "123"}), mock.call({"id": "456"}), mock.call({"id": "789"})]
        )

    async def test_fetch_sticker_pack(self, rest_client, serde_spy):
        expected_route = routes.GET_STICKER_PACK.compile(sticker_pack=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_sticker_pack = mock.Mock()

        returned = await rest_client.fetch_sticker_pack(StubModel(123))
        assert returned is serde_spy.deserialize_sticker_pack.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_sticker_pack.assert_called_once_with({"id": "123"})

    async def test_fetch_sticker_when_guild_sticker(self, rest_client, serde_spy):
        expected_route = routes.GET_STICKER.compile(sticker=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "123", "guild_id": "456"})
        serde_spy.deserialize_guild_sticker = mock.Mock()

        returned = await rest_client.fetch_sticker(StubModel(123))
        assert returned is serde_spy.deserialize_guild_sticker.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_sticker.assert_called_once_with({"id": "123", "guild_id": "456"})

    async def test_fetch_sticker_when_standard_sticker(self, rest_client, serde_spy):
        expected_route = routes.GET_STICKER.compile(sticker=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_standard_sticker = mock.Mock()

        returned = await rest_client.fetch_sticker(StubModel(123))
        assert returned is serde_spy.deserialize_standard_sticker.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_standard_sticker.assert_called_once_with({"id": "123"})

    async def test_fetch_guild_stickers(self, rest_client, serde_spy):
        sticker1 = object()
        sticker2 = object()
        sticker3 = object()
        expected_route = routes.GET_GUILD_STICKERS.compile(guild=987)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "123"}, {"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_guild_sticker = mock.Mock(side_effect=[sticker1, sticker2, sticker3])

        assert await rest_client.fetch_guild_stickers(StubModel(987)) == [sticker1, sticker2, sticker3]

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_sticker.assert_has_calls(
            [mock.call({"id": "123"}), mock.call({"id": "456"}), mock.call({"id": "789"})]
        )

    async def test_fetch_guild_sticker(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_STICKER.compile(guild=456, sticker=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})
        serde_spy.deserialize_guild_sticker = mock.Mock()

        returned = await rest_client.fetch_guild_sticker(StubModel(456), StubModel(123))
        assert returned is serde_spy.deserialize_guild_sticker.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_sticker.assert_called_once_with({"id": "123"})

    async def test_create_sticker(self, rest_client):
        rest_client.create_sticker = mock.AsyncMock()
        file = object()

        sticker = await rest_client.create_sticker(
            90210, "NewSticker", "funny", file, description="A sticker", reason="blah blah blah"
        )
        assert sticker is rest_client.create_sticker.return_value

        rest_client.create_sticker.assert_awaited_once_with(
            90210, "NewSticker", "funny", file, description="A sticker", reason="blah blah blah"
        )

    async def test_edit_sticker(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_STICKER.compile(guild=123, sticker=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_guild_sticker = mock.Mock()

        returned = await rest_client.edit_sticker(
            StubModel(123),
            StubModel(456),
            name="testing_sticker",
            description="blah",
            tag=":cry:",
            reason="i am bored and have too much time in my hands",
        )
        assert returned is serde_spy.deserialize_guild_sticker.return_value

        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"name": "testing_sticker", "description": "blah", "tags": ":cry:"},
            reason="i am bored and have too much time in my hands",
        )
        serde_spy.deserialize_guild_sticker.assert_called_once_with({"id": "456"})

    async def test_delete_sticker(self, rest_client):
        expected_route = routes.DELETE_GUILD_STICKER.compile(guild=123, sticker=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_sticker(
            StubModel(123), StubModel(456), reason="i am bored and have too much time in my hands"
        )

        rest_client._request.assert_awaited_once_with(
            expected_route, reason="i am bored and have too much time in my hands"
        )

    async def test_fetch_guild(self, rest_client, serde_spy):
        guild = StubModel(1234)
        expected_route = routes.GET_GUILD.compile(guild=123)
        expected_query = {"with_counts": "true"}
        rest_client._request = mock.AsyncMock(return_value={"id": "1234"})
        serde_spy.deserialize_rest_guild = mock.Mock(return_value=guild)

        assert await rest_client.fetch_guild(StubModel(123)) is guild

        rest_client._request.assert_awaited_once_with(expected_route, query=expected_query)
        serde_spy.deserialize_rest_guild.assert_called_once_with({"id": "1234"})

    async def test_fetch_guild_preview(self, rest_client, serde_spy):
        guild_preview = StubModel(1234)
        expected_route = routes.GET_GUILD_PREVIEW.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "1234"})
        serde_spy.deserialize_guild_preview = mock.Mock(return_value=guild_preview)

        assert await rest_client.fetch_guild_preview(StubModel(123)) is guild_preview

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_preview.assert_called_once_with({"id": "1234"})

    async def test_delete_guild(self, rest_client):
        expected_route = routes.DELETE_GUILD.compile(guild=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_guild(StubModel(123))

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_edit_guild(self, rest_client, file_resource, serde_spy):
        icon_resource = file_resource("icon data")
        splash_resource = file_resource("splash data")
        discovery_splash_resource = file_resource("discovery splash data")
        banner_resource = file_resource("banner data")
        expected_route = routes.PATCH_GUILD.compile(guild=123)
        expected_json = {
            "name": "hikari",
            "verification_level": 3,
            "default_message_notifications": 1,
            "explicit_content_filter": 1,
            "afk_timeout": 60,
            "preferred_locale": "en-UK",
            "system_channel_flags": 1,
            "description": "a cool guild",
            "premium_progress_bar_enabled": True,
            "afk_channel_id": "456",
            "owner_id": "789",
            "system_channel_id": "789",
            "rules_channel_id": "987",
            "public_updates_channel_id": "654",
            "safety_alerts_channel_id": "321",
            "icon": "icon data",
            "splash": "splash data",
            "discovery_splash": "discovery splash data",
            "banner": "banner data",
            "features": ["COMMUNITY", "RAID_ALERTS_DISABLED"],
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "123"})

        with mock.patch.object(
            files,
            "ensure_resource",
            side_effect=[icon_resource, splash_resource, discovery_splash_resource, banner_resource],
        ):
            result = await rest_client.edit_guild(
                StubModel(123),
                name="hikari",
                verification_level=guilds.GuildVerificationLevel.HIGH,
                default_message_notifications=guilds.GuildMessageNotificationsLevel.ONLY_MENTIONS,
                explicit_content_filter_level=guilds.GuildExplicitContentFilterLevel.MEMBERS_WITHOUT_ROLES,
                afk_channel=StubModel(456),
                afk_timeout=60,
                icon="icon.png",
                owner=StubModel(789),
                splash="splash.png",
                discovery_splash="discovery_splash.png",
                banner="banner.png",
                system_channel=StubModel(789),
                system_channel_flags=guilds.GuildSystemChannelFlag.SUPPRESS_USER_JOIN,
                rules_channel=StubModel(987),
                public_updates_channel=(654),
                safety_alerts_channel=StubModel(321),
                preferred_locale="en-UK",
                features=[guilds.GuildFeature.COMMUNITY, guilds.GuildFeature.RAID_ALERTS_DISABLED],
                description="a cool guild",
                premium_progress_bar_enabled=True,
                reason="hikari best",
            )
            assert result is serde_spy.deserialize_rest_guild.return_value

        serde_spy.deserialize_rest_guild.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="hikari best")

    async def test_edit_guild_when_images_are_None(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD.compile(guild=123)
        expected_json = {
            "name": "hikari",
            "verification_level": 3,
            "default_message_notifications": 1,
            "explicit_content_filter": 1,
            "afk_timeout": 60,
            "preferred_locale": "en-UK",
            "afk_channel_id": "456",
            "owner_id": "789",
            "system_channel_id": "789",
            "rules_channel_id": "987",
            "public_updates_channel_id": "654",
            "safety_alerts_channel_id": None,
            "description": None,
            "icon": None,
            "splash": None,
            "discovery_splash": None,
            "banner": None,
            "features": ["COMMUNITY", "RAID_ALERTS_DISABLED"],
        }
        rest_client._request = mock.AsyncMock(return_value={"ok": "NO"})

        result = await rest_client.edit_guild(
            StubModel(123),
            name="hikari",
            verification_level=guilds.GuildVerificationLevel.HIGH,
            default_message_notifications=guilds.GuildMessageNotificationsLevel.ONLY_MENTIONS,
            explicit_content_filter_level=guilds.GuildExplicitContentFilterLevel.MEMBERS_WITHOUT_ROLES,
            afk_channel=StubModel(456),
            afk_timeout=60,
            icon=None,
            owner=StubModel(789),
            splash=None,
            discovery_splash=None,
            banner=None,
            system_channel=StubModel(789),
            rules_channel=StubModel(987),
            public_updates_channel=(654),
            safety_alerts_channel=None,
            preferred_locale="en-UK",
            features=[guilds.GuildFeature.COMMUNITY, guilds.GuildFeature.RAID_ALERTS_DISABLED],
            description=None,
            reason="hikari best",
        )
        assert result is serde_spy.deserialize_rest_guild.return_value

        serde_spy.deserialize_rest_guild.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="hikari best")

    async def test_edit_guild_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD.compile(guild=123)
        expected_json = {}
        rest_client._request = mock.AsyncMock(return_value={"id": "42"})

        result = await rest_client.edit_guild(StubModel(123))
        assert result is serde_spy.deserialize_rest_guild.return_value

        serde_spy.deserialize_rest_guild.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_set_guild_incident_actions(self, rest_client, serde_spy):
        expected_route = routes.PUT_GUILD_INCIDENT_ACTIONS.compile(guild=123)
        expected_json = {"invites_disabled_until": "2023-09-01T14:48:02.222000+00:00", "dms_disabled_until": None}
        rest_client._request = mock.AsyncMock(return_value={"testing": "data"})

        result = await rest_client.set_guild_incident_actions(
            123, invites_disabled_until=datetime.datetime(2023, 9, 1, 14, 48, 2, 222000, tzinfo=datetime.UTC)
        )
        assert result is serde_spy.deserialize_guild_incidents.return_value

        serde_spy.deserialize_guild_incidents.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json)

    async def test_fetch_guild_channels(self, rest_client, serde_spy):
        channel1 = StubModel(456)
        channel2 = StubModel(789)
        expected_route = routes.GET_GUILD_CHANNELS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_channel = mock.Mock(side_effect=[channel1, channel2])

        assert await rest_client.fetch_guild_channels(StubModel(123)) == [channel1, channel2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_channel.call_count == 2
        serde_spy.deserialize_channel.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_guild_channels_ignores_unknown_channel_type(self, rest_client, serde_spy):
        channel1 = StubModel(456)
        expected_route = routes.GET_GUILD_CHANNELS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_channel = mock.Mock(side_effect=[errors.UnrecognisedEntityError("echelon"), channel1])

        assert await rest_client.fetch_guild_channels(StubModel(123)) == [channel1]

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_channel.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_create_guild_text_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_text_channel(
            guild,
            "general",
            position=1,
            topic="general chat",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=123332,
        )
        assert returned is serde_spy.deserialize_guild_text_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "general",
            channels.ChannelType.GUILD_TEXT,
            position=1,
            topic="general chat",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=123332,
        )
        serde_spy.deserialize_guild_text_channel.assert_called_once_with(rest_client._create_guild_channel.return_value)

    async def test_create_guild_news_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_news_channel(
            guild,
            "general",
            position=1,
            topic="general news",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
        )
        assert returned is serde_spy.deserialize_guild_news_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "general",
            channels.ChannelType.GUILD_NEWS,
            position=1,
            topic="general news",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
        )
        serde_spy.deserialize_guild_news_channel.assert_called_once_with(rest_client._create_guild_channel.return_value)

    async def test_create_guild_forum_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        tag1 = StubModel(1203)
        tag2 = StubModel(1204)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_forum_channel(
            guild,
            "help-center",
            position=1,
            topic="get help!",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[tag1, tag2],
            default_reaction_emoji="some reaction",
        )
        assert returned is serde_spy.deserialize_guild_forum_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "help-center",
            channels.ChannelType.GUILD_FORUM,
            position=1,
            topic="get help!",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[tag1, tag2],
            default_reaction_emoji="some reaction",
        )
        serde_spy.deserialize_guild_forum_channel.assert_called_once_with(
            rest_client._create_guild_channel.return_value
        )

    async def test_create_guild_media_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        tag1 = StubModel(1203)
        tag2 = StubModel(1204)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_media_channel(
            guild,
            "help-center",
            position=1,
            topic="get help!",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[tag1, tag2],
            default_reaction_emoji="some reaction",
        )
        assert returned is serde_spy.deserialize_guild_media_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "help-center",
            channels.ChannelType.GUILD_MEDIA,
            position=1,
            topic="get help!",
            nsfw=False,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            reason="because we need one",
            default_auto_archive_duration=5445234,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[tag1, tag2],
            default_reaction_emoji="some reaction",
        )
        serde_spy.deserialize_guild_media_channel.assert_called_once_with(
            rest_client._create_guild_channel.return_value
        )

    async def test_create_guild_voice_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_voice_channel(
            guild,
            "general",
            position=1,
            user_limit=60,
            bitrate=64,
            video_quality_mode=channels.VideoQualityMode.FULL,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            region="ok boomer",
            reason="because we need one",
        )
        assert returned is serde_spy.deserialize_guild_voice_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "general",
            channels.ChannelType.GUILD_VOICE,
            position=1,
            user_limit=60,
            bitrate=64,
            video_quality_mode=channels.VideoQualityMode.FULL,
            permission_overwrites=[overwrite1, overwrite2],
            region="ok boomer",
            category=category_channel,
            reason="because we need one",
        )
        serde_spy.deserialize_guild_voice_channel.assert_called_once_with(
            rest_client._create_guild_channel.return_value
        )

    async def test_create_guild_stage_channel(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        category_channel = StubModel(789)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_stage_channel(
            guild,
            "general",
            position=1,
            user_limit=60,
            bitrate=64,
            permission_overwrites=[overwrite1, overwrite2],
            category=category_channel,
            region="Doge Moon",
            reason="When doge == 1$",
        )
        assert returned is serde_spy.deserialize_guild_stage_channel.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "general",
            channels.ChannelType.GUILD_STAGE,
            position=1,
            user_limit=60,
            bitrate=64,
            permission_overwrites=[overwrite1, overwrite2],
            region="Doge Moon",
            category=category_channel,
            reason="When doge == 1$",
        )
        serde_spy.deserialize_guild_stage_channel.assert_called_once_with(
            rest_client._create_guild_channel.return_value
        )

    async def test_create_guild_category(self, rest_client: rest.RESTClientImpl, serde_spy):
        guild = StubModel(123)
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        rest_client._create_guild_channel = mock.AsyncMock()

        returned = await rest_client.create_guild_category(
            guild, "general", position=1, permission_overwrites=[overwrite1, overwrite2], reason="because we need one"
        )
        assert returned is serde_spy.deserialize_guild_category.return_value

        rest_client._create_guild_channel.assert_awaited_once_with(
            guild,
            "general",
            channels.ChannelType.GUILD_CATEGORY,
            position=1,
            permission_overwrites=[overwrite1, overwrite2],
            reason="because we need one",
        )
        serde_spy.deserialize_guild_category.assert_called_once_with(rest_client._create_guild_channel.return_value)

    @pytest.mark.parametrize(
        ("emoji", "expected_emoji_id", "expected_emoji_name"), [(123, 123, None), ("emoji", None, "emoji")]
    )
    @pytest.mark.parametrize("default_auto_archive_duration", [12322, (datetime.timedelta(minutes=12322)), 12322.0])
    async def test__create_guild_channel(
        self, rest_client, default_auto_archive_duration, emoji, expected_emoji_id, expected_emoji_name, serde_spy
    ):
        overwrite1 = StubModel(987)
        overwrite2 = StubModel(654)
        tag1 = StubModel(321)
        tag2 = StubModel(123)
        expected_route = routes.POST_GUILD_CHANNELS.compile(guild=123)
        expected_json = {
            "type": 0,
            "name": "general",
            "position": 1,
            "topic": "some topic",
            "nsfw": True,
            "bitrate": 64,
            "user_limit": 99,
            "rate_limit_per_user": 60,
            "rtc_region": "wicky wicky",
            "parent_id": "321",
            "permission_overwrites": [{"id": "987"}, {"id": "654"}],
            "default_auto_archive_duration": 12322,
            "default_thread_rate_limit_per_user": 40,
            "default_forum_layout": 1,
            "default_sort_order": 0,
            "default_reaction_emoji": {"emoji_id": expected_emoji_id, "emoji_name": expected_emoji_name},
            "available_tags": [{"id": "321"}, {"id": "123"}],
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.serialize_permission_overwrite = mock.Mock(side_effect=[{"id": "987"}, {"id": "654"}])
        serde_spy.serialize_forum_tag = mock.Mock(side_effect=[{"id": "321"}, {"id": "123"}])

        returned = await rest_client._create_guild_channel(
            StubModel(123),
            "general",
            channels.ChannelType.GUILD_TEXT,
            position=1,
            topic="some topic",
            nsfw=True,
            bitrate=64,
            user_limit=99,
            rate_limit_per_user=60,
            permission_overwrites=[overwrite1, overwrite2],
            region="wicky wicky",
            category=StubModel(321),
            reason="we have got the power",
            default_auto_archive_duration=default_auto_archive_duration,
            default_thread_rate_limit_per_user=40,
            default_forum_layout=channels.ForumLayoutType.LIST_VIEW,
            default_sort_order=channels.ForumSortOrderType.LATEST_ACTIVITY,
            available_tags=[tag1, tag2],
            default_reaction_emoji=emoji,
        )
        assert returned is rest_client._request.return_value

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="we have got the power"
        )
        assert serde_spy.serialize_permission_overwrite.call_count == 2
        serde_spy.serialize_permission_overwrite.assert_has_calls([mock.call(overwrite1), mock.call(overwrite2)])
        assert serde_spy.serialize_forum_tag.call_count == 2
        serde_spy.serialize_forum_tag.assert_has_calls([mock.call(tag1), mock.call(tag2)])

    @pytest.mark.parametrize(
        ("auto_archive_duration", "rate_limit_per_user"),
        [(12322, 42069), (datetime.timedelta(minutes=12322), datetime.timedelta(seconds=42069)), (12322.0, 42069.4)],
    )
    async def test_create_message_thread(
        self,
        rest_client: rest.RESTClientImpl,
        auto_archive_duration: int | datetime.datetime | float,
        rate_limit_per_user: int | datetime.datetime | float,
        serde_spy,
    ):
        expected_route = routes.POST_MESSAGE_THREADS.compile(channel=123432, message=595959)
        expected_payload = {"name": "Sass alert!!!", "auto_archive_duration": 12322, "rate_limit_per_user": 42069}
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})
        serde_spy.deserialize_guild_thread.return_value = mock.Mock(channels.GuildPublicThread)

        result = await rest_client.create_message_thread(
            StubModel(123432),
            StubModel(595959),
            "Sass alert!!!",
            auto_archive_duration=auto_archive_duration,
            rate_limit_per_user=rate_limit_per_user,
            reason="because we need one",
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_payload, reason="because we need one"
        )
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    async def test_create_message_thread_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_MESSAGE_THREADS.compile(channel=123432, message=595959)
        expected_payload = {"name": "Sass alert!!!", "auto_archive_duration": 1440}
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})
        serde_spy.deserialize_guild_thread.return_value = mock.Mock(channels.GuildNewsThread)

        result = await rest_client.create_message_thread(
            StubModel(123432), StubModel(595959), "Sass alert!!!", reason="because why not"
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_payload, reason="because why not")
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    async def test_create_message_thread_with_all_undefined(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_MESSAGE_THREADS.compile(channel=123432, message=595959)
        expected_payload = {"name": "Sass alert!!!"}
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})
        serde_spy.deserialize_guild_thread.return_value = mock.Mock(channels.GuildNewsThread)

        result = await rest_client.create_message_thread(
            StubModel(123432),
            StubModel(595959),
            "Sass alert!!!",
            auto_archive_duration=serde.UNSET,
            reason="because why not",
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_payload, reason="because why not")
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    @pytest.mark.parametrize(
        ("auto_archive_duration", "rate_limit_per_user"),
        [(54123, 101), (datetime.timedelta(minutes=54123), datetime.timedelta(seconds=101)), (54123.0, 101.4)],
    )
    async def test_create_thread(
        self,
        rest_client: rest.RESTClientImpl,
        auto_archive_duration: int | datetime.datetime | float,
        rate_limit_per_user: int | datetime.datetime | float,
        serde_spy,
    ):
        expected_route = routes.POST_CHANNEL_THREADS.compile(channel=321123)
        expected_payload = {
            "name": "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            "auto_archive_duration": 54123,
            "type": 10,
            "invitable": True,
            "rate_limit_per_user": 101,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})

        result = await rest_client.create_thread(
            StubModel(321123),
            channels.ChannelType.GUILD_NEWS_THREAD,
            "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            auto_archive_duration=auto_archive_duration,
            invitable=True,
            rate_limit_per_user=rate_limit_per_user,
            reason="think of the catgirls!!! >:3",
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_payload, reason="think of the catgirls!!! >:3"
        )
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    async def test_create_thread_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_CHANNEL_THREADS.compile(channel=321123)
        expected_payload = {
            "name": "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            "auto_archive_duration": 1440,
            "type": 12,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})

        result = await rest_client.create_thread(
            StubModel(321123),
            channels.ChannelType.GUILD_PRIVATE_THREAD,
            "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            reason="because why not",
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_payload, reason="because why not")
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    async def test_create_thread_with_all_undefined(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_CHANNEL_THREADS.compile(channel=321123)
        expected_payload = {
            "name": "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            "type": 12,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "54123123", "name": "dlksksldalksad"})

        result = await rest_client.create_thread(
            StubModel(321123),
            channels.ChannelType.GUILD_PRIVATE_THREAD,
            "Something something send help, they're keeping the catgirls locked up at <REDACTED>",
            auto_archive_duration=serde.UNSET,
            reason="because why not",
        )

        assert result is serde_spy.deserialize_guild_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_payload, reason="because why not")
        serde_spy.deserialize_guild_thread.assert_called_once_with(rest_client._request.return_value)

    @pytest.mark.parametrize(
        ("auto_archive_duration", "rate_limit_per_user"),
        [(54123, 101), (datetime.timedelta(minutes=54123), datetime.timedelta(seconds=101)), (54123.0, 101.4)],
    )
    async def test_create_forum_post_when_no_form(
        self,
        rest_client: rest.RESTClientImpl,
        auto_archive_duration: int | datetime.datetime | float,
        rate_limit_per_user: int | datetime.datetime | float,
        serde_spy,
    ):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        poll_obj = object()
        mock_body = data_binding.JSONObjectBuilder()

        expected_route = routes.POST_CHANNEL_THREADS.compile(channel=321123)
        expected_payload = {
            "name": "Post with secret content!",
            "auto_archive_duration": 54123,
            "rate_limit_per_user": 101,
            "applied_tags": ["12220", "12201"],
            "message": mock_body,
        }
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, None))
        rest_client._request = mock.AsyncMock(return_value={"some": "message"})

        result = await rest_client.create_forum_post(
            StubModel(321123),
            "Post with secret content!",
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            sticker=132543,
            stickers=[654234, 123321],
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=54123,
            auto_archive_duration=auto_archive_duration,
            rate_limit_per_user=rate_limit_per_user,
            tags=[12220, 12201],
            reason="Secrets!!",
        )

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            sticker=132543,
            stickers=[654234, 123321],
            tts=True,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=54123,
        )

        assert result is serde_spy.deserialize_guild_public_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_payload, reason="Secrets!!")
        serde_spy.deserialize_guild_public_thread.assert_called_once_with(rest_client._request.return_value)

    @pytest.mark.parametrize(
        ("auto_archive_duration", "rate_limit_per_user"),
        [(54123, 101), (datetime.timedelta(minutes=54123), datetime.timedelta(seconds=101)), (54123.0, 101.4)],
    )
    async def test_create_forum_post_when_form(
        self,
        rest_client: rest.RESTClientImpl,
        auto_archive_duration: int | datetime.datetime | float,
        rate_limit_per_user: int | datetime.datetime | float,
        serde_spy,
    ):
        attachment_obj = object()
        attachment_obj2 = object()
        component_obj = object()
        component_obj2 = object()
        embed_obj = object()
        embed_obj2 = object()
        poll_obj = object()
        mock_body = {"mock": "message body"}
        mock_form = mock.Mock()

        expected_route = routes.POST_CHANNEL_THREADS.compile(channel=321123)
        rest_client._build_message_payload = mock.Mock(return_value=(mock_body, mock_form))
        rest_client._request = mock.AsyncMock(return_value={"some": "message"})

        result = await rest_client.create_forum_post(
            StubModel(321123),
            "Post with secret content!",
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            sticker=314542,
            stickers=[56234, 123312],
            tts=True,
            mentions_everyone=False,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=54123,
            auto_archive_duration=auto_archive_duration,
            rate_limit_per_user=rate_limit_per_user,
            tags=[12220, 12201],
            reason="Secrets!!",
        )

        rest_client._build_message_payload.assert_called_once_with(
            content="new content",
            attachment=attachment_obj,
            attachments=[attachment_obj2],
            component=component_obj,
            components=[component_obj2],
            embed=embed_obj,
            embeds=[embed_obj2],
            poll=poll_obj,
            sticker=314542,
            stickers=[56234, 123312],
            tts=True,
            mentions_everyone=False,
            mentions_reply=serde.UNSET,
            user_mentions=[9876],
            role_mentions=[1234],
            flags=54123,
        )

        mock_form.add_field.assert_called_once_with(
            "payload_json",
            b'{"name":"Post with secret content!","auto_archive_duration":54123,"rate_limit_per_user":101,'
            b'"applied_tags":["12220","12201"],"message":{"mock":"message body"}}',
            content_type="application/json",
        )

        assert result is serde_spy.deserialize_guild_public_thread.return_value
        rest_client._request.assert_awaited_once_with(expected_route, form_builder=mock_form, reason="Secrets!!")
        serde_spy.deserialize_guild_public_thread.assert_called_once_with(rest_client._request.return_value)

    async def test_join_thread(self, rest_client: rest.RESTClientImpl):
        rest_client._request = mock.AsyncMock()

        await rest_client.join_thread(StubModel(54123123))

        rest_client._request.assert_awaited_once_with(routes.PUT_MY_THREAD_MEMBER.compile(channel=54123123))

    async def test_add_thread_member(self, rest_client: rest.RESTClientImpl):
        rest_client._request = mock.AsyncMock()

        # why is 8 afraid of 6 and 7?
        await rest_client.add_thread_member(StubModel(789), StubModel(666))

        rest_client._request.assert_awaited_once_with(routes.PUT_THREAD_MEMBER.compile(channel=789, user=666))

    async def test_leave_thread(self, rest_client: rest.RESTClientImpl):
        rest_client._request = mock.AsyncMock()

        await rest_client.leave_thread(StubModel(54123123))

        rest_client._request.assert_awaited_once_with(routes.DELETE_MY_THREAD_MEMBER.compile(channel=54123123))

    async def test_remove_thread_member(self, rest_client: rest.RESTClientImpl):
        rest_client._request = mock.AsyncMock()

        await rest_client.remove_thread_member(StubModel(669), StubModel(421))

        rest_client._request.assert_awaited_once_with(routes.DELETE_THREAD_MEMBER.compile(channel=669, user=421))

    async def test_fetch_thread_member(self, rest_client: rest.RESTClientImpl, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"id": "9239292", "user_id": "949494"})

        result = await rest_client.fetch_thread_member(StubModel(55445454), StubModel(45454454))

        assert result is serde_spy.deserialize_thread_member.return_value
        serde_spy.deserialize_thread_member.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            routes.GET_THREAD_MEMBER.compile(channel=55445454, user=45454454), query={}
        )

    async def test_fetch_thread_member_with_member(self, rest_client: rest.RESTClientImpl, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"id": "9239292", "user_id": "949494"})

        result = await rest_client.fetch_thread_member(StubModel(55445454), StubModel(45454454), with_member=True)

        assert result is serde_spy.deserialize_thread_member.return_value
        serde_spy.deserialize_thread_member.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            routes.GET_THREAD_MEMBER.compile(channel=55445454, user=45454454), query={"with_member": "true"}
        )

    async def test_fetch_thread_members(self, rest_client: rest.RESTClientImpl, mock_cache: mock.Mock):
        channel = StubModel(123)
        id = 123
        stub_iterator = mock.Mock()

        with mock.patch.object(special_endpoints, "ThreadMembersIterator", return_value=stub_iterator) as iterator:
            assert rest_client.fetch_thread_members(channel, after=id) == stub_iterator

            iterator.assert_called_once_with(
                request_call=rest_client._request,
                channel=channel,
                last_id=id,
                with_member=serde.UNSET,
                guild_id=mock_cache.get_thread.return_value.guild_id,
            )

    async def test_fetch_active_threads(self, rest_client: rest.RESTClientImpl): ...

    async def test_reposition_channels(self, rest_client):
        expected_route = routes.PATCH_GUILD_CHANNELS.compile(guild=123)
        expected_json = [{"id": "456", "position": 1}, {"id": "789", "position": 2}]
        rest_client._request = mock.AsyncMock()

        await rest_client.reposition_channels(
            StubModel(123), {1: StubModel(456), 2: StubModel(789)}, reason="because why not"
        )

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because why not")

    async def test_reposition_channels_without_position_and_parent(self, rest_client):
        expected_route = routes.PATCH_GUILD_CHANNELS.compile(guild=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.reposition_channels(StubModel(123), reason="because why not").add_reposition_channel(
            StubModel(456), parent=None
        )

        rest_client._request.assert_awaited_once_with(
            expected_route, json=[{"id": "456", "parent_id": None}], reason="because why not"
        )

    async def test_reposition_channels_no_channels(self, rest_client):
        expected_route = routes.PATCH_GUILD_CHANNELS.compile(guild=123)
        rest_client._request = mock.AsyncMock()

        await rest_client.reposition_channels(StubModel(123), reason="because why not")

        rest_client._request.assert_awaited_once_with(expected_route, json=[], reason="because why not")

    async def test_fetch_member(self, rest_client, serde_spy):
        member = StubModel(789)
        expected_route = routes.GET_GUILD_MEMBER.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        serde_spy.deserialize_member = mock.Mock(return_value=member)

        assert await rest_client.fetch_member(StubModel(123), StubModel(456)) == member

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_member.assert_called_once_with({"id": "789", "guild_id": 123})

    async def test_fetch_member_permissions(self, rest_client):
        expected_route = routes.GET_GUILD_MEMBER_PERMISSIONS.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "8"})

        result = await rest_client.fetch_member_permissions(StubModel(123), StubModel(456))

        assert result == permissions.Permissions.ADMINISTRATOR
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_my_member(self, rest_client, serde_spy):
        expected_route = routes.GET_MY_GUILD_MEMBER.compile(guild=45123)
        rest_client._request = mock.AsyncMock(return_value={"id": "595995"})

        result = await rest_client.fetch_my_member(StubModel(45123))

        assert result is serde_spy.deserialize_member.return_value
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 45123})

    async def test_search_members(self, rest_client, serde_spy):
        member = StubModel(645234123)
        expected_route = routes.GET_GUILD_MEMBERS_SEARCH.compile(guild=645234123)
        expected_query = {"query": "a name", "limit": "1000"}
        rest_client._request = mock.AsyncMock(return_value=[{"id": "764435"}])
        serde_spy.deserialize_member = mock.Mock(return_value=member)

        assert await rest_client.search_members(StubModel(645234123), "a name") == [member]

        serde_spy.deserialize_member.assert_called_once_with({"id": "764435", "guild_id": 645234123})
        rest_client._request.assert_awaited_once_with(expected_route, query=expected_query)

    async def test_search_messages(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_MESSAGES_SEARCH.compile(guild=645234123)
        rest_client._request = mock.AsyncMock(return_value={"total_results": 1})
        serde_spy.deserialize_message_search_result = mock.Mock()

        result = await rest_client.search_messages(
            StubModel(645234123),
            content="some words",
            limit=10,
            offset=25,
            max_id=StubModel(1002000000000000000),
            min_id=StubModel(1001000000000000000),
            slop=5,
            channels=[StubModel(123), 456],
            author_types=[
                message_models.MessageSearchAuthorType.BOT,
                message_models.MessageSearchAuthorType.NOT_WEBHOOK,
            ],
            authors=[StubModel(111)],
            mentioned_users=[StubModel(222)],
            mentioned_roles=[StubModel(333)],
            mentions_everyone=False,
            replied_to_users=[StubModel(444)],
            replied_to_messages=[StubModel(555)],
            pinned=True,
            has=[message_models.MessageSearchHasType.IMAGE, message_models.MessageSearchHasType.NOT_POLL],
            embed_types=[message_models.MessageSearchEmbedType.GIF],
            embed_providers=["Tenor"],
            link_hostnames=["discordapp.com"],
            attachment_filenames=["foo"],
            attachment_extensions=["txt"],
            sort_by=message_models.MessageSearchSortMode.RELEVANCE,
            sort_order=message_models.MessageSearchSortOrder.ASCENDING,
            include_nsfw=True,
        )

        assert result is serde_spy.deserialize_message_search_result.return_value
        serde_spy.deserialize_message_search_result.assert_called_once_with({"total_results": 1})
        rest_client._request.assert_awaited_once_with(expected_route, query=mock.ANY)
        _, kwargs = rest_client._request.call_args
        assert sorted(kwargs["query"].items()) == sorted(
            [
                ("content", "some words"),
                ("limit", "10"),
                ("offset", "25"),
                ("slop", "5"),
                ("mention_everyone", "false"),
                ("pinned", "true"),
                ("sort_by", "relevance"),
                ("sort_order", "asc"),
                ("include_nsfw", "true"),
                ("max_id", "1002000000000000000"),
                ("min_id", "1001000000000000000"),
                ("channel_id", "123"),
                ("channel_id", "456"),
                ("author_id", "111"),
                ("mentions", "222"),
                ("mentions_role_id", "333"),
                ("replied_to_user_id", "444"),
                ("replied_to_message_id", "555"),
                ("author_type", "bot"),
                ("author_type", "-webhook"),
                ("has", "image"),
                ("has", "-poll"),
                ("embed_type", "gif"),
                ("embed_provider", "Tenor"),
                ("link_hostname", "discordapp.com"),
                ("attachment_filename", "foo"),
                ("attachment_extension", "txt"),
            ]
        )

    async def test_search_messages_when_datetimes(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_MESSAGES_SEARCH.compile(guild=645234123)
        rest_client._request = mock.AsyncMock(return_value={"total_results": 0})
        serde_spy.deserialize_message_search_result = mock.Mock()
        date = datetime.datetime(2022, 3, 6, 12, 1, 58, 415625, tzinfo=datetime.UTC)

        await rest_client.search_messages(StubModel(645234123), max_id=date, min_id=date)

        rest_client._request.assert_awaited_once_with(expected_route, query=mock.ANY)
        _, kwargs = rest_client._request.call_args
        assert sorted(kwargs["query"].items()) == sorted(
            [("max_id", "950000286338908160"), ("min_id", "950000286338908160")]
        )

    async def test_search_messages_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_MESSAGES_SEARCH.compile(guild=645234123)
        rest_client._request = mock.AsyncMock(return_value={"total_results": 0})
        serde_spy.deserialize_message_search_result = mock.Mock()

        await rest_client.search_messages(StubModel(645234123))

        rest_client._request.assert_awaited_once_with(expected_route, query=mock.ANY)
        _, kwargs = rest_client._request.call_args
        assert dict(kwargs["query"]) == {}

    @staticmethod
    def _not_indexed_payload(retry_after):
        return {
            "message": "Index not yet available. Try again later",
            "code": 110000,
            "documents_indexed": 100,
            "retry_after": retry_after,
        }

    async def test_search_messages_when_not_indexed_waits_and_retries(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(side_effect=[self._not_indexed_payload(2), {"total_results": 0}])
        serde_spy.deserialize_message_search_result = mock.Mock()

        with mock.patch.object(asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            result = await rest_client.search_messages(StubModel(645234123))

        assert result is serde_spy.deserialize_message_search_result.return_value
        sleep.assert_awaited_once_with(2.0)
        assert rest_client._request.await_count == 2
        serde_spy.deserialize_message_search_result.assert_called_once_with({"total_results": 0})

    async def test_search_messages_when_not_indexed_and_retry_after_is_zero(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(side_effect=[self._not_indexed_payload(0), {"total_results": 0}])
        serde_spy.deserialize_message_search_result = mock.Mock()

        with mock.patch.object(asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            await rest_client.search_messages(StubModel(645234123))

        sleep.assert_awaited_once_with(1.0)

    async def test_search_messages_when_still_not_indexed_after_retry(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value=self._not_indexed_payload(2))
        serde_spy.deserialize_message_search_result = mock.Mock()

        with mock.patch.object(asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            with pytest.raises(errors.SearchNotIndexedError) as exc_info:
                await rest_client.search_messages(StubModel(645234123))

        assert exc_info.value.documents_indexed == 100
        assert exc_info.value.retry_after == 2.0
        sleep.assert_awaited_once_with(2.0)
        assert rest_client._request.await_count == 2
        serde_spy.deserialize_message_search_result.assert_not_called()

    async def test_search_messages_when_not_indexed_and_not_waiting_for_index(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value=self._not_indexed_payload(2))
        serde_spy.deserialize_message_search_result = mock.Mock()

        with mock.patch.object(asyncio, "sleep", new=mock.AsyncMock()) as sleep:
            with pytest.raises(errors.SearchNotIndexedError) as exc_info:
                await rest_client.search_messages(StubModel(645234123), wait_for_index=False)

        assert exc_info.value.documents_indexed == 100
        assert exc_info.value.retry_after == 2.0
        sleep.assert_not_called()
        rest_client._request.assert_awaited_once()

    async def test_edit_member(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_MEMBER.compile(guild=123, user=456)
        expected_json = {
            "nick": "test",
            "roles": ["654", "321"],
            "mute": True,
            "deaf": False,
            "channel_id": "987",
            "communication_disabled_until": "2021-10-18T07:18:11.554023+00:00",
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        mock_timestamp = datetime.datetime(2021, 10, 18, 7, 18, 11, 554023, tzinfo=datetime.UTC)

        result = await rest_client.edit_member(
            StubModel(123),
            StubModel(456),
            nickname="test",
            roles=[StubModel(654), StubModel(321)],
            mute=True,
            deaf=False,
            voice_channel=StubModel(987),
            communication_disabled_until=mock_timestamp,
            reason="because i can",
        )
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")

    async def test_edit_member_when_voice_channel_is_None(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_MEMBER.compile(guild=123, user=456)
        expected_json = {"nick": "test", "roles": ["654", "321"], "mute": True, "deaf": False, "channel_id": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        result = await rest_client.edit_member(
            StubModel(123),
            StubModel(456),
            nickname="test",
            roles=[StubModel(654), StubModel(321)],
            mute=True,
            deaf=False,
            voice_channel=None,
            reason="because i can",
        )
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")

    async def test_edit_member_when_communication_disabled_until_is_None(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_MEMBER.compile(guild=123, user=456)
        expected_json = {"communication_disabled_until": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        result = await rest_client.edit_member(
            StubModel(123), StubModel(456), communication_disabled_until=None, reason="because i can"
        )
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")

    async def test_edit_member_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_MEMBER.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        result = await rest_client.edit_member(StubModel(123), StubModel(456))
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)

    async def test_edit_my_member(self, rest_client, file_resource, serde_spy):
        expected_route = routes.PATCH_MY_GUILD_MEMBER.compile(guild=123)
        expected_json = {"nick": "test", "avatar": "avatar data", "banner": "banner data", "bio": "do not the beanos."}
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        avatar_resource = file_resource("avatar data")
        banner_resource = file_resource("banner data")

        with mock.patch.object(files, "ensure_resource", side_effect=[avatar_resource, banner_resource]):
            result = await rest_client.edit_my_member(
                StubModel(123),
                nickname="test",
                avatar=avatar_resource,
                banner=banner_resource,
                bio="do not the beanos.",
                reason="because i can",
            )

            assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")

    async def test_edit_my_member_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_MY_GUILD_MEMBER.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        result = await rest_client.edit_my_member(StubModel(123))
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)

    async def test_edit_my_member_with_nulls(self, rest_client, serde_spy):
        expected_route = routes.PATCH_MY_GUILD_MEMBER.compile(guild=123)
        expected_json = {"nick": None, "avatar": None, "banner": None, "bio": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})

        result = await rest_client.edit_my_member(StubModel(123), nickname=None, avatar=None, banner=None, bio=None)
        assert result is serde_spy.deserialize_member.return_value

        serde_spy.deserialize_member.assert_called_once_with({**rest_client._request.return_value, "guild_id": 123})
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_add_role_to_member(self, rest_client):
        expected_route = routes.PUT_GUILD_MEMBER_ROLE.compile(guild=123, user=456, role=789)
        rest_client._request = mock.AsyncMock()

        await rest_client.add_role_to_member(StubModel(123), StubModel(456), StubModel(789), reason="because i can")

        rest_client._request.assert_awaited_once_with(expected_route, reason="because i can")

    async def test_remove_role_from_member(self, rest_client):
        expected_route = routes.DELETE_GUILD_MEMBER_ROLE.compile(guild=123, user=456, role=789)
        rest_client._request = mock.AsyncMock()

        await rest_client.remove_role_from_member(
            StubModel(123), StubModel(456), StubModel(789), reason="because i can"
        )

        rest_client._request.assert_awaited_once_with(expected_route, reason="because i can")

    async def test_kick_user(self, rest_client):
        expected_route = routes.DELETE_GUILD_MEMBER.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.kick_user(StubModel(123), StubModel(456), reason="because i can")

        rest_client._request.assert_awaited_once_with(expected_route, reason="because i can")

    async def test_ban_user(self, rest_client):
        expected_route = routes.PUT_GUILD_BAN.compile(guild=123, user=456)
        expected_json = {"delete_message_seconds": 604800}
        rest_client._request = mock.AsyncMock()

        await rest_client.ban_user(
            StubModel(123), StubModel(456), delete_message_seconds=604800, reason="because i can"
        )

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")

    async def test_bulk_ban_users(self, rest_client, serde_spy):
        expected_route = routes.POST_GUILD_BULK_BAN.compile(guild=123)
        expected_json = {"user_ids": ["456", "789"], "delete_message_seconds": 604800}
        rest_client._request = mock.AsyncMock(return_value={"banned_users": ["456"], "failed_users": ["789"]})

        result = await rest_client.bulk_ban_users(
            StubModel(123), [StubModel(456), StubModel(789)], delete_message_seconds=604800, reason="because i can"
        )

        assert result is serde_spy.deserialize_bulk_ban_response.return_value
        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because i can")
        serde_spy.deserialize_bulk_ban_response.assert_called_once_with(rest_client._request.return_value)

    async def test_bulk_ban_users_with_timedelta(self, rest_client):
        expected_route = routes.POST_GUILD_BULK_BAN.compile(guild=123)
        expected_json = {"user_ids": ["456"], "delete_message_seconds": 3600.0}
        rest_client._request = mock.AsyncMock(return_value={"banned_users": ["456"], "failed_users": []})

        await rest_client.bulk_ban_users(
            StubModel(123), [StubModel(456)], delete_message_seconds=datetime.timedelta(hours=1)
        )

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_bulk_ban_users_without_optionals(self, rest_client):
        expected_route = routes.POST_GUILD_BULK_BAN.compile(guild=123)
        expected_json = {"user_ids": ["456"]}
        rest_client._request = mock.AsyncMock(return_value={"banned_users": [], "failed_users": ["456"]})

        await rest_client.bulk_ban_users(StubModel(123), [StubModel(456)])

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_unban_user(self, rest_client):
        expected_route = routes.DELETE_GUILD_BAN.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.unban_user(StubModel(123), StubModel(456), reason="because i can")

        rest_client._request.assert_awaited_once_with(expected_route, reason="because i can")

    async def test_fetch_ban(self, rest_client, serde_spy):
        ban = StubModel(789)
        expected_route = routes.GET_GUILD_BAN.compile(guild=123, user=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        serde_spy.deserialize_guild_member_ban = mock.Mock(return_value=ban)

        assert await rest_client.fetch_ban(StubModel(123), StubModel(456)) == ban

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_member_ban.assert_called_once_with({"id": "789"})

    async def test_fetch_role(self, rest_client, serde_spy):
        role = StubModel(456)
        expected_route = routes.GET_GUILD_ROLE.compile(guild=123, role=456)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_role = mock.Mock(return_value=role)

        assert await rest_client.fetch_role(StubModel(123), StubModel(456)) is role

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_fetch_role_permissions(self, rest_client):
        expected_route = routes.GET_GUILD_ROLE_PERMISSIONS.compile(guild=123, role=456)
        rest_client._request = mock.AsyncMock(return_value={"permissions": "8"})

        result = await rest_client.fetch_role_permissions(StubModel(123), StubModel(456))

        assert result == permissions.Permissions.ADMINISTRATOR
        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_fetch_roles(self, rest_client, serde_spy):
        role1 = StubModel(456)
        role2 = StubModel(789)
        expected_route = routes.GET_GUILD_ROLES.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_role = mock.Mock(side_effect=[role1, role2])

        assert await rest_client.fetch_roles(StubModel(123)) == [role1, role2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_role.call_count == 2
        serde_spy.deserialize_role.assert_has_calls(
            [mock.call({"id": "456", "guild_id": 123}), mock.call({"id": "789", "guild_id": 123})]
        )

    async def test_create_role(self, rest_client, file_resource_patch, serde_spy):
        expected_route = routes.POST_GUILD_ROLES.compile(guild=123)
        expected_json = {
            "name": "admin",
            "permissions": 8,
            "color": colors.Color.from_int(12345),
            "hoist": True,
            "icon": "some data",
            "mentionable": False,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        returned = await rest_client.create_role(
            StubModel(123),
            name="admin",
            permissions=permissions.Permissions.ADMINISTRATOR,
            color=colors.Color.from_int(12345),
            hoist=True,
            icon="icon.png",
            mentionable=False,
            reason="roles are cool",
        )
        assert returned is serde_spy.deserialize_role.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_create_role_when_permissions_undefined(self, rest_client, serde_spy):
        role = StubModel(456)
        expected_route = routes.POST_GUILD_ROLES.compile(guild=123)
        expected_json = {
            "name": "admin",
            "permissions": 0,
            "color": colors.Color.from_int(12345),
            "hoist": True,
            "mentionable": False,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_role = mock.Mock(return_value=role)

        returned = await rest_client.create_role(
            StubModel(123),
            name="admin",
            color=colors.Color.from_int(12345),
            hoist=True,
            mentionable=False,
            reason="roles are cool",
        )
        assert returned is role

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_create_role_when_color_and_colour_specified(self, rest_client):
        with pytest.raises(TypeError, match=r"Can not specify 'color' and 'colour' together."):
            await rest_client.create_role(
                StubModel(123), color=colors.Color.from_int(12345), colour=colors.Color.from_int(12345)
            )

    async def test_create_role_with_color_gradient(self, rest_client, serde_spy):
        expected_route = routes.POST_GUILD_ROLES.compile(guild=123)
        expected_json = {
            "name": "admin",
            "permissions": 0,
            "colors": {"primary_color": 123, "secondary_color": 456, "tertiary_color": None},
            "mentionable": False,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        returned = await rest_client.create_role(
            StubModel(123),
            name="admin",
            color=colors.ColorGradient.of(123, 456),
            mentionable=False,
            reason="roles are cool",
        )
        assert returned is serde_spy.deserialize_role.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_create_role_with_colour_gradient(self, rest_client, serde_spy):
        expected_route = routes.POST_GUILD_ROLES.compile(guild=123)
        expected_json = {
            "name": "admin",
            "permissions": 0,
            "colors": {"primary_color": 11127295, "secondary_color": 16759788, "tertiary_color": 16761760},
            "mentionable": False,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        returned = await rest_client.create_role(
            StubModel(123),
            name="admin",
            colour=colors.ColorGradient.of(11127295, 16759788, 16761760),
            mentionable=False,
            reason="roles are cool",
        )
        assert returned is serde_spy.deserialize_role.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")

    async def test_create_role_when_icon_unicode_emoji_specified(self, rest_client):
        with pytest.raises(TypeError, match=r"Can not specify 'icon' and 'unicode_emoji' together."):
            await rest_client.create_role(StubModel(123), icon="icon.png", unicode_emoji="\N{OK HAND SIGN}")

    async def test_reposition_roles(self, rest_client):
        expected_route = routes.PATCH_GUILD_ROLES.compile(guild=123)
        expected_json = [{"id": "456", "position": 1}, {"id": "789", "position": 2}]
        rest_client._request = mock.AsyncMock()

        await rest_client.reposition_roles(
            StubModel(123), {1: StubModel(456), 2: StubModel(789)}, reason="because why not"
        )

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="because why not")

    async def test_edit_role(self, rest_client, file_resource_patch, serde_spy):
        expected_route = routes.PATCH_GUILD_ROLE.compile(guild=123, role=789)
        expected_json = {
            "name": "admin",
            "permissions": 8,
            "color": colors.Color.from_int(12345),
            "hoist": True,
            "icon": "some data",
            "mentionable": False,
        }
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        returned = await rest_client.edit_role(
            StubModel(123),
            StubModel(789),
            name="admin",
            permissions=permissions.Permissions.ADMINISTRATOR,
            color=colors.Color.from_int(12345),
            hoist=True,
            icon="icon.png",
            mentionable=False,
            reason="roles are cool",
        )
        assert returned is serde_spy.deserialize_role.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_edit_role_when_color_and_colour_specified(self, rest_client):
        with pytest.raises(TypeError, match=r"Can not specify 'color' and 'colour' together."):
            await rest_client.edit_role(
                StubModel(123), StubModel(456), color=colors.Color.from_int(12345), colour=colors.Color.from_int(12345)
            )

    async def test_edit_role_with_color_gradient(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_ROLE.compile(guild=123, role=789)
        expected_json = {"colors": {"primary_color": 123, "secondary_color": 456, "tertiary_color": None}}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        returned = await rest_client.edit_role(
            StubModel(123), StubModel(789), color=colors.ColorGradient.of(123, 456), reason="roles are cool"
        )
        assert returned is serde_spy.deserialize_role.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason="roles are cool")
        serde_spy.deserialize_role.assert_called_once_with({"id": "456", "guild_id": 123})

    async def test_edit_role_when_removing_gradient_colors(self, rest_client):
        expected_route = routes.PATCH_GUILD_ROLE.compile(guild=123, role=789)
        expected_json = {"colors": {"primary_color": 123, "secondary_color": None, "tertiary_color": None}}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})

        await rest_client.edit_role(StubModel(123), StubModel(789), colour=colors.ColorGradient.of(123))

        rest_client._request.assert_awaited_once_with(expected_route, json=expected_json, reason=serde.UNSET)

    async def test_edit_role_when_icon_and_unicode_emoji_specified(self, rest_client):
        with pytest.raises(TypeError, match=r"Can not specify 'icon' and 'unicode_emoji' together."):
            await rest_client.edit_role(
                StubModel(123), StubModel(456), icon="icon.png", unicode_emoji="\N{OK HAND SIGN}"
            )

    async def test_delete_role(self, rest_client):
        expected_route = routes.DELETE_GUILD_ROLE.compile(guild=123, role=456)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_role(StubModel(123), StubModel(456), reason="testing")

        rest_client._request.assert_awaited_once_with(expected_route, reason="testing")

    async def test_fetch_role_member_counts(self, rest_client):
        expected_route = routes.GET_GUILD_ROLE_MEMBER_COUNTS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"456": 54})

        response = await rest_client.fetch_role_member_counts(StubModel(123))

        assert response == {snowflakes.Snowflake(456): 54}

        rest_client._request.assert_awaited_once_with(expected_route)

    async def test_estimate_guild_prune_count(self, rest_client):
        expected_route = routes.GET_GUILD_PRUNE.compile(guild=123)
        expected_query = {"days": "1"}
        rest_client._request = mock.AsyncMock(return_value={"pruned": "69"})

        assert await rest_client.estimate_guild_prune_count(StubModel(123), days=1) == 69
        rest_client._request.assert_awaited_once_with(expected_route, query=expected_query)

    async def test_estimate_guild_prune_count_with_include_roles(self, rest_client):
        expected_route = routes.GET_GUILD_PRUNE.compile(guild=123)
        expected_query = {"days": "1", "include_roles": "456,678"}
        rest_client._request = mock.AsyncMock(return_value={"pruned": "69"})

        returned = await rest_client.estimate_guild_prune_count(
            StubModel(123), days=1, include_roles=[StubModel(456), StubModel(678)]
        )
        assert returned == 69

        rest_client._request.assert_awaited_once_with(expected_route, query=expected_query)

    async def test_begin_guild_prune(self, rest_client):
        expected_route = routes.POST_GUILD_PRUNE.compile(guild=123)
        expected_json = {"days": 1, "compute_prune_count": True, "include_roles": ["456", "678"]}
        rest_client._request = mock.AsyncMock(return_value={"pruned": "69"})

        returned = await rest_client.begin_guild_prune(
            StubModel(123),
            days=1,
            compute_prune_count=True,
            include_roles=[StubModel(456), StubModel(678)],
            reason="cause inactive people bad",
        )
        assert returned == 69

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="cause inactive people bad"
        )

    async def test_fetch_guild_voice_regions(self, rest_client, serde_spy):
        voice_region1 = StubModel(456)
        voice_region2 = StubModel(789)
        expected_route = routes.GET_GUILD_VOICE_REGIONS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_voice_region = mock.Mock(side_effect=[voice_region1, voice_region2])

        assert await rest_client.fetch_guild_voice_regions(StubModel(123)) == [voice_region1, voice_region2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_voice_region.call_count == 2
        serde_spy.deserialize_voice_region.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_guild_invites(self, rest_client, serde_spy):
        invite1 = StubModel(456)
        invite2 = StubModel(789)
        expected_route = routes.GET_GUILD_INVITES.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_invite = mock.Mock(side_effect=[invite1, invite2])

        assert await rest_client.fetch_guild_invites(StubModel(123)) == [invite1, invite2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_invite.call_count == 2
        serde_spy.deserialize_invite.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_guild_invites_with_metadata(self, rest_client, serde_spy):
        invite1 = StubModel(456)
        invite2 = StubModel(789)
        expected_route = routes.GET_GUILD_INVITES.compile(guild=123)
        rest_client._request = mock.AsyncMock(
            return_value=[{"id": "456", "created_at": "metadata"}, {"id": "789", "created_at": "metadata"}]
        )
        serde_spy.deserialize_invite_with_metadata = mock.Mock(side_effect=[invite1, invite2])

        assert await rest_client.fetch_guild_invites(StubModel(123)) == [invite1, invite2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_invite_with_metadata.call_count == 2
        serde_spy.deserialize_invite_with_metadata.assert_has_calls(
            [mock.call({"id": "456", "created_at": "metadata"}), mock.call({"id": "789", "created_at": "metadata"})]
        )

    async def test_fetch_integrations(self, rest_client, serde_spy):
        integration1 = StubModel(456)
        integration2 = StubModel(789)
        expected_route = routes.GET_GUILD_INTEGRATIONS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "456"}, {"id": "789"}])
        serde_spy.deserialize_integration = mock.Mock(side_effect=[integration1, integration2])

        assert await rest_client.fetch_integrations(StubModel(123)) == [integration1, integration2]

        rest_client._request.assert_awaited_once_with(expected_route)
        assert serde_spy.deserialize_integration.call_count == 2
        serde_spy.deserialize_integration.assert_has_calls([mock.call({"id": "456"}), mock.call({"id": "789"})])

    async def test_fetch_widget(self, rest_client, serde_spy):
        widget = StubModel(789)
        expected_route = routes.GET_GUILD_WIDGET.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        serde_spy.deserialize_guild_widget = mock.Mock(return_value=widget)

        assert await rest_client.fetch_widget(StubModel(123)) == widget

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_widget.assert_called_once_with({"id": "789"})

    async def test_fetch_widget_settings(self, rest_client, serde_spy):
        widget = StubModel(789)
        expected_route = routes.GET_GUILD_WIDGET_SETTINGS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        serde_spy.deserialize_guild_widget_settings = mock.Mock(return_value=widget)

        assert await rest_client.fetch_widget_settings(StubModel(123)) == widget

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_widget_settings.assert_called_once_with({"id": "789"})

    async def test_edit_widget_settings(self, rest_client, serde_spy):
        widget = StubModel(456)
        expected_route = routes.PATCH_GUILD_WIDGET_SETTINGS.compile(guild=123)
        expected_json = {"enabled": True, "channel_id": "456"}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_guild_widget_settings = mock.Mock(return_value=widget)

        returned = await rest_client.edit_widget_settings(
            StubModel(123), channel=StubModel(456), enabled=True, reason="this should have been enabled"
        )
        assert returned is widget

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="this should have been enabled"
        )
        serde_spy.deserialize_guild_widget_settings.assert_called_once_with({"id": "456"})

    async def test_edit_widget_settings_when_channel_is_None(self, rest_client, serde_spy):
        widget = StubModel(456)
        expected_route = routes.PATCH_GUILD_WIDGET_SETTINGS.compile(guild=123)
        expected_json = {"enabled": True, "channel_id": None}
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_guild_widget_settings = mock.Mock(return_value=widget)

        returned = await rest_client.edit_widget_settings(
            StubModel(123), channel=None, enabled=True, reason="this should have been enabled"
        )
        assert returned is widget

        rest_client._request.assert_awaited_once_with(
            expected_route, json=expected_json, reason="this should have been enabled"
        )
        serde_spy.deserialize_guild_widget_settings.assert_called_once_with({"id": "456"})

    async def test_edit_widget(self, rest_client):
        guild = StubModel(123)
        channel = StubModel(456)
        rest_client.edit_widget_settings = mock.AsyncMock()

        with mock.patch.object(deprecation, "warn_deprecated") as warn_deprecated:
            returned = await rest_client.edit_widget(guild, channel=channel, enabled=True, reason="because")

        warn_deprecated.assert_called_once_with(
            "edit_widget", removal_version="2.8.0", additional_info="Use 'edit_widget_settings' instead."
        )
        assert returned is rest_client.edit_widget_settings.return_value
        rest_client.edit_widget_settings.assert_awaited_once_with(
            guild, channel=channel, enabled=True, reason="because"
        )

    async def test_edit_widget_settings_without_optionals(self, rest_client, serde_spy):
        widget = StubModel(456)
        expected_route = routes.PATCH_GUILD_WIDGET_SETTINGS.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "456"})
        serde_spy.deserialize_guild_widget_settings = mock.Mock(return_value=widget)

        assert await rest_client.edit_widget_settings(StubModel(123)) == widget

        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)
        serde_spy.deserialize_guild_widget_settings.assert_called_once_with({"id": "456"})

    async def test_fetch_welcome_screen(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"haha": "funny"})
        expected_route = routes.GET_GUILD_WELCOME_SCREEN.compile(guild=52341231)

        result = await rest_client.fetch_welcome_screen(StubModel(52341231))
        assert result is serde_spy.deserialize_welcome_screen.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_welcome_screen.assert_called_once_with(rest_client._request.return_value)

    async def test_edit_welcome_screen_with_optional_kwargs(self, rest_client, serde_spy):
        mock_channel = object()
        rest_client._request = mock.AsyncMock(return_value={"go": "home", "you're": "drunk"})
        expected_route = routes.PATCH_GUILD_WELCOME_SCREEN.compile(guild=54123564)

        result = await rest_client.edit_welcome_screen(
            StubModel(54123564), description="blam blam", enabled=True, channels=[mock_channel]
        )
        assert result is serde_spy.deserialize_welcome_screen.return_value

        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "description": "blam blam",
                "enabled": True,
                "welcome_channels": [serde_spy.serialize_welcome_channel.return_value],
            },
        )
        serde_spy.deserialize_welcome_screen.assert_called_once_with(rest_client._request.return_value)
        serde_spy.serialize_welcome_channel.assert_called_once_with(mock_channel)

    async def test_edit_welcome_screen_with_null_kwargs(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"go": "go", "power": "rangers"})
        expected_route = routes.PATCH_GUILD_WELCOME_SCREEN.compile(guild=54123564)

        result = await rest_client.edit_welcome_screen(StubModel(54123564), description=None, channels=None)
        assert result is serde_spy.deserialize_welcome_screen.return_value

        rest_client._request.assert_awaited_once_with(
            expected_route, json={"description": None, "welcome_channels": None}
        )
        serde_spy.deserialize_welcome_screen.assert_called_once_with(rest_client._request.return_value)
        serde_spy.serialize_welcome_channel.assert_not_called()

    async def test_edit_welcome_screen_without_optional_kwargs(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"screen": "NBO"})
        expected_route = routes.PATCH_GUILD_WELCOME_SCREEN.compile(guild=54123564)

        result = await rest_client.edit_welcome_screen(StubModel(54123564))
        assert result is serde_spy.deserialize_welcome_screen.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json={})
        serde_spy.deserialize_welcome_screen.assert_called_once_with(rest_client._request.return_value)

    async def test_fetch_guild_onboarding(self, rest_client, serde_spy):
        GUILD = 123
        rest_client._request = mock.AsyncMock(return_value={"haha": "funny"})
        expected_route = routes.GET_GUILD_ONBOARDING.compile(guild=GUILD)
        result = await rest_client.fetch_guild_onboarding(GUILD)
        assert result is serde_spy.deserialize_guild_onboarding.return_value
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_guild_onboarding.assert_called_once_with(rest_client._request.return_value)

    async def test_edit_guild_onboarding(self, rest_client, serde_spy):
        GUILD = 123
        expected_route = routes.PUT_GUILD_ONBOARDING.compile(guild=GUILD)
        rest_client._request = mock.AsyncMock(return_value={"haha": "funny"})
        result = await rest_client.edit_guild_onboarding(
            guild=GUILD,
            default_channel_ids=[456],
            enabled=True,
            mode=guilds.GuildOnboardingMode.ONBOARDING_DEFAULT,
            prompts=[
                special_endpoints.GuildOnboardingPromptBuilder(
                    title="Test Title", single_select=True, in_onboarding=True, required=True
                ),
                special_endpoints.GuildOnboardingPromptBuilder(
                    title="Test Title", single_select=True, in_onboarding=True, required=True
                ).set_id(187),
            ],
            reason="test reason",
        )
        assert result is serde_spy.deserialize_guild_onboarding.return_value
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "enabled": True,
                "default_channel_ids": ["456"],
                "mode": guilds.GuildOnboardingMode.ONBOARDING_DEFAULT.value,
                "prompts": [
                    {
                        "id": "0",
                        "title": "Test Title",
                        "single_select": True,
                        "in_onboarding": True,
                        "required": True,
                        "options": [],
                    },
                    {
                        "id": "187",
                        "title": "Test Title",
                        "single_select": True,
                        "in_onboarding": True,
                        "required": True,
                        "options": [],
                    },
                ],
            },
            reason="test reason",
        )
        serde_spy.deserialize_guild_onboarding.assert_called_once_with(rest_client._request.return_value)

    async def test_fetch_vanity_url(self, rest_client, serde_spy):
        vanity_url = StubModel(789)
        expected_route = routes.GET_GUILD_VANITY_URL.compile(guild=123)
        rest_client._request = mock.AsyncMock(return_value={"id": "789"})
        serde_spy.deserialize_vanity_url = mock.Mock(return_value=vanity_url)

        assert await rest_client.fetch_vanity_url(StubModel(123)) == vanity_url

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_vanity_url.assert_called_once_with({"id": "789"})

    async def test_fetch_template(self, rest_client, serde_spy):
        expected_route = routes.GET_TEMPLATE.compile(template="kodfskoijsfikoiok")
        rest_client._request = mock.AsyncMock(return_value={"code": "KSDAOKSDKIO"})

        result = await rest_client.fetch_template("kodfskoijsfikoiok")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_template.assert_called_once_with({"code": "KSDAOKSDKIO"})

    async def test_fetch_guild_templates(self, rest_client, serde_spy):
        expected_route = routes.GET_GUILD_TEMPLATES.compile(guild=43123123)
        rest_client._request = mock.AsyncMock(return_value=[{"code": "jirefu98ai90w"}])

        result = await rest_client.fetch_guild_templates(StubModel(43123123))
        assert result == [serde_spy.deserialize_template.return_value]

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_template.assert_called_once_with({"code": "jirefu98ai90w"})

    async def test_sync_guild_template(self, rest_client, serde_spy):
        expected_route = routes.PUT_GUILD_TEMPLATE.compile(guild=431231, template="oeroeoeoeoeo")
        rest_client._request = mock.AsyncMock(return_value={"code": "ldsaosdokskdoa"})

        result = await rest_client.sync_guild_template(StubModel(431231), template="oeroeoeoeoeo")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_template.assert_called_once_with({"code": "ldsaosdokskdoa"})

    async def test_create_template_without_description(self, rest_client, serde_spy):
        expected_routes = routes.POST_GUILD_TEMPLATES.compile(guild=1235432)
        rest_client._request = mock.AsyncMock(return_value={"code": "94949sdfkds"})

        result = await rest_client.create_template(StubModel(1235432), "OKOKOK")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_routes, json={"name": "OKOKOK"})
        serde_spy.deserialize_template.assert_called_once_with({"code": "94949sdfkds"})

    async def test_create_template_with_description(self, rest_client, serde_spy):
        expected_route = routes.POST_GUILD_TEMPLATES.compile(guild=4123123)
        rest_client._request = mock.AsyncMock(return_value={"code": "76345345"})

        result = await rest_client.create_template(StubModel(4123123), "33", description="43123123")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json={"name": "33", "description": "43123123"})
        serde_spy.deserialize_template.assert_called_once_with({"code": "76345345"})

    async def test_edit_template_without_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_TEMPLATE.compile(guild=3412312, template="oeodsosda")
        rest_client._request = mock.AsyncMock(return_value={"code": "9493293ikiwopop"})

        result = await rest_client.edit_template(StubModel(3412312), "oeodsosda")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_route, json={})
        serde_spy.deserialize_template.assert_called_once_with({"code": "9493293ikiwopop"})

    async def test_edit_template_with_optionals(self, rest_client, serde_spy):
        expected_route = routes.PATCH_GUILD_TEMPLATE.compile(guild=34123122, template="oeodsosda2")
        rest_client._request = mock.AsyncMock(return_value={"code": "9493293ikiwopop"})

        result = await rest_client.edit_template(
            StubModel(34123122), "oeodsosda2", name="new name", description="i'm lazy"
        )
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(
            expected_route, json={"name": "new name", "description": "i'm lazy"}
        )
        serde_spy.deserialize_template.assert_called_once_with({"code": "9493293ikiwopop"})

    async def test_delete_template(self, rest_client, serde_spy):
        expected_route = routes.DELETE_GUILD_TEMPLATE.compile(guild=3123123, template="eoiesri9er99")
        rest_client._request = mock.AsyncMock(return_value={"code": "oeoekfgkdkf"})

        result = await rest_client.delete_template(StubModel(3123123), "eoiesri9er99")
        assert result is serde_spy.deserialize_template.return_value

        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_template.assert_called_once_with({"code": "oeoekfgkdkf"})

    async def test_fetch_scheduled_event(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.GET_GUILD_SCHEDULED_EVENT.compile(guild=453123, scheduled_event=222332323)
        rest_client._request = mock.AsyncMock(return_value={"id": "4949494949"})

        result = await rest_client.fetch_scheduled_event(StubModel(453123), StubModel(222332323))

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "4949494949"})
        rest_client._request.assert_awaited_once_with(expected_route, query={"with_user_count": "true"})

    async def test_fetch_scheduled_events(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.GET_GUILD_SCHEDULED_EVENTS.compile(guild=65234123)
        rest_client._request = mock.AsyncMock(return_value=[{"id": "494920234", "type": "1"}])

        result = await rest_client.fetch_scheduled_events(StubModel(65234123))

        assert result == [serde_spy.deserialize_scheduled_event.return_value]
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "494920234", "type": "1"})
        rest_client._request.assert_awaited_once_with(expected_route, query={"with_user_count": "true"})

    async def test_fetch_scheduled_events_handles_unrecognised_events(
        self, rest_client: rest.RESTClientImpl, serde_spy
    ):
        mock_event = mock.Mock()
        serde_spy.deserialize_scheduled_event.side_effect = [
            errors.UnrecognisedEntityError("evil laugh"),
            mock_event,
        ]
        expected_route = routes.GET_GUILD_SCHEDULED_EVENTS.compile(guild=65234123)
        rest_client._request = mock.AsyncMock(
            return_value=[{"id": "432234", "type": "1"}, {"id": "4939394", "type": "494949"}]
        )

        result = await rest_client.fetch_scheduled_events(StubModel(65234123))

        assert result == [mock_event]
        serde_spy.deserialize_scheduled_event.assert_has_calls(
            [mock.call({"id": "432234", "type": "1"}), mock.call({"id": "4939394", "type": "494949"})]
        )
        rest_client._request.assert_awaited_once_with(expected_route, query={"with_user_count": "true"})

    async def test_create_stage_event(self, rest_client: rest.RESTClientImpl, file_resource_patch, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=123321)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "MEOsdasdWWWWW"})

        result = await rest_client.create_stage_event(
            StubModel(123321),
            StubModel(7654345),
            "boob man",
            datetime.datetime(2001, 1, 1, 17, 42, 41, 891222, tzinfo=datetime.UTC),
            description="o",
            end_time=datetime.datetime(2002, 2, 2, 17, 42, 41, 891222, tzinfo=datetime.UTC),
            image="tksksk.txt",
            privacy_level=654134,
            recurrence_rule=scheduled_events.ScheduledEventRecurrenceRule(
                start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
                frequency=scheduled_events.ScheduledEventRecurrenceFrequency.WEEKLY,
                by_weekday=[scheduled_events.ScheduledEventRecurrenceWeekday.WEDNESDAY],
            ),
            reason="bye bye",
        )

        assert result is serde_spy.deserialize_scheduled_stage_event.return_value
        serde_spy.deserialize_scheduled_stage_event.assert_called_once_with({"id": "494949", "name": "MEOsdasdWWWWW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "channel_id": "7654345",
                "name": "boob man",
                "description": "o",
                "entity_type": scheduled_events.ScheduledEventType.STAGE_INSTANCE,
                "privacy_level": 654134,
                "scheduled_start_time": "2001-01-01T17:42:41.891222+00:00",
                "scheduled_end_time": "2002-02-02T17:42:41.891222+00:00",
                "recurrence_rule": {
                    "start": "2001-01-01T00:00:00+00:00",
                    "frequency": 2,
                    "interval": 1,
                    "by_weekday": [2],
                    "by_n_weekday": None,
                    "by_month": None,
                    "by_month_day": None,
                },
                "image": "some data",
            },
            reason="bye bye",
        )

    async def test_create_stage_event_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=234432234)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "MEOWWWWW"})

        result = await rest_client.create_stage_event(
            StubModel(234432234),
            StubModel(654234432),
            "boob man",
            datetime.datetime(2021, 3, 11, 17, 42, 41, 891222, tzinfo=datetime.UTC),
        )

        assert result is serde_spy.deserialize_scheduled_stage_event.return_value
        serde_spy.deserialize_scheduled_stage_event.assert_called_once_with({"id": "494949", "name": "MEOWWWWW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "channel_id": "654234432",
                "name": "boob man",
                "entity_type": scheduled_events.ScheduledEventType.STAGE_INSTANCE,
                "privacy_level": scheduled_events.EventPrivacyLevel.GUILD_ONLY,
                "scheduled_start_time": "2021-03-11T17:42:41.891222+00:00",
            },
            reason=serde.UNSET,
        )

    async def test_create_voice_event(self, rest_client: rest.RESTClientImpl, file_resource_patch, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=76234123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494942342439", "name": "MEOW"})

        result = await rest_client.create_voice_event(
            StubModel(76234123),
            StubModel(65243123),
            "boom man",
            datetime.datetime(2021, 3, 9, 13, 42, 41, 891222, tzinfo=datetime.UTC),
            description="hhhhh",
            end_time=datetime.datetime(2069, 3, 9, 13, 1, 41, 891222, tzinfo=datetime.UTC),
            image="meow.txt",
            privacy_level=6523123,
            recurrence_rule=scheduled_events.ScheduledEventRecurrenceRule(
                start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
                frequency=scheduled_events.ScheduledEventRecurrenceFrequency.WEEKLY,
                by_weekday=[scheduled_events.ScheduledEventRecurrenceWeekday.WEDNESDAY],
            ),
            reason="it was the {insert political part here}",
        )

        assert result is serde_spy.deserialize_scheduled_voice_event.return_value
        serde_spy.deserialize_scheduled_voice_event.assert_called_once_with({"id": "494942342439", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "channel_id": "65243123",
                "name": "boom man",
                "entity_type": scheduled_events.ScheduledEventType.VOICE,
                "privacy_level": 6523123,
                "scheduled_start_time": "2021-03-09T13:42:41.891222+00:00",
                "scheduled_end_time": "2069-03-09T13:01:41.891222+00:00",
                "description": "hhhhh",
                "recurrence_rule": {
                    "start": "2001-01-01T00:00:00+00:00",
                    "frequency": 2,
                    "interval": 1,
                    "by_weekday": [2],
                    "by_n_weekday": None,
                    "by_month": None,
                    "by_month_day": None,
                },
                "image": "some data",
            },
            reason="it was the {insert political part here}",
        )

    async def test_create_voice_event_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=76234123)
        rest_client._request = mock.AsyncMock(return_value={"id": "123321123", "name": "MEOW"})

        result = await rest_client.create_voice_event(
            StubModel(76234123),
            StubModel(65243123),
            "boom man",
            datetime.datetime(2021, 3, 9, 13, 42, 41, 891222, tzinfo=datetime.UTC),
        )

        assert result is serde_spy.deserialize_scheduled_voice_event.return_value
        serde_spy.deserialize_scheduled_voice_event.assert_called_once_with({"id": "123321123", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "channel_id": "65243123",
                "name": "boom man",
                "entity_type": scheduled_events.ScheduledEventType.VOICE,
                "privacy_level": scheduled_events.EventPrivacyLevel.GUILD_ONLY,
                "scheduled_start_time": "2021-03-09T13:42:41.891222+00:00",
            },
            reason=serde.UNSET,
        )

    async def test_create_external_event(self, rest_client: rest.RESTClientImpl, file_resource_patch, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=34232412)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "MerwwerEOW"})

        result = await rest_client.create_external_event(
            StubModel(34232412),
            "hi",
            "Outside",
            datetime.datetime(2021, 3, 6, 2, 42, 41, 891222, tzinfo=datetime.UTC),
            datetime.datetime(2023, 5, 6, 16, 42, 41, 891222, tzinfo=datetime.UTC),
            description="This is a description",
            image="icon.png",
            privacy_level=6454,
            recurrence_rule=scheduled_events.ScheduledEventRecurrenceRule(
                start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
                frequency=scheduled_events.ScheduledEventRecurrenceFrequency.WEEKLY,
                by_weekday=[scheduled_events.ScheduledEventRecurrenceWeekday.WEDNESDAY],
            ),
            reason="chairman meow",
        )

        assert result is serde_spy.deserialize_scheduled_external_event.return_value
        serde_spy.deserialize_scheduled_external_event.assert_called_once_with({"id": "494949", "name": "MerwwerEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "name": "hi",
                "entity_metadata": {"location": "Outside"},
                "entity_type": scheduled_events.ScheduledEventType.EXTERNAL,
                "privacy_level": 6454,
                "scheduled_start_time": "2021-03-06T02:42:41.891222+00:00",
                "scheduled_end_time": "2023-05-06T16:42:41.891222+00:00",
                "description": "This is a description",
                "recurrence_rule": {
                    "start": "2001-01-01T00:00:00+00:00",
                    "frequency": 2,
                    "interval": 1,
                    "by_weekday": [2],
                    "by_n_weekday": None,
                    "by_month": None,
                    "by_month_day": None,
                },
                "image": "some data",
            },
            reason="chairman meow",
        )

    async def test_create_external_event_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=34232412)
        rest_client._request = mock.AsyncMock(return_value={"id": "494923443249", "name": "MEOW"})

        result = await rest_client.create_external_event(
            StubModel(34232412),
            "hi",
            "Outside",
            datetime.datetime(2021, 3, 6, 2, 42, 41, 891222, tzinfo=datetime.UTC),
            datetime.datetime(2023, 5, 6, 16, 42, 41, 891222, tzinfo=datetime.UTC),
        )

        assert result is serde_spy.deserialize_scheduled_external_event.return_value
        serde_spy.deserialize_scheduled_external_event.assert_called_once_with({"id": "494923443249", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "name": "hi",
                "entity_metadata": {"location": "Outside"},
                "entity_type": scheduled_events.ScheduledEventType.EXTERNAL,
                "privacy_level": scheduled_events.EventPrivacyLevel.GUILD_ONLY,
                "scheduled_start_time": "2021-03-06T02:42:41.891222+00:00",
                "scheduled_end_time": "2023-05-06T16:42:41.891222+00:00",
            },
            reason=serde.UNSET,
        )

    async def test_edit_scheduled_event(self, rest_client: rest.RESTClientImpl, file_resource_patch, serde_spy):
        expected_route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=345543, scheduled_event=123321123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "MEO43345W"})

        result = await rest_client.edit_scheduled_event(
            StubModel(345543),
            StubModel(123321123),
            channel=StubModel(45423423),
            description="hihihi",
            entity_type=scheduled_events.ScheduledEventType.VOICE,
            image="icon.png",
            location="Trans-land",
            name="Nihongo",
            privacy_level=69,
            start_time=datetime.datetime(2022, 3, 6, 12, 42, 41, 891222, tzinfo=datetime.UTC),
            end_time=datetime.datetime(2022, 5, 6, 12, 42, 41, 891222, tzinfo=datetime.UTC),
            recurrence_rule=scheduled_events.ScheduledEventRecurrenceRule(
                start=datetime.datetime(2001, 1, 1, tzinfo=datetime.UTC),
                frequency=scheduled_events.ScheduledEventRecurrenceFrequency.WEEKLY,
                by_weekday=[scheduled_events.ScheduledEventRecurrenceWeekday.WEDNESDAY],
            ),
            status=64,
            reason="go home",
        )

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "494949", "name": "MEO43345W"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "channel_id": "45423423",
                "entity_metadata": {"location": "Trans-land"},
                "name": "Nihongo",
                "privacy_level": 69,
                "scheduled_start_time": "2022-03-06T12:42:41.891222+00:00",
                "scheduled_end_time": "2022-05-06T12:42:41.891222+00:00",
                "description": "hihihi",
                "entity_type": scheduled_events.ScheduledEventType.VOICE,
                "status": 64,
                "recurrence_rule": {
                    "start": "2001-01-01T00:00:00+00:00",
                    "frequency": 2,
                    "interval": 1,
                    "by_weekday": [2],
                    "by_n_weekday": None,
                    "by_month": None,
                    "by_month_day": None,
                },
                "image": "some data",
            },
            reason="go home",
        )

    async def test_edit_scheduled_event_with_null_fields(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=345543, scheduled_event=123321123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "ME222222OW"})

        result = await rest_client.edit_scheduled_event(
            StubModel(345543), StubModel(123321123), channel=None, description=None, end_time=None, recurrence_rule=None
        )

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "494949", "name": "ME222222OW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"channel_id": None, "description": None, "scheduled_end_time": None, "recurrence_rule": None},
            reason=serde.UNSET,
        )

    async def test_edit_scheduled_event_without_optionals(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=345543, scheduled_event=123321123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494123321949", "name": "MEOW"})

        result = await rest_client.edit_scheduled_event(StubModel(345543), StubModel(123321123))

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "494123321949", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)

    async def test_edit_scheduled_event_when_changing_to_external(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=345543, scheduled_event=123321123)
        rest_client._request = mock.AsyncMock(return_value={"id": "49342344949", "name": "MEOW"})

        result = await rest_client.edit_scheduled_event(
            StubModel(345543),
            StubModel(123321123),
            entity_type=scheduled_events.ScheduledEventType.EXTERNAL,
            channel=StubModel(5461231),
        )

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "49342344949", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"channel_id": "5461231", "entity_type": scheduled_events.ScheduledEventType.EXTERNAL},
            reason=serde.UNSET,
        )

    async def test_edit_scheduled_event_when_changing_to_external_and_channel_id_not_explicitly_passed(
        self, rest_client: rest.RESTClientImpl, serde_spy
    ):
        expected_route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=345543, scheduled_event=123321123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949", "name": "MEOW"})

        result = await rest_client.edit_scheduled_event(
            StubModel(345543), StubModel(123321123), entity_type=scheduled_events.ScheduledEventType.EXTERNAL
        )

        assert result is serde_spy.deserialize_scheduled_event.return_value
        serde_spy.deserialize_scheduled_event.assert_called_once_with({"id": "494949", "name": "MEOW"})
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={"channel_id": None, "entity_type": scheduled_events.ScheduledEventType.EXTERNAL},
            reason=serde.UNSET,
        )

    async def test_delete_scheduled_event(self, rest_client: rest.RESTClientImpl):
        expected_route = routes.DELETE_GUILD_SCHEDULED_EVENT.compile(guild=54531123, scheduled_event=123321123321)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_scheduled_event(StubModel(54531123), StubModel(123321123321))

        rest_client._request.assert_awaited_once_with(expected_route, reason=serde.UNSET)

    async def test_delete_scheduled_event_with_reason(self, rest_client: rest.RESTClientImpl):
        expected_route = routes.DELETE_GUILD_SCHEDULED_EVENT.compile(guild=54531123, scheduled_event=123321123321)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_scheduled_event(StubModel(54531123), StubModel(123321123321), reason="cancelled event")

        rest_client._request.assert_awaited_once_with(expected_route, reason="cancelled event")

    async def test_fetch_stage_instance(self, rest_client, serde_spy):
        expected_route = routes.GET_STAGE_INSTANCE.compile(channel=123)
        mock_payload = {
            "id": "8406",
            "guild_id": "19703",
            "channel_id": "123",
            "topic": "ur mom",
            "privacy_level": 1,
            "discoverable_disabled": False,
        }
        rest_client._request = mock.AsyncMock(return_value=mock_payload)

        result = await rest_client.fetch_stage_instance(channel=StubModel(123))

        assert result is serde_spy.deserialize_stage_instance.return_value
        rest_client._request.assert_called_once_with(expected_route)
        serde_spy.deserialize_stage_instance.assert_called_once_with(mock_payload)

    async def test_create_stage_instance(self, rest_client, serde_spy):
        expected_route = routes.POST_STAGE_INSTANCE.compile()
        expected_json = {"channel_id": "7334", "topic": "ur mom", "guild_scheduled_event_id": "3361203239"}
        mock_payload = {
            "id": "8406",
            "guild_id": "19703",
            "channel_id": "7334",
            "topic": "ur mom",
            "privacy_level": 2,
            "guild_scheduled_event_id": "3361203239",
            "discoverable_disabled": False,
        }
        rest_client._request = mock.AsyncMock(return_value=mock_payload)

        result = await rest_client.create_stage_instance(
            channel=StubModel(7334), topic="ur mom", scheduled_event_id=StubModel(3361203239), reason="testing"
        )

        assert result is serde_spy.deserialize_stage_instance.return_value
        rest_client._request.assert_called_once_with(expected_route, json=expected_json, reason="testing")
        serde_spy.deserialize_stage_instance.assert_called_once_with(mock_payload)

    async def test_edit_stage_instance(self, rest_client, serde_spy):
        expected_route = routes.PATCH_STAGE_INSTANCE.compile(channel=7334)
        expected_json = {"topic": "ur mom", "privacy_level": 2}
        mock_payload = {
            "id": "8406",
            "guild_id": "19703",
            "channel_id": "7334",
            "topic": "ur mom",
            "privacy_level": 2,
            "discoverable_disabled": False,
        }
        rest_client._request = mock.AsyncMock(return_value=mock_payload)

        result = await rest_client.edit_stage_instance(
            channel=StubModel(7334),
            topic="ur mom",
            privacy_level=stage_instances.StageInstancePrivacyLevel.GUILD_ONLY,
            reason="testing",
        )

        assert result is serde_spy.deserialize_stage_instance.return_value
        rest_client._request.assert_called_once_with(expected_route, json=expected_json, reason="testing")
        serde_spy.deserialize_stage_instance.assert_called_once_with(mock_payload)

    async def test_delete_stage_instance(self, rest_client):
        expected_route = routes.DELETE_STAGE_INSTANCE.compile(channel=7334)
        rest_client._request = mock.AsyncMock()

        await rest_client.delete_stage_instance(channel=StubModel(7334), reason="testing")

        rest_client._request.assert_called_once_with(expected_route, reason="testing")

    async def test_fetch_poll_voters(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.GET_POLL_ANSWER.compile(
            channel=StubModel(45874392), message=StubModel(398475938475), answer=StubModel(4)
        )

        rest_client._request = mock.AsyncMock(return_value={"users": [{"id": "1234"}]})

        await rest_client.fetch_poll_voters(
            StubModel(45874392), StubModel(398475938475), StubModel(4), after=StubModel(43587935), limit=6
        )

        serde_spy.deserialize_user.assert_called_once_with({"id": "1234"})

        rest_client._request.assert_awaited_once_with(expected_route, query={"after": "43587935", "limit": "6"})

    async def test_end_poll(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.POST_EXPIRE_POLL.compile(
            channel=StubModel(45874392), message=StubModel(398475938475), answer=StubModel(4)
        )

        message_obj = mock.Mock()

        rest_client._request = mock.AsyncMock(return_value={"id": "398475938475"})

        serde_spy.deserialize_message = mock.Mock(return_value=message_obj)

        response = await rest_client.end_poll(StubModel(45874392), StubModel(398475938475))

        rest_client._request.assert_awaited_once_with(expected_route)

        assert response is message_obj

    async def test_fetch_auto_mod_rules(self, rest_client: rest.RESTClientImpl, serde_spy):
        mock_payload_1 = {"id": "432123"}
        mock_payload_2 = {"id": "949494994"}
        mock_result_1 = mock.Mock()
        mock_result_2 = mock.Mock()
        serde_spy.deserialize_auto_mod_rule.side_effect = [mock_result_1, mock_result_2]
        expected_route = routes.GET_GUILD_AUTO_MODERATION_RULES.compile(guild=123321)
        rest_client._request = mock.AsyncMock(return_value=[mock_payload_1, mock_payload_2])

        result = await rest_client.fetch_auto_mod_rules(StubModel(123321))

        assert result == [mock_result_1, mock_result_2]
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_auto_mod_rule.assert_has_calls([mock.call(mock_payload_1), mock.call(mock_payload_2)])

    async def test_fetch_auto_mod_rule(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.GET_GUILD_AUTO_MODERATION_RULE.compile(guild=123321, rule=5443123)
        rest_client._request = mock.AsyncMock(return_value={"id": "442123"})

        result = await rest_client.fetch_auto_mod_rule(StubModel(123321), StubModel(5443123))

        assert result is serde_spy.deserialize_auto_mod_rule.return_value
        rest_client._request.assert_awaited_once_with(expected_route)
        serde_spy.deserialize_auto_mod_rule.assert_called_once_with(rest_client._request.return_value)

    async def test_create_auto_mod_rule(self, rest_client: rest.RESTClientImpl, serde_spy):
        mock_action = mock.Mock(special_endpoints.AutoModBlockMessageActionBuilder)
        expected_route = routes.POST_GUILD_AUTO_MODERATION_RULE.compile(guild=123321)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949494"})

        result = await rest_client.create_auto_mod_rule(
            StubModel(123321),
            name="meow",
            event_type=auto_mod.AutoModEventType.MESSAGE_SEND,
            trigger=special_endpoints.AutoModKeywordTriggerBuilder(keyword_filter=["hello", "world"]),
            actions=[mock_action],
            enabled=False,
            exempt_roles=[StubModel(4212), StubModel(43123)],
            exempt_channels=[StubModel(566), StubModel(333), StubModel(222)],
            reason="a reason meow",
        )

        assert result is serde_spy.deserialize_auto_mod_rule.return_value
        serde_spy.deserialize_auto_mod_rule.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "name": "meow",
                "event_type": 1,
                "trigger_type": 1,
                "trigger_metadata": {"keyword_filter": ["hello", "world"], "regex_patterns": [], "allow_list": []},
                "actions": [mock_action.build.return_value],
                "enabled": False,
                "exempt_roles": ["4212", "43123"],
                "exempt_channels": ["566", "333", "222"],
            },
            reason="a reason meow",
        )
        mock_action.build.assert_called_once_with()

    async def test_create_auto_mod_rule_partial(self, rest_client: rest.RESTClientImpl, serde_spy):
        mock_action = mock.Mock(special_endpoints.AutoModBlockMessageActionBuilder)
        expected_route = routes.POST_GUILD_AUTO_MODERATION_RULE.compile(guild=123321)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949494"})

        result = await rest_client.create_auto_mod_rule(
            StubModel(123321),
            name="meow",
            event_type=auto_mod.AutoModEventType.MESSAGE_SEND,
            trigger=special_endpoints.AutoModKeywordTriggerBuilder(keyword_filter=["hello", "world"]),
            actions=[mock_action],
        )

        assert result is serde_spy.deserialize_auto_mod_rule.return_value
        serde_spy.deserialize_auto_mod_rule.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "name": "meow",
                "event_type": 1,
                "trigger_type": 1,
                "trigger_metadata": {"keyword_filter": ["hello", "world"], "regex_patterns": [], "allow_list": []},
                "actions": [mock_action.build.return_value],
            },
            reason=serde.UNSET,
        )
        mock_action.build.assert_called_once_with()

    async def test_edit_auto_mod_rule(self, rest_client: rest.RESTClientImpl, serde_spy):
        mock_action = mock.Mock(special_endpoints.AutoModBlockMessageActionBuilder)
        expected_route = routes.PATCH_GUILD_AUTO_MODERATION_RULE.compile(guild=123321, rule=5412123)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949494"})

        result = await rest_client.edit_auto_mod_rule(
            StubModel(123321),
            StubModel(5412123),
            name="meow",
            event_type=auto_mod.AutoModEventType.MESSAGE_SEND,
            trigger=special_endpoints.AutoModKeywordTriggerBuilder(keyword_filter=["hello", "world"]),
            actions=[mock_action],
            enabled=False,
            exempt_roles=[StubModel(4545), StubModel(5656)],
            exempt_channels=[StubModel(555), StubModel(666), StubModel(777)],
            reason="nyaa nyaa",
        )

        assert result is serde_spy.deserialize_auto_mod_rule.return_value
        serde_spy.deserialize_auto_mod_rule.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(
            expected_route,
            json={
                "name": "meow",
                "event_type": 1,
                "trigger_metadata": {"keyword_filter": ["hello", "world"], "regex_patterns": [], "allow_list": []},
                "actions": [mock_action.build.return_value],
                "enabled": False,
                "exempt_roles": ["4545", "5656"],
                "exempt_channels": ["555", "666", "777"],
            },
            reason="nyaa nyaa",
        )
        mock_action.build.assert_called_once_with()

    async def test_edit_auto_mod_rule_partial(self, rest_client: rest.RESTClientImpl, serde_spy):
        expected_route = routes.PATCH_GUILD_AUTO_MODERATION_RULE.compile(guild=123321, rule=44332222)
        rest_client._request = mock.AsyncMock(return_value={"id": "494949494"})

        result = await rest_client.edit_auto_mod_rule(StubModel(123321), StubModel(44332222))

        assert result is serde_spy.deserialize_auto_mod_rule.return_value
        serde_spy.deserialize_auto_mod_rule.assert_called_once_with(rest_client._request.return_value)
        rest_client._request.assert_awaited_once_with(expected_route, json={}, reason=serde.UNSET)

    async def test_delete_auto_mod_rule(self, rest_client: rest.RESTClientImpl):
        expected_route = routes.DELETE_GUILD_AUTO_MODERATION_RULE.compile(guild=54123, rule=651234)
        rest_client._request = mock.AsyncMock()

        result = await rest_client.delete_auto_mod_rule(StubModel(54123), StubModel(651234), reason="ok hi")

        assert result is None
        rest_client._request.assert_awaited_once_with(expected_route, reason="ok hi")

    async def test_fetch_default_soundboard_sounds(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value=[{"sound_id": "1"}])

        result = await rest_client.fetch_default_soundboard_sounds()

        assert result == [serde_spy.deserialize_soundboard_sound.return_value]
        rest_client._request.assert_awaited_once_with(routes.GET_DEFAULT_SOUNDBOARD_SOUNDS.compile())
        serde_spy.deserialize_soundboard_sound.assert_called_once_with({"sound_id": "1"})

    async def test_fetch_guild_soundboard_sounds(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"items": [{"sound_id": "2"}]})

        result = await rest_client.fetch_guild_soundboard_sounds(StubModel(123))

        assert result == [serde_spy.deserialize_soundboard_sound.return_value]
        rest_client._request.assert_awaited_once_with(routes.GET_GUILD_SOUNDBOARD_SOUNDS.compile(guild=123))
        serde_spy.deserialize_soundboard_sound.assert_called_once_with({"sound_id": "2"})

    async def test_fetch_guild_soundboard_sound(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})

        result = await rest_client.fetch_guild_soundboard_sound(StubModel(123), StubModel(456))

        assert result is serde_spy.deserialize_soundboard_sound.return_value
        rest_client._request.assert_awaited_once_with(routes.GET_GUILD_SOUNDBOARD_SOUND.compile(guild=123, sound=456))

    async def test_create_soundboard_sound(self, rest_client, serde_spy):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"OggS\x00\x02some audio"

        result = await rest_client.create_soundboard_sound(
            StubModel(123), "yay", files.Bytes(data, "yay.ogg"), volume=0.5, emoji="🦆", reason="because"
        )

        assert result is serde_spy.deserialize_soundboard_sound.return_value
        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={
                "name": "yay",
                "volume": 0.5,
                "emoji_id": None,
                "emoji_name": "🦆",
                "sound": f"data:audio/ogg;base64,{base64.b64encode(data).decode()}",
            },
            reason="because",
        )

    async def test_create_soundboard_sound_without_emoji_and_volume(self, rest_client):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"ID3\x04\x00some audio"

        await rest_client.create_soundboard_sound(StubModel(123), "yay", files.Bytes(data, "yay.mp3"))

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:audio/mpeg;base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    @pytest.mark.parametrize(
        ("filename", "data", "mimetype"),
        [
            ("yay.mp3", b"ID3\x04\x00some audio", "audio/mpeg"),
            ("yay.mp3", b"\xff\xfb\x90\x00some audio", "audio/mpeg"),
            ("yay.ogg", b"OggS\x00\x02some audio", "audio/ogg"),
        ],
    )
    async def test_create_soundboard_sound_with_path(self, rest_client, tmp_path, filename, data, mimetype):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        path = tmp_path / filename
        path.write_bytes(data)

        await rest_client.create_soundboard_sound(StubModel(123), "yay", str(path))

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:{mimetype};base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    async def test_create_soundboard_sound_with_file(self, rest_client, tmp_path):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"OggS\x00\x02some audio"
        path = tmp_path / "yay.ogg"
        path.write_bytes(data)

        await rest_client.create_soundboard_sound(StubModel(123), "yay", files.File(path))

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:audio/ogg;base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    async def test_create_soundboard_sound_with_raw_bytes(self, rest_client):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"\xff\xfb\x90\x00some audio"

        await rest_client.create_soundboard_sound(StubModel(123), "yay", data)

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:audio/mpeg;base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    async def test_create_soundboard_sound_prefers_detected_type_over_the_stream_mimetype(self, rest_client):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"OggS\x00\x02some audio"

        await rest_client.create_soundboard_sound(
            StubModel(123), "yay", files.Bytes(data, "yay.txt", mimetype="text/plain")
        )

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:audio/ogg;base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    async def test_create_soundboard_sound_falls_back_to_the_stream_mimetype(self, rest_client):
        rest_client._executor = None
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})
        data = b"not a known header"

        await rest_client.create_soundboard_sound(
            StubModel(123), "yay", files.Bytes(data, "yay.bin", mimetype="audio/mpeg")
        )

        rest_client._request.assert_awaited_once_with(
            routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=123),
            json={"name": "yay", "sound": f"data:audio/mpeg;base64,{base64.b64encode(data).decode()}"},
            reason=serde.UNSET,
        )

    async def test_edit_soundboard_sound_with_custom_emoji(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})

        result = await rest_client.edit_soundboard_sound(
            StubModel(123), StubModel(456), name="new", emoji=snowflakes.Snowflake(789)
        )

        assert result is serde_spy.deserialize_soundboard_sound.return_value
        rest_client._request.assert_awaited_once_with(
            routes.PATCH_GUILD_SOUNDBOARD_SOUND.compile(guild=123, sound=456),
            json={"name": "new", "emoji_id": "789", "emoji_name": None},
            reason=serde.UNSET,
        )

    async def test_edit_soundboard_sound_clearing_volume_and_emoji(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})

        result = await rest_client.edit_soundboard_sound(StubModel(123), StubModel(456), volume=None, emoji=None)

        assert result is serde_spy.deserialize_soundboard_sound.return_value
        rest_client._request.assert_awaited_once_with(
            routes.PATCH_GUILD_SOUNDBOARD_SOUND.compile(guild=123, sound=456),
            json={"volume": None, "emoji_id": None, "emoji_name": None},
            reason=serde.UNSET,
        )

    async def test_edit_soundboard_sound_without_arguments(self, rest_client, serde_spy):
        rest_client._request = mock.AsyncMock(return_value={"sound_id": "456"})

        result = await rest_client.edit_soundboard_sound(StubModel(123), StubModel(456))

        assert result is serde_spy.deserialize_soundboard_sound.return_value
        rest_client._request.assert_awaited_once_with(
            routes.PATCH_GUILD_SOUNDBOARD_SOUND.compile(guild=123, sound=456), json={}, reason=serde.UNSET
        )

    async def test_delete_soundboard_sound(self, rest_client):
        rest_client._request = mock.AsyncMock()

        result = await rest_client.delete_soundboard_sound(StubModel(123), StubModel(456), reason="bye")

        assert result is None
        rest_client._request.assert_awaited_once_with(
            routes.DELETE_GUILD_SOUNDBOARD_SOUND.compile(guild=123, sound=456), reason="bye"
        )

    async def test_send_soundboard_sound(self, rest_client):
        rest_client._request = mock.AsyncMock()

        await rest_client.send_soundboard_sound(StubModel(111), StubModel(456), source_guild=StubModel(123))

        rest_client._request.assert_awaited_once_with(
            routes.POST_SEND_SOUNDBOARD_SOUND.compile(channel=111), json={"sound_id": "456", "source_guild_id": "123"}
        )

    async def test_send_soundboard_sound_without_source_guild(self, rest_client):
        rest_client._request = mock.AsyncMock()

        await rest_client.send_soundboard_sound(StubModel(111), StubModel(456))

        rest_client._request.assert_awaited_once_with(
            routes.POST_SEND_SOUNDBOARD_SOUND.compile(channel=111), json={"sound_id": "456"}
        )


@pytest.mark.asyncio
class TestRESTClientMsgspecEndToEnd:
    """Unmocked `msgspec` end-to-end deserialization and hydration tests on `RESTClientImpl`."""

    async def test_fetch_dm_channel_caches_dm_id(self, rest_client: rest.RESTClientImpl, mock_cache: mock.Mock) -> None:
        rest_client._request = mock.AsyncMock(
            return_value={
                "id": "555",
                "type": 1,
                "last_message_id": None,
                "recipients": [{"id": "99", "username": "alice", "discriminator": "0", "avatar": None}],
            }
        )
        ch = await rest_client.fetch_channel(555)
        assert isinstance(ch, channels.DMChannel)
        assert ch.recipient.id == 99
        mock_cache.set_dm_channel_id.assert_called_once_with(snowflakes.Snowflake(99), snowflakes.Snowflake(555))

    async def test_fetch_thread_member_hydrates_cached_guild_id(
        self, rest_client: rest.RESTClientImpl, mock_cache: mock.Mock
    ) -> None:
        mock_cache.get_thread.return_value = mock.Mock(guild_id=snowflakes.Snowflake(77))
        rest_client._request = mock.AsyncMock(
            return_value={
                "id": "200",
                "user_id": "99",
                "join_timestamp": "2025-01-01T00:00:00+00:00",
                "flags": 0,
                "member": {
                    "user": {"id": "99", "username": "alice", "discriminator": "0", "avatar": None},
                    "roles": [],
                    "joined_at": "2025-01-01T00:00:00+00:00",
                    "deaf": False,
                    "mute": False,
                },
            }
        )
        tm = await rest_client.fetch_thread_member(200, 99, with_member=True)
        assert tm.member is not None
        assert tm.member.guild_id == 77
        assert snowflakes.Snowflake(77) in tm.member.role_ids

    async def test_fetch_active_threads_and_integrations_hydrate_fields(self, rest_client: rest.RESTClientImpl) -> None:
        rest_client._request = mock.AsyncMock(
            return_value={
                "threads": [
                    {
                        "id": "200",
                        "type": 11,
                        "guild_id": "77",
                        "parent_id": "10",
                        "owner_id": "99",
                        "name": "thread",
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
                    }
                ],
                "members": [
                    {
                        "id": "200",
                        "user_id": "99",
                        "join_timestamp": "2025-01-01T00:00:00+00:00",
                        "flags": 0,
                    }
                ],
                "has_more": False,
            }
        )
        active = await rest_client.fetch_active_threads(77)
        assert len(active) == 1
        assert active[0].member is not None and active[0].member.user_id == 99

        rest_client._request = mock.AsyncMock(
            return_value=[
                {
                    "id": "300",
                    "name": "twitch",
                    "type": "twitch",
                    "enabled": True,
                    "account": {"id": "acc", "name": "Acc"},
                }
            ]
        )
        integrations = await rest_client.fetch_integrations(77)
        assert len(integrations) == 1
        assert integrations[0].guild_id == 77
