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
"""Implementation of a V10 compatible REST API for Discord.

This also includes implementations designed towards providing
RESTful functionality.
"""

from __future__ import annotations

__all__: typing.Sequence[str] = ("RESTApp", "RESTClientImpl")

import asyncio
import contextlib
import csv
import datetime
import hashlib
import http
import io
import logging
import math
import os
import platform
import sys
import typing
import urllib.parse

import aiohttp
import msgspec

from cord_mcp.discord import _about as about
from cord_mcp.discord import (
    applications,
    audit_logs,
    auto_mod,
    colors,
    emojis,
    errors,
    files,
    guilds,
    invites,
    iterators,
    locales,
    scheduled_events,
    serde,
    sessions,
    snowflakes,
    soundboard,
    stage_instances,
    templates,
    traits,
    urls,
    voices,
    webhooks,
)
from cord_mcp.discord import channels as channels_
from cord_mcp.discord import components as components_
from cord_mcp.discord import embeds as embeds_
from cord_mcp.discord import messages as messages_
from cord_mcp.discord import permissions as permissions_
from cord_mcp.discord import stickers as stickers_
from cord_mcp.discord import users as users_
from cord_mcp.discord.api import rest as rest_api
from cord_mcp.discord.api import special_endpoints
from cord_mcp.discord.impl import buckets as buckets_impl
from cord_mcp.discord.impl import client_properties as client_properties_impl
from cord_mcp.discord.impl import config as config_impl
from cord_mcp.discord.impl import rate_limits
from cord_mcp.discord.impl import special_endpoints as special_endpoints_impl
from cord_mcp.discord.internal import data_binding, deprecation, mentions, net, routes, time, ux

if typing.TYPE_CHECKING:
    import concurrent.futures
    import types
    from typing import Self

    from cord_mcp.discord.api import cache as cache_api

_LOGGER: typing.Final[logging.Logger] = logging.getLogger("cord_mcp.discord.rest")

_APPLICATION_JSON: typing.Final[str] = "application/json"
_TEXT_CSV: typing.Final[str] = "text/csv"
_AUTHORIZATION_HEADER: typing.Final[str] = sys.intern("Authorization")
_HTTP_USER_AGENT: typing.Final[str] = (
    f"DiscordBot ({about.__url__}, {about.__version__}) {about.__author__} "
    f"AIOHTTP/{aiohttp.__version__} "
    f"{platform.python_implementation()}/{platform.python_version()} {platform.system()} {platform.architecture()[0]}"
)
_USER_AGENT_HEADER: typing.Final[str] = sys.intern("User-Agent")
_ORIGIN_HEADER: typing.Final[str] = sys.intern("Origin")
_NO_ORIGIN_METHODS: typing.Final[frozenset[str]] = frozenset(("GET", "HEAD"))
_X_AUDIT_LOG_REASON_HEADER: typing.Final[str] = sys.intern("X-Audit-Log-Reason")
_X_RATELIMIT_BUCKET_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Bucket")
_X_RATELIMIT_LIMIT_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Limit")
_X_RATELIMIT_REMAINING_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Remaining")
_X_RATELIMIT_RESET_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Reset")
_X_RATELIMIT_RESET_AFTER_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Reset-After")
_X_RATELIMIT_SCOPE_HEADER: typing.Final[str] = sys.intern("X-RateLimit-Scope")
_RETRY_ERROR_CODES: typing.Final[frozenset[int]] = frozenset((500, 502, 503, 504))
_MAX_BACKOFF_DURATION: typing.Final[int] = 16
# JSON error code returned with a 202 when the search index is not yet available.
_SEARCH_NOT_INDEXED_ERROR_CODE: typing.Final[int] = 110000


class RESTApp(traits.ExecutorAware):
    """The base for a HTTP-only Discord application.

    This comprises of a shared TCP connector connection pool, and can have
    [`cord_mcp.discord.impl.rest.RESTClientImpl`][] instances for specific credentials acquired
    from it.

    Parameters
    ----------
    executor
        The executor to use for blocking file IO operations. If [`None`][]
        is passed, then the default [`concurrent.futures.ThreadPoolExecutor`][] for
        the [`asyncio.AbstractEventLoop`][] will be used instead.
    http_settings
        HTTP settings to use. Sane defaults are used if this is
        [`None`][].
    dumps
        The JSON encoder this application should use.
    loads
        The JSON decoder this application should use.
    max_rate_limit
        Maximum number of seconds to sleep for when rate limited. If a rate
        limit occurs that is longer than this value, then a
        [`cord_mcp.discord.errors.RateLimitTooLongError`][] will be raised instead of waiting.
        The same applies to the total wait for `429`s on a used-up bucket
        (see `max_retries`).

        This is provided since some endpoints may respond with non-sensible
        rate limits.

        Defaults to five minutes if unspecified.
    max_retries
        Maximum number of times a request will be retried after a `5xx`
        status or a connection error, and, counted separately, after a
        `429` rate limit. A `429` for a used-up bucket (`X-RateLimit-Scope: user`
        and no requests remaining) with a `retry_after` above 0 is waited out
        without counting, until the waits for such `429`s would add up to more
        than `max_rate_limit`; then [`cord_mcp.discord.errors.RateLimitTooLongError`][]
        is raised.

        Defaults to 3 if set to [`None`][].
    proxy_settings
        Proxy settings to use. If [`None`][] then no proxy configuration
        will be used.
    url
        The base URL for the API. You can generally leave this as being
        [`None`][] and the correct default API base URL will be generated.
    """

    __slots__ = (
        "_bucket_manager",
        "_client_session",
        "_dumps",
        "_executor",
        "_http_settings",
        "_loads",
        "_max_concurrent_requests",
        "_max_rate_limit",
        "_max_rate_limit_explicit",
        "_max_retries",
        "_min_request_interval",
        "_proxy_settings",
        "_url",
        "_user_safe_defaults",
    )

    def __init__(
        self,
        *,
        executor: concurrent.futures.Executor | None = None,
        http_settings: config_impl.HTTPSettings | None = None,
        dumps: data_binding.JSONEncoder = data_binding.default_json_dumps,
        loads: data_binding.JSONDecoder = data_binding.default_json_loads,
        max_concurrent_requests: int | None = None,
        max_rate_limit: float | None = None,
        max_retries: int = 3,
        min_request_interval: float | None = None,
        proxy_settings: config_impl.ProxySettings | None = None,
        user_safe_defaults: bool | None = None,
        url: str | None = None,
    ) -> None:
        self._http_settings = config_impl.HTTPSettings() if http_settings is None else http_settings
        self._proxy_settings = config_impl.ProxySettings() if proxy_settings is None else proxy_settings
        self._loads = loads
        self._dumps = dumps
        self._executor = executor
        self._max_retries = max_retries
        self._max_rate_limit = max_rate_limit
        self._max_rate_limit_explicit = max_rate_limit is not None
        self._max_concurrent_requests = max_concurrent_requests
        self._min_request_interval = min_request_interval
        self._user_safe_defaults = user_safe_defaults
        self._url = url
        self._bucket_manager = buckets_impl.RESTBucketManager(300.0 if max_rate_limit is None else max_rate_limit)
        self._client_session: aiohttp.ClientSession | None = None

    @property
    @typing.override
    def executor(self) -> concurrent.futures.Executor | None:
        return self._executor

    @property
    def http_settings(self) -> config_impl.HTTPSettings:
        return self._http_settings

    @property
    def proxy_settings(self) -> config_impl.ProxySettings:
        return self._proxy_settings

    async def start(self) -> None:
        if self._client_session:
            msg = "Rest app has already been started"
            raise errors.ComponentStateConflictError(msg)

        self._bucket_manager.start()
        self._client_session = net.create_client_session(
            connector=net.create_tcp_connector(self._http_settings),
            connector_owner=True,  # Ensure closing the TCP connector
            http_settings=self._http_settings,
            raise_for_status=False,
            trust_env=self._proxy_settings.trust_env,
        )

    async def close(self) -> None:
        if self._client_session is None:
            msg = "Rest app is not running"
            raise errors.ComponentStateConflictError(msg)

        await self._client_session.close()
        await self._bucket_manager.close()

    @typing.overload
    def acquire(self, token: None = None) -> RESTClientImpl: ...

    @typing.overload
    def acquire(
        self, token: str, token_type: str | applications.TokenType = applications.TokenType.BEARER
    ) -> RESTClientImpl: ...

    def acquire(
        self, token: str | None = None, token_type: str | applications.TokenType | None = None
    ) -> RESTClientImpl:
        """Acquire an instance of this REST client.

        !!! note
            The returned REST client should be started before it can be used,
            either by calling [`cord_mcp.discord.impl.rest.RESTClientImpl.start`][] or by using it as an
            asynchronous context manager.

        Examples
        --------
        ```py
        rest_app = RESTApp()
        await rest_app.start()

        # Using the returned client as a context manager to implicitly start
        # and stop it.
        async with rest_app.acquire("A token", "Bot") as client:
            user = await client.fetch_my_user()

        await rest_app.close()
        ```

        Parameters
        ----------
        token
            The bot, user, or bearer token. If no token is to be used,
            this can be undefined.
        token_type
            The type of token in use. This should only be passed when [`str`][]
            is passed for `token`, can be `"Bot"`, `"User"`, or `"Bearer"` and will be
            defaulted to `"Bearer"` in this situation.

            This should be left as [`None`][] when [`None`][] is passed for
            `token`.

        Returns
        -------
        RESTClientImpl
            An instance of the REST client.

        Raises
        ------
        ValueError
            If `token_type` is provided when a token strategy is passed for `token`.
        """
        if not self._client_session:
            msg = "Rest app is not running so it cannot be interacted with"
            raise errors.ComponentStateConflictError(msg)

        if isinstance(token, str):
            token = token.strip()

            if token_type is None:
                token_type = applications.TokenType.BEARER

        return RESTClientImpl(
            cache=None,
            executor=self._executor,
            http_settings=self._http_settings,
            max_concurrent_requests=self._max_concurrent_requests,
            max_rate_limit=self._max_rate_limit,
            max_rate_limit_explicit=self._max_rate_limit_explicit,
            max_retries=self._max_retries,
            min_request_interval=self._min_request_interval,
            proxy_settings=self._proxy_settings,
            user_safe_defaults=self._user_safe_defaults,
            loads=self._loads,
            dumps=self._dumps,
            token=token,
            token_type=token_type,
            rest_url=self._url,
            bucket_manager=self._bucket_manager,
            bucket_manager_owner=False,
            client_session=self._client_session,
            client_session_owner=False,
        )


def _parse_retry_after(raw: object) -> float | None:
    if not isinstance(raw, str | int | float):
        return None
    try:
        value = float(raw)
    except OverflowError, ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _parse_bucket_headers(headers: typing.Mapping[str, str]) -> tuple[int, int, float, float] | None:
    try:
        limit = int(headers.get(_X_RATELIMIT_LIMIT_HEADER, "1"))
        remaining = int(headers.get(_X_RATELIMIT_REMAINING_HEADER, "1"))
        reset_at = float(headers.get(_X_RATELIMIT_RESET_HEADER, "0"))
        reset_after = float(headers.get(_X_RATELIMIT_RESET_AFTER_HEADER, "0"))
    except ValueError:
        return None
    if not math.isfinite(reset_at) or not math.isfinite(reset_after) or reset_after < 0:
        return None
    return limit, remaining, reset_at, reset_after


def _is_used_up_bucket(headers: typing.Mapping[str, str]) -> bool:
    if headers.get(_X_RATELIMIT_SCOPE_HEADER) != "user":
        return False
    try:
        return int(headers.get(_X_RATELIMIT_REMAINING_HEADER, "1")) <= 0
    except ValueError:
        return False


def _bucket_auth_key(token: str) -> str:
    # Discord rate-limits per account, so every token of one account must share its buckets.
    try:
        return f"account:{applications.get_token_id(token)}"
    except ValueError:
        return f"token:{hashlib.sha256(token.encode()).hexdigest()[:16]}"


def _stringify_http_message(headers: data_binding.Headers, body: bytes | None) -> str:
    string = "\n".join(
        f"    {name}: {value}" if name != _AUTHORIZATION_HEADER else f"    {name}: **REDACTED TOKEN**"
        for name, value in headers.items()
    )

    if body:
        string += "\n\n    "
        string += body.decode(errors="replace")

    return string


async def _read_body_for_trace(response: aiohttp.ClientResponse) -> bytes | None:
    try:
        return await response.read()
    except (TimeoutError, aiohttp.ClientError) as ex:
        # Re-arm the error so the request's own read fails exactly as it would without TRACE logging.
        response.content.set_exception(ex)
        return None


def _serialize_color_gradient(gradient: colors.ColorGradient, /) -> data_binding.JSONObject:
    return {
        "primary_color": int(gradient.primary_color),
        "secondary_color": int(gradient.secondary_color) if gradient.secondary_color is not None else None,
        "tertiary_color": int(gradient.tertiary_color) if gradient.tertiary_color is not None else None,
    }


def _put_emoji(body: data_binding.JSONObjectBuilder, emoji: str | emojis.Emoji | snowflakes.Snowflake | None) -> None:
    if emoji is None:
        body.put("emoji_id", None)
        body.put("emoji_name", None)
    elif isinstance(emoji, (int, emojis.CustomEmoji)):
        body.put_snowflake("emoji_id", emoji)
        body.put("emoji_name", None)
    else:
        body.put("emoji_id", None)
        body.put("emoji_name", str(emoji))


def _guess_sound_mimetype(data: bytes, /) -> str | None:
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    return None


def _transform_emoji_to_url_format(
    emoji: str | emojis.Emoji, emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]], /
) -> str:
    if isinstance(emoji, emojis.Emoji):
        if emoji_id is not msgspec.UNSET:
            msg = "emoji_id shouldn't be passed when an Emoji object is passed for emoji"
            raise ValueError(msg)

        return emoji.url_name

    if emoji_id is not msgspec.UNSET:
        return f"{emoji}:{snowflakes.Snowflake(emoji_id)}"

    return emoji


@typing.overload
def _to_searchable_snowflake_str(value: msgspec.UnsetType, /) -> msgspec.UnsetType: ...


@typing.overload
def _to_searchable_snowflake_str(
    value: snowflakes.SearchableSnowflakeishOr[snowflakes.Unique | guilds.Member], /
) -> str: ...


def _to_searchable_snowflake_str(
    value: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique | guilds.Member]], /
) -> serde.UnsetOr[str]:
    if value is msgspec.UNSET:
        return msgspec.UNSET

    if isinstance(value, datetime.datetime):
        return str(snowflakes.Snowflake.from_datetime(value))

    return str(int(value))


def _invite_code(invite: invites.InviteCode | str, /) -> str:
    return invite if isinstance(invite, str) else invite.code


def _build_target_users_file(
    users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member], /
) -> files.Resource[files.AsyncReader]:
    # Discord documents this as "a csv file with a single column of user IDs", so no header is written.
    buffer = io.StringIO(newline="")
    csv.writer(buffer).writerows((snowflakes.Snowflake(user),) for user in users)

    return files.ensure_resource(files.Bytes(buffer.getvalue().encode(), "target_users.csv", _TEXT_CSV))


def _parse_target_users_file(data: bytes, /) -> typing.Sequence[snowflakes.Snowflake]:
    # Unlike the uploaded file, the returned file is documented to carry a `user_id` header.
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    return [snowflakes.Snowflake(row["user_id"]) for row in reader]


def _serialize_recurrence_rule(rule: scheduled_events.ScheduledEventRecurrenceRule, /) -> data_binding.JSONObject:
    # count, end and by_year_day are deliberately not serialized as the API
    # doesn't allow them to be set externally.
    payload = data_binding.JSONObjectBuilder()
    payload.put("start", rule.start, conversion=datetime.datetime.isoformat)
    payload.put("frequency", int(rule.frequency))
    payload.put("interval", rule.interval)
    payload.put_array("by_weekday", rule.by_weekday, conversion=int)
    payload.put_array(
        "by_n_weekday", rule.by_n_weekday, conversion=lambda n_weekday: {"n": n_weekday.n, "day": int(n_weekday.day)}
    )
    payload.put_array("by_month", rule.by_month, conversion=int)
    payload.put_array("by_month_day", rule.by_month_day)
    return payload


def _build_prompts(
    prompts: typing.Sequence[special_endpoints.GuildOnboardingPromptBuilder],
) -> list[typing.MutableMapping[str, typing.Any]]:
    prompt_bodys: list[typing.MutableMapping[str, typing.Any]] = []
    for index, prompt in enumerate(prompts):
        if prompt.id is msgspec.UNSET:
            prompt.set_id(index)
        prompt_bodys.append(prompt.build())
    return prompt_bodys


def _serialize_permission_overwrite(overwrite: channels_.PermissionOverwrite, /) -> data_binding.JSONObject:
    return {
        "id": str(int(overwrite.id)),
        "type": int(overwrite.type),
        "allow": str(int(overwrite.allow)),
        "deny": str(int(overwrite.deny)),
    }


def _serialize_forum_tag(tag: channels_.ForumTag, /) -> data_binding.JSONObject:
    payload: dict[str, data_binding.JSONish] = {
        "name": tag.name,
        "moderated": tag.moderated,
        "emoji_id": str(tag.emoji_id) if tag.emoji_id else None,
        "emoji_name": str(tag.unicode_emoji) if tag.unicode_emoji else None,
    }
    if tag.id:
        payload["id"] = str(tag.id)
    return payload


def _serialize_shared_client_theme(theme: messages_.SharedClientTheme, /) -> data_binding.JSONObject:
    return {
        "colors": [color.raw_hex_code for color in theme.colors],
        "gradient_angle": theme.gradient_angle,
        "base_mix": theme.base_mix,
        "base_theme": int(theme.base_theme) if theme.base_theme is not None else None,
    }


