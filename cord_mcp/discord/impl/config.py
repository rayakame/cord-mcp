"""Data classes containing network and cache configuration settings."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "BasicAuthHeader",
    "CacheComponents",
    "CacheSettings",
    "HTTPSettings",
    "HTTPTimeoutSettings",
    "ProxySettings",
)

import base64
import ssl as ssl_
import typing

import msgspec

from cord_mcp.discord.api import config
from cord_mcp.discord.internal import data_binding

_BASICAUTH_TOKEN_PREFIX: typing.Final[str] = "Basic"
_PROXY_AUTHENTICATION_HEADER: typing.Final[str] = "Proxy-Authentication"


def _ssl_factory(value: bool | ssl_.SSLContext) -> ssl_.SSLContext:
    if not isinstance(value, bool):
        if not isinstance(value, ssl_.SSLContext):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"ssl must be a bool or ssl.SSLContext, got {type(value).__name__}"
            raise TypeError(msg)
        return value

    ssl_ctx = ssl_.create_default_context()
    ssl_ctx.check_hostname = value
    ssl_ctx.verify_mode = ssl_.CERT_REQUIRED if value else ssl_.CERT_NONE
    return ssl_ctx


class BasicAuthHeader(msgspec.Struct, kw_only=True):
    """An object that can be set as a producer for a basic auth header."""

    username: str
    """Username for the header (must not contain `':'`)."""

    password: str
    """Password to use."""

    charset: str = "utf-8"
    """Encoding to use for the username and password."""

    def __post_init__(self) -> None:
        if not isinstance(self.username, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"username must be str, got {type(self.username).__name__}"
            raise TypeError(msg)
        if not isinstance(self.password, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"password must be str, got {type(self.password).__name__}"
            raise TypeError(msg)
        if not isinstance(self.charset, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"charset must be str, got {type(self.charset).__name__}"
            raise TypeError(msg)

    @property
    def header(self) -> str:
        """Create the full `Authentication` header value."""
        raw_token = f"{self.username}:{self.password}".encode(self.charset)
        token_part = base64.b64encode(raw_token).decode(self.charset)
        return f"{_BASICAUTH_TOKEN_PREFIX} {token_part}"

    @typing.override
    def __str__(self) -> str:
        return self.header


class ProxySettings(config.ProxySettings):
    """Settings for configuring an HTTP-based proxy."""

    __slots__: typing.Sequence[str] = ("_trust_env", "_url", "auth", "headers")

    def __init__(
        self,
        *,
        auth: typing.Any = None,
        headers: data_binding.Headers | None = None,
        url: str | None = None,
        trust_env: bool = False,
    ) -> None:
        if not isinstance(trust_env, bool):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"trust_env must be bool, got {type(trust_env).__name__}"
            raise TypeError(msg)
        self.auth = auth
        self.headers = headers
        self._url = url
        self._trust_env = trust_env

    @property
    @typing.override
    def url(self) -> str | None:
        return self._url

    @url.setter
    def url(self, value: str | None) -> None:
        self._url = value

    @property
    @typing.override
    def trust_env(self) -> bool:
        return self._trust_env

    @trust_env.setter
    def trust_env(self, value: bool) -> None:
        self._trust_env = value

    @property
    def all_headers(self) -> data_binding.Headers | None:
        """Return all proxy headers, or `None` if none are configured."""
        if self.headers is None:
            if self.auth is None:
                return None
            return {_PROXY_AUTHENTICATION_HEADER: str(self.auth)}

        if self.auth is None:
            return self.headers
        return {**self.headers, _PROXY_AUTHENTICATION_HEADER: str(self.auth)}

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ProxySettings):
            return (self.auth, self.headers, self._url, self._trust_env) == (
                other.auth,
                other.headers,
                other._url,
                other._trust_env,
            )
        return NotImplemented

    @typing.override
    def __repr__(self) -> str:
        return (
            f"ProxySettings(auth={self.auth!r}, headers={self.headers!r}, "
            f"url={self._url!r}, trust_env={self._trust_env!r})"
        )


class HTTPTimeoutSettings(msgspec.Struct, kw_only=True):
    """Settings to control HTTP request timeouts."""

    acquire_and_connect: float | None = None
    request_socket_connect: float | None = None
    request_socket_read: float | None = None
    total: float | None = 30.0

    def __post_init__(self) -> None:
        for field_name in ("acquire_and_connect", "request_socket_connect", "request_socket_read", "total"):
            value = getattr(self, field_name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (float, int)) or value <= 0):
                msg = f"HTTPTimeoutSettings.{field_name} must be None, or a POSITIVE float/int"
                raise ValueError(msg)


class HTTPSettings(config.HTTPSettings):
    """Settings to control HTTP clients."""

    __slots__: typing.Sequence[str] = (
        "_max_redirects",
        "_ssl",
        "connection_limit",
        "enable_cleanup_closed",
        "force_close_transports",
        "timeouts",
    )

    def __init__(
        self,
        *,
        enable_cleanup_closed: bool = False,
        force_close_transports: bool = True,
        max_redirects: int | None = 10,
        connection_limit: int = 0,
        ssl: bool | ssl_.SSLContext = True,
        timeouts: HTTPTimeoutSettings | None = None,
    ) -> None:
        if not isinstance(enable_cleanup_closed, bool):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"enable_cleanup_closed must be bool, got {type(enable_cleanup_closed).__name__}"
            raise TypeError(msg)
        if not isinstance(force_close_transports, bool):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"force_close_transports must be bool, got {type(force_close_transports).__name__}"
            raise TypeError(msg)
        if max_redirects is not None and (
            isinstance(max_redirects, bool)
            or not isinstance(max_redirects, int)  # pyright: ignore[reportUnnecessaryIsInstance]
            or max_redirects <= 0
        ):
            msg = "http_settings.max_redirects must be None or a POSITIVE integer"
            raise ValueError(msg)
        resolved_timeouts = HTTPTimeoutSettings() if timeouts is None else timeouts
        if not isinstance(resolved_timeouts, HTTPTimeoutSettings):  # pyright: ignore[reportUnnecessaryIsInstance]
            msg = f"timeouts must be HTTPTimeoutSettings, got {type(resolved_timeouts).__name__}"
            raise TypeError(msg)

        self.enable_cleanup_closed = enable_cleanup_closed
        self.force_close_transports = force_close_transports
        self._max_redirects = max_redirects
        self.connection_limit = connection_limit
        self._ssl: ssl_.SSLContext = _ssl_factory(ssl)
        self.timeouts: HTTPTimeoutSettings = resolved_timeouts

    @property
    @typing.override
    def max_redirects(self) -> int | None:
        return self._max_redirects

    @max_redirects.setter
    def max_redirects(self, value: int | None) -> None:
        self._max_redirects = value

    @property
    @typing.override
    def ssl(self) -> ssl_.SSLContext:
        return self._ssl

    @ssl.setter
    def ssl(self, value: bool | ssl_.SSLContext) -> None:
        self._ssl = _ssl_factory(value)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, HTTPSettings):
            return (
                self.enable_cleanup_closed,
                self.force_close_transports,
                self._max_redirects,
                self.connection_limit,
                self._ssl,
                self.timeouts,
            ) == (
                other.enable_cleanup_closed,
                other.force_close_transports,
                other._max_redirects,
                other.connection_limit,
                other._ssl,
                other.timeouts,
            )
        return NotImplemented

    @typing.override
    def __repr__(self) -> str:
        return (
            f"HTTPSettings(enable_cleanup_closed={self.enable_cleanup_closed!r}, "
            f"force_close_transports={self.force_close_transports!r}, max_redirects={self._max_redirects!r}, "
            f"connection_limit={self.connection_limit!r}, ssl={self._ssl!r}, timeouts={self.timeouts!r})"
        )


CacheComponents = config.CacheComponents


class CacheSettings(config.CacheSettings):
    """Settings to control the cache."""

    __slots__: typing.Sequence[str] = ("_components", "_only_my_member", "max_dm_channel_ids", "max_messages")

    def __init__(
        self,
        *,
        components: config.CacheComponents | int = config.CacheComponents.ALL,
        max_messages: int = 300,
        max_dm_channel_ids: int = 50,
        only_my_member: bool = False,
    ) -> None:
        self._components: config.CacheComponents = config.CacheComponents(components)
        self.max_messages = max_messages
        self.max_dm_channel_ids = max_dm_channel_ids
        self._only_my_member = only_my_member

    @property
    @typing.override
    def components(self) -> config.CacheComponents:
        return self._components

    @components.setter
    def components(self, value: config.CacheComponents | int) -> None:
        self._components = config.CacheComponents(value)

    @property
    @typing.override
    def only_my_member(self) -> bool:
        return self._only_my_member

    @only_my_member.setter
    def only_my_member(self, value: bool) -> None:
        self._only_my_member = value

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, CacheSettings):
            return (self._components, self.max_messages, self.max_dm_channel_ids, self._only_my_member) == (
                other._components,
                other.max_messages,
                other.max_dm_channel_ids,
                other._only_my_member,
            )
        return NotImplemented

    @typing.override
    def __repr__(self) -> str:
        return (
            f"CacheSettings(components={self._components!r}, max_messages={self.max_messages!r}, "
            f"max_dm_channel_ids={self.max_dm_channel_ids!r}, only_my_member={self._only_my_member!r})"
        )
