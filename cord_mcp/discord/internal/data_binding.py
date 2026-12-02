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
"""Data binding utilities backed by `msgspec`."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Headers",
    "JSONArray",
    "JSONObject",
    "JSONObjectBuilder",
    "JSONPayload",
    "JSONish",
    "Query",
    "StringMapBuilder",
    "URLEncodedFormBuilder",
    "cast_variants_array",
    "default_json_dumps",
    "default_json_loads",
)

import datetime
import typing

import aiohttp
import msgspec
import multidict

from cord_mcp.discord import errors, files, serde, snowflakes

if typing.TYPE_CHECKING:
    import concurrent.futures
    import contextlib

    T_co = typing.TypeVar("T_co", covariant=True)

Headers = typing.Mapping[str, str]
"""Type hint for HTTP headers."""

Query = dict[str, str] | multidict.MultiDict[str]
"""Type hint for HTTP query string."""

JSONObject = typing.Mapping[str, typing.Any]
"""Type hint for a JSON-decoded object representation as a mapping."""

JSONArray = typing.Sequence[typing.Any]
"""Type hint for a JSON-decoded array representation as a sequence."""

JSONish = str | int | float | bool | None | JSONArray | JSONObject
"""Type hint for any valid JSON-decoded type."""

Stringish = str | int | bool | datetime.datetime | msgspec.UnsetType | None | snowflakes.Unique | typing.SupportsInt
"""Type hint for any valid item that can be put in a StringMapBuilder."""

JSONEncoder = typing.Callable[[typing.Any], bytes]
"""Type hint for JSON encoders returning UTF-8 bytes."""

JSONDecoder = typing.Callable[[str | bytes], typing.Any]
"""Type hint for JSON decoders raising `ValueError` on malformed input."""

_StringMapBuilderArg = typing.Mapping[str, str] | multidict.MultiMapping[str] | typing.Iterable[tuple[str, str]]

_APPLICATION_OCTET_STREAM: typing.Final[str] = "application/octet-stream"
_JSON_CONTENT_TYPE: typing.Final[str] = "application/json"
_UTF_8: typing.Final[str] = "utf-8"

default_json_dumps: JSONEncoder = serde.encode
"""Default `msgspec` JSON encoder."""

default_json_loads: JSONDecoder = serde.decode_any
"""Default `msgspec` JSON decoder."""


@typing.final
class JSONPayload(aiohttp.BytesPayload):
    """A JSON payload to use in an aiohttp request."""

    def __init__(self, value: typing.Any, dumps: JSONEncoder = default_json_dumps) -> None:
        super().__init__(dumps(value), content_type=_JSON_CONTENT_TYPE, encoding=_UTF_8)


@typing.final
class URLEncodedFormBuilder:
    """Helper class to generate [`aiohttp.FormData`][]."""

    __slots__: typing.Sequence[str] = ("_fields", "_resources")

    def __init__(self) -> None:
        self._fields: list[tuple[str, str | aiohttp.BytesPayload, str | None]] = []
        self._resources: list[tuple[str, files.Resource[files.AsyncReader]]] = []

    def add_field(self, name: str, data: str | bytes, *, content_type: str | None = None) -> None:
        field_data: str | aiohttp.BytesPayload = aiohttp.BytesPayload(data) if isinstance(data, bytes) else data
        self._fields.append((name, field_data, content_type))

    def add_resource(self, name: str, resource: files.Resource[files.AsyncReader]) -> None:
        self._resources.append((name, resource))

    async def build(
        self, stack: contextlib.AsyncExitStack, executor: concurrent.futures.Executor | None = None
    ) -> aiohttp.FormData:
        form = aiohttp.FormData()

        for field in self._fields:
            form.add_field(field[0], field[1], content_type=field[2])

        for name, resource in self._resources:
            stream = await stack.enter_async_context(resource.stream(executor=executor))
            mimetype = stream.mimetype or _APPLICATION_OCTET_STREAM
            form.add_field(name, stream, filename=stream.filename, content_type=mimetype)

        return form


@typing.final
class StringMapBuilder(multidict.MultiDict[str]):
    """Helper class used to quickly build query strings or header maps.

    Items equal to `msgspec.UNSET` are omitted automatically.
    """

    __slots__: typing.Sequence[str] = ()

    def __init__(  # pyright: ignore[reportInconsistentConstructor]
        self, arg: _StringMapBuilderArg = (), **kwargs: str
    ) -> None:
        super().__init__(arg, **kwargs)

    @typing.overload
    def put(self, key: str, value: Stringish, /) -> None: ...

    @typing.overload
    def put(
        self, key: str, value: serde.UnsetOr[T_co], /, *, conversion: typing.Callable[[T_co], Stringish]
    ) -> None: ...

    def put(
        self,
        key: str,
        value: serde.UnsetOr[typing.Any],
        /,
        *,
        conversion: typing.Callable[[typing.Any], typing.Any] | None = None,
    ) -> None:
        """Add a key and value to the string map unless `value is msgspec.UNSET`."""
        if value is msgspec.UNSET:
            return

        if conversion is not None:
            value = conversion(value)

        if value is True:
            str_val = "true"
        elif value is False:
            str_val = "false"
        elif value is None:
            str_val = "null"
        elif isinstance(value, snowflakes.Unique):
            str_val = str(value.id)
        elif isinstance(value, datetime.datetime):
            str_val = str(snowflakes.Snowflake.from_datetime(value))
        elif isinstance(value, typing.SupportsInt) and not isinstance(value, int):
            str_val = str(int(value))
        else:
            str_val = str(value)

        self.add(key, str_val)

    @typing.overload
    def put_array(self, key: str, values: serde.UnsetOr[typing.Iterable[Stringish]], /) -> None: ...

    @typing.overload
    def put_array(
        self,
        key: str,
        values: serde.UnsetOr[typing.Iterable[T_co]],
        /,
        *,
        conversion: typing.Callable[[T_co], Stringish],
    ) -> None: ...

    def put_array(
        self,
        key: str,
        values: serde.UnsetOr[typing.Iterable[typing.Any]],
        /,
        *,
        conversion: typing.Callable[[typing.Any], Stringish] | None = None,
    ) -> None:
        """Add each value under the same key unless `values is msgspec.UNSET`."""
        if values is msgspec.UNSET:
            return

        if conversion is not None:
            values = map(conversion, values)

        for value in values:
            self.put(key, value)


@typing.final
class JSONObjectBuilder(dict[str, JSONish]):
    """Helper class used to build JSON objects while omitting `msgspec.UNSET` fields."""

    __slots__: typing.Sequence[str] = ()

    def __init__(self) -> None:
        super().__init__()

    @typing.overload
    def put(self, key: str, value: serde.UnsetNoneOr[JSONish], /) -> None: ...

    @typing.overload
    def put(
        self, key: str, value: serde.UnsetNoneOr[T_co], /, *, conversion: typing.Callable[[T_co], JSONish]
    ) -> None: ...

    def put(
        self,
        key: str,
        value: serde.UnsetNoneOr[typing.Any],
        /,
        *,
        conversion: typing.Callable[[typing.Any], JSONish] | None = None,
    ) -> None:
        """Put a JSON value unless `value is msgspec.UNSET`."""
        if value is msgspec.UNSET:
            return

        if not conversion or value is None:
            self[key] = value
        else:
            self[key] = conversion(value)

    @typing.overload
    def put_array(self, key: str, values: serde.UnsetNoneOr[typing.Iterable[JSONish]], /) -> None: ...

    @typing.overload
    def put_array(
        self,
        key: str,
        values: serde.UnsetNoneOr[typing.Iterable[T_co]],
        /,
        *,
        conversion: typing.Callable[[T_co], JSONish],
    ) -> None: ...

    def put_array(
        self,
        key: str,
        values: serde.UnsetNoneOr[typing.Iterable[typing.Any]],
        /,
        *,
        conversion: typing.Callable[[typing.Any], JSONish] | None = None,
    ) -> None:
        """Put a JSON array unless `values is msgspec.UNSET`."""
        if values is msgspec.UNSET:
            return

        if values is not None:
            if conversion:
                self[key] = [conversion(value) for value in values]
            else:
                self[key] = list(values)
        else:
            self[key] = None

    def put_snowflake(self, key: str, value: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[typing.Any]], /) -> None:
        """Put a stringified Snowflake ID unless `value is msgspec.UNSET`."""
        if value is msgspec.UNSET:
            return

        if value is not None:
            self[key] = str(int(value))
        else:
            self[key] = None

    def put_snowflake_array(
        self, key: str, values: serde.UnsetNoneOr[typing.Iterable[snowflakes.SnowflakeishOr[typing.Any]]], /
    ) -> None:
        """Put an array of stringified Snowflake IDs unless `values is msgspec.UNSET`."""
        if values is msgspec.UNSET:
            return

        if values is not None:
            self[key] = [str(int(value)) for value in values]
        else:
            self[key] = None


def cast_variants_array[T_co, T](cast: typing.Callable[[T_co], T], raw_values: typing.Iterable[T_co], /) -> list[T]:
    """Cast an array of enum variants while ignoring unrecognised variant types."""
    results: list[T] = []

    for value in raw_values:
        try:
            results.append(cast(value))
        except errors.UnrecognisedEntityError, msgspec.ValidationError:
            pass

    return results