def _serialize_welcome_channel(channel: guilds.WelcomeChannel, /) -> data_binding.JSONObject:
    return {
        "channel_id": str(channel.channel_id),
        "description": channel.description,
        "emoji_id": str(channel.emoji_id) if channel.emoji_id else None,
        "emoji_name": str(channel.emoji_name) if channel.emoji_name else None,
    }


class RESTClientImpl(rest_api.RESTClient):
    """Implementation of the V10-compatible Discord HTTP API."""

    __slots__ = (
        "_bucket_auth_key",
        "_bucket_manager",
        "_bucket_manager_owner",
        "_cache",
        "_client_session",
        "_client_session_owner",
        "_close_event",
        "_dumps",
        "_executor",
        "_http_settings",
        "_last_request_at",
        "_loads",
        "_max_concurrent_requests",
        "_max_rate_limit_explicit",
        "_max_retries",
        "_min_request_interval",
        "_proxy_settings",
        "_request_semaphore",
        "_rest_url",
        "_token",
        "_token_type",
    )

    def __init__(
        self,
        *,
        cache: cache_api.MutableCache | None,
        executor: concurrent.futures.Executor | None,
        http_settings: config_impl.HTTPSettings,
        bucket_manager: buckets_impl.RESTBucketManager | None = None,
        bucket_manager_owner: bool = True,
        client_session: aiohttp.ClientSession | None = None,
        client_session_owner: bool = True,
        max_concurrent_requests: int | None = None,
        max_rate_limit: float | None = None,
        max_rate_limit_explicit: bool = False,
        max_retries: int = 3,
        min_request_interval: float | None = None,
        proxy_settings: config_impl.ProxySettings,
        user_safe_defaults: bool | None = None,
        dumps: data_binding.JSONEncoder = data_binding.default_json_dumps,
        loads: data_binding.JSONDecoder = data_binding.default_json_loads,
        token: str | None,
        token_type: applications.TokenType | str | None,
        rest_url: str | None,
    ) -> None:
        if max_retries > 5:
            msg = "'max_retries' must be below or equal to 5"
            raise ValueError(msg)

        if client_session_owner is False and client_session is None:
            msg = (
                "Cannot delegate ownership of unknown client session [client_session_owner=False, client_session=None]"
            )
            raise ValueError(msg)
        if bucket_manager_owner is False and bucket_manager is None:
            msg = (
                "Cannot delegate ownership of unknown bucket manager [bucket_manager_owner=False, bucket_manager=None]"
            )
            raise ValueError(msg)

        self._cache = cache
        self._executor = executor
        self._http_settings = http_settings
        self._max_retries = max_retries
        self._max_rate_limit_explicit = max_rate_limit_explicit or max_rate_limit is not None
        self._proxy_settings = proxy_settings
        self._dumps = dumps
        self._loads = loads
        self._bucket_manager = (
            buckets_impl.RESTBucketManager(300.0 if max_rate_limit is None else max_rate_limit)
            if bucket_manager is None
            else bucket_manager
        )
        self._bucket_manager_owner = bucket_manager_owner
        self._bucket_auth_key = "anonymous"
        self._client_session = client_session
        self._client_session_owner = client_session_owner
        self._close_event: asyncio.Event | None = None
        self._max_concurrent_requests = max_concurrent_requests
        self._min_request_interval = min_request_interval
        self._request_semaphore: asyncio.Semaphore | None = None
        self._last_request_at = 0.0

        self._token: str | None = None
        self._token_type: str | None = None
        if isinstance(token, str):
            if token_type is None:
                msg = "Token type required when a str is passed for `token`"
                raise ValueError(msg)

            resolved_token_type = applications.TokenType(token_type.title())
            self._bucket_auth_key = _bucket_auth_key(token)
            self._token = (
                token if resolved_token_type == applications.TokenType.USER else f"{token_type.title()} {token}"
            )
            self._token_type = resolved_token_type
            if user_safe_defaults or (
                user_safe_defaults is None
                and resolved_token_type in (applications.TokenType.USER, applications.TokenType.BEARER)
            ):
                self.apply_safe_defaults()

        # While passing files.URL for rest_url is not officially supported, this is still
        # casted to string here to avoid confusing issues passing a URL here could lead to.
        self._rest_url = str(rest_url) if rest_url is not None else urls.REST_API_URL

    @property
    @typing.override
    def is_alive(self) -> bool:
        return self._close_event is not None

    @property
    @typing.override
    def http_settings(self) -> config_impl.HTTPSettings:
        return self._http_settings

    @property
    @typing.override
    def proxy_settings(self) -> config_impl.ProxySettings:
        return self._proxy_settings

    @property
    @typing.override
    def token_type(self) -> str | applications.TokenType | None:
        return self._token_type

    def apply_safe_defaults(self) -> None:
        """Apply conservative pacing where no explicit values were given."""
        if self._max_concurrent_requests is None:
            self._max_concurrent_requests = 2
        if self._min_request_interval is None:
            self._min_request_interval = 0.1
        if self._bucket_manager_owner and not self._max_rate_limit_explicit:
            self._bucket_manager.max_rate_limit = 900.0
        if self._close_event is not None and self._request_semaphore is None:
            self._request_semaphore = self._create_request_semaphore()

    def _create_request_semaphore(self) -> asyncio.Semaphore | None:
        limit = self._max_concurrent_requests
        return asyncio.Semaphore(limit) if limit is not None and limit > 0 else None

    def set_token(self, token: str) -> None:
        """Replace the authentication token, e.g. after Discord rotated it in `READY`."""
        if self._token_type in (None, applications.TokenType.USER):
            self._token = token
        else:
            self._token = f"{self._token_type} {token}"

    @typing.override
    async def close(self) -> None:
        """Close the HTTP client and any open HTTP connections."""
        if not self._close_event or not self._client_session:
            msg = "Cannot close an inactive REST client"
            raise errors.ComponentStateConflictError(msg)

        self._close_event.set()
        self._close_event = None

        if self._client_session_owner:
            await self._client_session.close()
            self._client_session = None

        if self._bucket_manager_owner:
            await self._bucket_manager.close()

    def start(self) -> None:
        """Start the HTTP client.

        !!! note
            This must be called within an active event loop.

        Raises
        ------
        RuntimeError
            If this is called in an environment without an active event loop.
        """
        if self._close_event:
            msg = "Cannot start a REST Client which is already alive"
            raise errors.ComponentStateConflictError(msg)

        # Assert is in running loop
        asyncio.get_running_loop()

        self._close_event = asyncio.Event()
        self._request_semaphore = self._create_request_semaphore()

        if self._client_session_owner:
            self._client_session = net.create_client_session(
                connector=net.create_tcp_connector(self._http_settings),
                connector_owner=True,  # Ensure closing the TCP connector
                http_settings=self._http_settings,
                raise_for_status=False,
                trust_env=self._proxy_settings.trust_env,
            )

        if self._bucket_manager_owner:
            self._bucket_manager.start()

    async def __aenter__(self) -> Self:
        self.start()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: types.TracebackType | None
    ) -> None:
        await self.close()

    # These are only included at runtime in-order to avoid the model being typed as a synchronous context manager.
    if not typing.TYPE_CHECKING:

        def __enter__(self) -> typing.NoReturn:
            # This is async only.
            cls = type(self)
            msg = f"{cls.__module__}.{cls.__qualname__} is async-only, did you mean 'async with'?"
            raise TypeError(msg) from None

        def __exit__(
            self,
            exc_type: type[BaseException] | None,
            exc_val: BaseException | None,
            exc_tb: types.TracebackType | None,
        ) -> None:
            return None

    @typing.overload
    async def _request(
        self,
        compiled_route: routes.CompiledRoute,
        *,
        query: data_binding.StringMapBuilder | None = None,
        form_builder: data_binding.URLEncodedFormBuilder | None = None,
        json: data_binding.JSONObjectBuilder | data_binding.JSONArray | None = None,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
        auth: serde.UnsetNoneOr[str] = msgspec.UNSET,
        expect_json: typing.Literal[True] = True,
    ) -> data_binding.JSONObject | data_binding.JSONArray | None: ...

    @typing.overload
    async def _request(
        self,
        compiled_route: routes.CompiledRoute,
        *,
        query: data_binding.StringMapBuilder | None = None,
        form_builder: data_binding.URLEncodedFormBuilder | None = None,
        json: data_binding.JSONObjectBuilder | data_binding.JSONArray | None = None,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
        auth: serde.UnsetNoneOr[str] = msgspec.UNSET,
        expect_json: typing.Literal[False],
    ) -> bytes | None: ...

    # We rather keep everything we can here inline.
    @typing.final
    async def _request(
        self,
        compiled_route: routes.CompiledRoute,
        *,
        query: data_binding.StringMapBuilder | None = None,
        form_builder: data_binding.URLEncodedFormBuilder | None = None,
        json: data_binding.JSONObjectBuilder | data_binding.JSONArray | None = None,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
        auth: serde.UnsetNoneOr[str] = msgspec.UNSET,
        expect_json: bool = True,
    ) -> data_binding.JSONObject | data_binding.JSONArray | bytes | None:
        return await self._request_inner(
            compiled_route,
            query=query,
            form_builder=form_builder,
            json=json,
            reason=reason,
            auth=auth,
            expect_json=expect_json,
        )

    @contextlib.asynccontextmanager
    async def _request_slot(self, compiled_route: routes.CompiledRoute) -> typing.AsyncGenerator[aiohttp.ClientSession]:
        semaphore = self._request_semaphore
        async with semaphore if semaphore is not None else contextlib.nullcontext():
            await self._pace_request(compiled_route)
            session = self._client_session
            # A slot of the semaphore that a restart replaced does not count against the new limit.
            stale_slot = semaphore is not None and semaphore is not self._request_semaphore
            if self._close_event is None or session is None or stale_slot:
                msg = "Cannot use an inactive REST client"
                raise errors.ComponentStateConflictError(msg)
            yield session

    async def _pace_request(self, compiled_route: routes.CompiledRoute) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self._bucket_manager.acquire_global(compiled_route)
            interval = self._min_request_interval
            if not interval or interval <= 0:
                return
            now = loop.time()
            if not self._last_request_at or now - self._last_request_at >= interval:
                self._last_request_at = now
                return
            await asyncio.sleep(self._last_request_at + interval - now)

    @typing.final
    async def _request_inner(
        self,
        compiled_route: routes.CompiledRoute,
        *,
        query: data_binding.StringMapBuilder | None = None,
        form_builder: data_binding.URLEncodedFormBuilder | None = None,
        json: data_binding.JSONObjectBuilder | data_binding.JSONArray | None = None,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
        auth: serde.UnsetNoneOr[str] = msgspec.UNSET,
        expect_json: bool = True,
    ) -> data_binding.JSONObject | data_binding.JSONArray | bytes | None:
        # Make a ratelimit-protected HTTP request to an endpoint and expect some form of
        # JSON response, unless `expect_json` is `False`, in which case the raw body is
        # returned instead.
        if not self._close_event:
            msg = "Cannot use an inactive REST client"
            raise errors.ComponentStateConflictError(msg)

        uses_client_token = auth is msgspec.UNSET
        bucket_auth = self._bucket_auth_key if uses_client_token or auth == self._token else auth

        data: aiohttp.BytesPayload | aiohttp.FormData | None = None
        if json is not None:
            if form_builder:
                msg = "Can only provide one of 'json' or 'form_builder', not both"
                raise ValueError(msg)

            data = data_binding.JSONPayload(json, dumps=self._dumps)

        url = compiled_route.create_url(self._rest_url)

        request_stack = contextlib.AsyncExitStack()
        response_stack = contextlib.AsyncExitStack()
        # This is initiated the first time we time out or hit a 5xx error to
        # save a little memory when nothing goes wrong
        backoff: rate_limits.ExponentialBackOff | None = None
        retry_count = 0
        rate_limit_retry_count = 0
        used_up_wait = 0.0
        trace_logging_enabled = _LOGGER.isEnabledFor(ux.TRACE)

        while True:
            async with response_stack:
                try:
                    browser_headers = (
                        (await client_properties_impl.get_client_properties()).http_headers
                        if self._token_type is applications.TokenType.USER
                        else None
                    )
                    if form_builder:
                        data = await form_builder.build(request_stack, executor=self._executor)

                    if compiled_route.route.has_ratelimits:
                        await request_stack.enter_async_context(
                            self._bucket_manager.acquire_bucket(compiled_route, bucket_auth)
                        )

                    # The slot stays held until the response is consumed, so concurrency limits cover body reads.
                    session = await response_stack.enter_async_context(self._request_slot(compiled_route))

                    headers = data_binding.StringMapBuilder()
                    if browser_headers is None:
                        headers.put(_USER_AGENT_HEADER, _HTTP_USER_AGENT)
                    else:
                        headers.extend(browser_headers)
                        # Browsers omit Origin on same-origin GET and HEAD requests (Fetch spec).
                        if compiled_route.method not in _NO_ORIGIN_METHODS:
                            headers.put(_ORIGIN_HEADER, urls.BASE_URL)
                    # As per the docs, UTF-8 characters are only supported here if it's url-encoded.
                    headers.put(_X_AUDIT_LOG_REASON_HEADER, reason, conversion=urllib.parse.quote)
                    request_auth = self._token if uses_client_token else auth
                    if request_auth:
                        headers[_AUTHORIZATION_HEADER] = request_auth

                    if trace_logging_enabled:
                        uuid = time.uuid()
                        _LOGGER.log(
                            ux.TRACE,
                            "%s %s %s\n%s",
                            uuid,
                            compiled_route.method,
                            url,
                            _stringify_http_message(headers, self._dumps(json)) if json else None,
                        )
                        start = time.time()

                    # Make the request.
                    response = await response_stack.enter_async_context(
                        session.request(
                            compiled_route.method,
                            url,
                            headers=headers,
                            params=query,
                            data=data,
                            allow_redirects=self._http_settings.max_redirects is not None,
                            # Ignored by aiohttp when redirects are disabled, but it must be an int
                            max_redirects=self._http_settings.max_redirects or 0,
                            proxy=self._proxy_settings.url,
                            proxy_headers=self._proxy_settings.all_headers,
                        )
                    )

                    if trace_logging_enabled:
                        time_taken = (time.time() - start) * 1_000  # pyright: ignore[reportPossiblyUnboundVariable]
                        _LOGGER.log(
                            ux.TRACE,
                            "%s %s %s in %sms\n%s",
                            uuid,  # pyright: ignore[reportPossiblyUnboundVariable]
                            response.status,
                            response.reason,
                            time_taken,
                            _stringify_http_message(response.headers, await _read_body_for_trace(response)),
                        )

                    # Ensure we are not rate limited, and update rate limiting headers where appropriate.
                    time_before_retry = await self._parse_ratelimits(compiled_route, bucket_auth, response)

                except (TimeoutError, aiohttp.ClientConnectionError) as ex:
                    if retry_count >= self._max_retries:
                        raise errors.HTTPError(message=str(ex)) from ex

                    if backoff is None:
                        backoff = rate_limits.ExponentialBackOff(maximum=_MAX_BACKOFF_DURATION)

                    sleep_time = next(backoff)
                    _LOGGER.warning(
                        "Connection error (%s), backing off for %.2fs and retrying. Retries remaining: %s",
                        type(ex).__name__,
                        sleep_time,
                        self._max_retries - retry_count,
                    )
                    retry_count += 1

                    await response_stack.aclose()
                    await asyncio.sleep(sleep_time)
                    continue

                finally:
                    await request_stack.aclose()

                if time_before_retry is not None:
                    # The cap is for 429s we cannot explain; a used-up bucket frees up after retry_after, unless
                    # another user of the token keeps it used up, so those waits are bounded in time instead.
                    if time_before_retry > 0 and _is_used_up_bucket(response.headers):
                        used_up_wait += time_before_retry
                        if used_up_wait > self._bucket_manager.max_rate_limit:
                            raise errors.RateLimitTooLongError(
                                route=compiled_route,
                                is_global=False,
                                retry_after=used_up_wait,
                                max_retry_after=self._bucket_manager.max_rate_limit,
                                reset_at=time.time() + time_before_retry,
                                limit=None,
                                period=None,
                            )
                    elif rate_limit_retry_count >= self._max_retries:
                        raise await net.generate_error_response(response)
                    else:
                        rate_limit_retry_count += 1
                    await response_stack.aclose()
                    await asyncio.sleep(time_before_retry)
                    continue

                # Don't bother processing any further if we got NO CONTENT. There's not anything
                # to check.
                if response.status == http.HTTPStatus.NO_CONTENT:
                    return None

                # Handle the response when everything went good
                if 200 <= response.status < 300:
                    if not expect_json:
                        return await response.read()

                    if response.content_type == _APPLICATION_JSON:
                        # Only deserializing here stops Cloudflare shenanigans messing us around.
                        return self._loads(await response.read())

                    real_url = str(response.real_url)
                    msg = f"Expected JSON [{response.content_type=}, {real_url=}]"
                    raise errors.HTTPError(msg)

                # Handling 5xx errors
                if response.status in _RETRY_ERROR_CODES and retry_count < self._max_retries:
                    if not backoff:
                        backoff = rate_limits.ExponentialBackOff(maximum=_MAX_BACKOFF_DURATION)

                    sleep_time = next(backoff)
                    retry_count += 1
                    _LOGGER.warning(
                        "Received status %s on request, backing off for %.2fs and retrying. Retries remaining: %s",
                        response.status,
                        sleep_time,
                        self._max_retries - retry_count,
                    )

                    await response_stack.aclose()
                    await asyncio.sleep(sleep_time)
                    continue

                raise await net.generate_error_response(response)

    def _pause_for_edge_rate_limit(self, headers: typing.Mapping[str, str]) -> None:
        # Each 429 counts toward Discord's invalid request limit: never resend, and keep other requests off the edge.
        retry_after = _parse_retry_after(headers.get("Retry-After"))
        if retry_after:
            _LOGGER.warning("rate limited by Cloudflare, pausing all requests for %.2fs", retry_after)
            self._bucket_manager.throttle(retry_after)

    @typing.final
    async def _parse_ratelimits(
        self, compiled_route: routes.CompiledRoute, authentication: str | None, response: aiohttp.ClientResponse
    ) -> float | None:
        # Handle rate limiting.
        #
        # If returns a `float`, the time to wait before retrying the request. If `None`, the request
        # does not need to be retried.
        resp_headers = response.headers
        bucket = resp_headers.get(_X_RATELIMIT_BUCKET_HEADER)

        if bucket:
            bucket_headers = _parse_bucket_headers(resp_headers)
            if bucket_headers is None:
                # The response itself stands; failing it would make callers resend a request Discord already handled.
                _LOGGER.warning(
                    "ignoring malformed rate limit headers for bucket %s on '%s' "
                    "[limit:%r, remaining:%r, reset:%r, reset-after:%r]",
                    bucket,
                    compiled_route.route,
                    resp_headers.get(_X_RATELIMIT_LIMIT_HEADER),
                    resp_headers.get(_X_RATELIMIT_REMAINING_HEADER),
                    resp_headers.get(_X_RATELIMIT_RESET_HEADER),
                    resp_headers.get(_X_RATELIMIT_RESET_AFTER_HEADER),
                )
            else:
                limit, remaining, reset_at, reset_after = bucket_headers
                if not compiled_route.route.has_ratelimits:
                    # This should theoretically never see the light of day, but it scares me that Discord might
                    # pull a funny one and this may go unnoticed, so better safe to have it!
                    _LOGGER.error(
                        "Received an unexpected bucket header for '%s'. "
                        "The route will be treated as having a ratelimit for the duration of this applications "
                        "runtime. If you see this, please report it to the maintainers so the route can be updated!",
                        compiled_route.route,
                    )
                    compiled_route.route.has_ratelimits = True

                self._bucket_manager.update_rate_limits(
                    compiled_route=compiled_route,
                    authentication=authentication,
                    bucket_header=bucket,
                    remaining_header=remaining,
                    limit_header=limit,
                    reset_at=reset_at,
                    reset_after=reset_after,
                )

        if response.status != http.HTTPStatus.TOO_MANY_REQUESTS:
            return None

        # Discord have started applying ratelimits to operations on some endpoints
        # based on specific fields used in the JSON body.
        # This does not get reflected in the headers. The first we know is when we
        # get a 429.
        # The issue is that we may get the same response if Discord dynamically
        # adjusts the bucket ratelimits.
        #
        # We have no mechanism for handing field-based ratelimits, so if we get
        # to here, but notice remaining is greater than zero, we should just error.
        #
        # Seems Discord may raise this on some other undocumented cases, which
        # is nice of them. Apparently some dude spamming slurs in the Python
        # guild via a leaked webhook URL made people's clients exhibit this
        # behaviour.
        #
        # If we get ratelimited when running more than one bot under the same token,
        # or if the ratelimiting logic goes wrong, we will get a 429 and expect the
        # "remaining" header to be zeroed, or even negative as I don't trust that there
        # isn't some weird edge case here somewhere in Discord's implementation.
        # The local bucket does not take over that count, so wait out `retry_after` like any other 429.
        scope = resp_headers.get(_X_RATELIMIT_SCOPE_HEADER, "route")

        if response.content_type != _APPLICATION_JSON:
            self._pause_for_edge_rate_limit(resp_headers)
            # We don't know exactly what this could imply. It is likely Cloudflare interfering
            # but I'd rather we just give up than do something resulting in multiple failed
            # requests repeatedly.
            raise errors.HTTPResponseError(
                str(response.real_url),
                http.HTTPStatus.TOO_MANY_REQUESTS,
                response.headers,
                await response.read(),
                f"received rate limited response with unexpected response type {response.content_type}",
            )

        raw_body = self._loads(await response.read())
        assert isinstance(raw_body, dict)
        body = typing.cast("data_binding.JSONObject", raw_body)
        body_retry_after = _parse_retry_after(body.get("retry_after"))
        if body_retry_after is None and _is_used_up_bucket(resp_headers):
            # Discord's own bucket headers explain this 429, so it is retried, not treated as an edge ban.
            body_retry_after = _parse_retry_after(resp_headers.get("Retry-After")) or 0.0
        if body_retry_after is None:
            self._pause_for_edge_rate_limit(resp_headers)
            # This is most probably a Cloudflare ban, so just output the entire
            # body to the console and abort the request.
            raise errors.HTTPResponseError(
                str(response.real_url),
                http.HTTPStatus.TOO_MANY_REQUESTS,
                response.headers,
                str(body),
                str(body),
            )

        reason = body.get("message", "none")

        if body.get("global", False) is True:
            _LOGGER.error(
                "rate limited on the global bucket (reason: '%s'). You should consider lowering the number of requests "
                "you make or contacting Discord to raise this limit. Backing off and retrying request...",
                reason,
            )
            self._bucket_manager.throttle(body_retry_after)
            return 0

        if _is_used_up_bucket(resp_headers):
            _LOGGER.warning(
                "rate limited on bucket %s, maybe you are running more than one bot on this token? "
                "Backing off for %.2fs and retrying request...",
                bucket,
                body_retry_after,
            )
        else:
            _LOGGER.warning(
                "rate limited on a %s sub bucket on bucket %s (reason: '%s'). You should consider lowering the number "
                "of requests you make to '%s'. Backing off and retrying request...",
                scope,
                bucket,
                reason,
                compiled_route.route,
            )

        if body_retry_after > self._bucket_manager.max_rate_limit:
            raise errors.RateLimitTooLongError(
                route=compiled_route,
                is_global=False,
                retry_after=body_retry_after,
                max_retry_after=self._bucket_manager.max_rate_limit,
                reset_at=time.time() + body_retry_after,
                limit=None,
                period=None,
            )

        return body_retry_after

    @typing.override
    async def fetch_channel(
        self, channel: snowflakes.SnowflakeishOr[channels_.PartialChannel]
    ) -> channels_.PartialChannel:
        route = routes.GET_CHANNEL.compile(channel=channel)
        response = await self._request(route)
        assert isinstance(response, dict)
        result = serde.convert(response, channels_.ConcreteChannel)

        if self._cache and isinstance(result, channels_.DMChannel):
            self._cache.set_dm_channel_id(result.recipient.id, result.id)

        return result

    @typing.override
    async def fetch_channel_member_permissions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        implicit: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> permissions_.Permissions:
        route = routes.GET_CHANNEL_MEMBER_PERMISSIONS.compile(channel=channel, user=user)
        query = data_binding.StringMapBuilder()
        query.put("implicit", implicit)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        return permissions_.Permissions(int(response["permissions"]))

    @typing.override
    async def fetch_channel_role_permissions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        implicit: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> permissions_.Permissions:
        route = routes.GET_CHANNEL_ROLE_PERMISSIONS.compile(channel=channel, role=role)
        query = data_binding.StringMapBuilder()
        query.put("implicit", implicit)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        return permissions_.Permissions(int(response["permissions"]))

    @typing.override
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
        if isinstance(auto_archive_duration, datetime.timedelta):
            auto_archive_duration = round(auto_archive_duration.total_seconds() / 60)
        if isinstance(default_auto_archive_duration, datetime.timedelta):
            default_auto_archive_duration = round(default_auto_archive_duration.total_seconds() / 60)

        route = routes.PATCH_CHANNEL.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)

        if icon is None:
            body.put("icon", None)
        elif icon is not msgspec.UNSET:
            icon_resource = files.ensure_resource(icon)
            async with icon_resource.stream(executor=self._executor) as stream:
                body.put("icon", await stream.data_uri())

        body.put("flags", flags)
        body.put("position", position)
        body.put("topic", topic)
        body.put("nsfw", nsfw)
        body.put("bitrate", bitrate)
        body.put("video_quality_mode", video_quality_mode)
        body.put("user_limit", user_limit)
        body.put("rate_limit_per_user", rate_limit_per_user, conversion=time.timespan_to_int)
        body.put("rtc_region", region, conversion=str)
        body.put_snowflake("parent_id", parent_category)
        body.put_array(
            "permission_overwrites",
            permission_overwrites,
            conversion=_serialize_permission_overwrite,
        )
        body.put("default_auto_archive_duration", default_auto_archive_duration, conversion=int)
        # forum-only fields
        body.put(
            "default_thread_rate_limit_per_user", default_thread_rate_limit_per_user, conversion=time.timespan_to_int
        )
        body.put_array("available_tags", available_tags, conversion=_serialize_forum_tag)
        body.put("default_forum_layout", default_forum_layout)
        body.put("default_sort_order", default_sort_order)

        if default_reaction_emoji is not msgspec.UNSET:
            if default_reaction_emoji is None:
                emoji_id = None
                emoji_name = None
            elif isinstance(default_reaction_emoji, (int, emojis.CustomEmoji)):
                emoji_id = int(default_reaction_emoji)
                emoji_name = None
            else:
                emoji_id = None
                emoji_name = str(default_reaction_emoji)

            body.put("default_reaction_emoji", {"emoji_id": emoji_id, "emoji_name": emoji_name})
        # thread-only fields
        body.put("archived", archived)
        body.put("auto_archive_duration", auto_archive_duration, conversion=time.timespan_to_int)
        body.put("locked", locked)
        body.put("invitable", invitable)
        body.put_snowflake_array("applied_tags", applied_tags)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, channels_.ConcreteChannel)

    @typing.override
    async def follow_channel(
        self,
        news_channel: snowflakes.SnowflakeishOr[channels_.GuildNewsChannel],
        target_channel: snowflakes.SnowflakeishOr[channels_.GuildChannel],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.ChannelFollow:
        route = routes.POST_CHANNEL_FOLLOWERS.compile(channel=news_channel)
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("webhook_channel_id", target_channel)

        response = await self._request(route, json=body, reason=reason)

        assert isinstance(response, dict)
        return serde.convert(response, channels_.ChannelFollow)

    @typing.override
    async def delete_channel(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PartialChannel],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.PartialChannel:
        route = routes.DELETE_CHANNEL.compile(channel=channel)
        response = await self._request(route, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, channels_.ConcreteChannel)

    @typing.override
    async def set_voice_channel_status(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel],
        status: str | None,
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.PUT_CHANNEL_VOICE_STATUS.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("status", status)
        await self._request(route, json=body, reason=reason)

    @typing.override
    async def fetch_my_voice_state(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> voices.VoiceState:
        route = routes.GET_MY_GUILD_VOICE_STATE.compile(guild=guild)

        response = await self._request(route)

        assert isinstance(response, dict)
        return serde.convert(response, voices.VoiceState)

    @typing.override
    async def fetch_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> voices.VoiceState:
        route = routes.GET_GUILD_VOICE_STATE.compile(guild=guild, user=user)

        response = await self._request(route)

        assert isinstance(response, dict)
        return serde.convert(response, voices.VoiceState)

    @typing.override
    async def edit_my_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        suppress: serde.UnsetOr[bool] = msgspec.UNSET,
        request_to_speak: msgspec.UnsetType | bool | datetime.datetime = msgspec.UNSET,
    ) -> None:
        route = routes.PATCH_MY_GUILD_VOICE_STATE.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("channel_id", channel)
        body.put("suppress", suppress)

        if isinstance(request_to_speak, datetime.datetime):
            body.put("request_to_speak_timestamp", request_to_speak.isoformat())

        elif request_to_speak is True:
            body.put("request_to_speak_timestamp", time.utc_datetime().isoformat())

        elif request_to_speak is False:
            body.put("request_to_speak_timestamp", None)

        await self._request(route, json=body)

    @typing.override
    async def edit_voice_state(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        suppress: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> None:
        route = routes.PATCH_GUILD_VOICE_STATE.compile(guild=guild, user=user)
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("channel_id", channel)
        body.put("suppress", suppress)
        await self._request(route, json=body)

    @typing.override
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
        if target_type is msgspec.UNSET:
            if isinstance(target, users_.PartialUser | guilds.Member):
                target_type = channels_.PermissionOverwriteType.MEMBER
            elif isinstance(target, guilds.PartialRole):
                target_type = channels_.PermissionOverwriteType.ROLE
            elif isinstance(target, channels_.PermissionOverwrite):
                target_type = target.type
            else:
                msg = "Cannot determine the type of the target to update. Try specifying 'target_type' manually."
                raise TypeError(msg)

        target = target.id if isinstance(target, channels_.PermissionOverwrite) else target
        route = routes.PUT_CHANNEL_PERMISSIONS.compile(channel=channel, overwrite=target)
        body = data_binding.JSONObjectBuilder()
        body.put("type", target_type)
        body.put("allow", allow)
        body.put("deny", deny)
        await self._request(route, json=body, reason=reason)

    @typing.override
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
        route = routes.DELETE_CHANNEL_PERMISSIONS.compile(channel=channel, overwrite=target)
        await self._request(route, reason=reason)

    @typing.override
    async def fetch_channel_invites(
        self, channel: snowflakes.SnowflakeishOr[channels_.GuildChannel]
    ) -> typing.Sequence[invites.InviteWithMetadata]:
        route = routes.GET_CHANNEL_INVITES.compile(channel=channel)
        response = await self._request(route)
        assert isinstance(response, list)

        return serde.convert(response, list[invites.InviteWithMetadata])

    @typing.override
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
        route = routes.POST_CHANNEL_INVITES.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("max_age", max_age, conversion=time.timespan_to_int)
        body.put("max_uses", max_uses)
        body.put("temporary", temporary)
        body.put("unique", unique)
        body.put("target_type", target_type)
        body.put_snowflake("target_user_id", target_user)
        body.put_snowflake("target_application_id", target_application)
        body.put_snowflake_array("role_ids", role_ids)
        body.put_snowflake_array("target_user_ids", target_users)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, invites.InviteWithMetadata)

    @typing.override
    def trigger_typing(
        self, channel: snowflakes.SnowflakeishOr[channels_.TextableChannel]
    ) -> special_endpoints.TypingIndicator:
        if not self._close_event:
            msg = "Cannot use an inactive REST client"
            raise errors.ComponentStateConflictError(msg)

        return special_endpoints_impl.TypingIndicator(
            request_call=self._request, channel=channel, rest_close_event=self._close_event
        )

    @typing.override
    def fetch_pins(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[messages_.PinnedMessage]:
        first_id = before.isoformat() if before is not msgspec.UNSET else msgspec.UNSET

        return special_endpoints_impl.PinnedMessageIterator(
            request_call=self._request, channel=channel, first_id=first_id
        )

    @typing.override
    async def pin_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.PUT_CHANNEL_PINS.compile(channel=channel, message=message)
        await self._request(route, reason=reason)

    @typing.override
    async def unpin_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_CHANNEL_PIN.compile(channel=channel, message=message)
        await self._request(route, reason=reason)

    @typing.override
    def fetch_messages(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        after: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        around: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
    ) -> iterators.LazyIterator[messages_.Message]:
        if serde.count_unset(before, after, around) < 2:
            msg = "Expected no kwargs, or a maximum of one of 'before', 'after', 'around'"
            raise TypeError(msg)

        timestamp: serde.UnsetOr[str]

        if before is not msgspec.UNSET:
            direction = "before"
            timestamp = _to_searchable_snowflake_str(before)
        elif after is not msgspec.UNSET:
            direction = "after"
            timestamp = _to_searchable_snowflake_str(after)
        elif around is not msgspec.UNSET:
            direction = "around"
            timestamp = _to_searchable_snowflake_str(around)
        else:
            direction = "before"
            timestamp = msgspec.UNSET

        return special_endpoints_impl.MessageIterator(
            request_call=self._request,
            channel=channel,
            direction=direction,
            first_id=timestamp,
        )

    @typing.override
    async def fetch_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> messages_.Message:
        route = routes.GET_CHANNEL_MESSAGE.compile(channel=channel, message=message)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @staticmethod
    def _filter_web_resources(resources: list[files.Resource[typing.Any]]) -> list[files.Resource[typing.Any]]:
        return [r for r in resources if not isinstance(r, files.WebResource)]

    def _build_message_payload(
        self,
        /,
        *,
        content: serde.UnsetOr[typing.Any] = msgspec.UNSET,
        nonce: serde.UnsetOr[str] = msgspec.UNSET,
        attachment: serde.UnsetNoneOr[files.Resourceish | messages_.Attachment] = msgspec.UNSET,
        attachments: serde.UnsetNoneOr[typing.Sequence[files.Resourceish | messages_.Attachment]] = msgspec.UNSET,
        component: serde.UnsetNoneOr[special_endpoints.ComponentBuilder] = msgspec.UNSET,
        components: serde.UnsetNoneOr[typing.Sequence[special_endpoints.ComponentBuilder]] = msgspec.UNSET,
        embed: serde.UnsetNoneOr[embeds_.Embed] = msgspec.UNSET,
        embeds: serde.UnsetNoneOr[typing.Sequence[embeds_.Embed]] = msgspec.UNSET,
        poll: serde.UnsetOr[special_endpoints.PollBuilder] = msgspec.UNSET,
        shared_client_theme: serde.UnsetOr[messages_.SharedClientTheme] = msgspec.UNSET,
        sticker: serde.UnsetOr[snowflakes.SnowflakeishOr[stickers_.PartialSticker]] = msgspec.UNSET,
        stickers: serde.UnsetOr[snowflakes.SnowflakeishSequence[stickers_.PartialSticker]] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
        tts: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_everyone: serde.UnsetOr[bool] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        user_mentions: serde.UnsetOr[
            snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member] | bool
        ] = msgspec.UNSET,
        role_mentions: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole] | bool] = msgspec.UNSET,
        include_allowed_mentions: bool = True,
        edit: bool = False,
    ) -> tuple[data_binding.JSONObjectBuilder, data_binding.URLEncodedFormBuilder | None]:
        if not serde.any_unset(attachment, attachments):
            msg = "You may only specify one of 'attachment' or 'attachments', not both"
            raise ValueError(msg)

        if not serde.any_unset(component, components):
            msg = "You may only specify one of 'component' or 'components', not both"
            raise ValueError(msg)

        if not serde.any_unset(embed, embeds):
            msg = "You may only specify one of 'embed' or 'embeds', not both"
            raise ValueError(msg)

        if not serde.any_unset(sticker, stickers):
            msg = "You may only specify one of 'sticker' or 'stickers', not both"
            raise ValueError(msg)

        if serde.all_unset(embed, embeds) and isinstance(content, embeds_.Embed):
            # Syntactic sugar, common mistake to accidentally send an embed
            # as the content, so let's detect this and fix it for the user.
            embed = content
            content = msgspec.UNSET

        elif serde.all_unset(attachment, attachments) and isinstance(
            content, (files.Resource, files.RAWISH_TYPES, os.PathLike)
        ):
            # Syntactic sugar, common mistake to accidentally send an attachment
            # as the content, so let's detect this and fix it for the user. This
            # will still then work with normal implicit embed attachments as
            # we work this out later.
            attachment = typing.cast("files.Resourceish", content)
            content = msgspec.UNSET

        resources: list[files.Resource[typing.Any]] = []
        final_attachments: list[files.Resourceish | messages_.Attachment] = []
        if attachment:
            final_attachments.append(attachment)
        elif attachments:
            final_attachments.extend(attachments)

        serialized_components: serde.UnsetOr[list[data_binding.JSONObject]] = msgspec.UNSET
        if component is not msgspec.UNSET:
            if component is not None:
                component_payload, component_attachments = component.build()
                serialized_components = [component_payload]
                resources.extend(component_attachments)

                if component.type in components_.COMPONENT_V2_TYPES:
                    if flags is msgspec.UNSET:
                        flags = 0
                    flags |= messages_.MessageFlag.IS_COMPONENTS_V2
            else:
                serialized_components = []

        elif components is not msgspec.UNSET:
            serialized_components = []
            if components is not None:
                for comp in components:
                    component_payload, component_attachments = comp.build()
                    serialized_components.append(component_payload)
                    resources.extend(component_attachments)

                    if comp.type in components_.COMPONENT_V2_TYPES:
                        if flags is msgspec.UNSET:
                            flags = 0
                        flags |= messages_.MessageFlag.IS_COMPONENTS_V2

        serialized_embeds: serde.UnsetOr[data_binding.JSONArray] = msgspec.UNSET
        if embed is not msgspec.UNSET:
            if embed is not None:
                embed_payload, embed_attachments = embeds_.serialize_embed(embed)
                resources.extend(embed_attachments)
                serialized_embeds = [embed_payload]

            else:
                serialized_embeds = []

        elif embeds is not msgspec.UNSET:
            serialized_embeds = []
            if embeds is not None:
                for e in embeds:
                    embed_payload, embed_attachments = embeds_.serialize_embed(e)
                    resources.extend(embed_attachments)
                    serialized_embeds.append(embed_payload)

        body = data_binding.JSONObjectBuilder()
        body.put("content", content, conversion=lambda v: v if v is None else str(v))
        body.put("nonce", nonce)
        body.put("tts", tts)
        body.put("flags", flags)
        body.put("embeds", serialized_embeds)
        body.put("components", serialized_components)
        body.put("poll", poll, conversion=lambda p: p.build())
        body.put("shared_client_theme", shared_client_theme, conversion=_serialize_shared_client_theme)
        if include_allowed_mentions:
            body.put(
                "allowed_mentions",
                mentions.generate_allowed_mentions(mentions_everyone, mentions_reply, user_mentions, role_mentions),
            )
        body.put_snowflake_array("sticker_ids", (sticker,) if sticker else stickers)

        if nonce:
            body.put("enforce_nonce", True)

        form_builder: data_binding.URLEncodedFormBuilder | None = None
        if resources or final_attachments:
            attachments_payload: list[data_binding.JSONObject] = []
            attachment_id = 0

            # The rationale behind this large (and probably confusing) piece of code
            # is to always upload all attachments specified as `attachments=[]`, no
            # matter if they are the same, but for other resources spread across
            # all the other components/embeds, deduplicate them and only upload them once.
            final_attachments.extend(list(dict.fromkeys(self._filter_web_resources(resources))))

            for f in final_attachments:
                if edit and isinstance(f, messages_.Attachment):
                    attachments_payload.append({"id": f.id, "filename": f.filename})
                    continue

                if not form_builder:
                    form_builder = data_binding.URLEncodedFormBuilder()

                resource = files.ensure_resource(f)
                attachments_payload.append({"id": attachment_id, "filename": resource.filename})
                form_builder.add_resource(f"files[{attachment_id}]", resource)
                attachment_id += 1

            body.put("attachments", attachments_payload)

        elif attachment is None or attachments is None:
            body.put("attachments", [])

        return body, form_builder

    def _build_voice_message_payload(
        self,
        /,
        *,
        attachment: files.Resourceish | messages_.Attachment,
        waveform: str,
        duration: float,
        reply: serde.UnsetOr[snowflakes.SnowflakeishOr[messages_.PartialMessage]] = msgspec.UNSET,
        mentions_reply: serde.UnsetOr[bool] = msgspec.UNSET,
        reply_must_exist: serde.UnsetOr[bool] = msgspec.UNSET,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> tuple[data_binding.JSONObjectBuilder, data_binding.URLEncodedFormBuilder]:
        if not flags:
            flags = messages_.MessageFlag.IS_VOICE_MESSAGE
        else:
            flags |= messages_.MessageFlag.IS_VOICE_MESSAGE

        body = data_binding.JSONObjectBuilder()
        body.put("flags", flags)
        body.put(
            "allowed_mentions",
            mentions.generate_allowed_mentions(msgspec.UNSET, mentions_reply, msgspec.UNSET, msgspec.UNSET),
        )

        if reply:
            message_reference = data_binding.JSONObjectBuilder()
            message_reference.put_snowflake("message_id", reply)
            message_reference.put("fail_if_not_exists", reply_must_exist)

            body.put("message_reference", message_reference)

        form_builder = data_binding.URLEncodedFormBuilder()

        resource = files.ensure_resource(attachment)
        attachment_payload: dict[str, typing.Any] = {
            "duration_secs": duration,
            "waveform": waveform,
            "id": 0,
            "filename": resource.filename,
        }
        form_builder.add_resource("files[0]", resource)

        body.put("attachments", [attachment_payload])

        return body, form_builder

    @typing.override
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
        route = routes.POST_CHANNEL_MESSAGES.compile(channel=channel)
        body, form_builder = self._build_message_payload(
            content=content,
            attachment=attachment,
            attachments=attachments,
            component=component,
            components=components,
            embed=embed,
            embeds=embeds,
            poll=poll,
            shared_client_theme=shared_client_theme,
            sticker=sticker,
            stickers=stickers,
            nonce=nonce,
            tts=tts,
            mentions_everyone=mentions_everyone,
            mentions_reply=mentions_reply,
            user_mentions=user_mentions,
            role_mentions=role_mentions,
            flags=flags,
        )

        if reply:
            message_reference = data_binding.JSONObjectBuilder()
            message_reference.put_snowflake("message_id", reply)
            message_reference.put("fail_if_not_exists", reply_must_exist)

            body.put("message_reference", message_reference)

        if form_builder is not None:
            form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)
            response = await self._request(route, form_builder=form_builder)
        else:
            response = await self._request(route, json=body)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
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
        route = routes.POST_CHANNEL_MESSAGES.compile(channel=channel)

        body, form_builder = self._build_voice_message_payload(
            attachment=attachment,
            waveform=waveform,
            duration=duration,
            reply=reply,
            reply_must_exist=reply_must_exist,
            mentions_reply=mentions_reply,
            flags=flags,
        )
        form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)

        response = await self._request(route, form_builder=form_builder)
        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def crosspost_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildNewsChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> messages_.Message:
        route = routes.POST_CHANNEL_CROSSPOST.compile(channel=channel, message=message)

        response = await self._request(route)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def forward_message(
        self,
        channel_to: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        channel_from: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.TextableChannel]] = msgspec.UNSET,
        *,
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
    ) -> messages_.Message:
        route = routes.POST_CHANNEL_MESSAGES.compile(channel=channel_to)

        if isinstance(message, messages_.PartialMessage):
            channel_from = message.channel_id

        if channel_from is msgspec.UNSET:
            msg = "The message's channel of origin was not provided and could not be obtained from the message."
            raise ValueError(msg)

        message_reference = data_binding.JSONObjectBuilder()
        message_reference.put("type", messages_.MessageReferenceType.FORWARD)
        message_reference.put_snowflake("message_id", message)
        message_reference.put_snowflake("channel_id", channel_from)

        body = data_binding.JSONObjectBuilder()
        body.put("message_reference", message_reference)
        body.put("flags", flags)

        response = await self._request(route, json=body)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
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
        flags: msgspec.UnsetType | int | messages_.MessageFlag = msgspec.UNSET,
        omit_allowed_mentions: bool = False,
    ) -> messages_.Message:
        route = routes.PATCH_CHANNEL_MESSAGE.compile(channel=channel, message=message)
        body, form_builder = self._build_message_payload(
            content=content,
            attachment=attachment,
            attachments=attachments,
            component=component,
            components=components,
            embed=embed,
            embeds=embeds,
            flags=flags,
            mentions_everyone=mentions_everyone,
            mentions_reply=mentions_reply,
            user_mentions=user_mentions,
            role_mentions=role_mentions,
            include_allowed_mentions=not omit_allowed_mentions,
            edit=True,
        )

        if form_builder is not None:
            form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)
            response = await self._request(route, form_builder=form_builder)
        else:
            response = await self._request(route, json=body)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def delete_message(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_CHANNEL_MESSAGE.compile(channel=channel, message=message)
        await self._request(route, reason=reason)

    @typing.override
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
        route = routes.POST_DELETE_CHANNEL_MESSAGES_BULK.compile(channel=channel)

        deleted: list[snowflakes.SnowflakeishOr[messages_.PartialMessage]] = []

        iterator: iterators.LazyIterator[snowflakes.SnowflakeishOr[messages_.PartialMessage]]
        if isinstance(messages, typing.AsyncIterable):
            if other_messages:
                msg = "Cannot use *args with an async iterable."
                raise TypeError(msg)

            iterator = iterators.NOOPLazyIterator(messages)
        else:
            messages = tuple(messages) if isinstance(messages, typing.Iterable) else (messages,)
            iterator = iterators.FlatLazyIterator(messages + other_messages)

        async for chunk in iterator.chunk(100):
            # Discord only allows 2-100 messages in the BULK_DELETE endpoint. Because of that,
            # if the user wants 101 messages deleted, we will post 100 messages in bulk delete
            # and then the last message in a normal delete.
            # Along with this, the bucket size for v6 and v7 seems to be a bit restrictive. As of
            # 30th July 2020, this endpoint returned the following headers when being ratelimited:
            #       x-ratelimit-bucket         b05c0d8c2ab83895085006a8eae073a3
            #       x-ratelimit-limit          1
            #       x-ratelimit-remaining      0
            #       x-ratelimit-reset          1596033974.096
            #       x-ratelimit-reset-after    3.000
            # This kind of defeats the point of asynchronously gathering any of these
            # in the first place really. To save clogging up the event loop
            # (albeit at a cost of maybe a couple-dozen milliseconds per call),
            # we will invoke them sequentially instead.
            try:
                if len(chunk) == 1:
                    message = chunk[0]
                    try:
                        await self.delete_message(channel, message)
                    except errors.NotFoundError as ex:
                        # If the message is not found then this error should be suppressed
                        # to keep consistency with how the bulk delete endpoint functions.
                        if ex.code != 10008:  # Unknown Message
                            raise

                    deleted.append(message)

                else:
                    body = data_binding.JSONObjectBuilder()
                    body.put_snowflake_array("messages", chunk)
                    await self._request(route, json=body, reason=reason)
                    deleted += chunk

            except Exception as ex:
                raise errors.BulkDeleteError(deleted) from ex

    @typing.override
    async def add_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        route = routes.PUT_MY_REACTION.compile(
            emoji=_transform_emoji_to_url_format(emoji, emoji_id), channel=channel, message=message
        )
        await self._request(route)

    @typing.override
    async def delete_my_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_MY_REACTION.compile(
            emoji=_transform_emoji_to_url_format(emoji, emoji_id), channel=channel, message=message
        )
        await self._request(route)

    @typing.override
    async def delete_all_reactions_for_emoji(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_REACTION_EMOJI.compile(
            emoji=_transform_emoji_to_url_format(emoji, emoji_id), channel=channel, message=message
        )
        await self._request(route)

    @typing.override
    async def delete_reaction(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_REACTION_USER.compile(
            emoji=_transform_emoji_to_url_format(emoji, emoji_id), channel=channel, message=message, user=user
        )
        await self._request(route)

    @typing.override
    async def delete_all_reactions(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
    ) -> None:
        route = routes.DELETE_ALL_REACTIONS.compile(channel=channel, message=message)
        await self._request(route)

    @typing.override
    def fetch_reactions_for_emoji(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        emoji: str | emojis.Emoji,
        emoji_id: serde.UnsetOr[snowflakes.SnowflakeishOr[emojis.CustomEmoji]] = msgspec.UNSET,
        reaction_type: serde.UnsetOr[messages_.ReactionType] = msgspec.UNSET,
    ) -> iterators.LazyIterator[users_.User]:
        return special_endpoints_impl.ReactorIterator(
            request_call=self._request,
            channel=channel,
            message=message,
            emoji=_transform_emoji_to_url_format(emoji, emoji_id),
            reaction_type=reaction_type,
        )

    @typing.override
    async def create_webhook(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.WebhookChannelT],
        name: str,
        *,
        avatar: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> webhooks.IncomingWebhook:
        route = routes.POST_CHANNEL_WEBHOOKS.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)

        if avatar is not msgspec.UNSET:
            avatar_resource = files.ensure_resource(avatar)
            async with avatar_resource.stream(executor=self._executor) as stream:
                body.put("avatar", await stream.data_uri())

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, webhooks.IncomingWebhook)

    @typing.override
    async def fetch_webhook(
        self,
        webhook: snowflakes.SnowflakeishOr[webhooks.PartialWebhook],
        *,
        token: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> webhooks.PartialWebhook:
        if token is msgspec.UNSET:
            route = routes.GET_WEBHOOK.compile(webhook=webhook)
            auth = msgspec.UNSET
        else:
            route = routes.GET_WEBHOOK_WITH_TOKEN.compile(webhook=webhook, token=token)
            auth = None

        response = await self._request(route, auth=auth)
        assert isinstance(response, dict)
        return serde.convert(response, webhooks.ConcreteWebhook)

    @typing.override
    async def fetch_channel_webhooks(
        self, channel: snowflakes.SnowflakeishOr[channels_.WebhookChannelT]
    ) -> typing.Sequence[webhooks.PartialWebhook]:
        route = routes.GET_CHANNEL_WEBHOOKS.compile(channel=channel)
        response = await self._request(route)
        assert isinstance(response, list)
        return data_binding.cast_variants_array(lambda p: serde.convert(p, webhooks.ConcreteWebhook), response)

    @typing.override
    async def fetch_guild_webhooks(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[webhooks.PartialWebhook]:
        route = routes.GET_GUILD_WEBHOOKS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        return data_binding.cast_variants_array(lambda p: serde.convert(p, webhooks.ConcreteWebhook), response)

    @typing.override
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
        if token is msgspec.UNSET:
            route = routes.PATCH_WEBHOOK.compile(webhook=webhook)
            auth = msgspec.UNSET
        else:
            route = routes.PATCH_WEBHOOK_WITH_TOKEN.compile(webhook=webhook, token=token)
            auth = None

        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put_snowflake("channel_id", channel)

        if avatar is None:
            body.put("avatar", None)
        elif avatar is not msgspec.UNSET:
            avatar_resource = files.ensure_resource(avatar)
            async with avatar_resource.stream(executor=self._executor) as stream:
                body.put("avatar", await stream.data_uri())

        response = await self._request(route, json=body, reason=reason, auth=auth)
        assert isinstance(response, dict)
        return serde.convert(response, webhooks.ConcreteWebhook)

    @typing.override
    async def delete_webhook(
        self,
        webhook: snowflakes.SnowflakeishOr[webhooks.PartialWebhook],
        *,
        token: serde.UnsetOr[str] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        if token is msgspec.UNSET:
            route = routes.DELETE_WEBHOOK.compile(webhook=webhook)
            auth = msgspec.UNSET
        else:
            route = routes.DELETE_WEBHOOK_WITH_TOKEN.compile(webhook=webhook, token=token)
            auth = None

        await self._request(route, auth=auth, reason=reason)

    @typing.override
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
        webhook_id = webhook if isinstance(webhook, int) else webhook.webhook_id
        route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=webhook_id, token=token)

        query = data_binding.StringMapBuilder()
        query.put("wait", True)
        query.put("thread_id", thread)

        body, form_builder = self._build_voice_message_payload(
            attachment=attachment, waveform=waveform, duration=duration, flags=flags
        )
        body.put("username", username)
        body.put("avatar_url", avatar_url, conversion=str)
        form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)

        response = await self._request(route, form_builder=form_builder, query=query, auth=None)
        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def execute_webhook(
        self,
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
        # int(ExecutableWebhook) isn't guaranteed to be valid nor the ID used to execute this entity as a webhook.
        webhook_id = webhook if isinstance(webhook, int) else webhook.webhook_id
        route = routes.POST_WEBHOOK_WITH_TOKEN.compile(webhook=webhook_id, token=token)

        query = data_binding.StringMapBuilder()
        query.put("wait", True)
        query.put("with_components", True)
        query.put("thread_id", thread)

        body, form_builder = self._build_message_payload(
            content=content,
            attachment=attachment,
            attachments=attachments,
            component=component,
            components=components,
            embed=embed,
            embeds=embeds,
            poll=poll,
            tts=tts,
            flags=flags,
            mentions_everyone=mentions_everyone,
            user_mentions=user_mentions,
            role_mentions=role_mentions,
        )
        body.put("username", username)
        body.put("avatar_url", avatar_url, conversion=str)

        if form_builder is not None:
            form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)
            response = await self._request(route, form_builder=form_builder, query=query, auth=None)
        else:
            response = await self._request(route, json=body, query=query, auth=None)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def fetch_webhook_message(
        self,
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
    ) -> messages_.Message:
        # int(ExecutableWebhook) isn't guaranteed to be valid nor the ID used to execute this entity as a webhook.
        webhook_id = webhook if isinstance(webhook, int) else webhook.webhook_id
        route = routes.GET_WEBHOOK_MESSAGE.compile(webhook=webhook_id, token=token, message=message)
        query = data_binding.StringMapBuilder()
        query.put("thread_id", thread)
        response = await self._request(route, auth=None, query=query)
        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def edit_webhook_message(
        self,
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
        # int(ExecutableWebhook) isn't guaranteed to be valid nor the ID used to execute this entity as a webhook.
        webhook_id = webhook if isinstance(webhook, int) else webhook.webhook_id
        route = routes.PATCH_WEBHOOK_MESSAGE.compile(webhook=webhook_id, token=token, message=message)
        query = data_binding.StringMapBuilder()
        query.put("with_components", True)
        query.put("thread_id", thread)

        body, form_builder = self._build_message_payload(
            content=content,
            attachment=attachment,
            attachments=attachments,
            component=component,
            components=components,
            embed=embed,
            embeds=embeds,
            mentions_everyone=mentions_everyone,
            user_mentions=user_mentions,
            role_mentions=role_mentions,
            edit=True,
        )

        if form_builder is not None:
            form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)
            response = await self._request(route, form_builder=form_builder, query=query, auth=None)
        else:
            response = await self._request(route, json=body, query=query, auth=None)

        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def delete_webhook_message(
        self,
        webhook: webhooks.ExecutableWebhook | snowflakes.Snowflakeish,
        token: str,
        message: snowflakes.SnowflakeishOr[messages_.Message],
        *,
        thread: msgspec.UnsetType | snowflakes.SnowflakeishOr[channels_.GuildThreadChannel] = msgspec.UNSET,
    ) -> None:
        # int(ExecutableWebhook) isn't guaranteed to be valid nor the ID used to execute this entity as a webhook.
        webhook_id = webhook if isinstance(webhook, int) else webhook.webhook_id
        query = data_binding.StringMapBuilder()
        query.put("thread_id", thread)
        route = routes.DELETE_WEBHOOK_MESSAGE.compile(webhook=webhook_id, token=token, message=message)
        await self._request(route, query=query, auth=None)

    @typing.override
    async def fetch_gateway_url(self) -> str:
        route = routes.GET_GATEWAY.compile()
        # This doesn't need authorization.
        response = await self._request(route, auth=None)
        assert isinstance(response, dict)
        url = response["url"]
        assert isinstance(url, str)
        return url

    @typing.override
    async def fetch_gateway_bot_info(self) -> sessions.GatewayBotInfo:
        route = routes.GET_GATEWAY_BOT.compile()
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, sessions.GatewayBotInfo)

    @typing.override
    async def fetch_invite(
        self,
        invite: invites.InviteCode | str,
        *,
        with_counts: bool = True,
        scheduled_event: serde.UnsetOr[snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent]] = msgspec.UNSET,
    ) -> invites.Invite:
        route = routes.GET_INVITE.compile(invite_code=_invite_code(invite))
        query = data_binding.StringMapBuilder()
        query.put("with_counts", with_counts)
        query.put("guild_scheduled_event_id", scheduled_event)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        return serde.convert(response, invites.Invite)

    @typing.override
    async def delete_invite(
        self, invite: invites.InviteCode | str, reason: serde.UnsetOr[str] = msgspec.UNSET
    ) -> invites.Invite:
        route = routes.DELETE_INVITE.compile(invite_code=_invite_code(invite))
        response = await self._request(route, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, invites.Invite)

    @typing.override
    async def fetch_invite_target_user_ids(
        self, invite: invites.InviteCode | str
    ) -> typing.Sequence[snowflakes.Snowflake]:
        route = routes.GET_INVITE_TARGET_USERS.compile(invite_code=_invite_code(invite))
        response = await self._request(route, expect_json=False)
        assert isinstance(response, bytes)
        return _parse_target_users_file(response)

    @typing.override
    async def set_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        route = routes.PUT_INVITE_TARGET_USERS.compile(invite_code=_invite_code(invite))
        form_builder = data_binding.URLEncodedFormBuilder()
        form_builder.add_resource("target_users_file", _build_target_users_file(users))
        await self._request(route, form_builder=form_builder)

    @typing.override
    async def add_invite_target_user(
        self, invite: invites.InviteCode | str, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]
    ) -> None:
        route = routes.PUT_INVITE_TARGET_USER.compile(invite_code=_invite_code(invite), user=user)
        await self._request(route)

    @typing.override
    async def remove_invite_target_user(
        self, invite: invites.InviteCode | str, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]
    ) -> None:
        route = routes.DELETE_INVITE_TARGET_USER.compile(invite_code=_invite_code(invite), user=user)
        await self._request(route)

    @typing.override
    async def bulk_add_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        route = routes.POST_INVITE_TARGET_USERS_BULK_ADD.compile(invite_code=_invite_code(invite))
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake_array("user_ids", users)
        await self._request(route, json=body)

    @typing.override
    async def bulk_remove_invite_target_users(
        self,
        invite: invites.InviteCode | str,
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
    ) -> None:
        route = routes.POST_INVITE_TARGET_USERS_BULK_DELETE.compile(invite_code=_invite_code(invite))
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake_array("user_ids", users)
        await self._request(route, json=body)

    @typing.override
    async def fetch_invite_target_users_job(self, invite: invites.InviteCode | str) -> invites.TargetUsersJob:
        route = routes.GET_INVITE_TARGET_USERS_JOB_STATUS.compile(invite_code=_invite_code(invite))
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, invites.TargetUsersJob)

    @typing.override
    async def fetch_my_user(self) -> users_.OwnUser:
        route = routes.GET_MY_USER.compile()
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, users_.OwnUser)

    @typing.override
    async def edit_my_user(
        self,
        *,
        username: serde.UnsetOr[str] = msgspec.UNSET,
        avatar: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
        banner: serde.UnsetNoneOr[files.Resourceish] = msgspec.UNSET,
    ) -> users_.OwnUser:
        route = routes.PATCH_MY_USER.compile()
        body = data_binding.JSONObjectBuilder()
        body.put("username", username)

        if avatar is None:
            body.put("avatar", None)
        elif avatar is not msgspec.UNSET:
            avatar_resource = files.ensure_resource(avatar)
            async with avatar_resource.stream(executor=self._executor) as stream:
                body.put("avatar", await stream.data_uri())

        if banner is None:
            body.put("banner", None)
        elif banner is not msgspec.UNSET:
            banner_resource = files.ensure_resource(banner)
            async with banner_resource.stream(executor=self._executor) as stream:
                body.put("banner", await stream.data_uri())

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, users_.OwnUser)

    @typing.override
    def fetch_my_guilds(
        self,
        *,
        newest_first: bool = False,
        start_at: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[guilds.PartialGuild]] = msgspec.UNSET,
        shard: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> iterators.LazyIterator[applications.OwnGuild]:
        if start_at is msgspec.UNSET:
            start_at = snowflakes.Snowflake.max() if newest_first else snowflakes.Snowflake.min()

        return special_endpoints_impl.OwnGuildIterator(
            request_call=self._request,
            newest_first=newest_first,
            first_id=_to_searchable_snowflake_str(start_at),
            shard=shard,
        )

    @typing.override
    async def leave_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /) -> None:
        route = routes.DELETE_MY_GUILD.compile(guild=guild)
        await self._request(route)

    @typing.override
    async def create_dm_channel(
        self, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member], /
    ) -> channels_.DMChannel:
        route = routes.POST_MY_CHANNELS.compile()
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("recipient_id", user)
        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        channel = serde.convert(response, channels_.DMChannel)

        if self._cache:
            self._cache.set_dm_channel_id(user, channel.id)

        return channel

    @typing.override
    async def create_group_dm_channel(
        self,
        access_tokens: typing.Sequence[str],
        /,
        *,
        nicknames: serde.UnsetOr[
            typing.Mapping[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member], str]
        ] = msgspec.UNSET,
    ) -> channels_.GroupDMChannel:
        route = routes.POST_MY_CHANNELS.compile()
        body = data_binding.JSONObjectBuilder()
        body.put_array("access_tokens", access_tokens)

        if nicknames is not msgspec.UNSET:
            body.put("nicks", {str(int(user)): nickname for user, nickname in nicknames.items()})

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, channels_.GroupDMChannel)

    @typing.override
    async def add_recipient_to_group_dm(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GroupDMChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        access_token: str,
        nickname: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.PUT_CHANNEL_RECIPIENT.compile(channel=channel, user=user)
        body = data_binding.JSONObjectBuilder()
        body.put("access_token", access_token)
        body.put("nick", nickname)
        await self._request(route, json=body)

    @typing.override
    async def remove_recipient_from_group_dm(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GroupDMChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> None:
        route = routes.DELETE_CHANNEL_RECIPIENT.compile(channel=channel, user=user)
        await self._request(route)

    @typing.override
    async def fetch_application(self) -> applications.Application:
        route = routes.GET_MY_APPLICATION.compile()
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, applications.Application)

    @typing.override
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
        route = routes.PATCH_MY_APPLICATION.compile()
        body = data_binding.JSONObjectBuilder()
        body.put("description", description)
        body.put("custom_install_url", custom_install_url)
        body.put("role_connections_verification_url", role_connections_verification_url)
        body.put("flags", flags)
        body.put("interactions_endpoint_url", interactions_endpoint_url)
        body.put_array("tags", tags)
        body.put("event_webhooks_url", event_webhooks_url)
        body.put("event_webhooks_status", event_webhooks_status)
        body.put_array("event_webhooks_types", event_webhooks_types, conversion=str)

        if install_params is not msgspec.UNSET:
            body.put(
                "install_params",
                {"scopes": list(install_params.scopes), "permissions": int(install_params.permissions)},
            )

        if integration_types_config is not msgspec.UNSET:
            raw_config: dict[str, data_binding.JSONish] = {}
            for integration_type, config in integration_types_config.items():
                raw_integration_config: dict[str, data_binding.JSONish] = {}
                if config.oauth2_install_parameters is not None:
                    raw_integration_config["oauth2_install_params"] = {
                        "scopes": list(config.oauth2_install_parameters.scopes),
                        "permissions": int(config.oauth2_install_parameters.permissions),
                    }

                raw_config[str(int(integration_type))] = raw_integration_config

            body.put("integration_types_config", raw_config)

        if icon is None:
            body.put("icon", None)
        elif icon is not msgspec.UNSET:
            icon_resource = files.ensure_resource(icon)
            async with icon_resource.stream(executor=self._executor) as stream:
                body.put("icon", await stream.data_uri())

        if cover_image is None:
            body.put("cover_image", None)
        elif cover_image is not msgspec.UNSET:
            cover_image_resource = files.ensure_resource(cover_image)
            async with cover_image_resource.stream(executor=self._executor) as stream:
                body.put("cover_image", await stream.data_uri())

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, applications.Application)

    @typing.override
    async def fetch_application_role_connection_metadata_records(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication]
    ) -> typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord]:
        route = routes.GET_APPLICATION_ROLE_CONNECTION_METADATA_RECORDS.compile(application=application)

        response = await self._request(route)
        assert isinstance(response, list)
        return serde.convert(response, list[applications.ApplicationRoleConnectionMetadataRecord])

    @typing.override
    async def set_application_role_connection_metadata_records(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        records: typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord],
    ) -> typing.Sequence[applications.ApplicationRoleConnectionMetadataRecord]:
        route = routes.PUT_APPLICATION_ROLE_CONNECTION_METADATA_RECORDS.compile(application=application)

        body = [serde.to_builtins(r) for r in records]

        response = await self._request(route, json=body)
        assert isinstance(response, list)
        return serde.convert(response, list[applications.ApplicationRoleConnectionMetadataRecord])

    @typing.override
    async def fetch_activity_instance(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication], instance_id: str
    ) -> applications.ActivityInstance:
        route = routes.GET_APPLICATION_ACTIVITY_INSTANCE.compile(application=application, instance=instance_id)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, applications.ActivityInstance)

    @typing.override
    async def fetch_voice_regions(self) -> typing.Sequence[voices.VoiceRegion]:
        route = routes.GET_VOICE_REGIONS.compile()
        response = await self._request(route)
        assert isinstance(response, list)
        return serde.convert(response, list[voices.VoiceRegion])

    @typing.override
    async def fetch_user(self, user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]) -> users_.User:
        route = routes.GET_USER.compile(user=user)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, users_.User)

    @typing.override
    def fetch_audit_log(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        after: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[snowflakes.Unique]] = msgspec.UNSET,
        user: serde.UnsetOr[snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member]] = msgspec.UNSET,
        event_type: serde.UnsetOr[audit_logs.AuditLogEventType | int] = msgspec.UNSET,
    ) -> iterators.LazyIterator[audit_logs.AuditLog]:
        if not serde.any_unset(before, after):
            msg = "Can not specify 'before' and 'after' together."
            raise ValueError(msg)

        return special_endpoints_impl.AuditLogIterator(
            request_call=self._request,
            guild=guild,
            before=_to_searchable_snowflake_str(before),
            after=_to_searchable_snowflake_str(after),
            user=user,
            action_type=event_type,
        )

    @typing.override
    async def fetch_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> emojis.KnownCustomEmoji:
        route = routes.GET_GUILD_EMOJI.compile(guild=guild, emoji=emoji)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, emojis.KnownCustomEmoji)

    @typing.override
    async def fetch_guild_emojis(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[emojis.KnownCustomEmoji]:
        route = routes.GET_GUILD_EMOJIS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        guild_id = snowflakes.Snowflake(guild)
        return [
            serde.convert({**emoji_payload, "guild_id": guild_id}, emojis.KnownCustomEmoji)
            for emoji_payload in response
        ]

    @typing.override
    async def create_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        image: files.Resourceish,
        *,
        roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> emojis.KnownCustomEmoji:
        route = routes.POST_GUILD_EMOJIS.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        image_resource = files.ensure_resource(image)
        async with image_resource.stream(executor=self._executor) as stream:
            body.put("image", await stream.data_uri())

        body.put_snowflake_array("roles", roles)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, emojis.KnownCustomEmoji)

    @typing.override
    async def edit_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> emojis.KnownCustomEmoji:
        route = routes.PATCH_GUILD_EMOJI.compile(guild=guild, emoji=emoji)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put_snowflake_array("roles", roles)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, emojis.KnownCustomEmoji)

    @typing.override
    async def delete_emoji(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_EMOJI.compile(guild=guild, emoji=emoji)
        await self._request(route, reason=reason)

    @typing.override
    async def fetch_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> emojis.KnownCustomEmoji:
        route = routes.GET_APPLICATION_EMOJI.compile(application=application, emoji=emoji)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, emojis.KnownCustomEmoji)

    @typing.override
    async def fetch_application_emojis(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication]
    ) -> typing.Sequence[emojis.KnownCustomEmoji]:
        route = routes.GET_APPLICATION_EMOJIS.compile(application=application)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response["items"], list[emojis.KnownCustomEmoji])

    @typing.override
    async def create_application_emoji(
        self, application: snowflakes.SnowflakeishOr[guilds.PartialApplication], name: str, image: files.Resourceish
    ) -> emojis.KnownCustomEmoji:
        route = routes.POST_APPLICATION_EMOJIS.compile(application=application)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        image_resource = files.ensure_resource(image)
        async with image_resource.stream(executor=self._executor) as stream:
            body.put("image", await stream.data_uri())

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, emojis.KnownCustomEmoji)

    @typing.override
    async def edit_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
        name: str,
    ) -> emojis.KnownCustomEmoji:
        route = routes.PATCH_APPLICATION_EMOJI.compile(application=application, emoji=emoji)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, emojis.KnownCustomEmoji)

    @typing.override
    async def delete_application_emoji(
        self,
        application: snowflakes.SnowflakeishOr[guilds.PartialApplication],
        emoji: snowflakes.SnowflakeishOr[emojis.CustomEmoji],
    ) -> None:
        route = routes.DELETE_APPLICATION_EMOJI.compile(application=application, emoji=emoji)
        await self._request(route)

    @typing.override
    async def fetch_available_sticker_packs(self) -> typing.Sequence[stickers_.StickerPack]:
        route = routes.GET_STICKER_PACKS.compile()
        response = await self._request(route, auth=None)
        assert isinstance(response, dict)
        return serde.convert(response["sticker_packs"], list[stickers_.StickerPack])

    @typing.override
    async def fetch_sticker_pack(
        self, sticker_pack: snowflakes.SnowflakeishOr[stickers_.StickerPack]
    ) -> stickers_.StickerPack:
        route = routes.GET_STICKER_PACK.compile(sticker_pack=sticker_pack)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, stickers_.StickerPack)

    @typing.override
    async def fetch_sticker(
        self, sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker]
    ) -> stickers_.StandardSticker | stickers_.GuildSticker:
        route = routes.GET_STICKER.compile(sticker=sticker)
        response = await self._request(route)
        assert isinstance(response, dict)
        return (
            serde.convert(response, stickers_.GuildSticker)
            if "guild_id" in response
            else serde.convert(response, stickers_.StandardSticker)
        )

    @typing.override
    async def fetch_guild_stickers(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[stickers_.GuildSticker]:
        route = routes.GET_GUILD_STICKERS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        return serde.convert(response, list[stickers_.GuildSticker])

    @typing.override
    async def fetch_guild_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker],
    ) -> stickers_.GuildSticker:
        route = routes.GET_GUILD_STICKER.compile(guild=guild, sticker=sticker)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, stickers_.GuildSticker)

    @typing.override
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
        route = routes.POST_GUILD_STICKERS.compile(guild=guild)
        form = data_binding.URLEncodedFormBuilder()
        form.add_field("name", name)
        form.add_field("tags", tag)
        form.add_field("description", description or "")
        form.add_resource("file", files.ensure_resource(image))

        response = await self._request(route, form_builder=form, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, stickers_.GuildSticker)

    @typing.override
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
        route = routes.PATCH_GUILD_STICKER.compile(guild=guild, sticker=sticker)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("tags", tag)
        body.put("description", description)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, stickers_.GuildSticker)

    @typing.override
    async def delete_sticker(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sticker: snowflakes.SnowflakeishOr[stickers_.PartialSticker],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_STICKER.compile(guild=guild, sticker=sticker)
        await self._request(route, reason=reason)

    @typing.override
    async def fetch_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.RESTGuild:
        route = routes.GET_GUILD.compile(guild=guild)
        query = data_binding.StringMapBuilder()
        query.put("with_counts", True)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.RESTGuild)

    @typing.override
    async def fetch_guild_preview(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.GuildPreview:
        route = routes.GET_GUILD_PREVIEW.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildPreview)

    @typing.override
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
        features: serde.UnsetOr[typing.Sequence[str | guilds.GuildFeature]] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        premium_progress_bar_enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.RESTGuild:
        route = routes.PATCH_GUILD.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("verification_level", verification_level)
        body.put("default_message_notifications", default_message_notifications)
        body.put("explicit_content_filter", explicit_content_filter_level)
        body.put("afk_timeout", afk_timeout, conversion=time.timespan_to_int)
        body.put("preferred_locale", preferred_locale, conversion=str)
        body.put("system_channel_flags", system_channel_flags)
        body.put("description", description)
        body.put("premium_progress_bar_enabled", premium_progress_bar_enabled)
        body.put_array("features", features, conversion=str)
        body.put_snowflake("afk_channel_id", afk_channel)
        body.put_snowflake("owner_id", owner)
        body.put_snowflake("system_channel_id", system_channel)
        body.put_snowflake("rules_channel_id", rules_channel)
        body.put_snowflake("public_updates_channel_id", public_updates_channel)
        body.put_snowflake("safety_alerts_channel_id", safety_alerts_channel)

        stack = contextlib.AsyncExitStack()
        tasks: list[asyncio.Task[str]] = []

        async with stack:
            if icon is None:
                body.put("icon", None)
            elif icon is not msgspec.UNSET:
                icon_resource = files.ensure_resource(icon)
                stream = await stack.enter_async_context(icon_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("icon", future.result()))
                tasks.append(task)

            if splash is None:
                body.put("splash", None)
            elif splash is not msgspec.UNSET:
                splash_resource = files.ensure_resource(splash)
                stream = await stack.enter_async_context(splash_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("splash", future.result()))
                tasks.append(task)

            if discovery_splash is None:
                body.put("discovery_splash", None)
            elif discovery_splash is not msgspec.UNSET:
                discovery_splash_resource = files.ensure_resource(discovery_splash)
                stream = await stack.enter_async_context(discovery_splash_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("discovery_splash", future.result()))
                tasks.append(task)

            if banner is None:
                body.put("banner", None)
            elif banner is not msgspec.UNSET:
                banner_resource = files.ensure_resource(banner)
                stream = await stack.enter_async_context(banner_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("banner", future.result()))
                tasks.append(task)

            await asyncio.gather(*tasks)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.RESTGuild)

    @typing.override
    async def set_guild_incident_actions(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        invites_disabled_until: datetime.datetime | None = None,
        dms_disabled_until: datetime.datetime | None = None,
    ) -> guilds.GuildIncidents:
        route = routes.PUT_GUILD_INCIDENT_ACTIONS.compile(guild=guild)

        body = data_binding.JSONObjectBuilder()
        body.put("invites_disabled_until", invites_disabled_until.isoformat() if invites_disabled_until else None)
        body.put("dms_disabled_until", dms_disabled_until.isoformat() if dms_disabled_until else None)

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildIncidents)

    @typing.override
    async def delete_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> None:
        route = routes.DELETE_GUILD.compile(guild=guild)
        await self._request(route)

    @typing.override
    async def fetch_guild_channels(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[channels_.GuildChannel]:
        route = routes.GET_GUILD_CHANNELS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        channels = data_binding.cast_variants_array(
            lambda p: serde.convert(p, channels_.ConcreteGuildChannel), response
        )
        # Will always be guild channels unless Discord messes up severely on something!
        return typing.cast("typing.Sequence[channels_.GuildChannel]", channels)

    @typing.override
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
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_TEXT,
            position=position,
            topic=topic,
            nsfw=nsfw,
            rate_limit_per_user=rate_limit_per_user,
            permission_overwrites=permission_overwrites,
            category=category,
            default_auto_archive_duration=default_auto_archive_duration,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildTextChannel)

    @typing.override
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
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_NEWS,
            position=position,
            topic=topic,
            nsfw=nsfw,
            rate_limit_per_user=rate_limit_per_user,
            permission_overwrites=permission_overwrites,
            category=category,
            default_auto_archive_duration=default_auto_archive_duration,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildNewsChannel)

    @typing.override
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
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_FORUM,
            topic=topic,
            nsfw=nsfw,
            rate_limit_per_user=rate_limit_per_user,
            default_auto_archive_duration=default_auto_archive_duration,
            default_thread_rate_limit_per_user=default_thread_rate_limit_per_user,
            default_forum_layout=default_forum_layout,
            default_sort_order=default_sort_order,
            position=position,
            permission_overwrites=permission_overwrites,
            category=category,
            available_tags=available_tags,
            default_reaction_emoji=default_reaction_emoji,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildForumChannel)

    @typing.override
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
        default_reaction_emoji: serde.UnsetOr[str | emojis.Emoji | snowflakes.Snowflake] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildMediaChannel:
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_MEDIA,
            topic=topic,
            nsfw=nsfw,
            rate_limit_per_user=rate_limit_per_user,
            default_auto_archive_duration=default_auto_archive_duration,
            default_thread_rate_limit_per_user=default_thread_rate_limit_per_user,
            default_forum_layout=default_forum_layout,
            default_sort_order=default_sort_order,
            position=position,
            permission_overwrites=permission_overwrites,
            category=category,
            available_tags=available_tags,
            default_reaction_emoji=default_reaction_emoji,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildMediaChannel)

    @typing.override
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
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_VOICE,
            position=position,
            user_limit=user_limit,
            bitrate=bitrate,
            video_quality_mode=video_quality_mode,
            permission_overwrites=permission_overwrites,
            region=region,
            category=category,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildVoiceChannel)

    @typing.override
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
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_STAGE,
            position=position,
            user_limit=user_limit,
            bitrate=bitrate,
            permission_overwrites=permission_overwrites,
            region=region,
            category=category,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildStageChannel)

    @typing.override
    async def create_guild_category(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildCategory:
        response = await self._create_guild_channel(
            guild,
            name,
            channels_.ChannelType.GUILD_CATEGORY,
            position=position,
            permission_overwrites=permission_overwrites,
            reason=reason,
        )
        return serde.convert(response, channels_.GuildCategory)

    async def _create_guild_channel(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        type_: channels_.ChannelType,
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        nsfw: serde.UnsetOr[bool] = msgspec.UNSET,
        bitrate: serde.UnsetOr[int] = msgspec.UNSET,
        video_quality_mode: serde.UnsetOr[channels_.VideoQualityMode | int] = msgspec.UNSET,
        user_limit: serde.UnsetOr[int] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        permission_overwrites: serde.UnsetOr[typing.Sequence[channels_.PermissionOverwrite]] = msgspec.UNSET,
        region: serde.UnsetOr[voices.VoiceRegion | str] = msgspec.UNSET,
        category: serde.UnsetOr[snowflakes.SnowflakeishOr[channels_.GuildCategory]] = msgspec.UNSET,
        default_auto_archive_duration: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_thread_rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        default_forum_layout: serde.UnsetOr[channels_.ForumLayoutType | int] = msgspec.UNSET,
        default_sort_order: serde.UnsetOr[channels_.ForumSortOrderType | int] = msgspec.UNSET,
        available_tags: serde.UnsetOr[typing.Sequence[channels_.ForumTag]] = msgspec.UNSET,
        default_reaction_emoji: str | emojis.Emoji | msgspec.UnsetType | snowflakes.Snowflake = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> data_binding.JSONObject:
        if isinstance(default_auto_archive_duration, datetime.timedelta):
            default_auto_archive_duration = round(default_auto_archive_duration.total_seconds() / 60)

        route = routes.POST_GUILD_CHANNELS.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("type", type_)
        body.put("name", name)
        body.put("position", position)
        body.put("topic", topic)
        body.put("nsfw", nsfw)
        body.put("bitrate", bitrate)
        body.put("video_quality_mode", video_quality_mode)
        body.put("user_limit", user_limit)
        body.put("rate_limit_per_user", rate_limit_per_user, conversion=time.timespan_to_int)
        body.put("rtc_region", region, conversion=str)
        body.put_snowflake("parent_id", category)
        body.put_array(
            "permission_overwrites",
            permission_overwrites,
            conversion=_serialize_permission_overwrite,
        )
        body.put("default_auto_archive_duration", default_auto_archive_duration, conversion=int)
        body.put(
            "default_thread_rate_limit_per_user", default_thread_rate_limit_per_user, conversion=time.timespan_to_int
        )
        body.put_array("available_tags", available_tags, conversion=_serialize_forum_tag)
        body.put("default_forum_layout", default_forum_layout)
        body.put("default_sort_order", default_sort_order)

        if default_reaction_emoji:
            if isinstance(default_reaction_emoji, (int, emojis.CustomEmoji)):
                emoji_id = int(default_reaction_emoji)
                emoji_name = None
            else:
                emoji_id = None
                emoji_name = str(default_reaction_emoji)

            body.put("default_reaction_emoji", {"emoji_id": emoji_id, "emoji_name": emoji_name})

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return response

    @typing.override
    async def create_message_thread(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        name: str,
        /,
        *,
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = datetime.timedelta(days=1),
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildPublicThread | channels_.GuildNewsThread:
        if isinstance(auto_archive_duration, datetime.timedelta):
            auto_archive_duration = round(auto_archive_duration.total_seconds() / 60)

        route = routes.POST_MESSAGE_THREADS.compile(channel=channel, message=message)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("auto_archive_duration", auto_archive_duration, conversion=time.timespan_to_int)
        body.put("rate_limit_per_user", rate_limit_per_user, conversion=time.timespan_to_int)

        response = await self._request(route, json=body, reason=reason)

        assert isinstance(response, dict)
        thread_channel = serde.convert(response, channels_.ConcreteThreadChannel)
        assert isinstance(thread_channel, (channels_.GuildPublicThread, channels_.GuildNewsThread))
        return thread_channel

    @typing.override
    async def create_thread(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        type: channels_.ChannelType | int,
        name: str,
        /,
        *,
        auto_archive_duration: serde.UnsetOr[time.Intervalish] = datetime.timedelta(days=1),
        invitable: serde.UnsetOr[bool] = msgspec.UNSET,
        rate_limit_per_user: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildThreadChannel:
        if isinstance(auto_archive_duration, datetime.timedelta):
            auto_archive_duration = round(auto_archive_duration.total_seconds() / 60)

        route = routes.POST_CHANNEL_THREADS.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("auto_archive_duration", auto_archive_duration, conversion=time.timespan_to_int)
        body.put("type", type)
        body.put("invitable", invitable)
        body.put("rate_limit_per_user", rate_limit_per_user, conversion=time.timespan_to_int)

        response = await self._request(route, json=body, reason=reason)

        assert isinstance(response, dict)
        return serde.convert(response, channels_.ConcreteThreadChannel)

    @typing.override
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
        tags: serde.UnsetOr[typing.Sequence[snowflakes.SnowflakeishOr[channels_.ForumTag]]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> channels_.GuildPublicThread:
        if isinstance(auto_archive_duration, datetime.timedelta):
            auto_archive_duration = round(auto_archive_duration.total_seconds() / 60)

        route = routes.POST_CHANNEL_THREADS.compile(channel=channel)

        body = data_binding.JSONObjectBuilder()
        # Channel arguments
        body.put("name", name)
        body.put("auto_archive_duration", auto_archive_duration, conversion=time.timespan_to_int)
        body.put("rate_limit_per_user", rate_limit_per_user, conversion=time.timespan_to_int)
        body.put_snowflake_array("applied_tags", tags)

        # Message arguments
        message_body, form_builder = self._build_message_payload(
            content=content,
            attachment=attachment,
            attachments=attachments,
            component=component,
            components=components,
            embed=embed,
            embeds=embeds,
            poll=poll,
            sticker=sticker,
            stickers=stickers,
            tts=tts,
            mentions_everyone=mentions_everyone,
            mentions_reply=mentions_reply,
            user_mentions=user_mentions,
            role_mentions=role_mentions,
            flags=flags,
        )
        body.put("message", message_body)

        if form_builder is not None:
            form_builder.add_field("payload_json", self._dumps(body), content_type=_APPLICATION_JSON)
            response = await self._request(route, form_builder=form_builder, reason=reason)
        else:
            response = await self._request(route, json=body, reason=reason)

        assert isinstance(response, dict)
        return serde.convert(response, channels_.GuildPublicThread)

    @typing.override
    async def join_thread(self, channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel], /) -> None:
        route = routes.PUT_MY_THREAD_MEMBER.compile(channel=channel)
        await self._request(route)

    @typing.override
    async def add_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
    ) -> None:
        route = routes.PUT_THREAD_MEMBER.compile(channel=channel, user=user)
        await self._request(route)

    @typing.override
    async def leave_thread(self, channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel]) -> None:
        route = routes.DELETE_MY_THREAD_MEMBER.compile(channel=channel)
        await self._request(route)

    @typing.override
    async def remove_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
    ) -> None:
        route = routes.DELETE_THREAD_MEMBER.compile(channel=channel, user=user)
        await self._request(route)

    def _resolve_thread_guild_id(
        self, channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel]
    ) -> snowflakes.Snowflake | None:
        if isinstance(channel, channels_.GuildThreadChannel):
            return channel.guild_id
        if self._cache is not None and (cached_thread := self._cache.get_thread(channel)) is not None:
            return cached_thread.guild_id
        return None

    @typing.override
    async def fetch_thread_member(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        /,
        *,
        with_member: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> channels_.ThreadMember:
        route = routes.GET_THREAD_MEMBER.compile(channel=channel, user=user)
        query = data_binding.StringMapBuilder()
        query.put("with_member", with_member)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        tm = serde.convert(
            {**response, "id": response.get("id", snowflakes.Snowflake(channel))}, channels_.ThreadMember
        )
        guild_id = self._resolve_thread_guild_id(channel)
        if tm.member is not None and guild_id is not None and tm.member.guild_id == 0:
            role_ids = (*tm.member.role_ids, guild_id) if guild_id not in tm.member.role_ids else tm.member.role_ids
            tm = msgspec.structs.replace(
                tm, member=msgspec.structs.replace(tm.member, guild_id=guild_id, role_ids=role_ids)
            )
        return tm

    @typing.override
    def fetch_thread_members(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildThreadChannel],
        /,
        after: serde.UnsetOr[snowflakes.Snowflakeish] = msgspec.UNSET,
        *,
        with_member: serde.UnsetOr[bool] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.ThreadMember]:
        return special_endpoints_impl.ThreadMembersIterator(
            request_call=self._request,
            channel=channel,
            last_id=after,
            with_member=with_member,
            guild_id=self._resolve_thread_guild_id(channel),
        )

    @typing.override
    async def fetch_active_threads(
        self, guild: snowflakes.SnowflakeishOr[guilds.Guild], /
    ) -> typing.Sequence[channels_.GuildThreadChannel]:
        route = routes.GET_ACTIVE_THREADS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        members = {
            member.thread_id: member for member in serde.convert(response["members"], list[channels_.ThreadMember])
        }
        threads: list[channels_.GuildThreadChannel] = []
        for raw_thread in response["threads"]:
            thread = serde.convert(raw_thread, channels_.ConcreteThreadChannel)
            if thread.member is None and (member := members.get(thread.id)) is not None:
                thread = msgspec.structs.replace(thread, member=member)
            threads.append(thread)
        return threads

    @staticmethod
    def _deserialize_public_thread(
        payload: data_binding.JSONObject,
    ) -> channels_.GuildNewsThread | channels_.GuildPublicThread:
        return serde.convert(payload, channels_.GuildNewsThread | channels_.GuildPublicThread)

    @staticmethod
    def _deserialize_private_thread(
        payload: data_binding.JSONObject,
    ) -> channels_.GuildPrivateThread:
        return serde.convert(payload, channels_.GuildPrivateThread)

    @typing.override
    def fetch_public_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildNewsThread | channels_.GuildPublicThread]:
        return special_endpoints_impl.GuildThreadIterator(
            deserialize=self._deserialize_public_thread,
            request_call=self._request,
            route=routes.GET_PUBLIC_ARCHIVED_THREADS.compile(channel=channel),
            before=before.isoformat() if before is not msgspec.UNSET else msgspec.UNSET,
            before_is_timestamp=True,
        )

    @typing.override
    def fetch_private_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildPrivateThread]:
        return special_endpoints_impl.GuildThreadIterator(
            deserialize=self._deserialize_private_thread,
            request_call=self._request,
            route=routes.GET_PRIVATE_ARCHIVED_THREADS.compile(channel=channel),
            before=before.isoformat() if before is not msgspec.UNSET else msgspec.UNSET,
            before_is_timestamp=True,
        )

    @typing.override
    def fetch_joined_private_archived_threads(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.PermissibleGuildChannel],
        /,
        *,
        before: serde.UnsetOr[snowflakes.SearchableSnowflakeishOr[channels_.GuildThreadChannel]] = msgspec.UNSET,
    ) -> iterators.LazyIterator[channels_.GuildPrivateThread]:
        start = _to_searchable_snowflake_str(before)

        return special_endpoints_impl.GuildThreadIterator(
            deserialize=self._deserialize_private_thread,
            request_call=self._request,
            route=routes.GET_JOINED_PRIVATE_ARCHIVED_THREADS.compile(channel=channel),
            before=start,
            before_is_timestamp=False,
        )

    @typing.override
    def reposition_channels(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        positions: serde.UnsetOr[
            typing.Mapping[int, snowflakes.SnowflakeishOr[channels_.GuildChannel]]
        ] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> special_endpoints.ChannelRepositioner:
        builder = special_endpoints_impl.ChannelRepositioner(guild=guild, request_call=self._request, reason=reason)
        if positions is not msgspec.UNSET:
            for pos, channel in positions.items():
                builder.add_reposition_channel(channel, position=pos)
        return builder

    @typing.override
    async def fetch_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> guilds.Member:
        route = routes.GET_GUILD_MEMBER.compile(guild=guild, user=user)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Member)

    @typing.override
    async def fetch_member_permissions(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> permissions_.Permissions:
        route = routes.GET_GUILD_MEMBER_PERMISSIONS.compile(guild=guild, user=user)
        response = await self._request(route)
        assert isinstance(response, dict)
        return permissions_.Permissions(int(response["permissions"]))

    @typing.override
    def fetch_members(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        /,
        *,
        start_at: serde.UnsetOr[
            snowflakes.SearchableSnowflakeishOr[users_.PartialUser | guilds.Member]
        ] = msgspec.UNSET,
    ) -> iterators.LazyIterator[guilds.Member]:
        return special_endpoints_impl.MemberIterator(
            request_call=self._request,
            guild=guild,
            first_id=_to_searchable_snowflake_str(start_at),
        )

    @typing.override
    async def fetch_my_member(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.Member:
        route = routes.GET_MY_GUILD_MEMBER.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Member)

    @typing.override
    async def search_members(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], name: str
    ) -> typing.Sequence[guilds.Member]:
        route = routes.GET_GUILD_MEMBERS_SEARCH.compile(guild=guild)
        query = data_binding.StringMapBuilder()
        query.put("query", name)
        query.put("limit", 1000)
        response = await self._request(route, query=query)
        assert isinstance(response, list)
        guild_id = snowflakes.Snowflake(guild)
        return [serde.convert({**member_payload, "guild_id": guild_id}, guilds.Member) for member_payload in response]

    @typing.override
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
        route = routes.GET_GUILD_MESSAGES_SEARCH.compile(guild=guild)
        query = data_binding.StringMapBuilder()
        query.put("content", content)
        query.put("limit", limit)
        query.put("offset", offset)
        query.put("slop", slop)
        query.put("mention_everyone", mentions_everyone)
        query.put("pinned", pinned)
        query.put("sort_by", sort_by)
        query.put("sort_order", sort_order)
        query.put("include_nsfw", include_nsfw)

        query.put("max_id", _to_searchable_snowflake_str(max_id))
        query.put("min_id", _to_searchable_snowflake_str(min_id))

        query.put_array("channel_id", channels)
        query.put_array("author_id", authors)
        query.put_array("mentions", mentioned_users)
        query.put_array("mentions_role_id", mentioned_roles)
        query.put_array("replied_to_user_id", replied_to_users)
        query.put_array("replied_to_message_id", replied_to_messages)
        query.put_array("author_type", author_types)
        query.put_array("has", has)
        query.put_array("embed_type", embed_types)
        query.put_array("embed_provider", embed_providers)
        query.put_array("link_hostname", link_hostnames)
        query.put_array("attachment_filename", attachment_filenames)
        query.put_array("attachment_extension", attachment_extensions)

        response = await self._request(route, query=query)
        assert isinstance(response, dict)

        if wait_for_index and response.get("code") == _SEARCH_NOT_INDEXED_ERROR_CODE:
            # Discord asks for "a short delay" when it reports a retry_after of 0
            await asyncio.sleep(float(response["retry_after"]) or 1.0)
            response = await self._request(route, query=query)
            assert isinstance(response, dict)

        if response.get("code") == _SEARCH_NOT_INDEXED_ERROR_CODE:
            raise errors.SearchNotIndexedError(
                documents_indexed=int(response["documents_indexed"]), retry_after=float(response["retry_after"])
            )

        return serde.convert(response, messages_.MessageSearchResult)

    @typing.override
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
        route = routes.PATCH_GUILD_MEMBER.compile(guild=guild, user=user)
        body = data_binding.JSONObjectBuilder()
        body.put("nick", nickname)
        body.put("mute", mute)
        body.put("deaf", deaf)
        body.put_snowflake_array("roles", roles)
        body.put_snowflake("channel_id", voice_channel)

        if isinstance(communication_disabled_until, datetime.datetime):
            body.put("communication_disabled_until", communication_disabled_until.isoformat())
        else:
            body.put("communication_disabled_until", communication_disabled_until)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Member)

    @typing.override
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
        route = routes.PATCH_MY_GUILD_MEMBER.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("nick", nickname)
        body.put("bio", bio)

        stack = contextlib.AsyncExitStack()
        tasks: list[asyncio.Task[str]] = []

        async with stack:
            if avatar is None:
                body.put("avatar", None)
            elif avatar is not msgspec.UNSET:
                avatar_resource = files.ensure_resource(avatar)
                stream = await stack.enter_async_context(avatar_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("avatar", future.result()))
                tasks.append(task)

            if banner is None:
                body.put("banner", None)
            elif banner is not msgspec.UNSET:
                banner_resource = files.ensure_resource(banner)
                stream = await stack.enter_async_context(banner_resource.stream(executor=self._executor))

                task = asyncio.create_task(stream.data_uri())
                task.add_done_callback(lambda future: body.put("banner", future.result()))
                tasks.append(task)

            await asyncio.gather(*tasks)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Member)

    @typing.override
    async def add_role_to_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.PUT_GUILD_MEMBER_ROLE.compile(guild=guild, user=user, role=role)
        await self._request(route, reason=reason)

    @typing.override
    async def remove_role_from_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_MEMBER_ROLE.compile(guild=guild, user=user, role=role)
        await self._request(route, reason=reason)

    @typing.override
    async def kick_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_MEMBER.compile(guild=guild, user=user)
        await self._request(route, reason=reason)

    @typing.override
    def kick_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        return self.kick_user(guild, user, reason=reason)

    @typing.override
    async def ban_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        if isinstance(delete_message_seconds, datetime.timedelta):
            delete_message_seconds = delete_message_seconds.total_seconds()

        body = data_binding.JSONObjectBuilder()
        body.put("delete_message_seconds", delete_message_seconds)
        route = routes.PUT_GUILD_BAN.compile(guild=guild, user=user)
        await self._request(route, json=body, reason=reason)

    @typing.override
    def ban_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        return self.ban_user(guild, user, delete_message_seconds=delete_message_seconds, reason=reason)

    @typing.override
    async def unban_user(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_BAN.compile(guild=guild, user=user)
        await self._request(route, reason=reason)

    @typing.override
    def unban_member(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> typing.Coroutine[typing.Any, typing.Any, None]:
        return self.unban_user(guild, user, reason=reason)

    @typing.override
    async def bulk_ban_users(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        users: snowflakes.SnowflakeishSequence[users_.PartialUser | guilds.Member],
        *,
        delete_message_seconds: serde.UnsetOr[time.Intervalish] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.BulkBanResponse:
        if isinstance(delete_message_seconds, datetime.timedelta):
            delete_message_seconds = delete_message_seconds.total_seconds()

        body = data_binding.JSONObjectBuilder()
        body.put_snowflake_array("user_ids", users)
        body.put("delete_message_seconds", delete_message_seconds)

        route = routes.POST_GUILD_BULK_BAN.compile(guild=guild)
        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.BulkBanResponse)

    @typing.override
    async def fetch_ban(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        user: snowflakes.SnowflakeishOr[users_.PartialUser | guilds.Member],
    ) -> guilds.GuildBan:
        route = routes.GET_GUILD_BAN.compile(guild=guild, user=user)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildBan)

    @typing.override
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
        if start_at is msgspec.UNSET:
            start_at = snowflakes.Snowflake.max() if newest_first else snowflakes.Snowflake.min()

        return special_endpoints_impl.GuildBanIterator(
            self._request,
            guild,
            newest_first=newest_first,
            first_id=_to_searchable_snowflake_str(start_at),
        )

    @typing.override
    async def fetch_role(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], role: snowflakes.SnowflakeishOr[guilds.PartialRole]
    ) -> guilds.Role:
        route = routes.GET_GUILD_ROLE.compile(guild=guild, role=role)
        response = await self._request(route)
        assert isinstance(response, dict)
        guild_id = snowflakes.Snowflake(guild)
        return serde.convert({**response, "guild_id": guild_id}, guilds.Role)

    @typing.override
    async def fetch_role_permissions(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], role: snowflakes.SnowflakeishOr[guilds.PartialRole]
    ) -> permissions_.Permissions:
        route = routes.GET_GUILD_ROLE_PERMISSIONS.compile(guild=guild, role=role)
        response = await self._request(route)
        assert isinstance(response, dict)
        return permissions_.Permissions(int(response["permissions"]))

    @typing.override
    async def fetch_roles(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> typing.Sequence[guilds.Role]:
        route = routes.GET_GUILD_ROLES.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        guild_id = snowflakes.Snowflake(guild)
        return [serde.convert({**role_payload, "guild_id": guild_id}, guilds.Role) for role_payload in response]

    @typing.override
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
        if not serde.any_unset(color, colour):
            msg = "Can not specify 'color' and 'colour' together."
            raise TypeError(msg)

        if not serde.any_unset(icon, unicode_emoji):
            msg = "Can not specify 'icon' and 'unicode_emoji' together."
            raise TypeError(msg)

        route = routes.POST_GUILD_ROLES.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("permissions", permissions)
        merged_color = colour if color is msgspec.UNSET else color
        if isinstance(merged_color, colors.ColorGradient):
            body.put("colors", merged_color, conversion=_serialize_color_gradient)
        else:
            body.put("color", merged_color, conversion=colors.Color.of)
        body.put("hoist", hoist)
        body.put("unicode_emoji", unicode_emoji)
        body.put("mentionable", mentionable)

        if icon is not msgspec.UNSET:
            icon_resource = files.ensure_resource(icon)
            async with icon_resource.stream(executor=self._executor) as stream:
                body.put("icon", await stream.data_uri())

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Role)

    @typing.override
    async def reposition_roles(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        positions: typing.Mapping[int, snowflakes.SnowflakeishOr[guilds.PartialRole]],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.PATCH_GUILD_ROLES.compile(guild=guild)
        body = [{"id": str(int(role)), "position": pos} for pos, role in positions.items()]
        await self._request(route, json=body, reason=reason)

    @typing.override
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
        if not serde.any_unset(color, colour):
            msg = "Can not specify 'color' and 'colour' together."
            raise TypeError(msg)

        if not serde.any_unset(icon, unicode_emoji):
            msg = "Can not specify 'icon' and 'unicode_emoji' together."
            raise TypeError(msg)

        route = routes.PATCH_GUILD_ROLE.compile(guild=guild, role=role)

        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("permissions", permissions)
        merged_color = colour if color is msgspec.UNSET else color
        if isinstance(merged_color, colors.ColorGradient):
            body.put("colors", merged_color, conversion=_serialize_color_gradient)
        else:
            body.put("color", merged_color, conversion=colors.Color.of)
        body.put("hoist", hoist)
        body.put("unicode_emoji", unicode_emoji)
        body.put("mentionable", mentionable)

        if icon is None:
            body.put("icon", None)
        elif icon is not msgspec.UNSET:
            icon_resource = files.ensure_resource(icon)
            async with icon_resource.stream(executor=self._executor) as stream:
                body.put("icon", await stream.data_uri())

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert({**response, "guild_id": snowflakes.Snowflake(guild)}, guilds.Role)

    @typing.override
    async def delete_role(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        role: snowflakes.SnowflakeishOr[guilds.PartialRole],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_ROLE.compile(guild=guild, role=role)
        await self._request(route, reason=reason)

    @typing.override
    async def fetch_role_member_counts(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Mapping[snowflakes.Snowflake, int]:
        route = routes.GET_GUILD_ROLE_MEMBER_COUNTS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)

        return {snowflakes.Snowflake(role_id): int(count) for (role_id, count) in response.items()}

    @typing.override
    async def estimate_guild_prune_count(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        days: serde.UnsetOr[int] = msgspec.UNSET,
        include_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
    ) -> int:
        route = routes.GET_GUILD_PRUNE.compile(guild=guild)
        query = data_binding.StringMapBuilder()
        query.put("days", days)
        if include_roles is not msgspec.UNSET:
            roles = ",".join(str(int(role)) for role in include_roles)
            query.put("include_roles", roles)
        response = await self._request(route, query=query)
        assert isinstance(response, dict)
        return int(response["pruned"])

    @typing.override
    async def begin_guild_prune(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        days: serde.UnsetOr[int] = msgspec.UNSET,
        compute_prune_count: serde.UnsetOr[bool] = msgspec.UNSET,
        include_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> int | None:
        route = routes.POST_GUILD_PRUNE.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("days", days)
        body.put("compute_prune_count", compute_prune_count)
        body.put_snowflake_array("include_roles", include_roles)
        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        pruned = response.get("pruned")
        return int(pruned) if pruned is not None else None

    @typing.override
    async def fetch_guild_voice_regions(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[voices.VoiceRegion]:
        route = routes.GET_GUILD_VOICE_REGIONS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        return serde.convert(response, list[voices.VoiceRegion])

    @typing.override
    async def fetch_guild_invites(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[invites.InviteWithMetadata] | typing.Sequence[invites.Invite]:
        route = routes.GET_GUILD_INVITES.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)

        # If we are missing MANAGE_GUILD, we will only get normal invites (no metadata)
        if not response:
            return []

        if "created_at" in response[0]:
            return serde.convert(response, list[invites.InviteWithMetadata])

        return serde.convert(response, list[invites.Invite])

    @typing.override
    async def fetch_integrations(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[guilds.Integration]:
        route = routes.GET_GUILD_INTEGRATIONS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        guild_id = snowflakes.Snowflake(guild)
        return [
            msgspec.structs.replace(serde.convert(integration_payload, guilds.Integration), guild_id=guild_id)
            for integration_payload in response
        ]

    @typing.override
    async def fetch_widget(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.GuildWidget:
        route = routes.GET_GUILD_WIDGET.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildWidget)

    @typing.override
    async def fetch_widget_settings(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> guilds.GuildWidgetSettings:
        route = routes.GET_GUILD_WIDGET_SETTINGS.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildWidgetSettings)

    @typing.override
    @deprecation.deprecated("Use 'edit_widget_settings' instead.")
    async def edit_widget(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildChannel]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.GuildWidgetSettings:
        deprecation.warn_deprecated(
            "edit_widget", removal_version="2.8.0", additional_info="Use 'edit_widget_settings' instead."
        )
        return await self.edit_widget_settings(guild, channel=channel, enabled=enabled, reason=reason)

    @typing.override
    async def edit_widget_settings(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.GuildChannel]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> guilds.GuildWidgetSettings:
        route = routes.PATCH_GUILD_WIDGET_SETTINGS.compile(guild=guild)

        body = data_binding.JSONObjectBuilder()
        body.put("enabled", enabled)
        body.put_snowflake("channel_id", channel)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildWidgetSettings)

    @typing.override
    async def fetch_welcome_screen(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> guilds.WelcomeScreen:
        route = routes.GET_GUILD_WELCOME_SCREEN.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.WelcomeScreen)

    @typing.override
    async def edit_welcome_screen(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        *,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        channels: serde.UnsetNoneOr[typing.Sequence[guilds.WelcomeChannel]] = msgspec.UNSET,
    ) -> guilds.WelcomeScreen:
        route = routes.PATCH_GUILD_WELCOME_SCREEN.compile(guild=guild)

        body = data_binding.JSONObjectBuilder()

        body.put("description", description)
        body.put("enabled", enabled)
        body.put_array("welcome_channels", channels, conversion=_serialize_welcome_channel)

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.WelcomeScreen)

    @typing.override
    async def fetch_guild_onboarding(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> guilds.GuildOnboarding:
        route = routes.GET_GUILD_ONBOARDING.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildOnboarding)

    @typing.override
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
        route = routes.PUT_GUILD_ONBOARDING.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake_array("default_channel_ids", default_channel_ids)
        body.put("enabled", enabled)
        body.put("mode", mode, conversion=int)
        if prompts is not msgspec.UNSET:
            body.put("prompts", _build_prompts(prompts))

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, guilds.GuildOnboarding)

    @typing.override
    async def fetch_vanity_url(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> invites.VanityURL:
        route = routes.GET_GUILD_VANITY_URL.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, invites.VanityURL)

    @typing.override
    async def fetch_template(self, template: templates.Template | str) -> templates.Template:
        template = template if isinstance(template, str) else template.code
        route = routes.GET_TEMPLATE.compile(template=template)
        response = await self._request(route)
        assert isinstance(response, dict)
        return templates.deserialize_template(response)

    @typing.override
    async def fetch_guild_templates(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]
    ) -> typing.Sequence[templates.Template]:
        route = routes.GET_GUILD_TEMPLATES.compile(guild=guild)
        response = await self._request(route)
        assert isinstance(response, list)
        return [templates.deserialize_template(template_payload) for template_payload in response]

    @typing.override
    async def sync_guild_template(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], template: templates.Template | str
    ) -> templates.Template:
        template = template if isinstance(template, str) else template.code
        route = routes.PUT_GUILD_TEMPLATE.compile(guild=guild, template=template)
        response = await self._request(route)
        assert isinstance(response, dict)
        return templates.deserialize_template(response)

    @typing.override
    async def create_template(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        *,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
    ) -> templates.Template:
        route = routes.POST_GUILD_TEMPLATES.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("description", description)
        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return templates.deserialize_template(response)

    @typing.override
    async def edit_template(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        template: str | templates.Template,
        *,
        name: serde.UnsetOr[str] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
    ) -> templates.Template:
        template = template if isinstance(template, str) else template.code
        route = routes.PATCH_GUILD_TEMPLATE.compile(guild=guild, template=template)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("description", description)

        response = await self._request(route, json=body)
        assert isinstance(response, dict)
        return templates.deserialize_template(response)

    @typing.override
    async def delete_template(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], template: str | templates.Template
    ) -> templates.Template:
        template = template if isinstance(template, str) else template.code
        route = routes.DELETE_GUILD_TEMPLATE.compile(guild=guild, template=template)
        response = await self._request(route)
        assert isinstance(response, dict)
        return templates.deserialize_template(response)

    @typing.override
    def build_message_action_row(self) -> special_endpoints.MessageActionRowBuilder:
        return special_endpoints_impl.MessageActionRowBuilder()

    @typing.override
    def build_modal_action_row(self) -> special_endpoints.ModalActionRowBuilder:
        return special_endpoints_impl.ModalActionRowBuilder()

    @typing.override
    async def fetch_scheduled_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
    ) -> scheduled_events.ScheduledEvent:
        route = routes.GET_GUILD_SCHEDULED_EVENT.compile(guild=guild, scheduled_event=event)
        query = data_binding.StringMapBuilder()
        query.put("with_user_count", True)

        response = await self._request(route, query=query)

        assert isinstance(response, dict)
        return serde.convert(response, scheduled_events.ConcreteScheduledEvent)

    @typing.override
    async def fetch_scheduled_events(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[scheduled_events.ScheduledEvent]:
        route = routes.GET_GUILD_SCHEDULED_EVENTS.compile(guild=guild)
        query = data_binding.StringMapBuilder()
        query.put("with_user_count", True)

        response = await self._request(route, query=query)

        assert isinstance(response, list)
        return data_binding.cast_variants_array(
            lambda payload: serde.convert(payload, scheduled_events.ConcreteScheduledEvent), response
        )

    async def _create_or_edit_scheduled_stage(
        self,
        route: routes.CompiledRoute,
        entity_type: serde.UnsetNoneOr[int | scheduled_events.ScheduledEventType],
        name: serde.UnsetOr[str],
        *,
        channel: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels_.PartialChannel]] = msgspec.UNSET,
        location: serde.UnsetOr[str] = msgspec.UNSET,
        start_time: serde.UnsetOr[datetime.datetime] = msgspec.UNSET,
        description: serde.UnsetNoneOr[str] = msgspec.UNSET,
        end_time: serde.UnsetNoneOr[datetime.datetime] = msgspec.UNSET,
        image: serde.UnsetOr[files.Resourceish] = msgspec.UNSET,
        privacy_level: serde.UnsetOr[int | scheduled_events.EventPrivacyLevel] = msgspec.UNSET,
        status: serde.UnsetOr[int | scheduled_events.ScheduledEventStatus] = msgspec.UNSET,
        recurrence_rule: serde.UnsetNoneOr[scheduled_events.ScheduledEventRecurrenceRule] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> data_binding.JSONObject:
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("channel_id", channel)
        body.put("name", name)
        body.put("privacy_level", privacy_level)
        body.put("scheduled_start_time", start_time, conversion=datetime.datetime.isoformat)
        body.put("scheduled_end_time", end_time, conversion=datetime.datetime.isoformat)
        body.put("description", description)
        body.put("entity_type", entity_type)
        body.put("status", status)
        body.put("recurrence_rule", recurrence_rule, conversion=_serialize_recurrence_rule)

        if image is not msgspec.UNSET:
            image_resource = files.ensure_resource(image)
            async with image_resource.stream(executor=self._executor) as stream:
                body.put("image", await stream.data_uri())

        if location is not msgspec.UNSET:
            body["entity_metadata"] = {"location": location}

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return response

    @typing.override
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
        route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=guild)
        response = await self._create_or_edit_scheduled_stage(
            route,
            scheduled_events.ScheduledEventType.EXTERNAL,
            name,
            location=location,
            start_time=start_time,
            description=description,
            end_time=end_time,
            image=image,
            privacy_level=privacy_level,
            recurrence_rule=recurrence_rule,
            reason=reason,
        )
        return serde.convert(response, scheduled_events.ScheduledExternalEvent)

    @typing.override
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
        route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=guild)
        response = await self._create_or_edit_scheduled_stage(
            route,
            scheduled_events.ScheduledEventType.STAGE_INSTANCE,
            name,
            channel=channel,
            start_time=start_time,
            description=description,
            end_time=end_time,
            image=image,
            privacy_level=privacy_level,
            recurrence_rule=recurrence_rule,
            reason=reason,
        )
        return serde.convert(response, scheduled_events.ScheduledStageEvent)

    @typing.override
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
        route = routes.POST_GUILD_SCHEDULED_EVENT.compile(guild=guild)
        response = await self._create_or_edit_scheduled_stage(
            route,
            scheduled_events.ScheduledEventType.VOICE,
            name,
            channel=channel,
            start_time=start_time,
            description=description,
            end_time=end_time,
            image=image,
            privacy_level=privacy_level,
            recurrence_rule=recurrence_rule,
            reason=reason,
        )
        return serde.convert(response, scheduled_events.ScheduledVoiceEvent)

    @typing.override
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
        route = routes.PATCH_GUILD_SCHEDULED_EVENT.compile(guild=guild, scheduled_event=event)

        if entity_type is not msgspec.UNSET:
            entity_type = scheduled_events.ScheduledEventType(entity_type)

            # Yes this does have to be explicitly set to None when changing to EXTERNAL
            if entity_type is scheduled_events.ScheduledEventType.EXTERNAL and channel is msgspec.UNSET:
                channel = None

        response = await self._create_or_edit_scheduled_stage(
            route,
            entity_type,
            name,
            channel=channel,
            start_time=start_time,
            description=description,
            end_time=end_time,
            image=image,
            location=location,
            privacy_level=privacy_level,
            status=status,
            recurrence_rule=recurrence_rule,
            reason=reason,
        )
        return serde.convert(response, scheduled_events.ConcreteScheduledEvent)

    @typing.override
    async def delete_scheduled_event(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        event: snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent],
        /,
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_GUILD_SCHEDULED_EVENT.compile(guild=guild, scheduled_event=event)

        await self._request(route, reason=reason)

    @typing.override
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
        if start_at is msgspec.UNSET:
            start_at = snowflakes.Snowflake.max() if newest_first else snowflakes.Snowflake.min()

        return special_endpoints_impl.ScheduledEventUserIterator(
            self._request,
            guild,
            event,
            first_id=_to_searchable_snowflake_str(start_at),
            newest_first=newest_first,
        )

    @typing.override
    async def fetch_stage_instance(
        self, channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel]
    ) -> stage_instances.StageInstance:
        route = routes.GET_STAGE_INSTANCE.compile(channel=channel)
        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, stage_instances.StageInstance)

    @typing.override
    async def create_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        topic: str,
        privacy_level: serde.UnsetOr[int | stage_instances.StageInstancePrivacyLevel] = msgspec.UNSET,
        send_start_notification: serde.UnsetOr[bool] = msgspec.UNSET,
        scheduled_event_id: serde.UnsetOr[snowflakes.SnowflakeishOr[scheduled_events.ScheduledEvent]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stage_instances.StageInstance:
        route = routes.POST_STAGE_INSTANCE.compile()
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("channel_id", channel)
        body.put("topic", topic)
        body.put("privacy_level", privacy_level)
        body.put("send_start_notification", send_start_notification)
        body.put_snowflake("guild_scheduled_event_id", scheduled_event_id)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, stage_instances.StageInstance)

    @typing.override
    async def edit_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        *,
        topic: serde.UnsetOr[str] = msgspec.UNSET,
        privacy_level: serde.UnsetOr[int | stage_instances.StageInstancePrivacyLevel] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> stage_instances.StageInstance:
        route = routes.PATCH_STAGE_INSTANCE.compile(channel=channel)
        body = data_binding.JSONObjectBuilder()
        body.put("topic", topic)
        body.put("privacy_level", privacy_level)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, stage_instances.StageInstance)

    @typing.override
    async def delete_stage_instance(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildStageChannel],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        route = routes.DELETE_STAGE_INSTANCE.compile(channel=channel)
        await self._request(route, reason=reason)

    @typing.override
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
        route = routes.GET_POLL_ANSWER.compile(channel=channel, message=message, answer=answer_id)

        query = data_binding.StringMapBuilder()
        query.put("after", after)
        query.put("limit", limit)

        response = await self._request(route, query=query)

        assert isinstance(response, dict)

        return serde.convert(response["users"], list[users_.User])

    @typing.override
    async def end_poll(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.TextableChannel],
        message: snowflakes.SnowflakeishOr[messages_.PartialMessage],
        /,
    ) -> messages_.Message:
        route = routes.POST_EXPIRE_POLL.compile(channel=channel, message=message)

        response = await self._request(route)
        assert isinstance(response, dict)
        return serde.convert(response, messages_.Message)

    @typing.override
    async def fetch_auto_mod_rules(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[auto_mod.AutoModRule]:
        results = await self._request(routes.GET_GUILD_AUTO_MODERATION_RULES.compile(guild=guild))
        assert isinstance(results, list)
        return serde.convert(results, list[auto_mod.AutoModRule])

    @typing.override
    async def fetch_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        /,
    ) -> auto_mod.AutoModRule:
        result = await self._request(routes.GET_GUILD_AUTO_MODERATION_RULE.compile(guild=guild, rule=rule))
        assert isinstance(result, dict)
        return serde.convert(result, auto_mod.AutoModRule)

    @typing.override
    async def create_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        name: str,
        event_type: auto_mod.AutoModEventType | int,
        trigger: special_endpoints.AutoModTriggerBuilder,
        actions: typing.Sequence[special_endpoints.AutoModActionBuilder],
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        exempt_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        exempt_channels: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.PartialChannel]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> auto_mod.AutoModRule:
        route = routes.POST_GUILD_AUTO_MODERATION_RULE.compile(guild=guild)
        payload = data_binding.JSONObjectBuilder()
        payload.put("name", name)
        payload.put("event_type", event_type)
        payload.put("trigger_type", trigger.type)
        payload.put("trigger_metadata", trigger.build())
        payload.put("enabled", enabled)
        payload.put_snowflake_array("exempt_channels", exempt_channels)
        payload.put_snowflake_array("exempt_roles", exempt_roles)
        payload.put_array("actions", actions, conversion=lambda a: a.build())

        result = await self._request(route, json=payload, reason=reason)
        assert isinstance(result, dict)
        return serde.convert(result, auto_mod.AutoModRule)

    @typing.override
    async def edit_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        name: serde.UnsetOr[str] = msgspec.UNSET,
        event_type: serde.UnsetOr[auto_mod.AutoModEventType | int] = msgspec.UNSET,
        trigger: serde.UnsetOr[special_endpoints.AutoModTriggerBuilder] = msgspec.UNSET,
        actions: serde.UnsetOr[typing.Sequence[special_endpoints.AutoModActionBuilder]] = msgspec.UNSET,
        enabled: serde.UnsetOr[bool] = msgspec.UNSET,
        exempt_roles: serde.UnsetOr[snowflakes.SnowflakeishSequence[guilds.PartialRole]] = msgspec.UNSET,
        exempt_channels: serde.UnsetOr[snowflakes.SnowflakeishSequence[channels_.PartialChannel]] = msgspec.UNSET,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> auto_mod.AutoModRule:
        route = routes.PATCH_GUILD_AUTO_MODERATION_RULE.compile(guild=guild, rule=rule)
        payload = data_binding.JSONObjectBuilder()
        payload.put("name", name)
        payload.put("event_type", event_type)
        payload.put("enabled", enabled)
        payload.put_snowflake_array("exempt_channels", exempt_channels)
        payload.put_snowflake_array("exempt_roles", exempt_roles)
        payload.put("trigger_metadata", trigger, conversion=lambda m: m.build())
        payload.put_array("actions", actions, conversion=lambda a: a.build())

        result = await self._request(route, json=payload, reason=reason)
        assert isinstance(result, dict)
        return serde.convert(result, auto_mod.AutoModRule)

    @typing.override
    async def delete_auto_mod_rule(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        rule: snowflakes.SnowflakeishOr[auto_mod.AutoModRule],
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        await self._request(routes.DELETE_GUILD_AUTO_MODERATION_RULE.compile(guild=guild, rule=rule), reason=reason)

    @typing.override
    async def fetch_default_soundboard_sounds(self) -> typing.Sequence[soundboard.SoundboardSound]:
        response = await self._request(routes.GET_DEFAULT_SOUNDBOARD_SOUNDS.compile())
        assert isinstance(response, list)
        return serde.convert(response, list[soundboard.SoundboardSound])

    @typing.override
    async def fetch_guild_soundboard_sounds(
        self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild], /
    ) -> typing.Sequence[soundboard.SoundboardSound]:
        response = await self._request(routes.GET_GUILD_SOUNDBOARD_SOUNDS.compile(guild=guild))
        assert isinstance(response, dict)
        return serde.convert(response["items"], list[soundboard.SoundboardSound])

    @typing.override
    async def fetch_guild_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        /,
    ) -> soundboard.SoundboardSound:
        response = await self._request(routes.GET_GUILD_SOUNDBOARD_SOUND.compile(guild=guild, sound=sound))
        assert isinstance(response, dict)
        return serde.convert(response, soundboard.SoundboardSound)

    @typing.override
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
        route = routes.POST_GUILD_SOUNDBOARD_SOUND.compile(guild=guild)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("volume", volume)
        if emoji is not msgspec.UNSET:
            _put_emoji(body, emoji)

        async with files.ensure_resource(sound).stream(executor=self._executor) as stream:
            data = await stream.read()
            body.put("sound", files.to_data_uri(data, _guess_sound_mimetype(data) or stream.mimetype))

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, soundboard.SoundboardSound)

    @typing.override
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
        route = routes.PATCH_GUILD_SOUNDBOARD_SOUND.compile(guild=guild, sound=sound)
        body = data_binding.JSONObjectBuilder()
        body.put("name", name)
        body.put("volume", volume)
        if emoji is not msgspec.UNSET:
            _put_emoji(body, emoji)

        response = await self._request(route, json=body, reason=reason)
        assert isinstance(response, dict)
        return serde.convert(response, soundboard.SoundboardSound)

    @typing.override
    async def delete_soundboard_sound(
        self,
        guild: snowflakes.SnowflakeishOr[guilds.PartialGuild],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        *,
        reason: serde.UnsetOr[str] = msgspec.UNSET,
    ) -> None:
        await self._request(routes.DELETE_GUILD_SOUNDBOARD_SOUND.compile(guild=guild, sound=sound), reason=reason)

    @typing.override
    async def send_soundboard_sound(
        self,
        channel: snowflakes.SnowflakeishOr[channels_.GuildVoiceChannel | channels_.GuildStageChannel],
        sound: snowflakes.SnowflakeishOr[soundboard.SoundboardSound],
        *,
        source_guild: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.PartialGuild]] = msgspec.UNSET,
    ) -> None:
        body = data_binding.JSONObjectBuilder()
        body.put_snowflake("sound_id", sound)
        body.put_snowflake("source_guild_id", source_guild)
        await self._request(routes.POST_SEND_SOUNDBOARD_SOUND.compile(channel=channel), json=body)
