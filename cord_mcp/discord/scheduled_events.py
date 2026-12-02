"""Entities that are used to describe guild scheduled events on Discord."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "ConcreteScheduledEvent",
    "EventPrivacyLevel",
    "ScheduledEvent",
    "ScheduledEventEntityMetadata",
    "ScheduledEventRecurrenceFrequency",
    "ScheduledEventRecurrenceMonth",
    "ScheduledEventRecurrenceNWeekday",
    "ScheduledEventRecurrenceRule",
    "ScheduledEventRecurrenceWeekday",
    "ScheduledEventStatus",
    "ScheduledEventType",
    "ScheduledEventUser",
    "ScheduledExternalEvent",
    "ScheduledStageEvent",
    "ScheduledVoiceEvent",
)

import datetime
import typing

import msgspec

from cord_mcp.discord import guilds, snowflakes, urls, users
from cord_mcp.discord.internal import enums, routes

if typing.TYPE_CHECKING:
    from cord_mcp.discord import files


class EventPrivacyLevel(int, enums.Enum):
    """Enum of the possible scheduled event privacy levels."""

    GUILD_ONLY = 2


class ScheduledEventType(int, enums.Enum):
    """Enum of the scheduled event types."""

    STAGE_INSTANCE = 1
    VOICE = 2
    EXTERNAL = 3


class ScheduledEventStatus(int, enums.Enum):
    """Enum of the scheduled event statuses."""

    SCHEDULED = 1
    ACTIVE = 2
    COMPLETED = 3
    CANCELED = 4
    CANCELLED = CANCELED


class ScheduledEventRecurrenceFrequency(int, enums.Enum):
    """Enum of how often a scheduled event recurs."""

    YEARLY = 0
    MONTHLY = 1
    WEEKLY = 2
    DAILY = 3


class ScheduledEventRecurrenceWeekday(int, enums.Enum):
    """Enum of the weekdays a scheduled event can recur on."""

    MONDAY = 0
    TUESDAY = 1
    WEDNESDAY = 2
    THURSDAY = 3
    FRIDAY = 4
    SATURDAY = 5
    SUNDAY = 6


class ScheduledEventRecurrenceMonth(int, enums.Enum):
    """Enum of the months a scheduled event can recur on."""

    JANUARY = 1
    FEBRUARY = 2
    MARCH = 3
    APRIL = 4
    MAY = 5
    JUNE = 6
    JULY = 7
    AUGUST = 8
    SEPTEMBER = 9
    OCTOBER = 10
    NOVEMBER = 11
    DECEMBER = 12


class ScheduledEventRecurrenceNWeekday(msgspec.Struct, frozen=True, kw_only=True):
    """A specific day within a specific week for a scheduled event to recur on."""

    n: int
    day: ScheduledEventRecurrenceWeekday


class ScheduledEventRecurrenceRule(msgspec.Struct, frozen=True, kw_only=True):
    """The definition for how often a scheduled event should recur."""

    start: datetime.datetime
    frequency: ScheduledEventRecurrenceFrequency
    interval: int = 1
    by_weekday: typing.Sequence[ScheduledEventRecurrenceWeekday] | None = None
    by_n_weekday: typing.Sequence[ScheduledEventRecurrenceNWeekday] | None = None
    by_month: typing.Sequence[ScheduledEventRecurrenceMonth] | None = None
    by_month_day: typing.Sequence[int] | None = None
    end: datetime.datetime | None = None
    by_year_day: typing.Sequence[int] | None = None
    count: int | None = None


class ScheduledEventEntityMetadata(msgspec.Struct, frozen=True, kw_only=True):
    """Wire `entity_metadata` object on external scheduled events."""

    location: str = ""


class ScheduledEvent(snowflakes.Unique, frozen=True, kw_only=True):
    """Base class for scheduled events."""

    guild_id: snowflakes.Snowflake
    """ID of the guild this scheduled event belongs to."""

    name: str
    """Name of the scheduled event."""

    description: str | None = None
    """Description of the scheduled event."""

    start_time: datetime.datetime = msgspec.field(name="scheduled_start_time")
    """When the event is scheduled to start."""

    end_time: datetime.datetime | None = msgspec.field(name="scheduled_end_time", default=None)
    """When the event is scheduled to end, if set."""

    privacy_level: EventPrivacyLevel = EventPrivacyLevel.GUILD_ONLY
    """Privacy level of the scheduled event."""

    status: ScheduledEventStatus = ScheduledEventStatus.SCHEDULED
    """Status of the scheduled event."""

    creator: users.User | None = None
    """The user who created the scheduled event."""

    user_count: int | None = None
    """The number of users that have subscribed to the event."""

    image_hash: str | None = msgspec.field(name="image", default=None)
    """Hash of the cover image used for the scheduled event, if set."""

    recurrence_rule: ScheduledEventRecurrenceRule | None = None
    """The definition for how often this event should recur, if set."""

    @property
    def entity_type(self) -> ScheduledEventType:
        """The type of entity this scheduled event is associated with."""
        raise NotImplementedError

    def make_image_url(
        self,
        *,
        file_format: typing.Literal["PNG", "JPEG", "JPG", "WEBP"] = "PNG",
        size: int = 4096,
        lossless: bool = True,
    ) -> files.URL | None:
        """Generate the cover image URL for this scheduled event, if set."""
        if self.image_hash is None:
            return None

        return routes.SCHEDULED_EVENT_COVER.compile_to_file(
            urls.CDN_URL,
            scheduled_event_id=self.id,
            hash=self.image_hash,
            size=size,
            file_format=file_format,
            lossless=lossless,
        )


class ScheduledStageEvent(ScheduledEvent, frozen=True, kw_only=True, tag_field="entity_type", tag=1):
    """A scheduled event that takes place in a stage channel."""

    channel_id: snowflakes.Snowflake
    """ID of the stage channel this event is scheduled in."""

    @property
    @typing.override
    def entity_type(self) -> ScheduledEventType:
        return ScheduledEventType.STAGE_INSTANCE


class ScheduledVoiceEvent(ScheduledEvent, frozen=True, kw_only=True, tag_field="entity_type", tag=2):
    """A scheduled event that takes place in a voice channel."""

    channel_id: snowflakes.Snowflake
    """ID of the voice channel this scheduled event is in."""

    @property
    @typing.override
    def entity_type(self) -> ScheduledEventType:
        return ScheduledEventType.VOICE


class ScheduledExternalEvent(ScheduledEvent, frozen=True, kw_only=True, tag_field="entity_type", tag=3):
    """A scheduled event that takes place outside of Discord."""

    location: str = ""
    """The location of the scheduled event."""

    end_time: datetime.datetime | None = msgspec.field(name="scheduled_end_time", default=None)
    """When the event is scheduled to end."""

    entity_metadata: ScheduledEventEntityMetadata | None = None
    """Wire `entity_metadata` unpacked into `location`."""

    def __post_init__(self) -> None:
        if not self.location and self.entity_metadata is not None:
            msgspec.structs.force_setattr(self, "location", self.entity_metadata.location)

    @property
    @typing.override
    def entity_type(self) -> ScheduledEventType:
        return ScheduledEventType.EXTERNAL


type ConcreteScheduledEvent = ScheduledStageEvent | ScheduledVoiceEvent | ScheduledExternalEvent


class ScheduledEventUser(msgspec.Struct, frozen=True, kw_only=True):
    """A user who is subscribed to a scheduled event."""

    event_id: snowflakes.Snowflake = msgspec.field(name="guild_scheduled_event_id")
    """ID of the scheduled event they're subscribed to."""

    user: users.User
    """Object representing the user."""

    member: guilds.Member | None = None
    """Their guild member object if they're in the event's guild."""

    def __post_init__(self) -> None:
        if self.member is not None and getattr(self.member, "user", None) is None:
            msgspec.structs.force_setattr(self, "member", msgspec.structs.replace(self.member, user=self.user))

    @typing.override
    def __hash__(self) -> int:
        return hash((self.event_id, self.user.id))
