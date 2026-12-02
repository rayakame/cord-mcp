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
"""Application and entities that are used to describe message embeds on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "Embed",
    "EmbedAuthor",
    "EmbedField",
    "EmbedFlag",
    "EmbedFooter",
    "EmbedImage",
    "EmbedMediaFlag",
    "EmbedProvider",
    "EmbedResource",
    "EmbedResourceWithProxy",
    "EmbedVideo",
    "serialize_embed",
)

import datetime
import textwrap
import typing
import warnings

import msgspec

from cord_mcp.discord import colors, errors, files, serde
from cord_mcp.discord.internal import enums

if typing.TYPE_CHECKING:
    import concurrent.futures
    from typing import Self


@typing.final
class EmbedFlag(enums.Flag):
    """Additional flags for embeds."""

    NONE = 0
    """None."""

    CONTAINS_EXPLICIT_CONTENT = 1 << 4
    """This embed's media was flagged as explicit by Discord's content scanning."""

    IS_CONTENT_INVENTORY_ENTRY = 1 << 5
    """This embed is a fallback for a reply to an activity card."""

    CONTAINS_GORE_CONTENT = 1 << 6
    """This embed's media was flagged as gore by Discord's content scanning."""

    CONTAINS_SELF_HARM_CONTENT = 1 << 7
    """This embed's media was flagged as self-harm by Discord's content scanning."""


@typing.final
class EmbedMediaFlag(enums.Flag):
    """Additional flags for embed images and videos."""

    NONE = 0
    """None."""

    IS_ANIMATED = 1 << 5
    """This image is animated."""


class EmbedResource(msgspec.Struct, files.Resource[files.AsyncReader], frozen=True, kw_only=True):
    """A base type for any resource provided in an embed.

    Resources can be downloaded and uploaded.
    """

    resource: files.Resource[files.AsyncReader] = msgspec.field(name="url")
    """The resource this object wraps around."""

    @property
    @typing.final
    @typing.override
    def url(self) -> str:
        """URL of this embed resource."""
        return self.resource.url

    @property
    @typing.override
    def filename(self) -> str:
        """File name of this embed resource."""
        return self.resource.filename

    @typing.override
    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> files.AsyncReaderContextManager[files.AsyncReader]:
        """Produce a stream of data for the resource."""
        return self.resource.stream(executor=executor, head_only=head_only)


class EmbedResourceWithProxy(EmbedResource, frozen=True, kw_only=True):
    """Resource with a corresponding proxied element."""

    proxy_resource: files.Resource[files.AsyncReader] | None = msgspec.field(name="proxy_url", default=None)
    """The proxied version of the resource, or [`None`][] if not present."""

    @property
    @typing.final
    def proxy_url(self) -> str | None:
        """Proxied URL of this embed resource if applicable, else [`None`][]."""
        return self.proxy_resource.url if self.proxy_resource is not None else None

    @property
    @typing.final
    def proxy_filename(self) -> str | None:
        """File name of the proxied version of this embed resource if applicable, else [`None`][]."""
        return self.proxy_resource.filename if self.proxy_resource is not None else None


class EmbedImage(EmbedResourceWithProxy, frozen=True, kw_only=True):
    """Represents an embed image."""

    height: int | None = None
    """The height of the image, if present and known, otherwise [`None`][]."""

    width: int | None = None
    """The width of the image, if present and known, otherwise [`None`][]."""

    placeholder: str | None = None
    """A thumbhash placeholder of the media, if present and known, otherwise [`None`][]."""

    placeholder_version: int | None = None
    """The version of the placeholder, if present and known, otherwise [`None`][]."""

    flags: EmbedMediaFlag = EmbedMediaFlag.NONE
    """The flags of the media."""


class EmbedVideo(EmbedResourceWithProxy, frozen=True, kw_only=True):
    """Represents an embed video."""

    height: int | None = None
    """The height of the video."""

    width: int | None = None
    """The width of the video."""

    placeholder: str | None = None
    """A thumbhash placeholder of the media, if present and known, otherwise [`None`][]."""

    placeholder_version: int | None = None
    """The version of the placeholder, if present and known, otherwise [`None`][]."""

    flags: EmbedMediaFlag = EmbedMediaFlag.NONE
    """The flags of the media."""


class EmbedProvider(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an embed provider."""

    name: str | None = None
    """The name of the provider."""

    url: str | None = None
    """The URL of the provider."""


