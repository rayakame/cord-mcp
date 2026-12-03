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
import time
from unittest import mock

import pytest

from cord_mcp.discord import errors
from cord_mcp.discord.impl import buckets, rate_limits
from cord_mcp.discord.internal import routes

_real_sleep = asyncio.sleep


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self._reads_since_sleep = 0

    def time(self) -> float:
        self._reads_since_sleep += 1
        if self._reads_since_sleep > 1000:
            # A limiter spinning without sleeping would freeze the loop, and with it any test timeout.
            raise RuntimeError("rate limiter keeps reading the clock without sleeping")
        return self.now

    async def sleep(self, delay: float) -> None:
        self._reads_since_sleep = 0
        self.sleeps.append(delay)
        self.now += max(delay, 0.0)
        await _real_sleep(0)


class TestRESTBucket:
    @pytest.fixture
    def template(self):
        return routes.Route("GET", "/foo/bar")

    @pytest.fixture
    def compiled_route(self, template):
        return routes.CompiledRoute("/foo/bar", template, "1a2b3c")

    @pytest.mark.asyncio
    async def test_usage_when_unknown(self, compiled_route):
        bucket = buckets.RESTBucket(buckets.UNKNOWN_HASH, compiled_route, float("inf"))
        bucket._is_unknown = True

        with mock.patch.object(rate_limits.WindowedBurstRateLimiter, "acquire") as mock_ratelimit_acquire:
            async with bucket:
                assert bucket._in_transit == 1
                mock_ratelimit_acquire.assert_not_called()

        assert bucket._in_transit == 0

    @pytest.mark.asyncio
    async def test_usage_when_resolved(self, compiled_route):
        bucket = buckets.RESTBucket("resolved bucket", compiled_route, float("inf"))
        bucket._is_unknown = False

        with mock.patch.object(rate_limits.WindowedBurstRateLimiter, "acquire") as mock_ratelimit_acquire:
            async with bucket:
                assert bucket._in_transit == 1
                mock_ratelimit_acquire.assert_called_once_with()

        assert bucket._in_transit == 0

    def test_update_rate_limit_when_no_issues(self, compiled_route):
        bucket = buckets.RESTBucket("updating ratelimit test", compiled_route, float("inf"))
        now = time.time()

        bucket.remaining = 1
        bucket.limit = 2
        bucket.move_at = now
        bucket.reset_at = now
        bucket.period = 2

        now_update = now + 100
        bucket.update_rate_limit(0, 2, now_update, 4)

        assert bucket.remaining == 1
        assert bucket.limit == 2
        assert bucket.move_at == now
        assert bucket.reset_at == now_update
        assert bucket.period == 2

    def test_update_rate_limit_when_period_far_apart(self, compiled_route):
        bucket = buckets.RESTBucket("updating ratelimit test", compiled_route, float("inf"))
        now = 12123123

        bucket.remaining = 1
        bucket.limit = 3
        bucket.move_at = now
        bucket.reset_at = now
        bucket.period = 2
        bucket._out_of_sync = False
        bucket._is_fixed = False

        bucket.update_rate_limit(1, 3, 123123124, 4.5)

        assert bucket._is_fixed is False
        assert bucket.remaining == 1
        assert bucket.limit == 3
        assert bucket.reset_at == 123123124
        assert bucket.move_at == 123123121.75
        assert bucket.period == 2.25
        assert bucket._out_of_sync is False

    @pytest.mark.asyncio
    async def test_acquire_when_too_long_ratelimit(self, compiled_route):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, 60)
        bucket.move_at = time.time() + 999999999999999999999999999
        bucket._is_unknown = False

        with (
            mock.patch.object(buckets.RESTBucket, "is_rate_limited", return_value=True),
            pytest.raises(errors.RateLimitTooLongError),
        ):
            await bucket.acquire()

        assert bucket._in_transit == 0

    @pytest.mark.asyncio
    async def test_acquire_when_unknown_bucket(self, compiled_route):
        bucket = buckets.RESTBucket("UNKNOWN", compiled_route, float("inf"))
        assert bucket._in_transit == 0

        with mock.patch.object(rate_limits.WindowedBurstRateLimiter, "acquire") as super_acquire:
            await bucket.acquire()

        assert bucket._in_transit == 1
        super_acquire.assert_not_called()

    @pytest.mark.asyncio
    async def test_acquire_when_resolved_bucket(self, compiled_route):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False

        with mock.patch.object(rate_limits.WindowedBurstRateLimiter, "acquire") as super_acquire:
            await bucket.acquire()

        assert bucket._in_transit == 1
        super_acquire.assert_awaited_once_with()

    @pytest.mark.asyncio
    async def test_requests_cancelled_on_the_window_free_their_transit_slot(self, compiled_route):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False
        bucket.limit = 2
        bucket.remaining = 0
        bucket.period = 0.05
        bucket.move_at = time.time() + 0.05
        waiters = [asyncio.create_task(bucket.acquire()) for _ in range(2)]
        await asyncio.sleep(0)
        assert bucket._in_transit == 2

        for waiter in waiters:
            waiter.cancel()
        await asyncio.gather(*waiters, return_exceptions=True)

        assert bucket._in_transit == 0
        async with asyncio.timeout(1):
            async with bucket:
                assert bucket._in_transit == 1
        assert bucket._in_transit == 0
        bucket.close()

    @pytest.mark.asyncio
    async def test_cancelled_transit_waiter_does_not_strand_the_next_one(self, compiled_route):
        bucket = buckets.RESTBucket(buckets.UNKNOWN_HASH, compiled_route, float("inf"))
        await bucket.acquire()
        cancelled = asyncio.create_task(bucket.acquire())
        waiting = asyncio.create_task(bucket.acquire())
        await asyncio.sleep(0)

        cancelled.cancel()
        bucket.release()

        async with asyncio.timeout(1):
            await waiting
        assert cancelled.cancelled()
        assert bucket._in_transit == 1

    @pytest.mark.asyncio
    async def test_request_cancelled_on_the_window_wakes_the_transit_waiter(self, compiled_route):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False
        bucket.limit = 1
        bucket.remaining = 0
        bucket.period = 0.05
        bucket.move_at = time.time() + 0.05
        on_window = asyncio.create_task(bucket.acquire())
        await asyncio.sleep(0)
        on_transit = asyncio.create_task(bucket.acquire())
        await asyncio.sleep(0)
        assert bucket._transit_complete_event is not None

        on_window.cancel()

        async with asyncio.timeout(1):
            await on_transit
        assert on_window.cancelled()
        assert bucket._in_transit == 1
        bucket.close()

    @pytest.mark.asyncio
    async def test_release_after_a_limit_decrease_waits_for_the_new_limit(self, compiled_route):
        bucket = buckets.RESTBucket(buckets.UNKNOWN_HASH, compiled_route, float("inf"))
        bucket.limit = 3
        for _ in range(3):
            await bucket.acquire()
        waiting = asyncio.create_task(bucket.acquire())
        await asyncio.sleep(0)
        bucket.limit = 1

        bucket.release()
        bucket.release()
        for _ in range(5):
            await asyncio.sleep(0)

        assert not waiting.done()
        assert bucket._in_transit == 1

        bucket.release()
        async with asyncio.timeout(1):
            await waiting
        assert bucket._in_transit == 1

    @pytest.mark.parametrize("reset_after", [0.0, -1.0])
    def test_window_without_a_period_refills_instead_of_dividing_by_zero(self, compiled_route, reset_after):
        now = time.time()
        bucket = buckets.RESTBucket(buckets.UNKNOWN_HASH, compiled_route, float("inf"))
        bucket.resolve("abc", 4, 5, now, reset_after)
        bucket.remaining = 0

        assert not bucket.is_rate_limited(now + 0.01)
        assert bucket.remaining == 5
        assert bucket.move_at == now + 0.01
        assert bucket._out_of_sync is True

    def test_get_time_until_increase_on_an_out_of_sync_window(self, compiled_route):
        now = time.time()
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False
        bucket._out_of_sync = True
        bucket.limit = 2
        bucket.remaining = 0
        bucket.period = 0.5
        bucket.move_at = now - 0.45

        assert bucket.get_time_until_increase(now) == pytest.approx(0.05)

    @pytest.fixture
    def clock(self, monkeypatch):
        clock = FakeClock()
        monkeypatch.setattr(rate_limits.time, "time", clock.time)
        monkeypatch.setattr(rate_limits.asyncio, "sleep", clock.sleep)
        return clock

    @pytest.mark.asyncio
    async def test_out_of_sync_window_releases_one_period_after_it_was_due_to_move(self, compiled_route, clock):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False
        bucket._out_of_sync = True
        bucket.limit = 2
        bucket.remaining = 0
        bucket.period = 0.5
        bucket.move_at = clock.now - 0.45
        started = clock.now

        async with asyncio.timeout(5):
            await bucket.acquire()

        assert clock.now - started == pytest.approx(0.05, abs=0.002)
        bucket.close()

    @pytest.mark.asyncio
    async def test_waiting_on_an_out_of_sync_window_does_not_block_the_event_loop(self, compiled_route, clock):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False
        bucket._out_of_sync = True
        bucket.limit = 2
        bucket.remaining = 0
        bucket.period = 0.3
        bucket.move_at = clock.now + 0.05
        started = clock.now

        async with asyncio.timeout(5):
            await bucket.acquire()

        assert clock.sleeps[:2] == [pytest.approx(0.05), pytest.approx(0.3)]
        assert all(delay > 0 for delay in clock.sleeps)
        assert clock.now - started == pytest.approx(0.35, abs=0.002)
        bucket.close()

    def test_resolve_when_not_unknown(self, compiled_route):
        bucket = buckets.RESTBucket("spaghetti", compiled_route, float("inf"))
        bucket._is_unknown = False

        with pytest.raises(RuntimeError, match=r"Cannot resolve known bucket"):
            bucket.resolve("test", 1, 2, 3, 4)

        assert bucket.name == "spaghetti"

    def test_resolve(self, compiled_route):
        bucket = buckets.RESTBucket(buckets.UNKNOWN_HASH, compiled_route, float("inf"))

        bucket.resolve("test", 1, 3, 123123124, 4)

        assert bucket.name == "test"
        assert bucket.remaining == 1
        assert bucket.limit == 3
        assert bucket.period == 2
        assert bucket.move_at == 123123122


