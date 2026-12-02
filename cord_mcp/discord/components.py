"""Entities that are used to describe message and modal components on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "COMPONENT_V2_TYPES",
    "ActionRowChildT",
    "ActionRowComponent",
    "AutoPopulatedSelectMenuComponent",
    "ButtonComponent",
    "ButtonStyle",
    "ChannelSelectMenuComponent",
    "ComponentType",
    "ConcreteComponent",
    "ContainerComponent",
    "ContainerTypesT",
    "ContentScanFlag",
    "FileComponent",
    "InteractiveButtonTypes",
    "InteractiveButtonTypesT",
    "MediaGalleryComponent",
    "MediaGalleryItem",
    "MediaLoadingType",
    "MediaResource",
    "MediaResourceFlag",
    "MentionableSelectMenuComponent",
    "MessageActionRowComponent",
    "MessageComponentTypesT",
    "ModalActionRowComponent",
    "ModalComponentTypesT",
    "PartialComponent",
    "RoleSelectMenuComponent",
    "SectionAccessoryTypesT",
    "SectionComponent",
    "SectionComponentTypesT",
    "SelectDefaultValue",
    "SelectDefaultValueType",
    "SelectMenuComponent",
    "SelectMenuOption",
    "SelectMenuTypes",
    "SelectMenuTypesT",
    "SelectOption",
    "SeparatorComponent",
    "SpacingType",
    "TextDisplayComponent",
    "TextInputComponent",
    "TextInputStyle",
    "TextSelectMenuComponent",
    "ThumbnailComponent",
    "TopLevelComponentTypesT",
    "UserSelectMenuComponent",
)

import typing

import msgspec

from cord_mcp.discord import channels, colors, emojis, files, serde, snowflakes
from cord_mcp.discord.internal import enums

if typing.TYPE_CHECKING:
    import concurrent.futures


@typing.final
class ComponentType(int, enums.Enum):
    """Types of components found within Discord."""

    ACTION_ROW = 1
    BUTTON = 2
    TEXT_SELECT_MENU = 3
    TEXT_INPUT = 4
    USER_SELECT_MENU = 5
    ROLE_SELECT_MENU = 6
    MENTIONABLE_SELECT_MENU = 7
    CHANNEL_SELECT_MENU = 8
    SECTION = 9
    TEXT_DISPLAY = 10
    THUMBNAIL = 11
    MEDIA_GALLERY = 12
    FILE = 13
    SEPARATOR = 14
    CONTAINER = 17


@typing.final
class ButtonStyle(int, enums.Enum):
    """Enum of the available button styles."""

    PRIMARY = 1
    SECONDARY = 2
    SUCCESS = 3
    DANGER = 4
    LINK = 5
    PREMIUM = 6


@typing.final
class TextInputStyle(int, enums.Enum):
    """A text input style."""

    SHORT = 1
    PARAGRAPH = 2


@typing.final
class SpacingType(int, enums.Enum):
    """The type of spacing for a `SeparatorComponent`."""

    SMALL = 1
    LARGE = 2


@typing.final
class MediaLoadingType(int, enums.Enum):
    """Media loading type."""

    UNKNOWN = 0
    LOADING = 1
    LOADED_SUCCESS = 2
    LOADED_NOT_FOUND = 3


@typing.final
class MediaResourceFlag(enums.Flag):
    """Additional flags for media resources."""

    NONE = 0
    IS_ANIMATED = 1 << 0


@typing.final
class ContentScanFlag(enums.Flag):
    """Results of Discord's content scanning of a media resource."""

    NONE = 0
    IS_EXPLICIT_CONTENT = 1 << 0
    IS_GORE_CONTENT = 1 << 1
    IS_SELF_HARM_CONTENT = 1 << 2


class _ContentScanMetadata(msgspec.Struct, frozen=True, kw_only=True):
    flags: ContentScanFlag = ContentScanFlag.NONE


class PartialComponent(msgspec.Struct, frozen=True, kw_only=True):
    """Base class for all component entities."""

    id: int = 0
    """The ID of the component."""

    @property
    def type(self) -> ComponentType:
        """The type of component this is."""
        raise NotImplementedError


class ButtonComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=2):
    """Represents a button component."""

    style: ButtonStyle = ButtonStyle.PRIMARY
    """The button's style."""

    label: str | None = None
    """Text label which appears on the button."""

    emoji: emojis.Emoji | None = None
    """Custom or unicode emoji which appears on the button."""

    custom_id: str | None = None
    """Developer defined identifier for this button (<= 100 characters)."""

    url: str | None = None
    """URL for `ButtonStyle.LINK` style buttons."""

    sku_id: snowflakes.Snowflake | None = None
    """SKU ID for `ButtonStyle.PREMIUM` style buttons."""

    is_disabled: bool = msgspec.field(name="disabled", default=False)
    """Whether the button is disabled."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.BUTTON

    @typing.override
    def __hash__(self) -> int:
        return hash(self.custom_id)

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ButtonComponent):
            return self.custom_id == other.custom_id and self.id == other.id
        return NotImplemented

    @typing.override
    def __ne__(self, other: object) -> bool:
        return not (self == other)


class SelectMenuOption(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an option for a `TextSelectMenuComponent`."""

    label: str
    """User-facing name of the option, max 100 characters."""

    value: str
    """Dev-defined value of the option, max 100 characters."""

    description: str | None = None
    """Optional description of the option, max 100 characters."""

    emoji: emojis.Emoji | None = None
    """Custom or unicode emoji which appears on the option."""

    is_default: bool = msgspec.field(name="default", default=False)
    """Whether this option will be selected by default."""


SelectOption = SelectMenuOption


@typing.final
class SelectDefaultValueType(str, enums.Enum):
    """The type of entity a select menu default value refers to."""

    USER = "user"
    ROLE = "role"
    CHANNEL = "channel"


class SelectDefaultValue(msgspec.Struct, frozen=True, kw_only=True):
    """Represents an entity selected by default in an auto-populated select menu."""

    id: snowflakes.Snowflake
    """The ID of the user, role or channel."""

    type: SelectDefaultValueType
    """The type of entity the ID refers to."""


class SelectMenuComponent(PartialComponent, frozen=True, kw_only=True):
    """Represents a select menu component."""

    custom_id: str
    """Developer defined identifier for this menu (<= 100 characters)."""

    placeholder: str | None = None
    """Custom placeholder text shown if nothing is selected, max 100 characters."""

    min_values: int = 1
    """The minimum amount of options which must be chosen for this menu."""

    max_values: int = 1
    """The maximum amount of options which can be chosen for this menu."""

    is_disabled: bool = msgspec.field(name="disabled", default=False)
    """Whether the select menu is disabled."""

    @typing.override
    def __hash__(self) -> int:
        return hash(self.custom_id)


class TextSelectMenuComponent(SelectMenuComponent, frozen=True, kw_only=True, tag_field="type", tag=3):
    """Represents a text select menu component."""

    options: typing.Sequence[SelectMenuOption] = ()
    """Sequence of up to 25 of the options set for this menu."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.TEXT_SELECT_MENU


class AutoPopulatedSelectMenuComponent(SelectMenuComponent, frozen=True, kw_only=True):
    """Base class for select menu components whose options are populated by Discord."""

    default_values: typing.Sequence[SelectDefaultValue] = ()
    """The entities selected by default when the menu is shown."""


class UserSelectMenuComponent(AutoPopulatedSelectMenuComponent, frozen=True, kw_only=True, tag_field="type", tag=5):
    """Represents a user select menu component."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.USER_SELECT_MENU


class RoleSelectMenuComponent(AutoPopulatedSelectMenuComponent, frozen=True, kw_only=True, tag_field="type", tag=6):
    """Represents a role select menu component."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.ROLE_SELECT_MENU


class MentionableSelectMenuComponent(
    AutoPopulatedSelectMenuComponent, frozen=True, kw_only=True, tag_field="type", tag=7
):
    """Represents a mentionable select menu component, which lists both users and roles."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.MENTIONABLE_SELECT_MENU


class ChannelSelectMenuComponent(AutoPopulatedSelectMenuComponent, frozen=True, kw_only=True, tag_field="type", tag=8):
    """Represents a channel select menu component."""

    channel_types: typing.Sequence[channels.ChannelType] = ()
    """The valid channel types for this menu."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.CHANNEL_SELECT_MENU


class TextInputComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=4):
    """Represents a text input component."""

    custom_id: str
    """Developer set custom ID used for identifying interactions with this modal."""

    value: str = ""
    """Value provided for this text input."""

    style: TextInputStyle = TextInputStyle.SHORT
    """Style of the text input."""

    label: str | None = None
    """Label of the text input, if provided."""

    placeholder: str | None = None
    """Placeholder text of the text input, if provided."""

    min_length: int | None = None
    """Minimum input length, if specified."""

    max_length: int | None = None
    """Maximum input length, if specified."""

    is_required: bool = msgspec.field(name="required", default=True)
    """Whether this text input is required."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.TEXT_INPUT


ActionRowChildT = (
    ButtonComponent
    | TextSelectMenuComponent
    | TextInputComponent
    | UserSelectMenuComponent
    | RoleSelectMenuComponent
    | MentionableSelectMenuComponent
    | ChannelSelectMenuComponent
)


