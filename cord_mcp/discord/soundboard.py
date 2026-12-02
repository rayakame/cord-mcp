"""Entities that are used to describe soundboard sounds on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("SoundboardSound",)

import typing

import msgspec

from cord_mcp.discord import emojis, files, snowflakes, urls, users


class SoundboardSound(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a soundboard sound."""

    id: snowflakes.Snowflake = msgspec.field(name="sound_id")
    """ID of the sound."""

    name: str
    """Name of the sound."""

    volume: float = 1.0
    """Volume of the sound, from 0 to 1."""

    emoji: emojis.Emoji | None = None
    """Emoji of the sound, if set."""

    emoji_id: snowflakes.Snowflake | None = None
    """Wire custom emoji ID of the sound, if set."""

    emoji_name: str | None = None
    """Wire emoji name of the sound, if set."""

    guild_id: snowflakes.Snowflake | None = None
    """ID of the guild the sound belongs to, or `None` for default sounds."""

    is_available: bool = msgspec.field(name="available", default=True)
    """Whether the sound can be used."""

    user: users.User | None = None
    """User who created the sound, if included."""

    def __post_init__(self) -> None:
        if self.emoji is None:
            if self.emoji_id is not None:
                msgspec.structs.force_setattr(
                    self,
                    "emoji",
                    emojis.CustomEmoji(id=self.emoji_id, name=self.emoji_name or "", is_animated=False),
                )
            elif self.emoji_name is not None:
                msgspec.structs.force_setattr(self, "emoji", emojis.UnicodeEmoji(self.emoji_name))

    @property
    def url(self) -> files.URL:
        """URL of the sound file, served as MP3 or Ogg."""
        return files.URL(f"{urls.CDN_URL}/soundboard-sounds/{self.id}")