class TestRESTBucketManager:
    @pytest.fixture
    def bucket_manager(self):
        manager = buckets.RESTBucketManager(max_rate_limit=float("inf"))
        manager._gc_task = object()

        return manager

    def test_max_rate_limit_property(self, bucket_manager):
        bucket_manager._max_rate_limit = object()

        assert bucket_manager.max_rate_limit is bucket_manager._max_rate_limit

    @pytest.mark.asyncio
    async def test_max_rate_limit_setter_applies_to_existing_buckets(self, bucket_manager):
        route = routes.Route("GET", "/foo/{channel}").compile(channel=1)
        bucket_manager.update_rate_limits(route, "auth", "abc", 0, 2, time.time() + 600, 600)
        bucket = bucket_manager.acquire_bucket(route, "auth")
        assert isinstance(bucket, buckets.RESTBucket)
        bucket.move_at = time.time() + 600

        bucket_manager.max_rate_limit = 60

        async with asyncio.timeout(1):
            with pytest.raises(errors.RateLimitTooLongError):
                await bucket.acquire()
        assert bucket_manager.max_rate_limit == 60

    @pytest.mark.asyncio
    async def test_acquire_global_waits_for_pause(self, bucket_manager):
        route = routes.Route("GET", "/foo").compile()
        loop = asyncio.get_running_loop()
        bucket_manager.throttle(0.2)
        started = loop.time()

        await bucket_manager.acquire_global(route)

        assert loop.time() - started >= 0.15
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_acquire_global_when_not_paused(self, bucket_manager):
        await bucket_manager.acquire_global(routes.Route("GET", "/foo").compile())

    @pytest.mark.asyncio
    async def test_acquire_global_when_pause_too_long(self, bucket_manager):
        route = routes.Route("GET", "/foo").compile()
        bucket_manager._max_rate_limit = 1
        bucket_manager.throttle(60)

        with pytest.raises(errors.RateLimitTooLongError) as exc_info:
            await bucket_manager.acquire_global(route)

        assert exc_info.value.is_global is True
        assert exc_info.value.route is route
        assert bucket_manager._global_ratelimit.queue == []
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_acquire_global_queued_on_a_pause_fails_once_it_is_extended_past_the_cap(self, bucket_manager):
        route = routes.Route("GET", "/foo").compile()
        bucket_manager._max_rate_limit = 10
        bucket_manager.throttle(5)
        waiting = asyncio.create_task(bucket_manager.acquire_global(route))
        await asyncio.sleep(0)
        assert len(bucket_manager._global_ratelimit.queue) == 1

        bucket_manager.throttle(60)

        async with asyncio.timeout(1):
            with pytest.raises(errors.RateLimitTooLongError) as exc_info:
                await waiting
        assert exc_info.value.is_global is True
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_acquire_global_queued_on_a_pause_waits_out_an_extension_within_the_cap(self, bucket_manager):
        route = routes.Route("GET", "/foo").compile()
        bucket_manager.throttle(5)
        waiting = asyncio.create_task(bucket_manager.acquire_global(route))
        await asyncio.sleep(0)

        bucket_manager.throttle(60)
        for _ in range(5):
            await asyncio.sleep(0)

        assert not waiting.done()
        assert len(bucket_manager._global_ratelimit.queue) == 1
        bucket_manager._global_ratelimit.throttle(0)
        async with asyncio.timeout(1):
            await waiting
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_throttle_keeps_a_longer_pause(self, bucket_manager):
        bucket_manager.throttle(60)
        bucket_manager.throttle(1)
        await asyncio.sleep(0)

        assert bucket_manager._global_ratelimit.reset_at == pytest.approx(time.time() + 60, abs=1)
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_throttle_keeps_a_pause_of_equal_length(self, bucket_manager):
        with mock.patch.object(buckets.time, "time", return_value=1000.0):
            bucket_manager.throttle(5)
            pause = bucket_manager._global_ratelimit.throttle_task
            bucket_manager.throttle(5)
        await asyncio.sleep(0)

        assert pause is not None
        assert bucket_manager._global_ratelimit.throttle_task is pause
        assert not pause.cancelled()
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_throttle_extends_a_shorter_pause(self, bucket_manager):
        bucket_manager.throttle(1)
        bucket_manager.throttle(60)
        await asyncio.sleep(0)

        assert bucket_manager._global_ratelimit.reset_at == pytest.approx(time.time() + 60, abs=1)
        bucket_manager._global_ratelimit.close()

    @pytest.mark.asyncio
    async def test_restart_honours_a_shorter_new_pause(self):
        route = routes.Route("GET", "/foo").compile()
        loop = asyncio.get_running_loop()
        manager = buckets.RESTBucketManager(max_rate_limit=float("inf"))
        manager.start()
        manager.throttle(5)
        await manager.close()
        manager.start()

        manager.throttle(0.2)
        started = loop.time()
        await manager.acquire_global(route)

        assert loop.time() - started >= 0.15
        await manager.close()

    @pytest.mark.asyncio
    async def test_restart_does_not_fail_requests_on_the_old_pause(self):
        route = routes.Route("GET", "/foo").compile()
        manager = buckets.RESTBucketManager(max_rate_limit=1.0)
        manager.start()
        manager.throttle(5)
        await manager.close()
        manager.start()

        await manager.acquire_global(route)

        await manager.close()

    @pytest.mark.asyncio
    async def test_close(self, bucket_manager):
        class GcTaskMock:
            def __init__(self):
                self._awaited_count = 0
                self.cancel = mock.Mock()

            def __await__(self):
                if False:
                    yield  # Turns it into a generator

                self._awaited_count += 1

            def __call__(self):
                return self

            def assert_awaited_once(self):
                assert self._awaited_count == 1

        buckets_array = [mock.Mock() for _ in range(30)]
        bucket_manager._real_hashes_to_buckets = {f"blah{i}": b for i, b in enumerate(buckets_array)}
        bucket_manager._gc_task = gc_task = GcTaskMock()

        await bucket_manager.close()

        assert bucket_manager._real_hashes_to_buckets == {}

        for i, b in enumerate(buckets_array):
            b.close.assert_called_once(), i

        assert bucket_manager._gc_task is None
        gc_task.cancel.assert_called_once_with()
        gc_task.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_start(self, bucket_manager):
        bucket_manager._gc_task = None

        bucket_manager.start()
        assert bucket_manager._gc_task is not None

        # cancel created task
        bucket_manager._gc_task.cancel()
        try:
            await bucket_manager._gc_task
        except asyncio.CancelledError:
            pass

    @pytest.mark.asyncio
    async def test_start_when_already_started(self, bucket_manager):
        bucket_manager._gc_task = object()

        with pytest.raises(errors.ComponentStateConflictError):
            bucket_manager.start()

    @pytest.mark.asyncio
    async def test_gc_makes_gc_pass(self, bucket_manager):
        class ExitError(Exception): ...

        with mock.patch.object(buckets.RESTBucketManager, "_purge_stale_buckets") as purge_stale_buckets:
            with mock.patch.object(asyncio, "sleep", side_effect=[None, ExitError]):
                with pytest.raises(ExitError):
                    await bucket_manager._gc(0.001, 33)

        purge_stale_buckets.assert_called_with(33)

    @pytest.mark.asyncio
    async def test_purge_stale_buckets_any_buckets_that_are_empty_but_still_rate_limited_are_kept_alive(
        self, bucket_manager
    ):
        bucket = mock.Mock()
        bucket.is_empty = True
        bucket.is_unknown = False
        bucket.reset_at = time.time() + 999999999999999999999999999

        bucket_manager._real_hashes_to_buckets["foobar"] = bucket

        bucket_manager._purge_stale_buckets(0)

        assert "foobar" in bucket_manager._real_hashes_to_buckets
        bucket.close.assert_not_called()

    @pytest.mark.asyncio
    async def test_purge_stale_buckets_any_buckets_that_are_empty_but_not_rate_limited_and_not_expired_are_kept_alive(
        self, bucket_manager
    ):
        bucket = mock.Mock()
        bucket.is_empty = True
        bucket.is_unknown = False
        bucket.reset_at = time.time()

        bucket_manager._real_hashes_to_buckets["foobar"] = bucket

        bucket_manager._purge_stale_buckets(10)

        assert "foobar" in bucket_manager._real_hashes_to_buckets
        bucket.close.assert_not_called()

    @pytest.mark.asyncio
    async def test_purge_stale_buckets_any_buckets_that_are_empty_but_not_rate_limited_and_expired_are_closed(
        self, bucket_manager
    ):
        bucket = mock.Mock()
        bucket.is_empty = True
        bucket.is_unknown = False
        bucket.reset_at = time.time() - 999999999999999999999999999

        bucket_manager._real_hashes_to_buckets["foobar"] = bucket

        bucket_manager._purge_stale_buckets(0)

        assert "foobar" not in bucket_manager._real_hashes_to_buckets
        bucket.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_purge_stale_buckets_any_buckets_that_are_not_empty_are_kept_alive(self, bucket_manager):
        bucket = mock.Mock()
        bucket.is_empty = False
        bucket.is_unknown = True
        bucket.reset_at = time.time()

        bucket_manager._real_hashes_to_buckets["foobar"] = bucket

        bucket_manager._purge_stale_buckets(0)

        assert "foobar" in bucket_manager._real_hashes_to_buckets
        bucket.close.assert_not_called()

    @pytest.mark.asyncio
    async def test_acquire_route_when_not_in_routes_to_real_hashes_makes_new_bucket_using_initial_hash(
        self, bucket_manager
    ):
        route = mock.Mock()

        with mock.patch.object(buckets, "_create_authentication_hash", return_value="auth_hash"):
            with mock.patch.object(
                buckets, "_create_unknown_hash", return_value="UNKNOWN;auth_hash;bobs"
            ) as create_unknown_hash:
                bucket_manager.acquire_bucket(route, "auth")

        assert "UNKNOWN;auth_hash;bobs" in bucket_manager._real_hashes_to_buckets
        assert isinstance(bucket_manager._real_hashes_to_buckets["UNKNOWN;auth_hash;bobs"], buckets.RESTBucket)
        create_unknown_hash.assert_has_calls((mock.call(route, "auth_hash"), mock.call(route, "auth_hash")))

    @pytest.mark.asyncio
    async def test_acquire_route_when_not_in_routes_to_real_hashes_doesnt_cache_route(self, bucket_manager):
        route = mock.Mock()
        route.create_real_bucket_hash = mock.Mock(wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs")

        bucket_manager.acquire_bucket(route, "auth")

        assert bucket_manager._route_hash_to_bucket_hash.get(hash(route.route)) is None

    @pytest.mark.asyncio
    async def test_acquire_route_when_route_cached_already_obtains_hash_from_route_and_bucket_from_hash(
        self, bucket_manager
    ):
        mock_route_hash = 123123123
        route = mock.Mock()
        route.route = mock.Mock(__hash__=lambda _: mock_route_hash)
        route.create_real_bucket_hash = mock.Mock(return_value="eat pant;1234")
        bucket = mock.Mock(reset_at=time.time() + 999999999999999999999999999)
        bucket_manager._route_hash_to_bucket_hash[mock_route_hash] = "eat pant"
        bucket_manager._real_hashes_to_buckets["eat pant;1234"] = bucket

        assert bucket_manager.acquire_bucket(route, "auth") is bucket

    @pytest.mark.asyncio
    async def test_acquire_route_returns_context_manager(self, bucket_manager):
        route = mock.Mock()

        bucket = mock.Mock(reset_at=time.time() + 999999999999999999999999999)
        with mock.patch.object(buckets, "RESTBucket", return_value=bucket):
            route.create_real_bucket_hash = mock.Mock(
                wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs"
            )

            assert bucket_manager.acquire_bucket(route, "auth") is bucket

    @pytest.mark.asyncio
    async def test_acquire_unknown_route_returns_context_manager_for_new_bucket(self, bucket_manager):
        mock_route_hash = 123123123
        route = mock.Mock()
        route.route = mock.Mock(__hash__=lambda _: mock_route_hash)
        route.create_real_bucket_hash = mock.Mock(return_value="eat pant;bobs")
        bucket = mock.Mock(reset_at=time.time() + 999999999999999999999999999)
        bucket_manager._route_hash_to_bucket_hash[mock_route_hash] = "eat pant"
        bucket_manager._real_hashes_to_buckets["eat pant;bobs"] = bucket

        assert bucket_manager.acquire_bucket(route, "auth") is bucket

    @pytest.mark.asyncio
    async def test_update_rate_limits_if_wrong_bucket_hash_reroutes_route(self, bucket_manager):
        mock_route_hash = 123123123
        route = mock.Mock()
        route.route = mock.Mock(__hash__=lambda _: mock_route_hash)
        route.create_real_bucket_hash = mock.Mock(wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs")
        bucket_manager._route_hash_to_bucket_hash[mock_route_hash] = "123"

        with (
            mock.patch.object(buckets, "_create_authentication_hash", return_value="auth_hash"),
            mock.patch.object(buckets, "RESTBucket") as bucket,
        ):
            bucket_manager.update_rate_limits(route, "auth", "blep", 22, 23, 123123.56, 3.56)

        assert bucket_manager._route_hash_to_bucket_hash[mock_route_hash] == "blep"
        assert bucket_manager._real_hashes_to_buckets["blep;auth_hash;bobs"] is bucket.return_value
        bucket.return_value.resolve.assert_called_once_with("blep;auth_hash;bobs", 22, 23, 123123.56, 3.56)

    @pytest.mark.asyncio
    async def test_update_rate_limits_if_unknown_bucket_hash_reroutes_route(self, bucket_manager):
        mock_route_hash = 123123123
        route = mock.Mock()
        route.route = mock.Mock(__hash__=lambda _: mock_route_hash)
        route.create_real_bucket_hash = mock.Mock(wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs")
        bucket_manager._route_hash_to_bucket_hash[mock_route_hash] = "123"
        bucket = mock.Mock()
        bucket_manager._real_hashes_to_buckets["UNKNOWN;auth_hash;bobs"] = bucket

        with (
            mock.patch.object(
                buckets, "_create_authentication_hash", return_value="auth_hash"
            ) as create_authentication_hash,
            mock.patch.object(
                buckets, "_create_unknown_hash", return_value="UNKNOWN;auth_hash;bobs"
            ) as create_unknown_hash,
        ):
            bucket_manager.update_rate_limits(route, "auth", "blep", 22, 23, 123123.53, 3.56)

        assert bucket_manager._route_hash_to_bucket_hash[mock_route_hash] == "blep"
        assert bucket_manager._real_hashes_to_buckets["blep;auth_hash;bobs"] is bucket
        bucket.resolve.assert_called_once_with("blep;auth_hash;bobs", 22, 23, 123123.53, 3.56)
        bucket.update_rate_limit.assert_not_called()
        create_unknown_hash.assert_called_once_with(route, "auth_hash")
        create_authentication_hash.assert_called_once_with("auth")

    @pytest.mark.asyncio
    async def test_update_rate_limits_if_right_bucket_hash_does_nothing_to_hash(self, bucket_manager):
        route = mock.Mock()
        route.create_real_bucket_hash = mock.Mock(wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs")
        bucket_manager._route_hash_to_bucket_hash[route.route] = "123"
        bucket = mock.Mock(reset_at=time.time() + 999999999999999999999999999)
        bucket_manager._real_hashes_to_buckets["123;auth_hash;bobs"] = bucket

        with mock.patch.object(buckets, "_create_authentication_hash", return_value="auth_hash"):
            bucket_manager.update_rate_limits(route, "auth", "123", 22, 23, 123123.53, 7.65)

        assert bucket_manager._route_hash_to_bucket_hash[route.route] == "123"
        assert bucket_manager._real_hashes_to_buckets["123;auth_hash;bobs"] is bucket
        bucket.update_rate_limit.assert_called_once_with(22, 23, 123123.53, 7.65)

    @pytest.mark.asyncio
    async def test_update_rate_limits_updates_params(self, bucket_manager):
        route = mock.Mock()
        route.create_real_bucket_hash = mock.Mock(wraps=lambda initial_hash, auth: initial_hash + ";" + auth + ";bobs")
        bucket_manager._route_hash_to_bucket_hash[route.route] = "123"
        bucket = mock.Mock(reset_at=time.time() + 999999999999999999999999999)
        bucket_manager._real_hashes_to_buckets["123;auth_hash;bobs"] = bucket

        with mock.patch.object(buckets, "_create_authentication_hash", return_value="auth_hash"):
            bucket_manager.update_rate_limits(route, "auth", "123", 22, 23, 123123123.53, 5.32)

        bucket.update_rate_limit.assert_called_once_with(22, 23, 123123123.53, 5.32)

    @pytest.mark.parametrize(("gc_task", "is_alive"), [(None, False), ("some", True)])
    def test_is_alive(self, bucket_manager, gc_task, is_alive):
        bucket_manager._gc_task = gc_task
        assert bucket_manager.is_alive is is_alive