class ActionRowComponent[AllowedComponentsT: PartialComponent = PartialComponent](
    PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=1
):
    """Represents a row of components."""

    components: typing.Sequence[AllowedComponentsT] = ()
    """Sequence of the components contained within this row."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.ACTION_ROW

    @typing.overload
    def __getitem__(self, index: int, /) -> AllowedComponentsT: ...

    @typing.overload
    def __getitem__(self, slice_: slice, /) -> typing.Sequence[AllowedComponentsT]: ...

    def __getitem__(self, index_or_slice: int | slice, /) -> AllowedComponentsT | typing.Sequence[AllowedComponentsT]:
        return self.components[index_or_slice]

    def __iter__(self) -> typing.Iterator[AllowedComponentsT]:
        return iter(self.components)

    def __len__(self) -> int:
        return len(self.components)


class MediaResource(msgspec.Struct, files.Resource[files.AsyncReader], frozen=True, kw_only=True):
    """Represents a media resource."""

    resource: files.Resource[files.AsyncReader] = msgspec.field(name="url")
    """The resource this object wraps around."""

    proxy_resource: files.Resource[files.AsyncReader] | None = msgspec.field(name="proxy_url", default=None)
    """The proxied version of the resource, or `None` if not present."""

    width: serde.UnsetNoneOr[int] = msgspec.UNSET
    """The width of the media item."""

    height: serde.UnsetNoneOr[int] = msgspec.UNSET
    """The height of the media item."""

    content_type: serde.UnsetNoneOr[str] = msgspec.UNSET
    """The content type of the media item."""

    loading_state: serde.UnsetNoneOr[MediaLoadingType] = msgspec.UNSET
    """The loading state of the media item."""

    placeholder: serde.UnsetNoneOr[str] = msgspec.UNSET
    """A thumbhash placeholder of the media item, if it is an image or video."""

    placeholder_version: serde.UnsetNoneOr[int] = msgspec.UNSET
    """The version of the placeholder."""

    flags: serde.UnsetOr[MediaResourceFlag] = msgspec.UNSET
    """The flags of the media item."""

    content_scan_flags: serde.UnsetOr[ContentScanFlag] = msgspec.UNSET
    """The results of Discord's content scanning of the media item."""

    content_scan_metadata: serde.UnsetNoneOr[_ContentScanMetadata] = msgspec.UNSET
    """Wire `content_scan_metadata` object coerced into `content_scan_flags`."""

    def __post_init__(self) -> None:
        if self.loading_state == 0:
            msgspec.structs.force_setattr(self, "loading_state", None)
        if self.content_scan_flags is msgspec.UNSET and isinstance(self.content_scan_metadata, _ContentScanMetadata):
            msgspec.structs.force_setattr(self, "content_scan_flags", self.content_scan_metadata.flags)

    @property
    @typing.override
    def url(self) -> str:
        """URL of this media resource."""
        return self.resource.url

    @property
    @typing.override
    def filename(self) -> str:
        """File name of this media resource."""
        return self.resource.filename

    @property
    def proxy_url(self) -> str | None:
        """Proxied URL of this media resource if applicable, else `None`."""
        return self.proxy_resource.url if self.proxy_resource else None

    @property
    def proxy_filename(self) -> str | None:
        """File name of the proxied version of this media resource if applicable, else `None`."""
        return self.proxy_resource.filename if self.proxy_resource else None

    @typing.override
    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> files.AsyncReaderContextManager[files.AsyncReader]:
        """Produce a stream of data for the resource."""
        return self.resource.stream(executor=executor, head_only=head_only)


class ThumbnailComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=11):
    """Represents a thumbnail component."""

    media: MediaResource
    """The media for the thumbnail."""

    description: str | None = None
    """The description of the thumbnail."""

    is_spoiler: bool = msgspec.field(name="spoiler", default=False)
    """Whether the thumbnail is marked as a spoiler."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.THUMBNAIL


class TextDisplayComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=10):
    """Represents a text display component."""

    content: str
    """The content of the text display."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.TEXT_DISPLAY


SectionComponentTypesT = TextDisplayComponent
SectionAccessoryTypesT = ButtonComponent | ThumbnailComponent


class SectionComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=9):
    """Represents a section component."""

    components: typing.Sequence[SectionComponentTypesT]
    """The section's components."""

    accessory: SectionAccessoryTypesT
    """The section's accessory."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.SECTION


class MediaGalleryItem(msgspec.Struct, frozen=True, kw_only=True):
    """Represents a media gallery item."""

    media: MediaResource
    """The media for the gallery item."""

    description: str | None = None
    """The description of the gallery item."""

    is_spoiler: bool = msgspec.field(name="spoiler", default=False)
    """Whether the gallery item is marked as a spoiler."""


class MediaGalleryComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=12):
    """Represents a media gallery component."""

    items: typing.Sequence[MediaGalleryItem]
    """The media gallery's items."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.MEDIA_GALLERY


class SeparatorComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=14):
    """Represents a separator component."""

    spacing: SpacingType = SpacingType.SMALL
    """The spacing for the separator."""

    divider: bool = True
    """Whether there is a divider for the separator."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.SEPARATOR


class FileComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=13):
    """Represents a file component."""

    file: MediaResource
    """The media for the file."""

    is_spoiler: bool = msgspec.field(name="spoiler", default=False)
    """Whether the file has a spoiler."""

    name: str | None = None
    """The name of the file, if provided by Discord."""

    size: int | None = None
    """The size of the file in bytes, if provided by Discord."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.FILE


if typing.TYPE_CHECKING:
    ContainerTypesT = (
        ActionRowComponent[PartialComponent]
        | TextDisplayComponent
        | SectionComponent
        | MediaGalleryComponent
        | SeparatorComponent
        | FileComponent
    )
else:
    ContainerTypesT = (
        ActionRowComponent[ActionRowChildT]
        | TextDisplayComponent
        | SectionComponent
        | MediaGalleryComponent
        | SeparatorComponent
        | FileComponent
    )


class ContainerComponent(PartialComponent, frozen=True, kw_only=True, tag_field="type", tag=17):
    """Represents a container component."""

    accent_color: colors.Color | None = None
    """The accent colour for the container."""

    is_spoiler: bool = msgspec.field(name="spoiler", default=False)
    """Whether the container is marked as a spoiler."""

    components: typing.Sequence[ContainerTypesT] = ()
    """The components within the container."""

    @property
    @typing.override
    def type(self) -> ComponentType:
        return ComponentType.CONTAINER


if typing.TYPE_CHECKING:
    TopLevelComponentTypesT = (
        ActionRowComponent[PartialComponent]
        | TextDisplayComponent
        | SectionComponent
        | MediaGalleryComponent
        | SeparatorComponent
        | FileComponent
        | ContainerComponent
    )
else:
    TopLevelComponentTypesT = (
        ActionRowComponent[ActionRowChildT]
        | TextDisplayComponent
        | SectionComponent
        | MediaGalleryComponent
        | SeparatorComponent
        | FileComponent
        | ContainerComponent
    )

ConcreteComponent = TopLevelComponentTypesT | ActionRowChildT | ThumbnailComponent

SelectMenuTypesT = typing.Literal[
    ComponentType.TEXT_SELECT_MENU,
    3,
    ComponentType.USER_SELECT_MENU,
    5,
    ComponentType.ROLE_SELECT_MENU,
    6,
    ComponentType.MENTIONABLE_SELECT_MENU,
    7,
    ComponentType.CHANNEL_SELECT_MENU,
    8,
]

SelectMenuTypes: typing.AbstractSet[SelectMenuTypesT] = frozenset(
    (
        ComponentType.TEXT_SELECT_MENU,
        ComponentType.USER_SELECT_MENU,
        ComponentType.ROLE_SELECT_MENU,
        ComponentType.MENTIONABLE_SELECT_MENU,
        ComponentType.CHANNEL_SELECT_MENU,
    )
)

InteractiveButtonTypesT = typing.Literal[
    ButtonStyle.PRIMARY, 1, ButtonStyle.SECONDARY, 2, ButtonStyle.SUCCESS, 3, ButtonStyle.DANGER, 4
]

InteractiveButtonTypes: typing.AbstractSet[InteractiveButtonTypesT] = frozenset(
    (ButtonStyle.PRIMARY, ButtonStyle.SECONDARY, ButtonStyle.SUCCESS, ButtonStyle.DANGER)
)

MessageComponentTypesT = ButtonComponent | SelectMenuComponent
ModalComponentTypesT = TextInputComponent

MessageActionRowComponent = ActionRowComponent[MessageComponentTypesT]
ModalActionRowComponent = ActionRowComponent[ModalComponentTypesT]

COMPONENT_V2_TYPES: typing.Final[frozenset[ComponentType]] = frozenset(
    (
        ComponentType.SECTION,
        ComponentType.TEXT_DISPLAY,
        ComponentType.THUMBNAIL,
        ComponentType.MEDIA_GALLERY,
        ComponentType.FILE,
        ComponentType.SEPARATOR,
        ComponentType.CONTAINER,
    )
)
