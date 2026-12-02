"""Exceptions and warnings that can be thrown by this library."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "BadRequestError",
    "BulkDeleteError",
    "ClientHTTPResponseError",
    "ComponentStateConflictError",
    "ForbiddenError",
    "GatewayConnectionError",
    "GatewayError",
    "GatewayServerClosedConnectionError",
    "GatewayTransportError",
    "HTTPError",
    "HTTPResponseError",
    "HikariError",
    "HikariInterrupt",
    "HikariWarning",
    "InternalServerError",
    "MissingIntentError",
    "MissingIntentWarning",
    "NotFoundError",
    "RateLimitTooLongError",
    "SearchNotIndexedError",
    "SessionInvalidatedError",
    "ShardCloseCode",
    "UnauthorizedError",
    "UnrecognisedEntityError",
)

import http
import json
import typing

from cord_mcp.discord.internal import data_binding, enums

if typing.TYPE_CHECKING:
    from cord_mcp.discord import intents as intents_
    from cord_mcp.discord import messages, snowflakes
    from cord_mcp.discord.internal import routes


class HikariError(RuntimeError):
    """Base for an error raised by this API."""


class HikariWarning(RuntimeWarning):
    """Base for a warning raised by this API."""


class HikariInterrupt(KeyboardInterrupt):
    """Exception raised when a kill signal is handled internally."""

    def __init__(self, signum: int, signame: str) -> None:
        self.signum = signum
        self.signame = signame
        super().__init__(signum, signame)

    @typing.override
    def __str__(self) -> str:
        return f"Signal {self.signum} ({self.signame}) received"


class ComponentStateConflictError(HikariError):
    """Exception thrown when an action cannot be executed in the component's current state."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)

    @typing.override
    def __str__(self) -> str:
        return self.reason


class UnrecognisedEntityError(HikariError):
    """An exception thrown when an unrecognised entity is found."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)

    @typing.override
    def __str__(self) -> str:
        return self.reason


class GatewayError(HikariError):
    """A base exception type for anything that can be thrown by the Gateway."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)

    @typing.override
    def __str__(self) -> str:
        return self.reason


