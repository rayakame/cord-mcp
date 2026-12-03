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
"""Asyncio extensions and utilities."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "all_of",
    "cancel_and_wait",
    "completed_future",
    "destroy_loop",
    "first_completed",
    "get_or_make_loop",
    "wait_for_listeners",
    "waiting_owner",
)

import asyncio
import contextvars
import typing

if typing.TYPE_CHECKING:
    import logging


def completed_future[T_inv](result: T_inv | None = None, /) -> asyncio.Future[T_inv | None]:
    """Create a future on the current running loop that is completed, then return it.

    Parameters
    ----------
    result
        The value to set for the result of the future.
        [`T_inv`][] is a generic type placeholder for the type that
        the future will have set as the result. `T_inv` may be [`None`][],
        in which case, this will return [`asyncio.Future`][][[`None`][]].

    Returns
    -------
    asyncio.Future[T_inv]
        The completed future.

    Raises
    ------
    RuntimeError
        When called in an environment with no running event loop.
    """
    future = asyncio.get_running_loop().create_future()
    future.set_result(result)
    return future


async def first_completed(*aws: typing.Awaitable[typing.Any]) -> None:
    """Wait for the first awaitable to complete.

    The awaitables that don't complete first will be cancelled.

    Completion is defined as having a result or an exception set. Thus,
    cancelling any of the awaitables will also result in the others being
    cancelled.

    If the first awaitable raises an exception, then that exception will be
    propagated.

    !!! note
        If more than one awaitable is completed before entering this call, then
        the first future is always returned.

    Parameters
    ----------
    *aws
        Awaitables to wait for.
    """
    fs = tuple(map(asyncio.ensure_future, aws))
    iterator = asyncio.as_completed(fs)

    try:
        await next(iterator)
    except asyncio.CancelledError:
        msg = "first_completed gatherer cancelled"
        raise asyncio.CancelledError(msg) from None
    finally:
        await cancel_and_wait(fs)


async def all_of[T_co](*aws: typing.Awaitable[T_co]) -> typing.Sequence[T_co]:
    """Await the completion of all the given awaitable items.

    If any fail, then they are all cancelled.

    Parameters
    ----------
    *aws
        Awaitables to wait for.

    Returns
    -------
    typing.Sequence[T_co]
        The results of each awaitable in the order they were invoked in.
    """
    fs: tuple[asyncio.Future[T_co], ...] = tuple(map(asyncio.ensure_future, aws))
    gatherer = asyncio.gather(*fs)

    try:
        return await gatherer
    except asyncio.CancelledError:
        msg = "all_of gatherer cancelled"
        raise asyncio.CancelledError(msg) from None
    finally:
        await cancel_and_wait((*fs, gatherer))


async def cancel_and_wait(
    fs: typing.Iterable[asyncio.Future[typing.Any]], /, *, on_cancel: typing.Callable[[], object] | None = None
) -> None:
    """Cancel the futures that are not done yet and wait until all of them are.

    If the caller is cancelled meanwhile, this calls `on_cancel` once, still
    waits for the futures and then raises that cancellation. Otherwise, the
    first exception other than [`asyncio.CancelledError`][] that a cancelled
    future finished with is raised.

    Parameters
    ----------
    fs
        Futures to cancel.
    on_cancel
        Called the first time the caller is cancelled while waiting.
    """
    pending = [f for f in fs if not f.done()]
    if not pending:
        return

    for f in pending:
        f.cancel()

    cancellation: asyncio.CancelledError | None = None
    while True:
        try:
            await asyncio.wait(pending)
        except asyncio.CancelledError as ex:
            if cancellation is None and on_cancel is not None:
                on_cancel()
            cancellation = ex
        else:
            break

    # A cancelled gather finishes with a CancelledError exception and logs it unless it is retrieved.
    exceptions = [f.exception() for f in pending if not f.cancelled()]
    if cancellation is not None:
        raise cancellation

    for exception in exceptions:
        if exception is not None and not isinstance(exception, asyncio.CancelledError):
            raise exception


class _ListenerWait:
    __slots__ = ("owner", "waiting")

    def __init__(self, owner: object) -> None:
        self.owner = owner
        self.waiting = False


_LISTENER_WAIT: typing.Final[contextvars.ContextVar[_ListenerWait | None]] = contextvars.ContextVar(
    "listener_wait", default=None
)
# The event loop only keeps weak references to tasks, and listeners may outlive the wait for them.
_RUNNING_LISTENERS: typing.Final[set[asyncio.Future[typing.Any]]] = set()


def _retrieve_exception(future: asyncio.Future[typing.Any]) -> None:
    if not future.cancelled():
        future.exception()


async def wait_for_listeners(
    dispatch: typing.Callable[[], typing.Awaitable[typing.Any]],
    /,
    *,
    owner: object = None,
    stop: asyncio.Future[typing.Any] | None = None,
) -> None:
    """Start event listeners and wait for them without ever cancelling them.

    The wait ends once the listeners finish, `stop` is done, or the caller is
    cancelled. While it lasts, [`waiting_owner`][] returns `owner` inside the
    listeners and the tasks they start.

    Parameters
    ----------
    dispatch
        Starts the listeners and returns an awaitable that finishes with them.
    owner
        What waits for the listeners.
    stop
        A future that ends the wait once it is done.
    """
    wait = _ListenerWait(owner)
    # An eager task factory runs the listeners' first step inside dispatch().
    wait.waiting = stop is None or not stop.done()
    try:
        token = _LISTENER_WAIT.set(wait)
        try:
            listeners = asyncio.ensure_future(dispatch())
        finally:
            _LISTENER_WAIT.reset(token)

        listeners.add_done_callback(_retrieve_exception)
        if not listeners.done():
            _RUNNING_LISTENERS.add(listeners)
            listeners.add_done_callback(_RUNNING_LISTENERS.discard)

        if listeners.done() or (stop is not None and stop.done()):
            return

        await asyncio.wait((listeners,) if stop is None else (listeners, stop), return_when=asyncio.FIRST_COMPLETED)
    finally:
        wait.waiting = False


def waiting_owner() -> object:
    """Return the `owner` of the [`wait_for_listeners`][] call still waiting for the current task, if any.

    Returns
    -------
    object
        The owner, or [`None`][] when the current task was not started by
        listeners that are still waited for.
    """
    wait = _LISTENER_WAIT.get()
    return wait.owner if wait is not None and wait.waiting else None


def get_or_make_loop(
    *, loop_factory: typing.Callable[[], asyncio.AbstractEventLoop] | None = None
) -> asyncio.AbstractEventLoop:
    """Get the current usable event loop or create a new one.

    Parameters
    ----------
    loop_factory
        A callable which creates the event loop when there is no usable
        current one. Defaults to [`asyncio.new_event_loop`][].

    Returns
    -------
    asyncio.AbstractEventLoop
        The requested loop.
    """
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        pass
    else:
        # Closed loops cannot be reused.
        if not loop.is_closed():
            return loop

    loop = loop_factory() if loop_factory is not None else asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    return loop


async def _gather(coros: typing.Iterator[typing.Awaitable[typing.Any]]) -> None:
    # Calling asyncio.gather outside of a running event loop isn't safe and
    # will lead to RuntimeErrors in later versions of python, so this call is
    # kept within a coroutine function.
    await asyncio.gather(*coros)


def destroy_loop(loop: asyncio.AbstractEventLoop, logger: logging.Logger) -> None:
    """Destroy the passed loop.

    Parameters
    ----------
    loop
        The loop to destroy
    logger
        The logger to use for logging
    """

    async def murder(future: asyncio.Future[typing.Any]) -> None:
        # These include _GatheringFuture which must be awaited if the children
        # throw an asyncio.CancelledError, otherwise it will spam logs with warnings
        # about exceptions not being retrieved before GC.
        try:
            logger.debug("killing %s", future)
            future.cancel()
            await future
        except asyncio.CancelledError:
            pass
        except Exception as ex:
            loop.call_exception_handler(
                {
                    "message": "Future raised unexpected exception after requesting cancellation",
                    "exception": ex,
                    "future": future,
                }
            )

    remaining_tasks = tuple(t for t in asyncio.all_tasks(loop) if not t.done())

    if remaining_tasks:
        logger.warning("terminating %s remaining tasks forcefully", len(remaining_tasks))
        loop.run_until_complete(_gather(murder(task) for task in remaining_tasks))
    else:
        logger.debug("No remaining tasks exist, good job!")

    logger.debug("shutting down default executor")
    try:
        # This seems to raise a NotImplementedError when running with uvloop.
        loop.run_until_complete(loop.shutdown_default_executor())
    except NotImplementedError:
        pass

    logger.debug("shutting down asyncgens")
    loop.run_until_complete(loop.shutdown_asyncgens())

    logger.debug("closing event loop")
    loop.close()

    # Closed loops cannot be reused so it should also be un-set.
    asyncio.set_event_loop(None)
