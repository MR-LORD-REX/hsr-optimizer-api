"""Bounded asynchronous RPC pool with hard cancellation and process replacement."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from .settings import SRC, Settings

LOG = logging.getLogger(__name__)


class WorkerError(Exception):
    def __init__(self, code: str, message: str, status: int = 503):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


@dataclass(eq=False)
class Worker:
    process: asyncio.subprocess.Process
    stderr_task: asyncio.Task

    async def rpc(self, operation: str, payload: dict) -> Any:
        if self.process.returncode is not None:
            raise WorkerError("WORKER_EXITED", "Calculation worker exited.")
        identifier = uuid.uuid4().hex
        message = json.dumps({"id": identifier, "operation": operation, "payload": payload}, allow_nan=False, separators=(",", ":"))
        self.process.stdin.write(message.encode() + b"\n")
        await self.process.stdin.drain()
        line = await self.process.stdout.readline()
        if not line:
            raise WorkerError("WORKER_EXITED", "Calculation worker exited.")
        result = json.loads(line)
        if result.get("id") != identifier or not isinstance(result.get("ok"), bool):
            raise WorkerError("WORKER_PROTOCOL", "Calculation worker returned an invalid response.")
        if not result["ok"]:
            error = result.get("error", {})
            status = error.get("status", 422)
            if status not in {404, 422, 503, 504}:
                status = 500
            raise WorkerError(error.get("code", "CALCULATION_FAILED"), error.get("message", "Calculation failed."), status)
        return result["result"]

    async def stop(self):
        if self.process.returncode is None:
            self.process.kill()
        await self.process.wait()
        self.stderr_task.cancel()
        await asyncio.gather(self.stderr_task, return_exceptions=True)


class WorkerPool:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.available: asyncio.Queue[Worker] = asyncio.Queue()
        self.workers: set[Worker] = set()
        self.restarts: set[asyncio.Task] = set()
        self.pending = 0
        self.closing = False
        self.capabilities: dict = {}

    @property
    def ready(self) -> bool:
        return not self.closing and bool(self.workers) and any(w.process.returncode is None for w in self.workers)

    async def _stderr(self, stream):
        # Fribbels and third-party libraries may log; never forward payloads or raw exceptions.
        while await stream.readline():
            pass

    async def _spawn(self) -> Worker:
        # Worker has no use for API keys, HoYoLAB cookies or the caller's environment secrets.
        # Python uppercases Windows environment keys. Node 26 needs SYSTEMROOT at startup.
        allowed = {"PATH", "Path", "SystemRoot", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE", "HSR_ASSET_BASE_URL", "HSR_ENGINE_REVISION"}
        environment = {key: value for key, value in os.environ.items() if key in allowed}
        process = await asyncio.create_subprocess_exec(*self.settings.command, cwd=SRC.parent, env=environment,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=8388608)
        worker = Worker(process, asyncio.create_task(self._stderr(process.stderr)))
        try:
            async with asyncio.timeout(self.settings.startup_seconds):
                capabilities = await worker.rpc("capabilities", {})
            if not capabilities.get("engineRevision") or not capabilities.get("dataVersion"):
                raise WorkerError("WORKER_PROTOCOL", "Worker metadata is incomplete.")
            if self.capabilities and capabilities != self.capabilities:
                raise WorkerError("WORKER_VERSION_MISMATCH", "Worker versions are inconsistent.")
            self.capabilities = capabilities
        except BaseException:
            await worker.stop()
            raise
        if self.closing:
            await worker.stop()
            raise WorkerError("SHUTTING_DOWN", "Service is shutting down.")
        self.workers.add(worker)
        self.available.put_nowait(worker)
        return worker

    async def start(self):
        outcomes = await asyncio.gather(*(self._spawn() for _ in range(self.settings.worker_count)), return_exceptions=True)
        if any(isinstance(value, BaseException) for value in outcomes):
            await self.close()
            LOG.error("Worker startup failed: %s", ", ".join(type(value).__name__ for value in outcomes if isinstance(value, BaseException)))
            raise WorkerError("WORKER_STARTUP_FAILED", "Calculation worker could not be initialized.")

    async def _replace(self, worker: Worker):
        self.workers.discard(worker)
        await worker.stop()
        while not self.closing:
            try:
                await self._spawn()
                return
            except Exception:
                LOG.warning("Calculation worker restart failed; retrying.")
                await asyncio.sleep(2)

    def _restart(self, worker: Worker):
        if self.closing:
            return
        task = asyncio.create_task(self._replace(worker))
        self.restarts.add(task)
        task.add_done_callback(self.restarts.discard)

    async def execute(self, operation: str, payload: dict) -> Any:
        if not self.ready:
            raise WorkerError("NOT_READY", "Calculation workers are unavailable.")
        if self.pending >= self.settings.max_pending + self.settings.worker_count:
            raise WorkerError("OVERLOADED", "Calculation queue is full.")
        self.pending += 1
        worker = None
        reusable = True
        try:
            async with asyncio.timeout(self.settings.deadline_seconds):
                worker = await self.available.get()
                return await worker.rpc(operation, payload)
        except TimeoutError as error:
            reusable = False
            raise WorkerError("CALCULATION_TIMEOUT", "Calculation deadline exceeded.", 504) from error
        except asyncio.CancelledError:
            reusable = False
            raise
        except WorkerError as error:
            reusable = error.status in {404, 422}
            raise
        except Exception as error:
            reusable = False
            raise WorkerError("WORKER_FAILURE", "Calculation worker failed.") from error
        finally:
            self.pending -= 1
            if worker is not None:
                if reusable and not self.closing and worker.process.returncode is None:
                    self.available.put_nowait(worker)
                else:
                    self._restart(worker)

    async def close(self):
        self.closing = True
        for task in tuple(self.restarts):
            task.cancel()
        await asyncio.gather(*tuple(self.restarts), return_exceptions=True)
        await asyncio.gather(*(worker.stop() for worker in tuple(self.workers)), return_exceptions=True)
        self.workers.clear()


class ThreadWorkerPool:
    """Windows Selector HTTP loops delegate subprocess I/O to a Proactor thread.

    Uvicorn uses Selector for shared listening sockets on Windows; Proactor cannot
    attach those sockets in several processes. Each HTTP process owns this bridge
    and a private subprocess-capable loop. CPU work still runs in isolated Node.
    """
    def __init__(self, settings: Settings):
        self.loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        self.core = WorkerPool(settings)
        self.thread = threading.Thread(target=self._run, name="hsr-subprocess-io", daemon=True)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            tasks = tuple(asyncio.all_tasks(self.loop))
            for task in tasks:
                task.cancel()
            if tasks:
                self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.run_until_complete(self.loop.shutdown_default_executor())
            self.loop.close()

    async def _call(self, coroutine):
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coroutine, self.loop))

    @property
    def ready(self):
        workers = tuple(self.core.workers)
        return not self.core.closing and any(worker.process.returncode is None for worker in workers)

    @property
    def workers(self):
        return tuple(self.core.workers)

    @property
    def capabilities(self):
        return self.core.capabilities

    async def start(self):
        self.thread.start()
        try:
            await self._call(self.core.start())
        except BaseException:
            self.loop.call_soon_threadsafe(self.loop.stop)
            await asyncio.to_thread(self.thread.join)
            raise

    async def execute(self, operation: str, payload: dict):
        return await self._call(self.core.execute(operation, payload))

    async def close(self):
        if not self.thread.is_alive():
            return
        try:
            await self._call(self.core.close())
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            await asyncio.to_thread(self.thread.join)


def make_worker_pool(settings: Settings):
    if sys.platform == "win32" and not isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop):
        return ThreadWorkerPool(settings)
    return WorkerPool(settings)
