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
"""Special additional endpoints used by the REST API."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "AutoModActionBuilder",
    "AutoModBlockMemberInteractionActionBuilder",
    "AutoModBlockMessageActionBuilder",
    "AutoModKeywordPresetTriggerBuilder",
    "AutoModKeywordTriggerBuilder",
    "AutoModMemberProfileTriggerBuilder",
    "AutoModMentionSpamTriggerBuilder",
    "AutoModSendAlertMessageActionBuilder",
    "AutoModSpamTriggerBuilder",
    "AutoModTimeoutActionBuilder",
    "AutoModTriggerBuilder",
    "AutoPopulatedSelectMenuBuilder",
    "ButtonBuilder",
    "ChannelRepositioner",
    "ChannelSelectMenuBuilder",
    "ComponentBuilder",
    "ContainerComponentBuilder",
    "FileComponentBuilder",
    "GuildOnboardingPromptBuilder",
    "GuildOnboardingPromptOptionBuilder",
    "InteractiveButtonBuilder",
    "LinkButtonBuilder",
    "MediaGalleryComponentBuilder",
    "MediaGalleryItemBuilder",
    "MentionableSelectMenuBuilder",
    "MessageActionRowBuilder",
    "ModalActionRowBuilder",
    "PollAnswerBuilder",
    "PollBuilder",
    "PremiumButtonBuilder",
    "RepositionedChannel",
    "RoleSelectMenuBuilder",
    "SectionComponentBuilder",
    "SelectMenuBuilder",
    "SelectOptionBuilder",
    "SeparatorComponentBuilder",
    "TextDisplayComponentBuilder",
    "TextInputBuilder",
    "TextSelectMenuBuilder",
    "ThumbnailComponentBuilder",
    "TypingIndicator",
    "UserSelectMenuBuilder",
)

import abc
import typing

import msgspec

from cord_mcp.discord import components as components_
from cord_mcp.discord import polls, serde
from cord_mcp.discord.internal import deprecation

if typing.TYPE_CHECKING:
    import types
    from typing import Self

    from cord_mcp.discord import auto_mod, channels, colors, emojis, files, guilds, snowflakes, users


class TypingIndicator(abc.ABC):
    """Result type of [`cord_mcp.discord.api.rest.RESTClient.trigger_typing`][].

    This is an object that can either be awaited like a coroutine to trigger
    the typing indicator once, or an async context manager to keep triggering
    the typing indicator repeatedly until the context finishes.

    !!! note
        This is a helper class that is used by [`cord_mcp.discord.api.rest.RESTClient`][].
        You should only ever need to use instances of this class that are
        produced by that API.
    """

    __slots__: typing.Sequence[str] = ()

    @abc.abstractmethod
    def __await__(self) -> typing.Generator[None, typing.Any]: ...

    @abc.abstractmethod
    async def __aenter__(self) -> None: ...

    @abc.abstractmethod
    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        exception_traceback: types.TracebackType | None,
    ) -> None: ...


class ChannelRepositioner(abc.ABC):
    """Helper class used for repositioning channels in a guild.

    This is an object that should be awaited to trigger the repositioning.
    Only channels to be modified are required.

    !!! note
        This class should only be initialized by [`cord_mcp.discord.api.rest.RESTClient.reposition_channels`][].

    Examples
    --------
    Basic usage:
    ```py
    channel_repositioner = rest.reposition_channels(
        guild=GUILD_ID, reason="The reason."
    )
    channel_repositioner.add_reposition_channel(CHANNEL_ID, position=2)

    await channel_repositioner
    ```
    Change parent:
    ```py
    channel_repositioner = rest.reposition_channels(guild=GUILD_ID)
    channel_repositioner.add_reposition_channel(
        CHANNEL_ID, position=1, lock_permissions=True, parent=CATEGORY_ID
    )
    # when lock_permissions is set to True, the channels permissions will be synced
    # with the new parent.

    await channel_repositioner
    ```

    Raises
    ------
    cord_mcp.discord.errors.UnauthorizedError
        If you are unauthorized to make the request (invalid/missing token).
    cord_mcp.discord.errors.ForbiddenError
        If you cannot access the channel.
    cord_mcp.discord.errors.NotFoundError
        If the channel is not found.
    cord_mcp.discord.errors.RateLimitTooLongError
        Raised in the event that a rate limit occurs that is
        longer than `max_rate_limit` when making a request.
    cord_mcp.discord.errors.InternalServerError
        If an internal error occurs on Discord while handling the request.


    """

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def guild(self) -> snowflakes.SnowflakeishOr[guilds.PartialGuild]:
        """The guild."""

    @abc.abstractmethod
    def set_guild(self, guild: snowflakes.SnowflakeishOr[guilds.PartialGuild]) -> Self:
        """Set the guild.

        Returns
        -------
        ChannelRepositioner
            The channel repositioner.
        """

    @property
    @abc.abstractmethod
    def reason(self) -> serde.UnsetOr[str]:
        """If provided, the reason that will be recorded in the audit logs.

        Maximum of 512 characters.
        """

    @abc.abstractmethod
    def set_reason(self, reason: serde.UnsetOr[str]) -> Self:
        """Set the reason.

        Returns
        -------
        ChannelRepositioner
            The channel repositioner.
        """

    @property
    @abc.abstractmethod
    def positions(self) -> typing.Sequence[RepositionedChannel]:
        """The positions."""

    @abc.abstractmethod
    def set_positions(self, positions: typing.Sequence[RepositionedChannel]) -> Self:
        """Set the positions.

        Returns
        -------
        ChannelRepositioner
            The channel repositioner.
        """

    @abc.abstractmethod
    def add_reposition_channel(
        self,
        channel: snowflakes.SnowflakeishOr[channels.GuildChannel],
        *,
        position: serde.UnsetOr[int] = msgspec.UNSET,
        lock_permissions: serde.UnsetOr[bool] = msgspec.UNSET,
        parent: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]] = msgspec.UNSET,
    ) -> Self:
        """Add a channel that should be repositioned to the channel repositioner.

        Parameters
        ----------
        channel
            The channel that should be repositioned. This can either be a
            `[cord_mcp.discord.channels.GuildChannel`][] or the id of the channel.
        position
            The new position for the channel.

            If [`msgspec.UNSET`][], the position is left unchanged.
        lock_permissions
            Whether the channel should sync permissions to the new parent channel or not.
            When set to `False` or `UNDEFINED` the channel will not sync its permissions
            to the new parent. Only when set to `True` the channel will sync its
            permissions to the new parent.
        parent
            The id of the parent where this channel should be repositioned under.

            If [`None`][], the channel is moved out of its current category.

        Returns
        -------
        ChannelRepositioner
            The channel repositioner.
        """

    @abc.abstractmethod
    def __await__(self) -> typing.Generator[typing.Any, typing.Any, typing.Any]:
        """Reposition the channels in a guild.

        Raises
        ------
        cord_mcp.discord.errors.UnauthorizedError
            If you are unauthorized to make the request (invalid/missing token).
        cord_mcp.discord.errors.ForbiddenError
            If you cannot access the channel.
        cord_mcp.discord.errors.NotFoundError
            If the channel is not found.
        cord_mcp.discord.errors.RateLimitTooLongError
            Raised in the event that a rate limit occurs that is
            longer than `max_rate_limit` when making a request.
        cord_mcp.discord.errors.InternalServerError
            If an internal error occurs on Discord while handling the request.
        """


class RepositionedChannel(abc.ABC):
    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def channel(self) -> snowflakes.SnowflakeishOr[channels.GuildChannel]:
        """Channel property."""

    @abc.abstractmethod
    def set_channel(self, channel: snowflakes.SnowflakeishOr[channels.GuildChannel]) -> Self:
        """Set the channel.

        Returns
        -------
        RepositionedChannel
            The reposition channel helper.
        """

    @property
    @abc.abstractmethod
    def position(self) -> serde.UnsetOr[int]:
        """Position property."""

    @abc.abstractmethod
    def set_position(self, position: serde.UnsetOr[int]) -> Self:
        """Set the position.

        Returns
        -------
        RepositionedChannel
            The reposition channel helper.
        """

    @property
    @abc.abstractmethod
    def lock_permissions(self) -> serde.UnsetOr[bool]:
        """Lock permissions property."""

    @abc.abstractmethod
    def set_lock_permissions(self, lock: serde.UnsetOr[bool]) -> Self:
        """Set the lock.

        Returns
        -------
        RepositionedChannel
            The reposition channel helper.
        """

    @property
    @abc.abstractmethod
    def parent(self) -> serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]]:
        """Parent property."""

    @abc.abstractmethod
    def set_parent(self, parent: serde.UnsetNoneOr[snowflakes.SnowflakeishOr[channels.GuildCategory]]) -> Self:
        """Set the parent.

        Returns
        -------
        RepositionedChannel
            The reposition channel helper.
        """


class GuildOnboardingPromptOptionBuilder(abc.ABC):
    """Interface of a guild onboarding prompt option used to edit guild onboardings."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def title(self) -> str:
        """The prompt's title."""

    @abc.abstractmethod
    def set_title(self, title: str, /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def role_ids(self) -> snowflakes.SnowflakeishSequence[guilds.Role]:
        """The prompt's title."""

    @abc.abstractmethod
    def set_role_ids(self, role_ids: snowflakes.SnowflakeishSequence[guilds.Role], /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def channel_ids(self) -> snowflakes.SnowflakeishSequence[channels.GuildChannel]:
        """The prompt's title."""

    @abc.abstractmethod
    def set_channel_ids(self, channel_ids: snowflakes.SnowflakeishSequence[channels.GuildChannel], /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def description(self) -> serde.UnsetOr[str]:
        """The prompt's title."""

    @abc.abstractmethod
    def set_description(self, title: serde.UnsetOr[str], /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def emoji(self) -> serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str]:
        """Emoji which should appear on this option."""

    @abc.abstractmethod
    def set_emoji(self, emoji: serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str], /) -> Self:
        """Set the emoji to display on this option.

        Parameters
        ----------
        emoji
            Object, ID or raw string of the emoji which should be displayed on
            this option.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class GuildOnboardingPromptBuilder(abc.ABC):
    """Interface of a guild onboarding prompt used to respond to edit guild onboardings.

    !!! Note
        You cannot set the type of the prompt. Discord will automatically do that
        based on how many options the prompt has.
    """

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def id(self) -> serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.GuildOnboardingPrompt]]:
        """The prompt's id."""

    @abc.abstractmethod
    def set_id(self, id: serde.UnsetOr[snowflakes.SnowflakeishOr[guilds.GuildOnboardingPrompt]], /) -> Self:
        """Set this prompt's id.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def title(self) -> str:
        """The prompt's title."""

    @abc.abstractmethod
    def set_title(self, title: str, /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def single_select(self) -> bool:
        """The prompt's title."""

    @abc.abstractmethod
    def set_single_select(self, single_select: bool, /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def required(self) -> bool:
        """The prompt's title."""

    @abc.abstractmethod
    def set_required(self, required: bool, /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def in_onboarding(self) -> bool:
        """The prompt's title."""

    @abc.abstractmethod
    def set_in_onboarding(self, in_onboarding: bool, /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @property
    @abc.abstractmethod
    def options(self) -> typing.Sequence[GuildOnboardingPromptOptionBuilder]:
        """The prompt's title."""

    @abc.abstractmethod
    def set_options(self, options: typing.Sequence[GuildOnboardingPromptOptionBuilder], /) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @abc.abstractmethod
    def add_option(
        self,
        title: str,
        role_ids: serde.UnsetNoneOr[snowflakes.SnowflakeishSequence[guilds.Role]] = msgspec.UNSET,
        channel_ids: serde.UnsetNoneOr[snowflakes.SnowflakeishSequence[channels.GuildChannel]] = msgspec.UNSET,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: serde.UnsetOr[snowflakes.Snowflakeish | emojis.Emoji | str] = msgspec.UNSET,
    ) -> Self:
        """Set this prompt's title.

        Returns
        -------
        GuildOnboardingPromptBuilder
            The guild onboarding builder.
        """

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class ComponentBuilder(abc.ABC):
    """Base class for all component builder classes."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def type(self) -> int | components_.ComponentType:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def id(self) -> serde.UnsetOr[int]:
        """ID of the component.

        It will be used to order components in the layout.

        If not provided, it will be auto populated through increment.
        """

    @abc.abstractmethod
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        """Build a JSON object from this builder and collects all attachments added as components.

        Returns
        -------
        tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]
            The built json object representation of this builder, and the attachments added.
        """


class ButtonBuilder(ComponentBuilder, abc.ABC):
    """Builder class for a message button component."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.BUTTON]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def style(self) -> components_.ButtonStyle | int:
        """Button's style."""

    @property
    @abc.abstractmethod
    def emoji(self) -> snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType:
        """Emoji which should appear on this button."""

    @property
    @abc.abstractmethod
    def label(self) -> serde.UnsetOr[str]:
        """Text label which should appear on this button.

        !!! note
            The text label to that should appear on this button. This may be
            up to 80 characters long.
        """

    @property
    @abc.abstractmethod
    def is_disabled(self) -> bool:
        """Whether the button should be marked as disabled."""

    @abc.abstractmethod
    def set_emoji(self, emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType, /) -> Self:
        """Set the emoji to display on this button.

        Parameters
        ----------
        emoji
            Object, ID or raw string of the emoji which should be displayed on
            this button.

        Returns
        -------
        ButtonBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_label(self, label: serde.UnsetOr[str], /) -> Self:
        """Set the text label which should be displayed on this button.

        Parameters
        ----------
        label
            The text label to show on this button.

            This may be up to 80 characters long.

        Returns
        -------
        ButtonBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_is_disabled(self, state: bool, /) -> Self:
        """Set whether this button should be disabled.

        Parameters
        ----------
        state
            Whether this button should be disabled.

        Returns
        -------
        ButtonBuilder
            The builder object to enable chained calls.
        """


class LinkButtonBuilder(ButtonBuilder, abc.ABC):
    """Builder interface for link buttons."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def url(self) -> str:
        """URL this button should link to when pressed."""


class PremiumButtonBuilder(ButtonBuilder, abc.ABC):
    """Builder interface for premium buttons."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def sku_id(self) -> int:
        """The SKU ID this button should link to when pressed."""


class InteractiveButtonBuilder(ButtonBuilder, abc.ABC):
    """Builder interface for interactive buttons."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def custom_id(self) -> str:
        """Developer set custom ID used for identifying interactions with this button."""

    @abc.abstractmethod
    def set_custom_id(self, custom_id: str, /) -> Self:
        """Set the custom ID used for identifying this button.

        Parameters
        ----------
        custom_id
            Developer set custom ID used for identifying this button.

        Returns
        -------
        InteractiveButtonBuilder
            The builder object to enable chained calls.
        """


class SelectOptionBuilder(abc.ABC):
    """Builder class for select menu options."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def label(self) -> str:
        """User-facing name of the option, max 100 characters."""

    @property
    @abc.abstractmethod
    def value(self) -> str:
        """Developer-defined value of the option, max 100 characters."""

    @property
    @abc.abstractmethod
    def description(self) -> serde.UnsetOr[str]:
        """Description of the option, max 100 characters."""

    @property
    @abc.abstractmethod
    def emoji(self) -> snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType:
        """Emoji which should appear on this option."""

    @property
    @abc.abstractmethod
    def is_default(self) -> bool:
        """Whether this option should be marked as selected by default."""

    @abc.abstractmethod
    def set_label(self, label: str, /) -> Self:
        """Set the option's label.

        Parameters
        ----------
        label
            Label to set for this option. This can be up to 100 characters
            long.

        Returns
        -------
        SelectOptionBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_value(self, value: str, /) -> Self:
        """Set the option's value.

        Parameters
        ----------
        value
            Value to set for this option. This can be up to 100 characters
            long.

        Returns
        -------
        SelectOptionBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_description(self, value: serde.UnsetOr[str], /) -> Self:
        """Set the option's description.

        Parameters
        ----------
        value
            Description to set for this option. This can be up to 100 characters
            long.

        Returns
        -------
        SelectOptionBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_emoji(self, emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType, /) -> Self:
        """Set the emoji to display on this option.

        Parameters
        ----------
        emoji
            Object, ID or raw string of the emoji which should be displayed on
            this option.

        Returns
        -------
        SelectOptionBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_is_default(self, state: bool, /) -> Self:
        """Set whether this option should be selected by default.

        Parameters
        ----------
        state
            Whether this option should be selected by default.

        Returns
        -------
        SelectOptionBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class SelectMenuBuilder(ComponentBuilder, abc.ABC):
    """Builder class for a select menu."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def custom_id(self) -> str:
        """Developer set custom ID used for identifying interactions with this menu."""

    @property
    @abc.abstractmethod
    def is_disabled(self) -> serde.UnsetOr[bool]:
        """Whether the select menu should be marked as disabled.

        If left undefined, Discord defaults this to [`False`][].

        !!! warning
            Modals cannot contain disabled components and will error if this is set.
        """

    @property
    @abc.abstractmethod
    def is_required(self) -> serde.UnsetOr[bool]:
        """Whether a selection is required to submit the modal this menu is in.

        If left undefined, Discord defaults this to [`True`][].

        !!! note
            This is only used by select menus in modals and ignored in messages.
        """

    @property
    @abc.abstractmethod
    def placeholder(self) -> serde.UnsetOr[str]:
        """Placeholder text to display when no options are selected."""

    @property
    @abc.abstractmethod
    def min_values(self) -> serde.UnsetOr[int]:
        """Minimum number of options which must be chosen.

        If left undefined, Discord defaults this to 1.
        Must be less than or equal to [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.max_values`][] and greater
        than or equal to 0.

        !!! note
            In modals this must be at least 1 unless
            [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.is_required`][] is [`False`][].
        """

    @property
    @abc.abstractmethod
    def max_values(self) -> serde.UnsetOr[int]:
        """Maximum number of options which can be chosen.

        If left undefined, Discord defaults this to 1.
        Must be greater than or equal to [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.min_values`][] and
        less than or equal to 25.
        """

    @abc.abstractmethod
    def set_custom_id(self, custom_id: str, /) -> Self:
        """Set the custom ID used for identifying this menu.

        Parameters
        ----------
        custom_id
            Developer set custom ID used for identifying this menu.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_is_disabled(self, state: serde.UnsetOr[bool], /) -> Self:
        """Set whether this menu is disabled.

        !!! warning
            Modals cannot contain disabled components and will error if this is set.

        Parameters
        ----------
        state
            Whether this menu is disabled.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_is_required(self, state: serde.UnsetOr[bool], /) -> Self:
        """Set whether a selection is required to submit the modal this menu is in.

        !!! note
            This is only used by select menus in modals and ignored in messages.

        Parameters
        ----------
        state
            Whether a selection is required.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_placeholder(self, value: serde.UnsetOr[str], /) -> Self:
        """Set place-holder text to be shown when no option is selected.

        Parameters
        ----------
        value
            Place-holder text to be displayed when no option is selected.
            Max 100 characters.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_min_values(self, value: serde.UnsetOr[int], /) -> Self:
        """Set the minimum amount of options which need to be selected for this menu.

        !!! note
            Discord defaults this to 1 if not set and it must be greater than or equal to 0
            and less than or equal to [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.max_values`][].
            In modals this must be at least 1 unless
            [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.is_required`][] is [`False`][].

        Parameters
        ----------
        value
            The minimum amount of options which need to be selected for this menu.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_max_values(self, value: serde.UnsetOr[int], /) -> Self:
        """Set the maximum amount of options which can be selected for this menu.

        !!! note
            Discord defaults this to 1 if not set and it must be less than or equal to 25
            and greater than or equal to [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.min_values`][].

        Parameters
        ----------
        value
            The maximum amount of options which can selected for this menu.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """


class TextSelectMenuBuilder[ParentT_co](SelectMenuBuilder, abc.ABC):
    """Builder class for a text select menu."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def parent(self) -> ParentT_co:
        """Parent object which initialised this builder."""

    @property
    @abc.abstractmethod
    def options(self) -> typing.Sequence[SelectOptionBuilder]:
        """Sequence of the options set for this select menu."""

    @abc.abstractmethod
    def add_option(
        self,
        label: str,
        value: str,
        /,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        is_default: bool = False,
    ) -> Self:
        """Add an option to this menu.

        Parameters
        ----------
        label
            The user-facing name of this option, max 100 characters.
        value
            The developer defined value of this option, max 100 characters.
        description
            The option's description.

            This can be up to 100 characters long.
        emoji
            The option's display emoji.
        is_default
            Whether this option should be selected by default.

        Returns
        -------
        TextSelectMenuBuilder
            The select menu builder to enable call chaining.
        """


class AutoPopulatedSelectMenuBuilder(SelectMenuBuilder, abc.ABC):
    """Base class for builders of select menus whose options are populated by Discord."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def default_values(self) -> serde.UnsetOr[typing.Sequence[components_.SelectDefaultValue]]:
        """The entities selected by default when the menu is shown.

        The amount of default values must be between
        [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.min_values`][] and
        [`cord_mcp.discord.api.special_endpoints.SelectMenuBuilder.max_values`][].
        """

    @abc.abstractmethod
    def set_default_values(self, values: serde.UnsetOr[typing.Sequence[components_.SelectDefaultValue]], /) -> Self:
        """Set the entities selected by default when the menu is shown.

        Parameters
        ----------
        values
            The default values to set.

            Each value must be of a type the menu can list.

        Returns
        -------
        AutoPopulatedSelectMenuBuilder
            The builder object to enable chained calls.
        """


class UserSelectMenuBuilder[ParentT_co](AutoPopulatedSelectMenuBuilder, abc.ABC):
    """Builder class for a user select menu."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def parent(self) -> ParentT_co:
        """Parent object which initialised this builder."""

    @abc.abstractmethod
    def add_default_user(self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /) -> Self:
        """Add a user which is selected by default when the menu is shown.

        Parameters
        ----------
        user
            Object or ID of the user to select by default.

        Returns
        -------
        UserSelectMenuBuilder
            The builder object to enable chained calls.
        """


class RoleSelectMenuBuilder[ParentT_co](AutoPopulatedSelectMenuBuilder, abc.ABC):
    """Builder class for a role select menu."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def parent(self) -> ParentT_co:
        """Parent object which initialised this builder."""

    @abc.abstractmethod
    def add_default_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> Self:
        """Add a role which is selected by default when the menu is shown.

        Parameters
        ----------
        role
            Object or ID of the role to select by default.

        Returns
        -------
        RoleSelectMenuBuilder
            The builder object to enable chained calls.
        """


class MentionableSelectMenuBuilder[ParentT_co](AutoPopulatedSelectMenuBuilder, abc.ABC):
    """Builder class for a mentionable select menu, which lists both users and roles."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def parent(self) -> ParentT_co:
        """Parent object which initialised this builder."""

    @abc.abstractmethod
    def add_default_user(self, user: snowflakes.SnowflakeishOr[users.PartialUser | guilds.Member], /) -> Self:
        """Add a user which is selected by default when the menu is shown.

        Parameters
        ----------
        user
            Object or ID of the user to select by default.

        Returns
        -------
        MentionableSelectMenuBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_default_role(self, role: snowflakes.SnowflakeishOr[guilds.PartialRole], /) -> Self:
        """Add a role which is selected by default when the menu is shown.

        Parameters
        ----------
        role
            Object or ID of the role to select by default.

        Returns
        -------
        MentionableSelectMenuBuilder
            The builder object to enable chained calls.
        """


class ChannelSelectMenuBuilder[ParentT_co](AutoPopulatedSelectMenuBuilder, abc.ABC):
    """Builder class for a channel select menu."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def parent(self) -> ParentT_co:
        """Parent object which initialised this builder."""

    @abc.abstractmethod
    def add_default_channel(self, channel: snowflakes.SnowflakeishOr[channels.PartialChannel], /) -> Self:
        """Add a channel which is selected by default when the menu is shown.

        Parameters
        ----------
        channel
            Object or ID of the channel to select by default.

        Returns
        -------
        ChannelSelectMenuBuilder
            The builder object to enable chained calls.
        """

    @property
    @abc.abstractmethod
    def channel_types(self) -> serde.UnsetOr[typing.Sequence[channels.ChannelType]]:
        """The channel types that can be selected in this menu.

        If left undefined, all channel types can be selected.
        """

    @abc.abstractmethod
    def set_channel_types(self, value: serde.UnsetOr[typing.Sequence[channels.ChannelType]], /) -> Self:
        """Set the valid channel types for this menu.

        Parameters
        ----------
        value
            The valid channel types for this menu.

            If left undefined, all channel types can be selected.

        Returns
        -------
        SelectMenuBuilder
            The builder object to enable chained calls.
        """


class TextInputBuilder(ComponentBuilder, abc.ABC):
    """Builder class for text inputs components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.TEXT_INPUT]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def custom_id(self) -> str:
        """Developer set custom ID used for identifying this text input.

        !!! note
            This custom_id is never used in component interaction events.
            It is meant to be used purely for resolving components modal interactions.
        """

    @property
    @abc.abstractmethod
    def label(self) -> str:
        """Label above this text input."""

    @property
    @abc.abstractmethod
    def style(self) -> components_.TextInputStyle:
        """Style to use for the text input."""

    @property
    @abc.abstractmethod
    def placeholder(self) -> serde.UnsetOr[str]:
        """Placeholder text for when the text input is empty."""

    @property
    @abc.abstractmethod
    def value(self) -> serde.UnsetOr[str]:
        """Pre-filled text that will be sent if the user does not write anything."""

    @property
    @abc.abstractmethod
    def is_required(self) -> bool:
        """Whether this text input is required to be filled-in."""

    @property
    @abc.abstractmethod
    def min_length(self) -> int:
        """Minimum length the text should have."""

    @property
    @abc.abstractmethod
    def max_length(self) -> int:
        """Maximum length the text should have."""

    @abc.abstractmethod
    def set_style(self, style: components_.TextInputStyle | int, /) -> Self:
        """Set the style to use for the text input.

        Parameters
        ----------
        style
            Style to use for the text input.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_custom_id(self, custom_id: str, /) -> Self:
        """Set the custom ID used for identifying this text input.

        Parameters
        ----------
        custom_id
            Developer set custom ID used for identifying this text input.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_label(self, label: str, /) -> Self:
        """Set the label above this text input.

        Parameters
        ----------
        label
            Label above this text input.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_placeholder(self, placeholder: serde.UnsetOr[str], /) -> Self:
        """Set the placeholder text for when the text input is empty.

        Parameters
        ----------
        placeholder
            Placeholder text that will disappear when the user types anything.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_value(self, value: serde.UnsetOr[str], /) -> Self:
        """Pre-filled text that will be sent if the user does not write anything.

        Parameters
        ----------
        value
            Pre-filled text that will be sent if the user does not write anything.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_required(self, required: bool, /) -> Self:
        """Set whether this text input is required to be filled-in.

        Parameters
        ----------
        required
            Whether this text input is required to be filled-in.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_min_length(self, min_length: int, /) -> Self:
        """Set the minimum length the text should have.

        Parameters
        ----------
        min_length
            The minimum length the text should have.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def set_max_length(self, max_length: int, /) -> Self:
        """Set the maximum length the text should have.

        Parameters
        ----------
        max_length
            The maximum length the text should have.

        Returns
        -------
        TextInputBuilder
            The builder object to enable chained calls.
        """


class MessageActionRowBuilder(ComponentBuilder, abc.ABC):
    """Builder class for action row components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.ACTION_ROW]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def components(self) -> typing.Sequence[MessageActionRowBuilderComponentsT]:
        """Sequence of the component builders registered within this action row."""

    @abc.abstractmethod
    def add_component(self, component: MessageActionRowBuilderComponentsT, /) -> Self:
        """Add a component to this action row builder.

        !!! warning
            It is generally better to use
            [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_interactive_button`][]
            and [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_select_menu`][]
            to add your component to the builder. Those methods utilize this one.

        Parameters
        ----------
        component
            The component builder to add to the action row.

        Returns
        -------
        ActionRowBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_interactive_button(
        self,
        style: components_.InteractiveButtonTypesT,
        custom_id: str,
        /,
        *,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add an interactive button component to this action row builder.

        Either `emoji` or `label` (exclusively) must be provided to be the button's
        displayed label.

        Parameters
        ----------
        style
            The button's style.
        custom_id
            The developer-defined custom identifier used to identify which button
            triggered component interactions.
        emoji
            The button's display emoji.
        label
            The button's display label.
        is_disabled
            Whether the button should be marked as disabled.
        id
            The ID to give to the button.

            If not provided, auto populated through increment.

        Returns
        -------
        ActionRowBuilder
            The action row builder to enable chained calls.
        """

    @abc.abstractmethod
    def add_link_button(
        self,
        url: str,
        /,
        *,
        emoji: snowflakes.Snowflakeish | emojis.Emoji | str | msgspec.UnsetType = msgspec.UNSET,
        label: serde.UnsetOr[str] = msgspec.UNSET,
        is_disabled: bool = False,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add a link button component to this action row builder.

        Either `emoji` or `label` (exclusively) must be provided to be the button's
        displayed label.

        Parameters
        ----------
        url
            The URL the link button should redirect to.
        emoji
            The button's display emoji.
        label
            The button's display label.
        is_disabled
            Whether the button should be marked as disabled.
        id
            The ID to give to the button.

            If not provided, auto populated through increment.

        Returns
        -------
        ActionRowBuilder
            The action row builder to enable chained calls.
        """

    @abc.abstractmethod
    def add_premium_button(self, sku_id: int, /, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        """Add a premium button component to this action row builder.

        Parameters
        ----------
        sku_id
            The SKU ID that this button will link to.
        id
            The ID to give to the button.

            If not provided, auto populated through increment.

        Returns
        -------
        ActionRowBuilder
            The action row builder to enable chained calls.
        """

    @abc.abstractmethod
    @deprecation.deprecated("Use 'add_user_menu', 'add_role_menu' or 'add_mentionable_menu' instead.")
    def add_select_menu(
        self,
        type_: components_.ComponentType | int,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add a select menu component to this action row builder.

        !!! deprecated 2.7.1
            Use [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_user_menu`][],
            [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_role_menu`][] or
            [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_mentionable_menu`][]
            instead. This will be removed in `2.9.0`.

        For channel select menus and text select menus see
        [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_channel_menu`][]
        and [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_text_menu`][].

        Parameters
        ----------
        type_
            The type for the select menu.
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        ActionRowBuilder
            The action row builder to enable chained calls.

        Raises
        ------
        ValueError
            If an invalid select menu type is passed.
        """

    @abc.abstractmethod
    def add_channel_menu(
        self,
        custom_id: str,
        /,
        *,
        channel_types: serde.UnsetOr[typing.Sequence[channels.ChannelType]] = msgspec.UNSET,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> ChannelSelectMenuBuilder[Self]:
        """Add a channel select menu component to this action row builder.

        Parameters
        ----------
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        channel_types
            The channel types this select menu should allow.

            If left undefined then there will be no channel type restriction.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        ChannelSelectMenuBuilder
            The channel select menu builder.

            [`cord_mcp.discord.api.special_endpoints.ChannelSelectMenuBuilder.parent`][] can be used to return to this
            action row while chaining calls.

        Raises
        ------
        ValueError
            If an invalid select menu type is passed.
        """

    @abc.abstractmethod
    def add_text_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> TextSelectMenuBuilder[Self]:
        """Add a select menu component to this action row builder.

        Parameters
        ----------
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        TextSelectMenuBuilder
            The text select menu builder.

            [`cord_mcp.discord.api.special_endpoints.TextSelectMenuBuilder.add_option`][] should be called to add
            options to the returned builder then
            [`cord_mcp.discord.api.special_endpoints.TextSelectMenuBuilder.parent`][] can be used to return to this
            action row while chaining calls.

        Raises
        ------
        ValueError
            If an invalid select menu type is passed.
        """

    @abc.abstractmethod
    def add_user_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> UserSelectMenuBuilder[Self]:
        """Add a user select menu component to this action row builder.

        Parameters
        ----------
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        UserSelectMenuBuilder
            The user select menu builder.

            The `add_default_*` methods of the returned builder can be used to
            set default values then
            [`cord_mcp.discord.api.special_endpoints.UserSelectMenuBuilder.parent`][] can be used to
            return to this action row while chaining calls.
        """

    @abc.abstractmethod
    def add_role_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> RoleSelectMenuBuilder[Self]:
        """Add a role select menu component to this action row builder.

        Parameters
        ----------
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        RoleSelectMenuBuilder
            The role select menu builder.

            The `add_default_*` methods of the returned builder can be used to
            set default values then
            [`cord_mcp.discord.api.special_endpoints.RoleSelectMenuBuilder.parent`][] can be used to
            return to this action row while chaining calls.
        """

    @abc.abstractmethod
    def add_mentionable_menu(
        self,
        custom_id: str,
        /,
        *,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        min_values: serde.UnsetOr[int] = msgspec.UNSET,
        max_values: serde.UnsetOr[int] = msgspec.UNSET,
        is_disabled: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> MentionableSelectMenuBuilder[Self]:
        """Add a mentionable select menu component to this action row builder.

        Parameters
        ----------
        custom_id
            A developer-defined custom identifier used to identify which menu
            triggered component interactions.
        placeholder
            Placeholder text to show when no entries have been selected.
        min_values
            The minimum amount of entries which need to be selected.

            If left undefined, Discord defaults this to 1.
        max_values
            The maximum amount of entries which can be selected.

            If left undefined, Discord defaults this to 1.
        is_disabled
            Whether this select menu should be marked as disabled.

            If left undefined, Discord defaults this to [`False`][].
        id
            The ID to give to the menu.

            If not provided, auto populated through increment.

        Returns
        -------
        MentionableSelectMenuBuilder
            The mentionable select menu builder.

            The `add_default_*` methods of the returned builder can be used to
            set default values then
            [`cord_mcp.discord.api.special_endpoints.MentionableSelectMenuBuilder.parent`][] can be used to
            return to this action row while chaining calls.
        """


class ModalActionRowBuilder(ComponentBuilder, abc.ABC):
    """Builder class for modal action row components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.ACTION_ROW]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def components(self) -> typing.Sequence[ModalActionRowBuilderComponentsT]:
        """Sequence of the component builders registered within this action row."""

    @abc.abstractmethod
    def add_component(self, component: ModalActionRowBuilderComponentsT, /) -> Self:
        """Add a component to this action row builder.

        !!! warning
            It is generally better to use
            [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_interactive_button`][]
            and [`cord_mcp.discord.api.special_endpoints.MessageActionRowBuilder.add_select_menu`][]
            to add your component to the builder. Those methods utilize this one.

        Parameters
        ----------
        component
            The component builder to add to the action row.

        Returns
        -------
        ActionRowBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_text_input(
        self,
        custom_id: str,
        label: str,
        /,
        *,
        style: components_.TextInputStyle = components_.TextInputStyle.SHORT,
        placeholder: serde.UnsetOr[str] = msgspec.UNSET,
        value: serde.UnsetOr[str] = msgspec.UNSET,
        required: bool = True,
        min_length: int = 0,
        max_length: int = 4000,
    ) -> Self:
        """Add a text input component to this action row builder.

        Parameters
        ----------
        custom_id
            Developer set custom ID used for identifying this text input.
        label
            Label above this text input.
        style
            The text input's style.
        placeholder
            Placeholder text to display when the text input is empty.
        value
            Default text to pre-fill the field with.
        required
            Whether text must be supplied for this text input.
        min_length
            Minimum length the input text can be.

            This can be greater than or equal to 0 and less than or equal to 4000.
        max_length
            Maximum length the input text can be.

            This can be greater than or equal to 1 and less than or equal to 4000.

        Returns
        -------
        ModalActionRowBuilder
            The modal action row builder to enable call chaining.
        """


class SectionComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for section components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.SECTION]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def components(self) -> typing.Sequence[SectionBuilderComponentsT]:
        """The components attached to the section."""

    @property
    @abc.abstractmethod
    def accessory(self) -> SectionBuilderAccessoriesT:
        """The accessory attached to the section."""

    @abc.abstractmethod
    def add_component(self, component: SectionBuilderComponentsT) -> Self:
        """Add a component to this section builder.

        !!! warning
            It is generally better to use
            [`cord_mcp.discord.api.special_endpoints.SectionComponentBuilder.add_text_display`][]
            to add your component to the builder. Those methods utilize this one.

        Parameters
        ----------
        component
            The component builder to add to the section.

        Returns
        -------
        SectionComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_text_display(self, content: str, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        """Add a text display component to this section builder.

        Parameters
        ----------
        content
            The content for the text display.
        id
            The ID to give to the text display.

            If not provided, auto populated through increment.

        Returns
        -------
        SectionComponentBuilder
            The builder object to enable chained calls.
        """


class TextDisplayComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for text display components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.TEXT_DISPLAY]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def content(self) -> str:
        """The content for the text display."""


class ThumbnailComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for thumbnail components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.THUMBNAIL]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def media(self) -> files.Resourceish:
        """The media of this thumbnail."""

    @property
    @abc.abstractmethod
    def description(self) -> serde.UnsetOr[str]:
        """The description for the thumbnails media."""

    @property
    @abc.abstractmethod
    def is_spoiler(self) -> bool:
        """Whether the media is marked as a spoiler."""


class MediaGalleryComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for media gallery components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.MEDIA_GALLERY]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def items(self) -> typing.Sequence[MediaGalleryItemBuilder]:
        """The items in the media gallery."""

    @abc.abstractmethod
    def add_item(self, item: MediaGalleryItemBuilder) -> Self:
        """Add a component to this media gallery builder.

        !!! warning
            It is generally better to use
            [`cord_mcp.discord.api.special_endpoints.MediaGalleryComponentBuilder.add_media_gallery_item`][]
            to add your component to the builder. Those methods utilize this one.

        Parameters
        ----------
        item
            The media gallery item builder to add to the section.

        Returns
        -------
        MediaGalleryComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_media_gallery_item(
        self,
        media: files.Resourceish,
        *,
        description: serde.UnsetOr[str] = msgspec.UNSET,
        spoiler: bool = False,
    ) -> Self:
        """Add a media gallery item component to this media gallery builder.

        Parameters
        ----------
        media
            The media for the gallery item.
        description
            The description for the media gallery item.
        spoiler
            Whether the media has a spoiler.

        Returns
        -------
        MediaGalleryComponentBuilder
            The builder object to enable chained calls.
        """


class MediaGalleryItemBuilder(abc.ABC):
    """Builder class for a media gallery item."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def media(self) -> files.Resourceish:
        """The media for the gallery item."""

    @property
    @abc.abstractmethod
    def description(self) -> serde.UnsetOr[str]:
        """The description for the media gallery item."""

    @property
    @abc.abstractmethod
    def is_spoiler(self) -> bool:
        """Whether the media is marked as a spoiler."""

    @abc.abstractmethod
    def build(
        self,
    ) -> tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]:
        """Build a JSON object from this builder and collects all attachments added as components.

        Returns
        -------
        tuple[typing.MutableMapping[str, typing.Any], typing.Sequence[files.Resource[files.AsyncReader]]]
            The built json object representation of this builder, and the attachments added.
        """


class SeparatorComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for separator components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.SEPARATOR]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def spacing(self) -> serde.UnsetOr[components_.SpacingType]:
        """The spacing for the separator."""

    @property
    @abc.abstractmethod
    def divider(self) -> serde.UnsetOr[bool]:
        """Whether the separator has a divider."""


class FileComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for file components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.FILE]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def file(self) -> files.Resourceish:
        """The file to attach."""

    @property
    @abc.abstractmethod
    def is_spoiler(self) -> bool:
        """Whether the file has a spoiler."""


class ContainerComponentBuilder(ComponentBuilder, abc.ABC):
    """Builder class for container components."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[components_.ComponentType.CONTAINER]:
        """Type of component this builder represents."""

    @property
    @abc.abstractmethod
    def accent_color(self) -> serde.UnsetOr[colors.Color]:
        """The accent color for the container.

        If undefined, the accent colour is hidden, if None, then no colour is set.
        """

    @property
    @abc.abstractmethod
    def is_spoiler(self) -> bool:
        """Whether the container has a spoiler."""

    @property
    @abc.abstractmethod
    def components(self) -> typing.Sequence[ContainerBuilderComponentsT]:
        """The components attached to the container."""

    @abc.abstractmethod
    def add_component(self, component: ContainerBuilderComponentsT) -> Self:
        """Add a component to this container builder.

        !!! warning
            It is generally better to use
            [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder.add_action_row`][]
            and [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder.add_text_display`][]
            and [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder.add_media_gallery`][]
            and [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder.add_separator`][]
            and [`cord_mcp.discord.api.special_endpoints.ContainerComponentBuilder.add_file`][]
            to add your component to the builder. Those methods utilize this one.

        Parameters
        ----------
        component
            The component builder to add to the container.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_action_row(
        self,
        components: typing.Sequence[MessageActionRowBuilderComponentsT],
        *,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add a action row component to this container builder.

        Parameters
        ----------
        components
            The components to add to the action row.
        id
            The ID to give to the action row.

            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_text_display(self, content: str, *, id: serde.UnsetOr[int] = msgspec.UNSET) -> Self:
        """Add a text display component to this container builder.

        Parameters
        ----------
        content
            The content of the text display.
        id
            The ID to give to the text display.

            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_section(
        self,
        components: typing.Sequence[SectionBuilderComponentsT] = (),
        *,
        accessory: SectionBuilderAccessoriesT,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add a section component to this container builder.

        Parameters
        ----------
        components
            The text display components to add to the section.
        accessory
            The accessory component (button or thumbnail) for the section.
        id
            The ID to give to the section.

            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_media_gallery(
        self, items: typing.Sequence[MediaGalleryItemBuilder], *, id: serde.UnsetOr[int] = msgspec.UNSET
    ) -> Self:
        """Add a media gallery component to this container builder.

        Parameters
        ----------
        items
            The gallery media items to add to the media gallery.
        id
            The ID to give to the media gallery.

            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def add_separator(
        self,
        *,
        spacing: serde.UnsetOr[components_.SpacingType] = msgspec.UNSET,
        divider: serde.UnsetOr[bool] = msgspec.UNSET,
        id: serde.UnsetOr[int] = msgspec.UNSET,
    ) -> Self:
        """Add a separator component to this container builder.

        Parameters
        ----------
        spacing
            The spacing for the separator.
        divider
            Whether the separator has a divider.
        id
            The ID to give to the separator.

            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
        """

    @abc.abstractmethod
    def add_file(
        self, file: files.Resourceish, *, spoiler: bool = False, id: serde.UnsetOr[int] = msgspec.UNSET
    ) -> Self:
        """Add a spoiler component to this container builder.

        Parameters
        ----------
        file
            The file.
        spoiler
            Whether the file has a spoiler.
        id
            The ID to give to the file.
            If not provided, auto populated through increment.

        Returns
        -------
        ContainerComponentBuilder
            The builder object to enable chained calls.
        """


class PollBuilder(abc.ABC):
    """Builder class for polls."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def question_text(self) -> str:
        """The question text for the poll."""

    @property
    @abc.abstractmethod
    def answers(self) -> typing.Sequence[PollAnswerBuilder]:
        """The answers for the poll."""

    @property
    @abc.abstractmethod
    def duration(self) -> serde.UnsetOr[int]:
        """The duration of the poll in hours."""

    @property
    @abc.abstractmethod
    def allow_multiselect(self) -> bool:
        """Whether a user can select multiple answers."""

    @property
    @abc.abstractmethod
    def layout_type(self) -> serde.UnsetOr[polls.PollLayoutType]:
        """The layout type for the poll."""

    @abc.abstractmethod
    def add_answer(
        self,
        *,
        text: serde.UnsetOr[str] = msgspec.UNSET,
        emoji: serde.UnsetOr[emojis.Emoji] = msgspec.UNSET,
    ) -> Self:
        """Add an answer to the poll.

        Parameters
        ----------
        text
            The text for the answer.
        emoji
            The emoji for the answer.

        Returns
        -------
        PollAnswerBuilder
            The builder object to enable chained calls.
        """

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class PollAnswerBuilder(abc.ABC):
    """Builder class for poll answers."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def text(self) -> serde.UnsetOr[str]:
        """The text for the media object."""

    @property
    @abc.abstractmethod
    def emoji(self) -> serde.UnsetOr[emojis.Emoji]:
        """The emoji for the media object."""

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


if typing.TYPE_CHECKING:
    MessageActionRowBuilderComponentsT = ButtonBuilder | SelectMenuBuilder

    ModalActionRowBuilderComponentsT = TextInputBuilder

    ContainerBuilderComponentsT = (
        MessageActionRowBuilder
        | TextDisplayComponentBuilder
        | SectionComponentBuilder
        | MediaGalleryComponentBuilder
        | SeparatorComponentBuilder
        | FileComponentBuilder
    )

    SectionBuilderAccessoriesT = ButtonBuilder | ThumbnailComponentBuilder
    SectionBuilderComponentsT = TextDisplayComponentBuilder


class AutoModActionBuilder(abc.ABC):
    """Builder class for auto mod actions."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def type(self) -> auto_mod.AutoModActionType:
        """Type of action this builder represents."""

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class AutoModBlockMessageActionBuilder(AutoModActionBuilder, abc.ABC):
    """Builder class for auto mod block message action."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.BLOCK_MESSAGE]: ...

    @property
    @abc.abstractmethod
    def custom_message(self) -> str | None:
        """The custom message sent when a message is blocked."""


class AutoModSendAlertMessageActionBuilder(AutoModActionBuilder, abc.ABC):
    """Builder class for auto mod send alert message action."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.SEND_ALERT_MESSAGE]: ...

    @property
    @abc.abstractmethod
    def channel_id(self) -> snowflakes.Snowflake:
        """The channel to send the alert message to."""


class AutoModTimeoutActionBuilder(AutoModActionBuilder, abc.ABC):
    """Builder class for auto mod duration seconds action."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.TIMEOUT]: ...

    @property
    @abc.abstractmethod
    def duration_seconds(self) -> int:
        """The amount of seconds to time the user out for."""


class AutoModBlockMemberInteractionActionBuilder(AutoModActionBuilder, abc.ABC):
    """Builder class for auto mod block member interaction action."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModActionType.BLOCK_MEMBER_INTERACTION]: ...


class AutoModTriggerBuilder(abc.ABC):
    """Builder class for auto mod triggers."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    def type(self) -> auto_mod.AutoModTriggerType:
        """Type of trigger this builder represents."""

    @abc.abstractmethod
    def build(self) -> typing.MutableMapping[str, typing.Any]:
        """Build a JSON object from this builder.

        Returns
        -------
        typing.MutableMapping[str, typing.Any]
            The built json object representation of this builder.
        """


class AutoModKeywordTriggerBuilder(AutoModTriggerBuilder, abc.ABC):
    """Builder class for auto mod keyword trigger."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.KEYWORD]: ...

    @property
    @abc.abstractmethod
    def keyword_filter(self) -> typing.Sequence[str]:
        """The filter strings this trigger checks for.

        This supports a wildcard matching strategy which is documented at
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-keyword-matching-strategies>.
        """

    @property
    @abc.abstractmethod
    def regex_patterns(self) -> typing.Sequence[str]:
        """The filter regexs this trigger checks for.

        Currently, this only supports rust flavored regular expressions.
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-trigger-metadata>
        """

    @property
    @abc.abstractmethod
    def allow_list(self) -> typing.Sequence[str]:
        """A sequence of filters which will be exempt from triggering the preset trigger.

        This supports a wildcard matching strategy which is documented at
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-keyword-matching-strategies>.
        """


class AutoModSpamTriggerBuilder(AutoModTriggerBuilder, abc.ABC):
    """Builder class for auto mod spam trigger."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.SPAM]: ...


class AutoModKeywordPresetTriggerBuilder(AutoModTriggerBuilder, abc.ABC):
    """Builder class for auto mod keyword preset trigger."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.KEYWORD_PRESET]: ...

    @property
    @abc.abstractmethod
    def presets(self) -> typing.Sequence[auto_mod.AutoModKeywordPresetType]:
        """The predefined presets provided by Discord to match against."""

    @property
    @abc.abstractmethod
    def allow_list(self) -> typing.Sequence[str]:
        """A sequence of filters which will be exempt from triggering the preset trigger.

        This supports a wildcard matching strategy which is documented at
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-keyword-matching-strategies>.
        """


class AutoModMentionSpamTriggerBuilder(AutoModTriggerBuilder, abc.ABC):
    """Builder class for auto mod mention spam trigger."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.MENTION_SPAM]: ...

    @property
    @abc.abstractmethod
    def mention_total_limit(self) -> int:
        """Total number of unique role and user mentions allowed per message."""

    @property
    @abc.abstractmethod
    def mention_raid_protection_enabled(self) -> bool:
        """Whether to automatically detect mention raids."""


class AutoModMemberProfileTriggerBuilder(AutoModTriggerBuilder, abc.ABC):
    """Builder class for auto mod member profile trigger."""

    __slots__: typing.Sequence[str] = ()

    @property
    @abc.abstractmethod
    @typing.override
    def type(self) -> typing.Literal[auto_mod.AutoModTriggerType.MEMBER_PROFILE]: ...

    @property
    @abc.abstractmethod
    def keyword_filter(self) -> typing.Sequence[str]:
        """The filter strings this trigger checks for.

        This supports a wildcard matching strategy which is documented at
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-keyword-matching-strategies>.
        """

    @property
    @abc.abstractmethod
    def regex_patterns(self) -> typing.Sequence[str]:
        """The filter regexs this trigger checks for.

        Currently, this only supports rust flavored regular expressions.
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-trigger-metadata>.
        """

    @property
    @abc.abstractmethod
    def allow_list(self) -> typing.Sequence[str]:
        """A sequence of filters which will be exempt from triggering the preset trigger.

        This supports a wildcard matching strategy which is documented at
        <https://discord.com/developers/docs/resources/auto-moderation#auto-moderation-rule-object-keyword-matching-strategies>.
        """