class EmbedFooter(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an embed footer."""

    text: str | None = None
    """The footer text, or [`None`][] if not present."""

    icon: EmbedResourceWithProxy | None = None
    """The URL of the footer icon, or [`None`][] if not present."""

    icon_url: files.Resource[files.AsyncReader] | None = None
    """Wire `icon_url` field coerced into `icon` when `icon` is omitted."""

    proxy_icon_url: files.Resource[files.AsyncReader] | None = None
    """Wire `proxy_icon_url` field coerced into `icon` when `icon` is omitted."""

    def __post_init__(self) -> None:
        if self.icon is None and self.icon_url is not None:
            msgspec.structs.force_setattr(
                self,
                "icon",
                EmbedResourceWithProxy(resource=self.icon_url, proxy_resource=self.proxy_icon_url),
            )


class EmbedAuthor(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an author of an embed."""

    name: str | None = None
    """The name of the author, or [`None`][] if not specified."""

    url: str | None = None
    """The URL that the author's name should act as a hyperlink to."""

    icon: EmbedResourceWithProxy | None = None
    """The author's icon, or [`None`][] if not present."""

    icon_url: files.Resource[files.AsyncReader] | None = None
    """Wire `icon_url` field coerced into `icon` when `icon` is omitted."""

    proxy_icon_url: files.Resource[files.AsyncReader] | None = None
    """Wire `proxy_icon_url` field coerced into `icon` when `icon` is omitted."""

    def __post_init__(self) -> None:
        if self.icon is None and self.icon_url is not None:
            msgspec.structs.force_setattr(
                self,
                "icon",
                EmbedResourceWithProxy(resource=self.icon_url, proxy_resource=self.proxy_icon_url),
            )


class EmbedField(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a field in an embed."""

    name: str
    """The name of the field."""

    value: str
    """The value of the field."""

    is_inline: bool = msgspec.field(name="inline", default=False)
    """Whether the field should display inline."""


def _ensure_embed_resource(
    resource: files.Resourceish | EmbedResource | typing.Any,
) -> files.Resource[files.AsyncReader]:
    if isinstance(resource, EmbedResource):
        return resource.resource
    if isinstance(resource, files.Resource):
        return typing.cast("files.Resource[files.AsyncReader]", resource)
    raw_any: typing.Any = resource
    if hasattr(raw_any, "url") and hasattr(raw_any, "filename") and isinstance(raw_any.url, str):
        return typing.cast("files.Resource[files.AsyncReader]", files.URL(raw_any.url, filename=raw_any.filename))
    return files.ensure_resource(resource)


class Embed(msgspec.Struct, kw_only=True):
    """Represents a Discord message embed."""

    title: str | None = None
    """The title of the embed, or [`None`][] if not set."""

    description: str | None = None
    """The description of the embed, or [`None`][] if not set."""

    url: str | None = None
    """The URL of the embed title, or [`None`][] if not set."""

    color: colors.Color | None = None
    """The color of the embed, or [`None`][] if not set."""

    timestamp: datetime.datetime | None = None
    """The UTC/timezone-aware timestamp of the embed, or [`None`][] if not set."""

    fields: list[EmbedField] = msgspec.field(default_factory=serde.empty_list)
    """The list of fields in the embed."""

    author: EmbedAuthor | None = None
    """The author to show in the embed, or [`None`][] if not set."""

    footer: EmbedFooter | None = None
    """The footer of the embed, or [`None`][] if not set."""

    image: EmbedImage | None = None
    """The image set in the embed, or [`None`][] if not set."""

    thumbnail: EmbedImage | None = None
    """The thumbnail set in the embed, or [`None`][] if not set."""

    video: EmbedVideo | None = None
    """The video to show in the embed, or [`None`][] if not set."""

    provider: EmbedProvider | None = None
    """The provider to show in the embed, or [`None`][] if not set."""

    flags: EmbedFlag = EmbedFlag.NONE
    """The flags of the embed."""

    def __post_init__(self) -> None:
        if self.color is not None and not isinstance(self.color, colors.Color):  # pyright: ignore[reportUnnecessaryIsInstance]
            self.color = colors.Color.of(typing.cast("colors.Colorish", self.color))

        if self.timestamp is not None and self.timestamp.tzinfo is None:
            self._warn_naive_datetime()
            self.timestamp = self.timestamp.astimezone()

    @staticmethod
    def _warn_naive_datetime() -> None:
        message = textwrap.dedent(
            """
            You forgot to set a timezone on the timestamp you just set in an embed!

            Hikari converts all datetime objects to UTC (GMT+0) internally, since
            Discord expects all timestamps to be provided using UTC. This means
            that failing to set a timezone may result in bugs where the time appears
            to be incorrectly offset by several hours.

            To avoid this, you should tell the datetime to use the system timezone
            explicitly, or specify a timezone when creating your datetime object.
            Hikari will detect this and perform the correct conversion for you.

              timestamp = datetime.datetime.now().astimezone()
              # or
              timestamp = datetime.datetime.now(tz=datetime.UTC)

            NOTE: datetime.utcnow WILL NOT WORK CORRECTLY WITH THIS IMPLEMENTATION.

            Relying on timezone-naive datetimes may be deprecated and result in
            an error in future releases.

            The offending line of code causing this warning was:"""
        )

        warnings.warn(message, category=errors.HikariWarning, stacklevel=3)

    @classmethod
    def from_received_embed(
        cls,
        *,
        title: str | None = None,
        description: str | None = None,
        url: str | None = None,
        color: colors.Color | None = None,
        timestamp: datetime.datetime | None = None,
        image: EmbedImage | None = None,
        thumbnail: EmbedImage | None = None,
        video: EmbedVideo | None = None,
        author: EmbedAuthor | None = None,
        provider: EmbedProvider | None = None,
        footer: EmbedFooter | None = None,
        fields: typing.Sequence[EmbedField] | None = None,
        flags: EmbedFlag = EmbedFlag.NONE,
    ) -> Embed:
        """Generate an embed from received payload attributes."""
        return cls(
            title=title,
            description=description,
            url=url,
            color=color,
            timestamp=timestamp,
            fields=list(fields) if fields else [],
            author=author,
            footer=footer,
            image=image,
            thumbnail=thumbnail,
            video=video,
            provider=provider,
            flags=flags,
        )

    @property
    def colour(self) -> colors.Color | None:
        """Alias of [`cord_mcp.discord.embeds.Embed.color`][]."""
        return self.color

    @colour.setter
    def colour(self, value: colors.Colorish | None) -> None:
        self.color = colors.Color.of(value) if value is not None else None

    def set_author(
        self,
        *,
        name: str | None = None,
        url: str | None = None,
        icon: files.Resourceish | EmbedResource | None = None,
    ) -> Self:
        """Set the author of this embed."""
        if name is None and url is None and icon is None:
            self.author = None
        else:
            real_icon = EmbedResourceWithProxy(resource=_ensure_embed_resource(icon)) if icon is not None else None
            self.author = EmbedAuthor(name=name, url=url, icon=real_icon)
        return self

    def set_footer(self, text: str | None, *, icon: files.Resourceish | EmbedResource | None = None) -> Self:
        """Set the footer of this embed."""
        if text is None:
            if icon is not None:
                msg = (
                    "Cannot specify footer text in embed to be None while setting a non-None icon. "
                    "Set some textual content in order to use a footer icon."
                )
                raise TypeError(msg)

            self.footer = None
        else:
            real_icon = EmbedResourceWithProxy(resource=_ensure_embed_resource(icon)) if icon is not None else None
            self.footer = EmbedFooter(icon=real_icon, text=text)
        return self

    def set_image(self, image: files.Resourceish | EmbedResource | None = None, /) -> Self:
        """Set the image on this embed."""
        if image is not None:
            self.image = EmbedImage(resource=_ensure_embed_resource(image))
        else:
            self.image = None
        return self

    def set_thumbnail(self, image: files.Resourceish | EmbedResource | None = None, /) -> Self:
        """Set the thumbnail on this embed."""
        if image is not None:
            self.thumbnail = EmbedImage(resource=_ensure_embed_resource(image))
        else:
            self.thumbnail = None
        return self

    def add_field(self, name: str | None = None, value: str | None = None, *, inline: bool = False) -> Self:
        """Add a new field to this embed."""
        if name is None:
            name = ""
        if value is None:
            value = ""
        self.fields.append(EmbedField(name=name, value=value, is_inline=inline))
        return self

    def edit_field(
        self,
        index: int,
        name: serde.UnsetOr[str] = serde.UNSET,
        value: serde.UnsetOr[str] = serde.UNSET,
        /,
        *,
        inline: serde.UnsetOr[bool] = serde.UNSET,
    ) -> Self:
        """Edit an existing field on this embed."""
        field = self.fields[index]
        self.fields[index] = EmbedField(
            name=field.name if name is serde.UNSET else name,
            value=field.value if value is serde.UNSET else value,
            is_inline=field.is_inline if inline is serde.UNSET else inline,
        )
        return self

    def remove_field(self, index: int, /) -> Self:
        """Remove an existing field from this embed."""
        del self.fields[index]
        return self

    def clear_fields(self) -> Self:
        """Remove all existing fields from this embed."""
        self.fields.clear()
        return self

    def total_length(self) -> int:
        """Get the total character count of the embed."""
        total = len(self.title or "") + len(self.description or "")

        for field in self.fields:
            total += len(field.name) + len(field.value)

        if self.footer and self.footer.text:
            total += len(self.footer.text)

        if self.author and self.author.name:
            total += len(self.author.name)

        return total


def serialize_embed(embed: Embed) -> tuple[dict[str, typing.Any], list[files.Resource[files.AsyncReader]]]:
    """Serialize an [`Embed`][] to a Discord JSON dict and collect local file uploads."""
    payload: dict[str, typing.Any] = {}
    uploads: list[files.Resource[files.AsyncReader]] = []

    if embed.title is not None:
        payload["title"] = embed.title

    if embed.description is not None:
        payload["description"] = embed.description

    if embed.url is not None:
        payload["url"] = embed.url

    if embed.timestamp is not None:
        ts = embed.timestamp
        if ts.tzinfo is None:
            ts = ts.astimezone()
        payload["timestamp"] = ts.astimezone(datetime.UTC).isoformat()

    if embed.color is not None:
        payload["color"] = int(embed.color)

    if embed.footer is not None:
        footer_payload: dict[str, typing.Any] = {}

        if embed.footer.text is not None:
            footer_payload["text"] = embed.footer.text

        if embed.footer.icon is not None:
            if not isinstance(embed.footer.icon.resource, files.WebResource):
                uploads.append(embed.footer.icon.resource)

            footer_payload["icon_url"] = embed.footer.icon.url

        payload["footer"] = footer_payload

    if embed.image is not None:
        if not isinstance(embed.image.resource, files.WebResource):
            uploads.append(embed.image.resource)

        payload["image"] = {"url": embed.image.url}

    if embed.thumbnail is not None:
        if not isinstance(embed.thumbnail.resource, files.WebResource):
            uploads.append(embed.thumbnail.resource)

        payload["thumbnail"] = {"url": embed.thumbnail.url}

    if embed.author is not None:
        author_payload: dict[str, typing.Any] = {}

        if embed.author.name is not None:
            author_payload["name"] = embed.author.name

        if embed.author.url is not None:
            author_payload["url"] = embed.author.url

        if embed.author.icon is not None:
            if not isinstance(embed.author.icon.resource, files.WebResource):
                uploads.append(embed.author.icon.resource)

            author_payload["icon_url"] = embed.author.icon.url

        payload["author"] = author_payload

    if embed.fields:
        field_payloads: list[dict[str, typing.Any]] = []
        for i, field in enumerate(embed.fields):
            name = str(field.name) if field.name is not None else None  # pyright: ignore[reportUnnecessaryComparison]
            value = str(field.value) if field.value is not None else None  # pyright: ignore[reportUnnecessaryComparison]

            if name is None:
                msg = f"in embed.fields[{i}].name - cannot have `None`"
                raise TypeError(msg)

            if value is None:
                msg = f"in embed.fields[{i}].value - cannot have `None`"
                raise TypeError(msg)

            field_payloads.append({"name": name, "value": value, "inline": field.is_inline})
        payload["fields"] = field_payloads

    return payload, uploads
