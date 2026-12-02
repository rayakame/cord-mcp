"""Entities that are used to describe emojis on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("CustomEmoji", "Emoji", "KnownCustomEmoji", "UnicodeEmoji")

import re
import typing

import msgspec

from cord_mcp.discord import files, snowflakes, urls, users
from cord_mcp.discord.internal import routes

if typing.TYPE_CHECKING:
    import concurrent.futures

_TWEMOJI_PNG_BASE_URL: typing.Final[str] = "https://raw.githubusercontent.com/discord/twemoji/master/assets/72x72/"
_CUSTOM_EMOJI_REGEX: typing.Final[typing.Pattern[str]] = re.compile(r"<(?P<flags>[^:]*):(?P<name>[^:]*):(?P<id>\d+)>")


@typing.runtime_checkable
class Emoji(typing.Protocol):
    """Structural protocol for Unicode and custom Discord emojis."""

    __slots__: typing.Sequence[str] = ()

    @property
    def name(self) -> str | None:
        """Return the generic name/representation for this emoji."""
        ...

    @property
    def url(self) -> str:
        """URL of the emoji image to display in clients."""
        ...

    @property
    def url_name(self) -> str:
        """Name of the part of the emoji to use in HTTP requests."""
        ...

    @property
    def mention(self) -> str:
        """Mention string to use to mention the emoji with."""
        ...

    @classmethod
    def parse(cls, string: str, /) -> UnicodeEmoji | CustomEmoji:
        """Parse a given string into an emoji object."""
        if string.startswith("<") and string.endswith(">"):
            return CustomEmoji.parse(string)
        return UnicodeEmoji.parse(string)


class UnicodeEmoji(str):
    """Represents a unicode emoji."""

    __slots__: typing.Sequence[str] = ()

    @property
    def name(self) -> str:
        """Return the code points which form the emoji."""
        return str(self)

    @property
    @typing.final
    def url_name(self) -> str:
        return str(self)

    @property
    def mention(self) -> str:
        return str(self)

    @property
    @typing.final
    def codepoints(self) -> typing.Sequence[int]:
        """Integer codepoints that make up this emoji, as UTF-8."""
        return [ord(c) for c in self]

    @property
    def filename(self) -> str:
        """Filename to use if re-uploading this emoji's PNG."""
        codepoints = list(self.codepoints)
        if codepoints[1:2] == [0xFE0F] and len(codepoints) <= 4 and codepoints[2:3] != [0x200D]:
            codepoints = [codepoints[0], *codepoints[2:]]
        return "-".join(f"{c:x}" for c in codepoints) + ".png"

    @property
    def url(self) -> str:
        """Get the Twemoji PNG URL of this emoji."""
        return _TWEMOJI_PNG_BASE_URL + self.filename

    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> files.AsyncReaderContextManager[files.WebReader]:
        """Stream the emoji image from Twemoji CDN."""
        return files.URL(self.url, filename=self.filename).stream(executor=executor, head_only=head_only)

    @property
    @typing.final
    def unicode_escape(self) -> str:
        """Get the unicode escape string for this emoji."""
        return bytes(self, "unicode_escape").decode("utf-8")

    @classmethod
    @typing.final
    def parse_codepoints(cls, codepoint: int, *codepoints: int) -> UnicodeEmoji:
        """Create a unicode emoji from one or more UTF-32 codepoints."""
        return cls("".join(map(chr, (codepoint, *codepoints))))

    @classmethod
    @typing.final
    def parse_unicode_escape(cls, escape: str) -> UnicodeEmoji:
        """Create a unicode emoji from a unicode escape string."""
        return cls(escape.encode("utf-8"), "unicode_escape")

    @classmethod
    @typing.final
    def parse(cls, string: str, /) -> UnicodeEmoji:
        """Parse a given string into a unicode emoji object."""
        return cls(string)


class CustomEmoji(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a custom Discord emoji."""

    name: str | None = None
    """The name of the emoji."""

    is_animated: bool = msgspec.field(name="animated", default=False)
    """Whether the emoji is animated."""

    @typing.override
    def __str__(self) -> str:
        return self.mention

    @typing.override
    def __hash__(self) -> int:
        return hash(self.id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, CustomEmoji):
            return self.id == other.id
        return False

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)

    @property
    def filename(self) -> str:
        return str(self.id) + (".gif" if self.is_animated else ".png")

    @property
    @typing.final
    def url_name(self) -> str:
        return f"{self.name or ''}:{self.id}"

    @property
    @typing.final
    def mention(self) -> str:
        return f"<{'a' if self.is_animated else ''}:{self.url_name}>"

    @property
    @typing.final
    def url(self) -> str:
        ext = "gif" if self.is_animated else "png"
        return routes.CDN_CUSTOM_EMOJI.compile(urls.CDN_URL, emoji_id=self.id, file_format=ext)

    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> files.AsyncReaderContextManager[files.WebReader]:
        """Stream this custom emoji's image from Discord's CDN."""
        return files.URL(self.url, filename=self.filename).stream(executor=executor, head_only=head_only)

    @classmethod
    def parse(cls, string: str, /) -> CustomEmoji:
        """Parse a given emoji mention string into a custom emoji object."""
        if emoji_match := _CUSTOM_EMOJI_REGEX.match(string):
            return CustomEmoji(
                id=snowflakes.Snowflake(emoji_match.group("id")),
                name=emoji_match.group("name"),
                is_animated=emoji_match.group("flags").lower() == "a",
            )

        msg = "Expected an emoji mention"
        raise ValueError(msg)


class KnownCustomEmoji(CustomEmoji, frozen=True, kw_only=True):
    """Represents a custom emoji from a known guild or application."""

    guild_id: snowflakes.Snowflake | None = None
    """The ID of the guild this emoji belongs to, if applicable."""

    role_ids: typing.Sequence[snowflakes.Snowflake] = msgspec.field(name="roles", default=())
    """The IDs of the roles that are whitelisted to use this emoji."""

    user: users.User | None = None
    """The user that created the emoji, if available."""

    is_colons_required: bool = msgspec.field(name="require_colons", default=True)
    """Whether this emoji must be wrapped in colons."""

    is_managed: bool = msgspec.field(name="managed", default=False)
    """Whether the emoji is managed by an integration."""

    is_available: bool = msgspec.field(name="available", default=True)
    """Whether this emoji can currently be used."""
