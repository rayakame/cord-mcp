"""Entities that are used to describe guild templates on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = ("Template", "TemplateGuild", "TemplateRole", "deserialize_template")

import datetime
import typing

import msgspec

from cord_mcp.discord import channels as channels_
from cord_mcp.discord import colors, guilds, locales, serde, snowflakes, users
from cord_mcp.discord import permissions as permissions_

if typing.TYPE_CHECKING:
    from cord_mcp.discord.internal import data_binding


class TemplateRole(guilds.PartialRole, frozen=True, kw_only=True):
    """The partial role object attached to `Template`."""

    permissions: permissions_.Permissions = permissions_.Permissions.NONE
    """The guild wide permissions this role gives to the members it's attached to."""

    color: colors.Color = colors.Color(0)
    """The colour of this role."""

    is_hoisted: bool = msgspec.field(name="hoist", default=False)
    """Whether this role is hoisting the members it's attached to in the member list."""

    is_mentionable: bool = msgspec.field(name="mentionable", default=False)
    """Whether this role can be mentioned by all regardless of permissions."""


class TemplateGuild(guilds.PartialGuild, frozen=True, kw_only=True):
    """The partial guild object attached to `Template`."""

    icon_hash: str | None = None
    """The hash for the guild icon, if there is one."""

    description: str | None = None
    """The guild's description, if set."""

    verification_level: guilds.GuildVerificationLevel = guilds.GuildVerificationLevel.NONE
    """The verification level needed for a user to participate in this guild."""

    default_message_notifications: guilds.GuildMessageNotificationsLevel = (
        guilds.GuildMessageNotificationsLevel.ALL_MESSAGES
    )
    """The default setting for message notifications in this guild."""

    explicit_content_filter: guilds.GuildExplicitContentFilterLevel = guilds.GuildExplicitContentFilterLevel.DISABLED
    """The setting for the explicit content filter in this guild."""

    preferred_locale: locales.Locale = locales.Locale.EN_US
    """The preferred locale to use for this guild."""

    afk_timeout: serde.SecondsDelta = datetime.timedelta(seconds=300)
    """Timeout for activity before a member is classed as AFK."""

    roles: serde.IdMap[TemplateRole] = msgspec.field(default_factory=serde.empty_dict)
    """The roles in the guild."""

    channels: typing.Mapping[snowflakes.Snowflake, channels_.GuildChannel] = msgspec.field(
        default_factory=serde.empty_dict
    )
    """The channels for the guild."""

    afk_channel_id: snowflakes.Snowflake | None = None
    """The ID for the channel that AFK voice users get sent to."""

    system_channel_id: snowflakes.Snowflake | None = None
    """The ID of the system channel or `None` if it is not enabled."""

    system_channel_flags: guilds.GuildSystemChannelFlag = guilds.GuildSystemChannelFlag.NONE
    """Flags for the guild system channel."""


class Template(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a template used for creating guilds."""

    code: str
    """The template's unique ID."""

    name: str
    """The template's name."""

    description: str | None = None
    """The template's description."""

    usage_count: int = 0
    """The number of times the template has been used to create a guild."""

    creator: users.User
    """The user who created the template."""

    created_at: datetime.datetime
    """When the template was created."""

    updated_at: datetime.datetime
    """When the template was last synced with the source guild."""

    source_guild: TemplateGuild = msgspec.field(name="serialized_source_guild")
    """The partial object of the guild this template is based on."""

    is_unsynced: bool = msgspec.field(name="is_dirty", default=False)
    """Whether this template is missing changes from its source guild."""

    @typing.override
    def __str__(self) -> str:
        return f"https://discord.new/{self.code}"

    @typing.override
    def __hash__(self) -> int:
        return hash(self.code)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Template):
            return self.code == other.code
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


def deserialize_template(payload: data_binding.JSONObject) -> Template:
    """Deserialize a Discord guild `Template` payload (injecting `source_guild_id` into nested channels)."""
    guild_id = snowflakes.Snowflake(payload["source_guild_id"])
    source_guild_payload = dict(payload["serialized_source_guild"])
    raw_channels = source_guild_payload.pop("channels", ())

    template_channels: dict[snowflakes.Snowflake, channels_.GuildChannel] = {}
    for ch_payload in raw_channels:
        enriched = {**ch_payload, "guild_id": guild_id}
        channel = serde.convert(enriched, channels_.ConcreteGuildChannel)
        template_channels[channel.id] = channel

    source_guild_payload["id"] = guild_id
    source_guild_payload["channels"] = {}
    source_guild = msgspec.structs.replace(
        serde.convert(source_guild_payload, TemplateGuild),
        channels=template_channels,
    )
    return Template(
        code=payload["code"],
        name=payload["name"],
        description=payload.get("description"),
        usage_count=int(payload["usage_count"]),
        creator=serde.convert(payload["creator"], users.User),
        created_at=serde.convert(payload["created_at"], datetime.datetime),
        updated_at=serde.convert(payload["updated_at"], datetime.datetime),
        source_guild=source_guild,
        is_unsynced=bool(payload.get("is_dirty", False)),
    )
