"""Entities that are used to describe webhooks on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ApplicationWebhook",
    "ChannelFollowerWebhook",
    "ConcreteWebhook",
    "ExecutableWebhook",
    "IncomingWebhook",
    "PartialWebhook",
    "WebhookType",
)

import typing

import msgspec

from cord_mcp.discord import channels as channels_
from cord_mcp.discord import guilds as guilds_
from cord_mcp.discord import serde, snowflakes, urls
from cord_mcp.discord import users as users_
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import files as files_


@typing.final
class WebhookType(int, enums.Enum):
    """Types of webhook."""

    INCOMING = 1
    CHANNEL_FOLLOWER = 2
    APPLICATION = 3


class PartialWebhook(snowflakes.Unique, frozen=True, kw_only=True):
    """Base class for all webhook implementations."""

    name: str | None = None
    """The name of the webhook."""

    avatar_hash: str | None = msgspec.field(name="avatar", default=None)
    """The avatar hash of the webhook."""

    application_id: snowflakes.Snowflake | None = None
    """The ID of the application that created this webhook."""

    @property
    def type(self) -> WebhookType:
        """The type of the webhook."""
        raise NotImplementedError

    @typing.override
    def __str__(self) -> str:
        return self.name if self.name is not None else f"Unnamed webhook ID {self.id}"

    @property
    def mention(self) -> str:
        """Return a raw mention string for the given webhook's user."""
        return f"<@{self.id}>"

    @property
    def default_avatar_url(self) -> files_.URL:
        """Default avatar URL for the webhook."""
        return routes.CDN_DEFAULT_USER_AVATAR.compile_to_file(urls.CDN_URL, style=0, file_format="png")

    def make_avatar_url(
        self,
        *,
        file_format: serde.UnsetOr[typing.Literal["PNG", "JPEG", "JPG", "WEBP", "AWEBP", "GIF"]] = msgspec.UNSET,
        size: int = 4096,
        lossless: bool = True,
    ) -> files_.URL | None:
        """Generate the avatar URL for this webhook, if set."""
        if self.avatar_hash is None:
            return None

        resolved_format = (
            ("GIF" if self.avatar_hash.startswith("a_") else "PNG")
            if file_format is msgspec.UNSET or not file_format
            else file_format
        )
        return routes.CDN_USER_AVATAR.compile_to_file(
            urls.CDN_URL,
            user_id=self.id,
            hash=self.avatar_hash,
            size=size,
            file_format=resolved_format,
            lossless=lossless,
        )


class IncomingWebhook(PartialWebhook, frozen=True, kw_only=True, tag_field="type", tag=1):
    """Represents an incoming webhook object on Discord."""

    channel_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The channel ID this webhook is for."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The guild ID of the webhook."""

    author: users_.User | None = msgspec.field(name="user", default=None)
    """The user that created the webhook."""

    token: str | None = None
    """The token for the webhook, if available."""

    @property
    def webhook_id(self) -> snowflakes.Snowflake:
        """ID used to execute this entity as a webhook."""
        return self.id

    @property
    @typing.override
    def type(self) -> WebhookType:
        return WebhookType.INCOMING


class ChannelFollowerWebhook(PartialWebhook, frozen=True, kw_only=True, tag_field="type", tag=2):
    """Represents a channel follower webhook object on Discord."""

    channel_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The channel ID this webhook is for."""

    guild_id: snowflakes.Snowflake = snowflakes.Snowflake(0)
    """The guild ID of the webhook."""

    author: users_.User | None = msgspec.field(name="user", default=None)
    """The user that created the webhook."""

    if typing.TYPE_CHECKING:
        source_channel: channels_.PartialChannel | None = None
    else:
        source_channel: channels_.RawPartialChannel | None = None
    """The partial object of the channel this webhook is following."""

    source_guild: guilds_.PartialGuild | None = None
    """The partial object of the guild this webhook is following."""

    @property
    @typing.override
    def type(self) -> WebhookType:
        return WebhookType.CHANNEL_FOLLOWER


class ApplicationWebhook(PartialWebhook, frozen=True, kw_only=True, tag_field="type", tag=3):
    """Represents an application webhook object on Discord."""

    application_id: snowflakes.Snowflake  # pyright: ignore[reportGeneralTypeIssues]
    """The ID of the application that owns this webhook."""

    @property
    @typing.override
    def type(self) -> WebhookType:
        return WebhookType.APPLICATION


ExecutableWebhook = IncomingWebhook
type ConcreteWebhook = IncomingWebhook | ChannelFollowerWebhook | ApplicationWebhook
