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
from __future__ import annotations

import asyncio
import gc
import weakref
from unittest import mock

import pytest

from cord_mcp.discord.internal import aio
from tests.discord import hikari_test_helpers


class CoroutineStub:
    def __init__(self, *args, **kwargs):
        self.awaited = False
        self.args = args
        self.kwargs = kwargs

    def __eq__(self, other):
        return isinstance(other, CoroutineStub) and self.args == other.args and self.kwargs == other.kwargs

    def __await__(self):
        self.awaited = True
        # asyncio.sleep(0) is a special case that will just quickly return without doing anything special
        return asyncio.sleep(0)

    def __repr__(self):
        args = ", ".join(map(repr, self.args))
        kwargs = ", ".join(f"{key!s}={value!r}" for key, value in self.kwargs.items())
        return f"({args}, {kwargs})"


class CoroutineFunctionStub:
    def __call__(self, *args, **kwargs):
        return CoroutineStub(*args, **kwargs)


class TestCoroutineFunctionStubUsedInTests:
    def test_coro_stub_eq(self):
        assert CoroutineStub(9, 18, x=27) == CoroutineStub(9, 18, x=27)

    # POC for the stuff we use in tests
    def test_coro_stub_neq(self):
        assert CoroutineStub(9, 18, x=27) != CoroutineStub(9, 18, x=36)


class TestCompletedFuture:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("args", [(), (12,)])
    async def test_is_awaitable(self, args):
        await aio.completed_future(*args)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("args", [(), (12,)])
    async def test_is_completed(self, args):
        future = aio.completed_future(*args)
        assert future.done()

    @pytest.mark.asyncio
    async def test_default_result_is_none(self):
        assert aio.completed_future().result() is None

    @pytest.mark.asyncio
    async def test_non_default_result(self):
        assert aio.completed_future(...).result() is ...


