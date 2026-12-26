"""FastAPI is the public server; CPU calculations run in persistent Node children."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import ValidationError

from models.benchmark.request import BenchmarkRequest, HOYO_PY_VERSION
from models.benchmark.response import BenchmarkResponse
from models.available_characters import CharacterCatalogResponse
from models.available_lightcones import LightConeCatalogResponse
from models.available_paths import PathsResponse
from models.available_elements import ElementsResponse
from models.available_sets import SetsResponse
from models.available_stats import StatsResponse
from models.default_team import DefaultTeamResponse
from models.capabilities import CapabilitiesResponse
from models.health import HealthResponse
from models.errors import ErrorResponse
from models.common import ScoringMode
from . import __version__
from .validation import ContractError, validate_query, validate_request
from .cache import ResultCache
from .settings import Settings
from .worker_pool import WorkerError, make_worker_pool

LOG = logging.getLogger(__name__)
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


class BodyLimitMiddleware:
    """Bound both Content-Length and streamed request bodies before JSON parsing."""
    def __init__(self, app, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > self.limit:
                response = JSONResponse({"detail": {"code": "BODY_TOO_LARGE", "message": "Request body exceeds the configured limit."}}, status_code=413)
                return await response(scope, receive, send)
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)


def query_guard(allowed: set[str]):
    def dependency(request: Request):
        validate_query(dict(request.query_params), allowed)
        if len(request.query_params.multi_items()) != len(set(request.query_params.keys())):
            raise ContractError("DUPLICATE_QUERY_PARAMETER", "query", "Query parameters may appear only once.")
    return dependency


async def run_benchmark(request: Request, payload: dict):
    async def watch_disconnect():
        while not await request.is_disconnected():
            await asyncio.sleep(0.1)

    job = asyncio.create_task(request.app.state.pool.execute("benchmark", payload))
    disconnected = asyncio.create_task(watch_disconnect())
    try:
        done, _ = await asyncio.wait({job, disconnected}, return_when=asyncio.FIRST_COMPLETED)
        if job in done:
            return await job
        raise WorkerError("CLIENT_DISCONNECTED", "The client disconnected before calculation completed.", 499)
    finally:
        for task in (job, disconnected):
            if not task.done():
                task.cancel()
        await asyncio.gather(job, disconnected, return_exceptions=True)


def create_app(settings: Settings | None = None, pool_factory=make_worker_pool) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(application):
        application.state.pool = pool_factory(settings)
        application.state.cache = ResultCache(settings.cache_entries, settings.cache_seconds)
        await application.state.pool.start()
        try:
            yield
        finally:
            await application.state.pool.close()

    errors = {status: {"model": ErrorResponse} for status in (401, 413, 422, 500, 503, 504)}
    application = FastAPI(title="HSR Optimizer API", version=__version__, lifespan=lifespan, responses=errors,
        description="Benchmark an independently fetched hoyo-py build using Fribbels. Teammates use preset buffs and selected sets. Character and light-cone levels and traces follow Fribbels max-level normalization.")
    application.add_middleware(BodyLimitMiddleware, limit=settings.max_body_bytes)
    if settings.cors_origins:
        application.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-API-Key"], expose_headers=["X-Request-ID"])

    def authorize(request: Request, api_key: str | None = Depends(API_KEY_HEADER)):
        if settings.api_key and not hmac.compare_digest(api_key or "", settings.api_key):
            raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "A valid API key is required."})

    @application.exception_handler(ContractError)
    async def contract_error(request, error):
        return JSONResponse(status_code=422, content={"detail": {"code": error.code, "path": error.path, "message": str(error)}})

    @application.exception_handler(WorkerError)
    async def worker_error(request, error):
        return JSONResponse(status_code=error.status, content={"detail": {"code": error.code, "message": error.message}},
            headers={"Retry-After": "2"} if error.status == 503 else None)

    @application.exception_handler(RequestValidationError)
    @application.exception_handler(ValidationError)
    async def invalid_request(request, error):
        # Pydantic's default error body includes the caller's supplied values.
        return JSONResponse(status_code=422, content={"detail": [{"code": row["type"], "path": ".".join(map(str, row["loc"])),
            "message": "Input does not match the API contract."} for row in error.errors()[:20]]})

    @application.exception_handler(ResponseValidationError)
    async def invalid_response(request, error):
        LOG.error("Worker response failed public schema validation.")
        return JSONResponse(status_code=500, content={"detail": {"code": "INVALID_WORKER_RESPONSE", "message": "Calculation response did not match the API contract."}})

    @application.exception_handler(Exception)
    async def unexpected_error(request, error):
        LOG.error("Unexpected HTTP processing failure: %s", type(error).__name__)
        return JSONResponse(status_code=500, content={"detail": {"code": "INTERNAL_ERROR", "message": "Request could not be completed."}})

    @application.post("/api/benchmark", response_model=BenchmarkResponse, tags=["benchmark"],
        dependencies=[Depends(authorize), Depends(query_guard({"team", "customMain"}))])
    async def benchmark(body: BenchmarkRequest, request: Request, team: bool = Query(False), customMain: bool = Query(False)):
        """A full mainCharacter snapshot is always required. customMain=true requires body.customMain overrides; team=true requires three configured teammates with explicit set selections."""
        validated = validate_request(body.model_dump(mode="json"), team=team, custom_main=customMain)
        payload = validated.model_dump(mode="json", exclude_none=True)
        # No account identity enters Node, logs, hashes, or cached calculation responses.
        source = payload["mainCharacter"]
        payload["mainCharacter"] = {"meta": {key: source["meta"][key] for key in ("provider", "language", "schema_version") if key in source["meta"]}, "character": source["character"]}
        # Set None is a meaningful explicit selection and must survive JSON projection.
        if validated.team is not None:
            payload["team"] = [member.model_dump(mode="json") for member in validated.team]
        if validated.customMain is not None:
            payload["customMain"] = validated.customMain.model_dump(mode="json")
        versions = request.app.state.pool.capabilities
        key = hashlib.sha256(json.dumps({"body": payload, "versions": versions}, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        request_id = uuid.uuid4().hex
        result = request.app.state.cache.get(key)
        if result is None:
            result = await run_benchmark(request, {"body": payload, "requestId": request_id})
            # Only a validated compact result can be cached.
            try:
                BenchmarkResponse.model_validate(result)
            except ValidationError as error:
                raise WorkerError("INVALID_WORKER_RESPONSE", "Calculation response did not match the API contract.", 500) from error
            request.app.state.cache.put(key, result)
        result["requestId"] = request_id
        return JSONResponse(content=BenchmarkResponse.model_validate(result).model_dump(mode="json"), headers={"X-Request-ID": request_id})

    async def invoke(request: Request, operation: str, payload: dict | None = None):
        return await request.app.state.pool.execute(operation, payload or {})


    @application.get("/api/getDefaultTeam", response_model=DefaultTeamResponse, responses={404: {"model": ErrorResponse}}, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard({"charId", "scoringMode"}))])
    async def default_team(request: Request, charId: str = Query(min_length=1, max_length=64), scoringMode: ScoringMode = "auto"):
        return await invoke(request, "getDefaultTeam", {"charId": charId, "scoringMode": scoringMode})

    @application.get("/api/availableCharacters", response_model=CharacterCatalogResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard({"includeBeta"}))])
    async def characters(request: Request, includeBeta: bool = True):
        return await invoke(request, "availableCharacters", {"includeBeta": includeBeta})

    @application.get("/api/availableLightcones", response_model=LightConeCatalogResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard({"includeBeta"}))])
    async def lightcones(request: Request, includeBeta: bool = True):
        return await invoke(request, "availableLightcones", {"includeBeta": includeBeta})

    @application.get("/api/availablePaths", response_model=PathsResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard(set()))])
    async def paths(request: Request):
        return await invoke(request, "availablePaths")

    @application.get("/api/availableElements", response_model=ElementsResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard(set()))])
    async def elements(request: Request):
        return await invoke(request, "availableElements")

    @application.get("/api/availableSets", response_model=SetsResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard({"category"}))])
    async def sets(request: Request, category: Literal["all", "relic", "ornament"] = "all"):
        return await invoke(request, "availableSets", {"category": category})

    @application.get("/api/availableStats", response_model=StatsResponse, tags=["catalog"], dependencies=[Depends(authorize), Depends(query_guard(set()))])
    async def stats(request: Request):
        return await invoke(request, "availableStats")

    @application.get("/api/capabilities", response_model=CapabilitiesResponse, tags=["metadata"], dependencies=[Depends(authorize), Depends(query_guard(set()))])
    async def capabilities(request: Request):
        return {
            **request.app.state.pool.capabilities,
            "apiVersion": request.app.version,
            "supportedHoyoPyVersion": HOYO_PY_VERSION,
        }

    @application.get("/health/live", response_model=HealthResponse, tags=["health"], dependencies=[Depends(query_guard(set()))])
    async def live():
        return {"status": "live", "readyWorkers": None}

    @application.get("/health/ready", response_model=HealthResponse, responses={503: {"model": HealthResponse}}, tags=["health"], dependencies=[Depends(query_guard(set()))])
    async def ready(request: Request):
        ready = request.app.state.pool.ready
        workers = getattr(request.app.state.pool, "workers", ())
        count = sum(w.process.returncode is None for w in workers)
        return JSONResponse({"status": "ready" if ready else "unavailable", "readyWorkers": count}, status_code=200 if ready else 503)

    @application.head("/", include_in_schema=False)
    async def root_head():
        return {"status": "ok"}

    return application


app = create_app()
