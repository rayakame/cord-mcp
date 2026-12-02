"""Entities that are used to describe stickers on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "GuildSticker",
    "PartialSticker",
    "StandardSticker",
    "StickerFormatType",
    "StickerPack",
    "StickerType",
)

import typing

import msgspec

from cord_mcp.discord import serde, snowflakes, urls, users
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import files


@typing.final
class StickerType(int, enums.Enum):
    """The sticker type."""

    STANDARD = 1
    """An official sticker in a pack."""

    GUILD = 2
    """A sticker uploaded to a guild."""


@typing.final
class StickerFormatType(int, enums.Enum):
    """The format types of a sticker's asset."""

    PNG = 1
    """A PNG sticker."""

    APNG = 2
    """An animated PNG sticker."""

    LOTTIE = 3
    """A lottie sticker."""

    GIF = 4
    """A GIF sticker."""


class PartialSticker(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents the partial stickers found attached to messages on Discord."""

    name: str
    """The name of the sticker."""

    format_type: StickerFormatType
    """The format of this sticker's asset."""

    @property
    def url(self) -> files.URL:
        """Default CDN URL for this sticker."""
        return self.make_url()

    def make_url(
        self,
        *,
        file_format: serde.UnsetOr[
            typing.Literal["LOTTIE", "PNG", "JPEG", "JPG", "WEBP", "APNG", "AWEBP", "GIF"]
        ] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL:
        """Generate the image URL for this sticker."""
        sticker_format = StickerFormatType(self.format_type)

        resolved_format: str
        if file_format is msgspec.UNSET or not file_format:
            if sticker_format == StickerFormatType.LOTTIE:
                resolved_format = "LOTTIE"
            elif sticker_format == StickerFormatType.APNG:
                resolved_format = "APNG"
            elif sticker_format == StickerFormatType.GIF:
                resolved_format = "GIF"
            else:
                resolved_format = "PNG"
        else:
            resolved_format = file_format

        if sticker_format == StickerFormatType.GIF:
            if resolved_format == "APNG":
                msg = "This asset is a GIF, which is not available as APNG."
                raise TypeError(msg)
        elif sticker_format == StickerFormatType.APNG:
            if resolved_format in ("AWEBP", "GIF"):
                msg = "This asset is an APNG, which is not available as AWEBP or GIF."
                raise TypeError(msg)
        elif sticker_format == StickerFormatType.PNG:
            if resolved_format in {"APNG", "AWEBP", "GIF"}:
                msg = f"This asset is not animated, so it cannot be retrieved as {resolved_format}."
                raise TypeError(msg)
        elif sticker_format == StickerFormatType.LOTTIE and resolved_format != "LOTTIE":
            msg = "This asset is a LOTTIE, which is not available in alternative formats."
            raise TypeError(msg)

        if resolved_format == "LOTTIE" and self.format_type != StickerFormatType.LOTTIE:
            msg = "This asset is not a LOTTIE, so it cannot be retrieved in the LOTTIE format."
            raise TypeError(msg)

        return routes.CDN_STICKER.compile_to_file(
            urls.MEDIA_PROXY_URL if self.format_type != StickerFormatType.LOTTIE else urls.CDN_URL,
            sticker_id=self.id,
            file_format=resolved_format,
            size=size,
            lossless=lossless,
        )


class StandardSticker(PartialSticker, frozen=True, kw_only=True):
    """Represents a standard Discord sticker that belongs to a pack."""

    description: str | None = None
    """The description of this sticker."""

    pack_id: snowflakes.Snowflake
    """ID of the package this sticker belongs to."""

    sort_value: int = 0
    """The sort value for the sticker in its pack."""

    tags: serde.CommaTags = ()
    """A sequence of this sticker's tags."""

    @property
    def type(self) -> StickerType:
        """The sticker type."""
        return StickerType.STANDARD


class GuildSticker(PartialSticker, frozen=True, kw_only=True):
    """Represents a Discord sticker that belongs to a guild."""

    description: str | None = None
    """The description of this sticker."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The guild this sticker belongs to."""

    is_available: bool = msgspec.field(name="available", default=True)
    """Whether the sticker can be used."""

    tag: str = msgspec.field(name="tags", default="")
    """This sticker's tag."""

    user: users.User | None = None
    """The user that uploaded this sticker, if available."""

    @property
    def type(self) -> StickerType:
        """The sticker type."""
        return StickerType.GUILD


class StickerPack(snowflakes.Unique, frozen=True, kw_only=True):
    """Represents a sticker pack on Discord."""

    name: str
    """The name of the pack."""

    description: str
    """The description of the pack."""

    cover_sticker_id: snowflakes.Snowflake | None = None
    """The ID of a sticker in the pack which is shown as the pack's icon."""

    stickers: typing.Sequence[StandardSticker] = ()
    """The stickers that belong to this pack."""

    sku_id: snowflakes.Snowflake
    """The ID of the pack's SKU."""

    banner_asset_id: snowflakes.Snowflake | None = None
    """ID of the sticker pack's banner image, if set."""

    def make_banner_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the pack's banner image URL, if set."""
        if self.banner_asset_id is None:
            return None

        return routes.CDN_STICKER_PACK_BANNER.compile_to_file(
            urls.CDN_URL, hash=self.banner_asset_id, size=size, file_format=file_format, lossless=lossless
        )
