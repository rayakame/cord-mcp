from __future__ import annotations

from unittest import mock

import pytest

from cord_mcp.discord import intents
from cord_mcp.discord.events import base_events


@base_events.requires_intents(intents.Intents.GUILDS)
class DummyGuildEvent(base_events.Event, frozen=True, kw_only=True):
    pass


@base_events.no_recursive_throw()
@base_events.requires_intents(intents.Intents.GUILD_PRESENCES)
class DummyPresenceEvent(base_events.Event, frozen=True, kw_only=True):
    pass


@base_events.no_recursive_throw()
class ErrorEvent(base_events.Event, frozen=True, kw_only=True):
    pass


class DummyGuildDerivedEvent(DummyGuildEvent, frozen=True, kw_only=True):
    pass


class DummyPresenceDerivedEvent(DummyPresenceEvent, frozen=True, kw_only=True):
    pass


def test_is_no_recursive_throw_event_marked() -> None:
    assert base_events.is_no_recursive_throw_event(DummyPresenceEvent)
    assert base_events.is_no_recursive_throw_event(ErrorEvent)
    assert not base_events.is_no_recursive_throw_event(DummyGuildEvent)
    assert not base_events.is_no_recursive_throw_event(DummyGuildDerivedEvent)


def test_requires_intents() -> None:
    assert list(base_events.get_required_intents_for(DummyGuildEvent)) == [intents.Intents.GUILDS]
    assert list(base_events.get_required_intents_for(DummyPresenceEvent)) == [intents.Intents.GUILD_PRESENCES]
    assert list(base_events.get_required_intents_for(ErrorEvent)) == []


def test_inherited_requires_intents() -> None:
    assert list(base_events.get_required_intents_for(DummyPresenceDerivedEvent)) == [intents.Intents.GUILD_PRESENCES]
    assert list(base_events.get_required_intents_for(DummyGuildDerivedEvent)) == [intents.Intents.GUILDS]


def test_inherited_is_no_recursive_throw_event() -> None:
    assert base_events.is_no_recursive_throw_event(DummyPresenceDerivedEvent)
    assert not base_events.is_no_recursive_throw_event(DummyGuildDerivedEvent)


@pytest.fixture(scope="session")
def error() -> RuntimeError:
    try:
        raise RuntimeError("blah")
    except RuntimeError as ex:
        return ex


@pytest.fixture
def event(error: RuntimeError) -> base_events.ExceptionEvent[base_events.Event]:
    return base_events.ExceptionEvent(
        exception=error, failed_event=mock.Mock(base_events.Event), failed_callback=mock.AsyncMock()
    )


class TestExceptionEvent:
    def test_exc_info_property(self, event: base_events.ExceptionEvent[base_events.Event], error: RuntimeError) -> None:
        assert event.exc_info == (type(error), error, error.__traceback__)

    @pytest.mark.asyncio
    async def test_retry(self, event: base_events.ExceptionEvent[base_events.Event]) -> None:
        await event.retry()
        event.failed_callback.assert_awaited_once_with(event.failed_event)  # type: ignore[attr-defined]