@pytest.mark.asyncio
class TestFirstCompleted:
    @hikari_test_helpers.timeout()
    async def test_first_future_completes(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        f1.set_result(None)
        await aio.first_completed(f1, f2, f3)
        assert f1.done()
        assert f2.cancelled()
        assert f3.cancelled()

    @hikari_test_helpers.timeout()
    async def test_second_future_completes(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        f2.set_result(None)
        await aio.first_completed(f1, f2, f3)
        assert f1.cancelled()
        assert f2.done()
        assert f3.cancelled()

    @hikari_test_helpers.timeout()
    async def test_cancelled_propagates(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()
        f1.cancel()
        f2.cancel()
        f3.cancel()

        with pytest.raises(asyncio.CancelledError):
            await aio.first_completed(f1, f2, f3)

        assert f1.cancelled()
        assert f2.cancelled()
        assert f3.cancelled()

    @hikari_test_helpers.timeout()
    async def test_single_cancelled_propagates(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()
        f1.cancel()

        with pytest.raises(asyncio.CancelledError):
            await aio.first_completed(f1, f2, f3)

        assert f1.cancelled()
        assert f2.cancelled()
        assert f3.cancelled()

    # If the CI runners are slow, this may be flaky.
    @hikari_test_helpers.retry(3)
    @hikari_test_helpers.timeout()
    async def test_result_propagates(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()
        f3.set_result(22)

        await aio.first_completed(f1, f2, f3)

        assert f1.cancelled()
        assert f2.cancelled()
        assert f3.done()
        assert not f3.cancelled()

    # If the CI runners are slow, this may be flaky.
    @hikari_test_helpers.retry(3)
    @hikari_test_helpers.timeout()
    async def test_exception_propagates(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        error = FileExistsError("aaaa")
        f2.set_exception(error)

        with pytest.raises(FileExistsError):
            await aio.first_completed(f1, f2, f3)

        assert f1.cancelled()
        assert f2.done()
        assert f3.cancelled()

    @hikari_test_helpers.timeout()
    async def test_waits_for_cancelled_awaitables_to_finish(self):
        with SlowToCancel() as child:
            child.release.set()
            task = asyncio.create_task(child.run())
            await asyncio.sleep(0)

            await aio.first_completed(aio.completed_future(), task)

            assert task.cancelled()
            assert child.cleaned_up

    @pytest.mark.parametrize("first_result", [None, FileExistsError("first")])
    @hikari_test_helpers.timeout()
    async def test_cancellation_during_cleanup_is_not_lost(self, first_result):
        first = asyncio.get_running_loop().create_future()
        with SlowToCancel() as child:
            child_task = asyncio.create_task(child.run())
            waiter = asyncio.create_task(aio.first_completed(first, child_task))
            await asyncio.sleep(0)
            if first_result is None:
                first.set_result(None)
            else:
                first.set_exception(first_result)
            await child.cancelled.wait()

            waiter.cancel()
            await asyncio.sleep(0)
            child.release.set()

            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert child.cleaned_up
            assert child_task.cancelled()

    @hikari_test_helpers.timeout()
    async def test_cancelled_gather_is_retrieved(self):
        loop = asyncio.get_running_loop()
        contexts = []
        loop.set_exception_handler(lambda _, context: contexts.append(context))
        try:
            gather = asyncio.gather(asyncio.Event().wait())
            await aio.first_completed(aio.completed_future(), gather)
            del gather
            gc.collect()
        finally:
            loop.set_exception_handler(None)

        assert contexts == []


@pytest.mark.asyncio
class TestAllOf:
    # If the CI runners are slow, this may be flaky.
    @hikari_test_helpers.retry(3)
    @hikari_test_helpers.timeout()
    async def test_waits_for_all(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        async def quickly_run_task(task):
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=0.01)
            except TimeoutError:
                pass

        waiter = event_loop.create_task(aio.all_of(f1, f2, f3))
        await quickly_run_task(waiter)
        assert not waiter.cancelled()
        assert not waiter.done()

        f1.set_result(1)
        await quickly_run_task(waiter)
        assert not waiter.cancelled()
        assert not waiter.done()

        f2.set_result(2)
        await quickly_run_task(waiter)
        assert not waiter.cancelled()
        assert not waiter.done()

        f3.set_result(3)
        await quickly_run_task(waiter)
        assert not waiter.cancelled()
        assert waiter.done()

    # If the CI runners are slow, this may be flaky.
    @hikari_test_helpers.retry(3)
    @hikari_test_helpers.timeout()
    async def test_cancels_all_if_one_errors(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        waiter = event_loop.create_task(aio.all_of(f1, f2, f3))
        assert not waiter.cancelled()
        assert not waiter.done()

        f2.set_exception(FileNotFoundError("boop"))
        with pytest.raises(FileNotFoundError, match="boop"):
            await waiter

        assert f1.cancelled()
        assert f3.cancelled()

    # If the CI runners are slow, this may be flaky.
    @hikari_test_helpers.retry(3)
    @hikari_test_helpers.timeout()
    async def test_cancels_all_if_cancelled(self):
        event_loop = asyncio.get_running_loop()

        f1 = event_loop.create_future()
        f2 = event_loop.create_future()
        f3 = event_loop.create_future()

        waiter = event_loop.create_task(aio.all_of(f1, f2, f3))
        event_loop.call_later(0.001, lambda *_: waiter.cancel())
        with pytest.raises(asyncio.CancelledError):
            await waiter

        assert waiter.cancelled(), "future was forcefully cancelled?"
        assert waiter.done(), "asyncio.CancelledError not raised?"

    @hikari_test_helpers.timeout()
    async def test_cancellation_during_cleanup_is_not_lost(self):
        failing = asyncio.get_running_loop().create_future()
        with SlowToCancel() as child:
            child_task = asyncio.create_task(child.run())
            waiter = asyncio.create_task(aio.all_of(failing, child_task))
            await asyncio.sleep(0)
            failing.set_exception(FileNotFoundError("boop"))
            await child.cancelled.wait()

            waiter.cancel()
            await asyncio.sleep(0)
            child.release.set()

            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert child.cleaned_up


class SlowToCancel:
    def __init__(self) -> None:
        self.cancelled = asyncio.Event()
        self.release = asyncio.Event()
        self.cleaned_up = False

    def __enter__(self) -> SlowToCancel:
        return self

    def __exit__(self, *_: object) -> None:
        self.release.set()

    async def run(self) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            await self.release.wait()
            self.cleaned_up = True
            raise


@pytest.mark.asyncio
class TestCancelAndWait:
    @hikari_test_helpers.timeout()
    async def test_cancels_pending_and_keeps_done(self):
        loop = asyncio.get_running_loop()
        done = loop.create_future()
        done.set_result(1)
        failed = loop.create_future()
        failed.set_exception(FileNotFoundError("ignored"))
        pending = loop.create_future()

        try:
            await aio.cancel_and_wait((done, failed, pending))
        finally:
            assert isinstance(failed.exception(), FileNotFoundError)

        assert done.result() == 1
        assert pending.cancelled()

    @hikari_test_helpers.timeout()
    async def test_when_empty(self):
        await aio.cancel_and_wait(())

    @hikari_test_helpers.timeout()
    async def test_waits_until_cancelled_tasks_finish(self):
        with SlowToCancel() as child:
            task = asyncio.create_task(child.run())
            await asyncio.sleep(0)
            waiter = asyncio.create_task(aio.cancel_and_wait((task,)))
            await child.cancelled.wait()

            for _ in range(5):
                await asyncio.sleep(0)
            assert not waiter.done()

            child.release.set()
            await waiter
            assert task.cancelled()
            assert child.cleaned_up

    @hikari_test_helpers.timeout()
    async def test_own_cancellation_is_raised_after_children_finish(self):
        with SlowToCancel() as child:
            task = asyncio.create_task(child.run())
            await asyncio.sleep(0)
            waiter = asyncio.create_task(aio.cancel_and_wait((task,)))
            await child.cancelled.wait()

            for _ in range(2):
                waiter.cancel()
                for _ in range(5):
                    await asyncio.sleep(0)
                assert not waiter.done()
            child.release.set()

            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert child.cleaned_up

    @hikari_test_helpers.timeout()
    async def test_raises_exception_raised_on_cancellation(self):
        async def fails_on_cancel():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise FileNotFoundError("cleanup failed") from None

        task = asyncio.create_task(fails_on_cancel())
        await asyncio.sleep(0)

        with pytest.raises(FileNotFoundError, match="cleanup failed"):
            await aio.cancel_and_wait((task,))

    @hikari_test_helpers.timeout()
    async def test_own_cancellation_wins_over_child_exception(self):
        release = asyncio.Event()

        async def fails_on_cancel():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await release.wait()
                raise FileNotFoundError("cleanup failed") from None

        task = asyncio.create_task(fails_on_cancel())
        try:
            await asyncio.sleep(0)
            waiter = asyncio.create_task(aio.cancel_and_wait((task,)))
            await asyncio.sleep(0)
            waiter.cancel()
            await asyncio.sleep(0)
        finally:
            release.set()

        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert isinstance(task.exception(), FileNotFoundError)

    @hikari_test_helpers.timeout()
    async def test_calls_on_cancel_once_when_cancelled_while_waiting(self):
        on_cancel = mock.Mock()

        with SlowToCancel() as child:
            task = asyncio.create_task(child.run())
            await asyncio.sleep(0)
            waiter = asyncio.create_task(aio.cancel_and_wait((task,), on_cancel=on_cancel))
            await child.cancelled.wait()
            on_cancel.assert_not_called()

            for _ in range(2):
                waiter.cancel()
                for _ in range(5):
                    await asyncio.sleep(0)
            on_cancel.assert_called_once_with()
            assert not waiter.done()
            child.release.set()

            with pytest.raises(asyncio.CancelledError):
                await waiter

    @hikari_test_helpers.timeout()
    async def test_does_not_call_on_cancel_when_not_cancelled(self):
        on_cancel = mock.Mock()
        task = asyncio.create_task(asyncio.Event().wait())
        await asyncio.sleep(0)

        await aio.cancel_and_wait((task,), on_cancel=on_cancel)

        on_cancel.assert_not_called()


@pytest.mark.asyncio
class TestWaitForListeners:
    @hikari_test_helpers.timeout()
    async def test_waits_for_the_listeners(self):
        release = asyncio.Event()
        listener = None

        def dispatch():
            nonlocal listener
            listener = asyncio.create_task(release.wait())
            return asyncio.gather(listener)

        waiter = asyncio.create_task(aio.wait_for_listeners(dispatch))
        for _ in range(5):
            await asyncio.sleep(0)
        assert not waiter.done()

        release.set()
        await waiter
        assert listener is not None
        assert listener.done()

    @hikari_test_helpers.timeout()
    async def test_when_listeners_already_finished(self):
        await aio.wait_for_listeners(aio.completed_future)

    @pytest.mark.parametrize("end", ["stop", "cancel"])
    @hikari_test_helpers.timeout()
    async def test_stop_or_cancellation_ends_the_wait_without_cancelling_the_listeners(self, end):
        stop = asyncio.get_running_loop().create_future()
        listeners = []

        def dispatch():
            listeners.append(asyncio.create_task(asyncio.Event().wait()))
            return asyncio.gather(*listeners)

        waiter = asyncio.create_task(aio.wait_for_listeners(dispatch, stop=stop))
        await asyncio.sleep(0)
        if end == "stop":
            stop.set_result(None)
        else:
            waiter.cancel()
        await asyncio.wait((waiter,))

        if end == "cancel":
            assert waiter.cancelled()
        else:
            assert waiter.result() is None
        assert not listeners[0].done()
        listeners[0].cancel()
        await asyncio.wait(listeners)

    @hikari_test_helpers.timeout()
    async def test_keeps_listeners_it_stops_waiting_for_alive(self):
        refs = []

        async def listener():
            await asyncio.Event().wait()

        def dispatch():
            task = asyncio.create_task(listener())
            refs.append(weakref.ref(task))
            return asyncio.gather(task)

        stop = asyncio.get_running_loop().create_future()
        waiter = asyncio.create_task(aio.wait_for_listeners(dispatch, stop=stop))
        await asyncio.sleep(0)
        stop.set_result(None)
        await waiter
        gc.collect()

        task = refs[0]()
        assert task is not None
        assert not task.done()
        task.cancel()
        await asyncio.wait((task,))

    @hikari_test_helpers.timeout()
    async def test_returns_at_once_when_stop_is_done(self):
        stop = aio.completed_future()
        listener = asyncio.get_running_loop().create_future()

        await aio.wait_for_listeners(lambda: listener, stop=stop)

        assert not listener.done()

    @hikari_test_helpers.timeout()
    async def test_waiting_owner_while_the_listeners_are_waited_for(self):
        owner = object()
        release = asyncio.Event()
        seen = []

        async def child():
            seen.append(("child", aio.waiting_owner()))

        async def listener():
            seen.append(("listener", aio.waiting_owner()))
            await asyncio.create_task(child())
            await release.wait()
            await asyncio.sleep(0)
            seen.append(("after", aio.waiting_owner()))

        stop = asyncio.get_running_loop().create_future()
        listener_tasks = []

        def dispatch():
            listener_tasks.append(asyncio.create_task(listener()))
            return asyncio.gather(*listener_tasks)

        waiter = asyncio.create_task(aio.wait_for_listeners(dispatch, owner=owner, stop=stop))
        for _ in range(5):
            await asyncio.sleep(0)
        stop.set_result(None)
        await waiter
        release.set()
        await asyncio.wait(listener_tasks)

        assert seen == [("listener", owner), ("child", owner), ("after", None)]
        assert aio.waiting_owner() is None

    @pytest.mark.parametrize("stop_done", [False, True])
    @hikari_test_helpers.timeout()
    async def test_waiting_owner_in_listeners_started_eagerly(self, stop_done):
        owner = object()
        release = asyncio.Event()
        seen = []

        async def listener():
            seen.append(aio.waiting_owner())
            await release.wait()

        listener_tasks = []

        def dispatch():
            listener_tasks.append(asyncio.create_task(listener(), eager_start=True))
            return asyncio.gather(*listener_tasks)

        stop = asyncio.get_running_loop().create_future()
        if stop_done:
            stop.set_result(None)
        waiter = asyncio.create_task(aio.wait_for_listeners(dispatch, owner=owner, stop=stop))
        for _ in range(5):
            await asyncio.sleep(0)
        release.set()
        await waiter
        await asyncio.wait(listener_tasks)

        assert seen == [None if stop_done else owner]
        assert aio.waiting_owner() is None

    @hikari_test_helpers.timeout()
    async def test_waiting_owner_after_dispatch_raised(self):
        release = asyncio.Event()
        seen = []

        async def listener():
            await release.wait()
            seen.append(aio.waiting_owner())

        listener_tasks = []

        def dispatch():
            listener_tasks.append(asyncio.create_task(listener()))
            raise RuntimeError("dispatch failed")

        with pytest.raises(RuntimeError, match="dispatch failed"):
            await aio.wait_for_listeners(dispatch, owner=object())
        release.set()
        await asyncio.wait(listener_tasks)

        assert seen == [None]


def test_get_or_make_loop():
    mock_loop = mock.Mock(asyncio.AbstractEventLoop, is_closed=mock.Mock(return_value=False))
    asyncio.set_event_loop(mock_loop)

    assert aio.get_or_make_loop() is mock_loop

    # Make sure to "cleanup" event loop or pytest_asyncio will error
    mock_loop.is_closed = mock.Mock(return_value=True)


def test_get_or_make_loop_handles_runtime_error():
    asyncio.set_event_loop(None)
    mock_loop = mock.Mock(asyncio.AbstractEventLoop)

    with mock.patch.object(asyncio, "new_event_loop", return_value=mock_loop) as new_event_loop:
        assert aio.get_or_make_loop() is mock_loop

        new_event_loop.assert_called_once_with()

    assert asyncio.get_event_loop() is mock_loop
    mock_loop.is_closed = mock.Mock(return_value=True)


def test_get_or_make_loop_with_loop_factory_reuses_current_loop():
    mock_loop = mock.Mock(asyncio.AbstractEventLoop, is_closed=mock.Mock(return_value=False))
    asyncio.set_event_loop(mock_loop)
    loop_factory = mock.Mock()

    assert aio.get_or_make_loop(loop_factory=loop_factory) is mock_loop

    loop_factory.assert_not_called()

    # Make sure to "cleanup" event loop or pytest_asyncio will error
    mock_loop.is_closed = mock.Mock(return_value=True)


def test_get_or_make_loop_with_loop_factory_when_no_current_loop():
    asyncio.set_event_loop(None)
    mock_loop = mock.Mock(asyncio.AbstractEventLoop)
    loop_factory = mock.Mock(return_value=mock_loop)

    with mock.patch.object(asyncio, "new_event_loop") as new_event_loop:
        assert aio.get_or_make_loop(loop_factory=loop_factory) is mock_loop

    loop_factory.assert_called_once_with()
    new_event_loop.assert_not_called()
    assert asyncio.get_event_loop() is mock_loop

    # Make sure to "cleanup" event loop or pytest_asyncio will error
    mock_loop.is_closed = mock.Mock(return_value=True)


def test_get_or_make_loop_handles_closed_loop():
    asyncio.set_event_loop(mock.Mock(asyncio.AbstractEventLoop, is_closed=mock.Mock(return_value=True)))
    mock_loop = mock.Mock(asyncio.AbstractEventLoop)

    with mock.patch.object(asyncio, "new_event_loop", return_value=mock_loop) as new_event_loop:
        assert aio.get_or_make_loop() is mock_loop

        new_event_loop.assert_called_once_with()

    assert asyncio.get_event_loop() is mock_loop
    mock_loop.is_closed = mock.Mock(return_value=True)


def test_get_or_make_loop_with_loop_factory_handles_closed_loop():
    asyncio.set_event_loop(mock.Mock(asyncio.AbstractEventLoop, is_closed=mock.Mock(return_value=True)))
    mock_loop = mock.Mock(asyncio.AbstractEventLoop)
    loop_factory = mock.Mock(return_value=mock_loop)

    with mock.patch.object(asyncio, "new_event_loop") as new_event_loop:
        assert aio.get_or_make_loop(loop_factory=loop_factory) is mock_loop

    loop_factory.assert_called_once_with()
    new_event_loop.assert_not_called()
    assert asyncio.get_event_loop() is mock_loop
    mock_loop.is_closed = mock.Mock(return_value=True)
