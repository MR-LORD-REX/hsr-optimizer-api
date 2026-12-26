import asyncio
import sys
from pathlib import Path

import pytest

from api.settings import Settings
from api.worker_pool import ThreadWorkerPool, WorkerError, WorkerPool


def settings(**options):
    return Settings(command=(sys.executable, "-u", str(Path(__file__).with_name("fake_worker.py"))), startup_seconds=5, **options)


@pytest.mark.asyncio
async def test_persistent_worker_reuses_process_after_safe_input_rejection():
    pool = WorkerPool(settings())
    await pool.start()
    process_id = next(iter(pool.workers)).process.pid
    try:
        assert await pool.execute("echo", {"n": 1}) == {"n": 1}
        with pytest.raises(WorkerError) as error:
            await pool.execute("reject", {})
        assert error.value.status == 422
        assert await pool.execute("echo", {"n": 2}) == {"n": 2}
        assert next(iter(pool.workers)).process.pid == process_id
    finally:
        await pool.close()
    assert not pool.ready


@pytest.mark.asyncio
async def test_deadline_kills_stuck_process_and_replaces_worker():
    pool = WorkerPool(settings(deadline_seconds=1))
    await pool.start()
    original = next(iter(pool.workers)).process
    try:
        with pytest.raises(WorkerError) as error:
            await pool.execute("slow", {})
        assert error.value.status == 504
        for _ in range(100):
            if pool.available.qsize() and original.returncode is not None:
                break
            await asyncio.sleep(0.02)
        assert original.returncode is not None
        assert await pool.execute("echo", {"alive": True}) == {"alive": True}
        assert next(iter(pool.workers)).process.pid != original.pid
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_admission_is_bounded_and_cancellation_does_not_reuse_dirty_pipe():
    pool = WorkerPool(settings(max_pending=1))
    await pool.start()
    first = asyncio.create_task(pool.execute("slow", {}))
    await asyncio.sleep(0.05)
    second = asyncio.create_task(pool.execute("echo", {"queued": True}))
    await asyncio.sleep(0.01)
    try:
        with pytest.raises(WorkerError) as error:
            await pool.execute("echo", {})
        assert error.value.code == "OVERLOADED"
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        assert await second == {"queued": True}
    finally:
        first.cancel()
        second.cancel()
        await asyncio.gather(first, second, return_exceptions=True)
        await pool.close()


@pytest.mark.asyncio
async def test_invalid_protocol_never_returns_unvalidated_payload():
    pool = WorkerPool(settings())
    await pool.start()
    try:
        with pytest.raises(WorkerError) as error:
            await pool.execute("invalid", {})
        assert error.value.code == "WORKER_FAILURE"
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_thread_bridge_propagates_cancellation_and_closes_processes():
    pool = ThreadWorkerPool(settings())
    await pool.start()
    initial = pool.workers[0].process
    job = asyncio.create_task(pool.execute("slow", {}))
    await asyncio.sleep(0.05)
    job.cancel()
    await asyncio.gather(job, return_exceptions=True)
    try:
        for _ in range(100):
            if initial.returncode is not None and pool.core.available.qsize():
                break
            await asyncio.sleep(0.02)
        assert initial.returncode is not None
        assert await pool.execute("echo", {"healthy": True}) == {"healthy": True}
    finally:
        await pool.close()
    assert not pool.thread.is_alive()
    assert pool.loop.is_closed()


@pytest.mark.asyncio
async def test_worker_gets_windows_systemroot_without_api_credentials(monkeypatch):
    monkeypatch.setenv("SYSTEMROOT", "test-windows-root")
    monkeypatch.setenv("HSR_API_KEY", "test-only")
    captured = {}

    async def capture_launch(*args, **kwargs):
        captured.update(kwargs["env"])
        raise OSError("No process needed for this check.")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", capture_launch)
    with pytest.raises(OSError):
        await WorkerPool(settings())._spawn()
    assert captured["SYSTEMROOT"] == "test-windows-root"
    assert "HSR_API_KEY" not in captured
