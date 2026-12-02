"""High-performance `msgspec` JSON serialization, deserialization, and wire-coercion hooks."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "UNSET",
    "CommaTags",
    "DaysDelta",
    "HexBytes",
    "IdMap",
    "MillisecondsDelta",
    "MinutesDelta",
    "SecondsDelta",
    "UnixMillisDatetime",
    "UnixSecondsDatetime",
    "UnsetNoneOr",
    "UnsetOr",
    "UnsetType",
    "all_unset",
    "any_unset",
    "convert",
    "count_unset",
    "dec_hook",
    "decode",
    "decode_any",
    "empty_dict",
    "empty_list",
    "enc_hook",
    "encode",
    "encode_str",
    "to_builtins",
)

import datetime
import types
import typing

import msgspec

from cord_mcp.discord import colors, snowflakes
from cord_mcp.discord.internal import enums, time

UNSET: typing.Final = msgspec.UNSET
"""Sentinel indicating an omitted field in partial payloads or outbound PATCH/POST requests."""

UnsetType: typing.TypeAlias = msgspec.UnsetType  # noqa: UP040
"""Runtime-accessible alias for `msgspec.UnsetType`."""

type UnsetOr[T] = T | msgspec.UnsetType
"""Value of type `T`, or `UNSET` when omitted."""

type UnsetNoneOr[T] = T | msgspec.UnsetType | None
"""Value of type `T`, explicit `None`, or `UNSET` when omitted."""


def empty_dict() -> dict[typing.Any, typing.Any]:
    """Typed empty `dict` factory for `msgspec.field(default_factory=serde.empty_dict)`."""
    return {}


def empty_list() -> list[typing.Any]:
    """Typed empty `list` factory for `msgspec.field(default_factory=serde.empty_list)`."""
    return []


class _SecondsDelta(datetime.timedelta):
    """Wire integer/float seconds decoded into a `datetime.timedelta`."""

    __slots__ = ()


class _MinutesDelta(datetime.timedelta):
    """Wire integer/float minutes decoded into a `datetime.timedelta`."""

    __slots__ = ()


class _MillisecondsDelta(datetime.timedelta):
    """Wire integer/float milliseconds decoded into a `datetime.timedelta`."""

    __slots__ = ()


class _DaysDelta(datetime.timedelta):
    """Wire integer/float days decoded into a `datetime.timedelta`."""

    __slots__ = ()


class _UnixSecondsDatetime(datetime.datetime):
    """Wire UNIX timestamp in seconds decoded into a UTC `datetime.datetime`."""

    __slots__ = ()


class _UnixMillisDatetime(datetime.datetime):
    """Wire UNIX timestamp in milliseconds decoded into a UTC `datetime.datetime`."""

    __slots__ = ()


class _HexBytes(bytes):
    """Wire hex-encoded string decoded into `bytes`."""

    __slots__ = ()


class _CommaTags(tuple[str, ...]):
    """Wire comma-separated string decoded into a `tuple[str, ...]`."""

    __slots__ = ()


class _IdMap[V](dict[snowflakes.Snowflake, V]):
    """Wire array of Snowflake-keyed entities decoded into `{entity.id: entity}`."""

    __slots__ = ()


if typing.TYPE_CHECKING:
    type SecondsDelta = datetime.timedelta
    type MinutesDelta = datetime.timedelta
    type MillisecondsDelta = datetime.timedelta
    type DaysDelta = datetime.timedelta
    type UnixSecondsDatetime = datetime.datetime
    type UnixMillisDatetime = datetime.datetime
    type HexBytes = bytes
    type CommaTags = typing.Sequence[str]
    type IdMap[V] = typing.Mapping[snowflakes.Snowflake, V]
else:
    SecondsDelta = _SecondsDelta
    MinutesDelta = _MinutesDelta
    MillisecondsDelta = _MillisecondsDelta
    DaysDelta = _DaysDelta
    UnixSecondsDatetime = _UnixSecondsDatetime
    UnixMillisDatetime = _UnixMillisDatetime
    HexBytes = _HexBytes
    CommaTags = _CommaTags
    IdMap = _IdMap


def _coerce_unix_datetime(cls: type[datetime.datetime], epoch: float, *, is_millis: bool) -> datetime.datetime:
    scaled = epoch / 1_000.0 if is_millis else float(epoch)
    try:
        return cls.fromtimestamp(scaled, datetime.UTC)
    except OSError, OverflowError, ValueError:
        bound = datetime.datetime.max if scaled > 0 else datetime.datetime.min
        return cls(
            bound.year,
            bound.month,
            bound.day,
            bound.hour,
            bound.minute,
            bound.second,
            bound.microsecond,
            tzinfo=datetime.UTC,
        )


def _coerce_enum(tp: type[enums.Enum], obj: object) -> enums.Enum:
    obj_type: type[typing.Any] = getattr(tp, "__objtype__", object)
    if obj_type is int:
        if isinstance(obj, bool):
            msg = f"Expected int for {tp.__name__}, got bool"
            raise TypeError(msg)
        if isinstance(obj, str) and obj.isascii() and (obj.isdigit() or (obj.startswith("-") and obj[1:].isdigit())):
            obj = int(obj)
    member_map = typing.cast("typing.Mapping[object, enums.Enum]", getattr(tp, "_value_to_member_map_", {}))
    member = member_map.get(obj)
    if member is not None:
        return member
    if not isinstance(obj, obj_type):
        msg = f"Expected {obj_type.__name__} for {tp.__name__}, got {type(obj).__name__}"
        raise TypeError(msg)
    unknown = tp.__new__(tp, obj)
    unknown._name_ = str(obj)
    unknown._value_ = obj
    return unknown


def _coerce_flag(tp: type[enums.Flag], obj: object) -> enums.Flag:
    if isinstance(obj, bool):
        msg = f"Expected int or numeric str for {tp.__name__}, got bool"
        raise TypeError(msg)
    if isinstance(obj, int):
        return tp(obj)
    if isinstance(obj, str) and obj.isascii() and obj.isdigit():
        return tp(int(obj))
    msg = f"Expected int or numeric str for {tp.__name__}, got {type(obj).__name__}"
    raise TypeError(msg)


def dec_hook(tp: typing.Any, obj: object) -> object:
    """Custom `msgspec` decode hook for Discord Snowflakes, Colors, Enums, Flags, Resources, and wire wrappers."""
    if tp is snowflakes.Snowflake:
        if isinstance(obj, bool):
            msg = "Expected Snowflake int or str, got bool"
            raise TypeError(msg)
        if isinstance(obj, int):
            return snowflakes.Snowflake(obj)
        if isinstance(obj, str) and obj.isascii() and obj.isdigit():
            return snowflakes.Snowflake(int(obj))
        msg = f"Expected Snowflake int or numeric str, got {obj!r}"
        raise TypeError(msg)

    if tp is colors.Color:
        if isinstance(obj, bool):
            msg = "Expected Color int or hex str, got bool"
            raise TypeError(msg)
        if isinstance(obj, (int, str)):
            return colors.Color.of(obj)
        msg = f"Expected Color int or hex str, got {type(obj).__name__}"
        raise TypeError(msg)

    origin = typing.get_origin(tp)
    if origin is _IdMap:
        (val_tp,) = typing.get_args(tp)
        if isinstance(obj, (list, tuple)):
            items: list[typing.Any] = msgspec.convert(
                typing.cast("typing.Sequence[typing.Any]", obj),
                type=types.GenericAlias(list, (val_tp,)),
                dec_hook=dec_hook,
                str_keys=True,
            )
            return _IdMap({item.id: item for item in items})
        if isinstance(obj, dict):
            mapped: dict[snowflakes.Snowflake, typing.Any] = msgspec.convert(
                obj,
                type=types.GenericAlias(dict, (snowflakes.Snowflake, val_tp)),
                dec_hook=dec_hook,
                str_keys=True,
            )
            return _IdMap(mapped)
        msg = f"Expected list or dict for IdMap, got {type(obj).__name__}"
        raise TypeError(msg)

    from cord_mcp.discord import files

    if origin is files.Resource or tp is files.Resource or tp is files.WebResource or tp is files.URL:
        if isinstance(obj, files.Resource):
            return typing.cast("files.Resource[typing.Any]", obj)
        if isinstance(obj, str):
            return files.URL(obj)
        msg = f"Expected URL str for Resource, got {type(obj).__name__}"
        raise TypeError(msg)

    if isinstance(tp, type):
        if issubclass(tp, enums.Enum):
            return _coerce_enum(tp, obj)
        if issubclass(tp, enums.Flag):
            return _coerce_flag(tp, obj)

    if tp is _SecondsDelta:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _SecondsDelta(seconds=obj)
        if isinstance(obj, datetime.timedelta):
            return _SecondsDelta(seconds=obj.total_seconds())
        msg = f"Expected numeric seconds, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _MinutesDelta:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _MinutesDelta(minutes=obj)
        if isinstance(obj, datetime.timedelta):
            return _MinutesDelta(seconds=obj.total_seconds())
        msg = f"Expected numeric minutes, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _MillisecondsDelta:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _MillisecondsDelta(milliseconds=obj)
        if isinstance(obj, datetime.timedelta):
            return _MillisecondsDelta(seconds=obj.total_seconds())
        msg = f"Expected numeric milliseconds, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _DaysDelta:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _DaysDelta(days=obj)
        if isinstance(obj, datetime.timedelta):
            return _DaysDelta(seconds=obj.total_seconds())
        msg = f"Expected numeric days, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _UnixSecondsDatetime:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _coerce_unix_datetime(_UnixSecondsDatetime, obj, is_millis=False)
        if isinstance(obj, str):
            dt = time.iso8601_datetime_string_to_datetime(obj)
            return _coerce_unix_datetime(_UnixSecondsDatetime, dt.timestamp(), is_millis=False)
        msg = f"Expected UNIX seconds timestamp, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _UnixMillisDatetime:
        if isinstance(obj, (int, float)) and not isinstance(obj, bool):
            return _coerce_unix_datetime(_UnixMillisDatetime, obj, is_millis=True)
        if isinstance(obj, str):
            dt = time.iso8601_datetime_string_to_datetime(obj)
            return _coerce_unix_datetime(_UnixMillisDatetime, dt.timestamp() * 1_000.0, is_millis=True)
        msg = f"Expected UNIX milliseconds timestamp, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _HexBytes:
        if isinstance(obj, bytes):
            return _HexBytes(obj)
        if isinstance(obj, str):
            return _HexBytes.fromhex(obj)
        msg = f"Expected hex str, got {type(obj).__name__}"
        raise TypeError(msg)

    if tp is _CommaTags:
        if isinstance(obj, str):
            return _CommaTags(part.strip() for part in obj.split(",") if part.strip()) if obj else _CommaTags()
        if isinstance(obj, (list, tuple)):
            seq = typing.cast("typing.Sequence[typing.Any]", obj)
            return _CommaTags(str(part) for part in seq)
        msg = f"Expected comma-separated str, got {type(obj).__name__}"
        raise TypeError(msg)

    from cord_mcp.discord import emojis

    if tp is emojis.UnicodeEmoji:
        if isinstance(obj, str):
            return emojis.UnicodeEmoji(obj)
        if isinstance(obj, dict):
            raw_map = typing.cast("typing.Mapping[str, typing.Any]", obj)
            name = raw_map.get("name")
            if isinstance(name, str):
                return emojis.UnicodeEmoji(name)
        msg = f"Expected str or emoji dict for UnicodeEmoji, got {obj!r}"
        raise TypeError(msg)

    if tp is emojis.Emoji:
        if isinstance(obj, (emojis.UnicodeEmoji, emojis.CustomEmoji)):
            return obj
        if isinstance(obj, str):
            return emojis.UnicodeEmoji(obj)
        if isinstance(obj, dict):
            raw_map = typing.cast("typing.Mapping[str, typing.Any]", obj)
            raw_id = raw_map.get("id")
            if raw_id is not None:
                return emojis.CustomEmoji(
                    id=snowflakes.Snowflake(int(raw_id)),
                    name=raw_map.get("name"),
                    is_animated=bool(raw_map.get("animated", False)),
                )
            raw_name = raw_map.get("name")
            if isinstance(raw_name, str):
                return emojis.UnicodeEmoji(raw_name)
        msg = f"Expected emoji str or dict, got {obj!r}"
        raise TypeError(msg)

    msg = f"Unsupported type {tp!r} for value {obj!r}"
    raise NotImplementedError(msg)


def enc_hook(obj: object) -> object:
    """Custom `msgspec` encode hook for Discord types."""
    if isinstance(obj, snowflakes.Snowflake):
        return str(int(obj))
    if isinstance(obj, colors.Color):
        return int(obj)
    if isinstance(obj, enums.Enum):
        return obj.value
    if isinstance(obj, enums.Flag):
        from cord_mcp.discord import permissions

        if isinstance(obj, permissions.Permissions):
            return str(int(obj))
        return int(obj)
    if isinstance(obj, snowflakes.Unique):
        return str(int(obj.id))
    from cord_mcp.discord import files

    if isinstance(obj, files.Resource):
        return obj.url
    if isinstance(obj, _MinutesDelta):
        return int(obj.total_seconds() // 60)
    if isinstance(obj, _MillisecondsDelta):
        return int(obj.total_seconds() * 1_000)
    if isinstance(obj, _DaysDelta):
        return int(obj.total_seconds() // 86_400)
    if isinstance(obj, datetime.timedelta):
        return int(obj.total_seconds())
    if isinstance(obj, _UnixMillisDatetime):
        return int(obj.timestamp() * 1_000)
    if isinstance(obj, _UnixSecondsDatetime):
        return obj.timestamp()
    if isinstance(obj, _HexBytes):
        return bytes(obj).hex()
    if isinstance(obj, _CommaTags):
        return ", ".join(obj)
    if isinstance(obj, _IdMap):
        return dict(typing.cast("_IdMap[typing.Any]", obj))
    msg = f"Object of type {type(obj).__name__} is not JSON serializable"
    raise TypeError(msg)


_RAW_ENCODER: typing.Final[msgspec.json.Encoder] = msgspec.json.Encoder(enc_hook=enc_hook)
_RAW_DECODER: typing.Final[msgspec.json.Decoder[typing.Any]] = msgspec.json.Decoder()


def decode[T](buf: bytes | bytearray | memoryview | str, type: typing.TypeForm[T], *, strict: bool = True) -> T:
    """Decode UTF-8 JSON bytes or string directly into `type` using `msgspec`."""
    return msgspec.json.decode(buf, type=type, strict=strict, dec_hook=dec_hook)


def decode_any(buf: bytes | bytearray | memoryview | str) -> typing.Any:
    """Decode UTF-8 JSON bytes or string into untyped Python builtins."""
    return _RAW_DECODER.decode(buf)


def encode(obj: object) -> bytes:
    """Encode an object or `msgspec.Struct` into compact UTF-8 JSON bytes."""
    return _RAW_ENCODER.encode(obj)


def encode_str(obj: object) -> str:
    """Encode an object or `msgspec.Struct` into a compact UTF-8 JSON string."""
    return _RAW_ENCODER.encode(obj).decode("utf-8")


def convert[T](obj: object, type: typing.TypeForm[T], *, strict: bool = True) -> T:
    """Convert an already-parsed JSON object/array into `type` using `msgspec`."""
    return msgspec.convert(obj, type=type, strict=strict, dec_hook=dec_hook, str_keys=True)


def to_builtins(obj: object) -> typing.Any:
    """Convert a `msgspec.Struct` or custom Discord value into plain JSON-compatible builtins."""
    return msgspec.to_builtins(obj, enc_hook=enc_hook)


def any_unset(*items: object) -> bool:
    """Return `True` if at least one argument is `UNSET`."""
    return any(item is msgspec.UNSET for item in items)


def all_unset(*items: object) -> bool:
    """Return `True` if all arguments are `UNSET`."""
    return all(item is msgspec.UNSET for item in items)


def count_unset(*items: object) -> int:
    """Count how many arguments are `UNSET`."""
    return sum(item is msgspec.UNSET for item in items)