@typing.final
class ShardCloseCode(int, enums.Enum):
    """Reasons for a shard connection closure."""

    NORMAL_CLOSURE = 1_000
    GOING_AWAY = 1_001
    PROTOCOL_ERROR = 1_002
    TYPE_ERROR = 1_003
    ENCODING_ERROR = 1_007
    POLICY_VIOLATION = 1_008
    TOO_BIG = 1_009
    UNEXPECTED_CONDITION = 1_011
    UNKNOWN_ERROR = 4_000
    UNKNOWN_OPCODE = 4_001
    DECODE_ERROR = 4_002
    NOT_AUTHENTICATED = 4_003
    AUTHENTICATION_FAILED = 4_004
    ALREADY_AUTHENTICATED = 4_005
    INVALID_SEQ = 4_007
    RATE_LIMITED = 4_008
    SESSION_TIMEOUT = 4_009
    INVALID_SHARD = 4_010
    SHARDING_REQUIRED = 4_011
    INVALID_VERSION = 4_012
    INVALID_INTENT = 4_013
    DISALLOWED_INTENT = 4_014

    @property
    def is_standard(self) -> bool:
        """Return [`True`][] if this is a standard code."""
        return (self.value // 1000) == 1


class GatewayTransportError(GatewayError):
    """An exception thrown if an issue occurs at the transport layer."""

    @typing.override
    def __str__(self) -> str:
        return f"Gateway transport error: {self.reason}"


class GatewayConnectionError(GatewayError):
    """An exception thrown if a connection issue occurs."""

    @typing.override
    def __str__(self) -> str:
        return f"Failed to connect to server: {self.reason!r}"


class GatewayServerClosedConnectionError(GatewayError):
    """An exception raised when the server closes the connection."""

    def __init__(
        self,
        reason: str,
        code: ShardCloseCode | int | None = None,
        can_reconnect: bool = False,
    ) -> None:
        self.code = code
        self.can_reconnect = can_reconnect
        super().__init__(reason)

    @typing.override
    def __str__(self) -> str:
        return f"Server closed connection with code {self.code} ({self.reason})"


class SessionInvalidatedError(GatewayError):
    """Exception thrown when a payload could not be sent because the shard started a new session."""


class HTTPError(HikariError):
    """Base exception raised if an HTTP error occurs while making a request."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class HTTPResponseError(HTTPError):
    """Base exception for an erroneous HTTP response."""

    def __init__(
        self,
        url: str,
        status: http.HTTPStatus | int,
        headers: data_binding.Headers,
        raw_body: typing.Any,
        message: str = "",
        code: int = 0,
    ) -> None:
        self.url = url
        self.status = status
        self.headers = headers
        self.raw_body = raw_body
        self.code = code
        super().__init__(message)

    @typing.override
    def __str__(self) -> str:
        if isinstance(self.status, http.HTTPStatus):
            name = self.status.name.replace("_", " ").title()
            name_value = f"{name} {self.status.value}"
        else:
            name_value = f"Unknown Status {self.status}"

        code_str = f" ({self.code})" if self.code else ""

        if self.message:
            body = self.message
        else:
            try:
                body = self.raw_body.decode("utf-8")
            except AttributeError, UnicodeDecodeError, TypeError, ValueError:
                body = str(self.raw_body)

        chomped = len(body) > 200
        return f"{name_value}:{code_str} '{body[:200]}{'...' if chomped else ''}' for {self.url}"


class ClientHTTPResponseError(HTTPResponseError):
    """Base exception for an erroneous HTTP response that is a client error."""


def _dump_errors(obj: data_binding.JSONObject, obj_string: str = "") -> str:
    string = ""
    for key, value in obj.items():
        if isinstance(value, list):
            string += (obj_string or "root") + ":"
            for item in typing.cast("list[typing.Any]", value):
                if isinstance(item, typing.Mapping):
                    string += f"\n - {item['message']}"
            string += "\n\n"
            continue

        current_obj_string = f"{obj_string}{'.' if obj_string else ''}{key}"
        string += _dump_errors(value, current_obj_string)

    return string


class BadRequestError(ClientHTTPResponseError):
    """Raised when you send an invalid request somehow."""

    def __init__(
        self,
        url: str,
        headers: data_binding.Headers,
        raw_body: typing.Any,
        message: str = "",
        code: int = 0,
        *,
        errors: typing.Mapping[str, data_binding.JSONObject] | None = None,
    ) -> None:
        self.errors = errors
        self._cached_str: str | None = None
        super().__init__(url, http.HTTPStatus.BAD_REQUEST, headers, raw_body, message, code)

    @typing.override
    def __str__(self) -> str:
        if self._cached_str:
            return self._cached_str

        value = super().__str__()
        if self.errors:
            value += "\n\n"
            try:
                value += _dump_errors(self.errors).strip("\n")
            except KeyError:
                value += json.dumps(self.errors, indent=2)

        self._cached_str = value
        return value


class UnauthorizedError(ClientHTTPResponseError):
    """Raised when you are not authorized to access a specific resource."""

    def __init__(
        self,
        url: str,
        headers: data_binding.Headers,
        raw_body: typing.Any,
        message: str = "",
        code: int = 0,
    ) -> None:
        super().__init__(url, http.HTTPStatus.UNAUTHORIZED, headers, raw_body, message, code)


class ForbiddenError(ClientHTTPResponseError):
    """Raised when you are not allowed to access a specific resource."""

    def __init__(
        self,
        url: str,
        headers: data_binding.Headers,
        raw_body: typing.Any,
        message: str = "",
        code: int = 0,
    ) -> None:
        super().__init__(url, http.HTTPStatus.FORBIDDEN, headers, raw_body, message, code)


class NotFoundError(ClientHTTPResponseError):
    """Raised when something is not found."""

    def __init__(
        self,
        url: str,
        headers: data_binding.Headers,
        raw_body: typing.Any,
        message: str = "",
        code: int = 0,
    ) -> None:
        super().__init__(url, http.HTTPStatus.NOT_FOUND, headers, raw_body, message, code)


class RateLimitTooLongError(HTTPError):
    """Internal error raised if the wait for a rate limit is too long."""

    def __init__(
        self,
        *,
        route: routes.CompiledRoute,
        is_global: bool,
        retry_after: float,
        max_retry_after: float,
        reset_at: float,
        limit: int | None,
        period: float | None,
    ) -> None:
        self.route = route
        self.is_global = is_global
        self.retry_after = retry_after
        self.max_retry_after = max_retry_after
        self.reset_at = reset_at
        self.limit = limit
        self.period = period
        message = (
            "The request has been rejected, as you would be waiting for more than "
            f"the max retry-after ({max_retry_after}) on route '{route}' "
            f"[is_global={is_global}]"
        )
        super().__init__(message)

    @property
    def remaining(self) -> typing.Literal[0]:
        """Remaining requests in this window (always `0`)."""
        return 0

    @typing.override
    def __str__(self) -> str:
        return self.message


class InternalServerError(HTTPResponseError):
    """Base exception for an erroneous HTTP response that is a 5xx server error."""


class MissingIntentWarning(HikariWarning):
    """Warning raised when subscribing to an event that cannot be fired due to missing intents."""


class BulkDeleteError(HikariError):
    """Exception raised when a bulk delete fails midway through a call."""

    def __init__(self, deleted_messages: snowflakes.SnowflakeishSequence[messages.PartialMessage]) -> None:
        self.deleted_messages = deleted_messages
        super().__init__(deleted_messages)

    @typing.override
    def __str__(self) -> str:
        return f"Error encountered when bulk deleting messages ({len(self.deleted_messages)} messages deleted)"


class SearchNotIndexedError(HikariError):
    """An exception thrown when the search index for the entity is not yet available."""

    def __init__(self, documents_indexed: int, retry_after: float) -> None:
        self.documents_indexed = documents_indexed
        self.retry_after = retry_after
        super().__init__(documents_indexed, retry_after)

    @typing.override
    def __str__(self) -> str:
        return (
            f"The search index is not yet available, retry after {self.retry_after}s "
            f"[documents_indexed={self.documents_indexed}]"
        )


class MissingIntentError(HikariError, ValueError):
    """Error raised when you try to perform an action without an intent."""

    def __init__(self, intents: intents_.Intents) -> None:
        self.intents = intents
        super().__init__(intents)

    @typing.override
    def __str__(self) -> str:
        return "You are missing the following intent(s): " + ", ".join(map(str, self.intents.split()))
