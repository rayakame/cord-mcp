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
"""Utility methods used for parsing timestamps and datetimes from Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "DISCORD_EPOCH",
    "Intervalish",
    "datetime_to_discord_epoch",
    "discord_epoch_to_datetime",
    "iso8601_datetime_string_to_datetime",
    "local_datetime",
    "slow_iso8601_datetime_string_to_datetime",
    "time",
    "time_ns",
    "timespan_to_int",
    "unix_epoch_to_datetime",
    "utc_datetime",
    "uuid",
)

import datetime
import time as time_
import typing
import uuid as uuid_

Intervalish = int | float | datetime.timedelta
"""Type hint representing a naive time period or time span."""

DISCORD_EPOCH: typing.Final[datetime.timedelta] = datetime.timedelta(seconds=1_420_070_400)
"""Discord epoch used within snowflake identifiers."""


def slow_iso8601_datetime_string_to_datetime(datetime_str: str) -> datetime.datetime:
    """Parse an ISO-8601/RFC-3339 datestring into a [`datetime.datetime`][]."""
    if datetime_str.endswith(("z", "Z")):
        datetime_str = datetime_str[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(datetime_str)


iso8601_datetime_string_to_datetime: typing.Callable[[str], datetime.datetime] = (
    slow_iso8601_datetime_string_to_datetime
)


def discord_epoch_to_datetime(epoch: int, /) -> datetime.datetime:
    """Parse a Discord epoch into a [`datetime.datetime`][] object.

    Parameters
    ----------
    epoch
        Number of milliseconds since [1/1/2015 00:00:00 UTC][].

    Returns
    -------
    datetime.datetime
        Number of seconds since [1/1/1970 00:00:00 UTC][].
    """
    return datetime.datetime.fromtimestamp(epoch / 1_000, datetime.UTC) + DISCORD_EPOCH


def datetime_to_discord_epoch(timestamp: datetime.datetime) -> int:
    """Parse a [`datetime.datetime`][] object into an [`int`][] `DISCORD_EPOCH` offset.

    Parameters
    ----------
    timestamp
        Number of seconds since `1/1/1970 00:00:00 UTC`.

    Returns
    -------
    int
        Number of milliseconds since `1/1/2015 00:00:00 UTC`.
    """
    return int((timestamp - DISCORD_EPOCH).timestamp() * 1_000)


def unix_epoch_to_datetime(epoch: float, /, *, is_millis: bool = True) -> datetime.datetime:
    """Parse a UNIX epoch to a [`datetime.datetime`][] object.

    !!! note
        If an epoch that's outside the range of what this system can handle,
        this will return [`datetime.datetime.max`][] if the timestamp is positive,
        or [`datetime.datetime.min`][] otherwise.

    Parameters
    ----------
    epoch
        Number of seconds/milliseconds since [1/1/1970 00:00:00 UTC][].
    is_millis
        [`True`][] by default, indicates the input timestamp is measured in
        milliseconds rather than seconds.

    Returns
    -------
    datetime.datetime
        Number of seconds since [1/1/1970 00:00:00 UTC][].
    """
    # Which of these an out of range timestamp raises depends on the platform and Python version
    try:
        epoch /= (is_millis * 1_000) or 1
        return datetime.datetime.fromtimestamp(epoch, datetime.UTC)
    except OSError, OverflowError, ValueError:
        if epoch > 0:
            return datetime.datetime.max.replace(tzinfo=datetime.UTC)
        return datetime.datetime.min.replace(tzinfo=datetime.UTC)


def timespan_to_int(value: Intervalish, /) -> int:
    """Cast the given timespan in seconds to an integer value.

    Parameters
    ----------
    value
        The number of seconds.

    Returns
    -------
    int
        The integer number of seconds. Fractions are discarded. Negative values
        are removed.
    """
    if isinstance(value, datetime.timedelta):
        value = value.total_seconds()
    return int(max(0, value))


def local_datetime() -> datetime.datetime:
    """Return the current date/time for the system's time zone."""
    return utc_datetime().astimezone()


def utc_datetime() -> datetime.datetime:
    """Return the current date/time for UTC (GMT+0)."""
    return datetime.datetime.now(tz=datetime.UTC)


if typing.TYPE_CHECKING:

    def time() -> float:
        """Epoch time in seconds (since 00:00:00 UTC on January 1, 1970)."""
        raise NotImplementedError

    def time_ns() -> int:
        """Epoch time in nanoseconds (since 00:00:00 UTC on January 1, 1970)."""
        raise NotImplementedError

else:
    time = time_.time
    """Epoch time in seconds (since 00:00:00 UTC on January 1, 1970)."""

    time_ns = time_.time_ns
    """Epoch time in nanoseconds (since 00:00:00 UTC on January 1, 1970)."""


def uuid() -> str:
    """Generate a unique UUID (1ns precision)."""
    return uuid_.uuid1(None, time_ns()).hex
