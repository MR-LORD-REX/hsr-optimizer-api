"""Asynchronous HTTP interface to the HSR Optimizer API."""

from __future__ import annotations

import asyncio
import warnings
from collections.abc import Sequence
from types import TracebackType
from typing import Any, Literal, Self, TypeVar

import hoyo
import httpx
from hoyo.games.hsr.models.character import Relic
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel, ValidationError

from .builds import CharacterInput, _kit_id, benchmark_payload, build_request
from .errors import (
    HoyoVersionWarning,
    InvalidResponseError,
    NotEligibleError,
    TransportError,
    api_error,
)
from .models import (
    BenchmarkRequest,
    BenchmarkResponse,
    CapabilitiesResponse,
    CharacterCatalogResponse,
    ConfiguredTeammate,
    CustomMain,
    DefaultTeamResponse,
    ElementsResponse,
    HealthResponse,
    LightConeCatalogResponse,
    PathsResponse,
    ScoringMode,
    SetsResponse,
    StatsResponse,
)
from .models.benchmark.eligibility import build_eligibility_issue
from .version import __version__

DEFAULT_BASE_URL = "https://hsr-optimizer-api.onrender.com"
_Response = TypeVar("_Response", bound=BaseModel)


def _version_matches(installed: str, supported: str) -> bool:
    try:
        return Version(installed) == Version(supported)
    except InvalidVersion:
        return installed == supported


class Client:
    """Reuse one client for a sequence of benchmarks and catalog lookups."""

    sdk_version = __version__

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        *,
        api_key: str | None = None,
        timeout: float | httpx.Timeout = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Use a host root or a deployment prefix, excluding /api and /docs."""
        url = httpx.URL(base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or url.query
            or url.fragment
            or url.userinfo
        ):
            raise ValueError(
                "base_url must be an HTTP(S) URL without credentials, query, or fragment."
            )
        headers = {"User-Agent": f"hsr-opt/{self.sdk_version}", "Accept": "application/json"}
        if api_key is not None:
            headers["X-API-Key"] = api_key
        self._http = httpx.AsyncClient(
            base_url=url, headers=headers, timeout=timeout, transport=transport
        )
        self._capabilities: CapabilitiesResponse | None = None
        self._capabilities_lock = asyncio.Lock()
        self._warned_version: str | None = None

    @property
    def base_url(self) -> str:
        return str(self._http.base_url).rstrip("/")

    @property
    def hoyo_py_version(self) -> str:
        """Version of the hoyo-py model classes loaded in this process."""
        return hoyo.__version__

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the connection pool when not using an async context manager."""
        await self._http.aclose()

    async def _request(
        self,
        path: str,
        model: type[_Response],
        *,
        params: dict[str, str | bool] | None = None,
        body: dict[str, Any] | None = None,
        capabilities: CapabilitiesResponse | None = None,
    ) -> _Response:
        method = "GET" if body is None else "POST"
        try:
            response = await self._http.request(method, path, params=params, json=body)
        except httpx.RequestError as exc:
            raise TransportError(f"{method} {path} failed ({type(exc).__name__}).") from exc

        if not response.is_success:
            if path == "/health/ready" and response.status_code == 503:
                try:
                    health = model.model_validate_json(response.content)
                except ValidationError:
                    pass
                else:
                    if isinstance(health, HealthResponse) and health.status == "unavailable":
                        return health
            raise api_error(response, capabilities, self.hoyo_py_version)

        try:
            data = response.json()
            if model is CapabilitiesResponse and isinstance(data, dict):
                # The original public 1.0.0 server predates version discovery.
                # Never infer a private host's model version from our installation.
                legacy = self.base_url == DEFAULT_BASE_URL and "apiVersion" not in data
                data.setdefault("apiVersion", "1.0.0" if legacy else "unknown")
                data.setdefault("supportedHoyoPyVersion", "0.1.0b2" if legacy else "unknown")
            return model.model_validate(data)
        except ValueError as exc:
            location = ""
            if isinstance(exc, ValidationError):
                field = exc.errors(include_input=False)[0]["loc"]
                if field:
                    location = " at " + ".".join(map(str, field))
            raise InvalidResponseError(
                f"{method} {path} returned an invalid {model.__name__}{location}."
            ) from None

    async def get_capabilities(self, *, refresh: bool = False) -> CapabilitiesResponse:
        """Get API, model, and engine versions, cached per client until refreshed."""
        async with self._capabilities_lock:
            if self._capabilities is None or refresh:
                self._capabilities = await self._request("/api/capabilities", CapabilitiesResponse)
            return self._capabilities.model_copy(deep=True)

    async def benchmark(
        self,
        character: CharacterInput | BenchmarkRequest,
        team: Sequence[ConfiguredTeammate] | None = None,
        relics: Sequence[Relic] | None = None,
        custom_main: CustomMain | None = None,
        *,
        scoring_mode: ScoringMode = "auto",
        engine_character_id: str | int | None = None,
    ) -> BenchmarkResponse:
        """Score a fetched build or a prepared BenchmarkRequest using Fribbels.

        Pass exactly three teammates for a configured team, six relics for a
        replacement build, or a CustomMain to change eidolon and light cone.
        Ineligible builds raise NotEligibleError before any HTTP request.
        """
        if isinstance(character, BenchmarkRequest):
            if (
                any(x is not None for x in (team, relics, custom_main, engine_character_id))
                or scoring_mode != "auto"
            ):
                raise ValueError(
                    "Pass either a prepared BenchmarkRequest or a character with options."
                )
            request = character
        else:
            request = build_request(
                character,
                team=team,
                relics=relics,
                custom_main=custom_main,
                scoring_mode=scoring_mode,
                engine_character_id=engine_character_id,
            )

        issue = build_eligibility_issue(request.mainCharacter.character)
        if issue is not None:
            raise NotEligibleError(issue)

        capabilities = await self.get_capabilities()
        supported = capabilities.supportedHoyoPyVersion
        if (
            supported != "unknown"
            and self._warned_version != supported
            and not _version_matches(self.hoyo_py_version, supported)
        ):
            warnings.warn(
                f"Installed hoyo-py {self.hoyo_py_version} differs from the version supported "
                f"by API {capabilities.apiVersion} (hoyo-py {supported}). "
                "Continuing because the character models may still be compatible.",
                HoyoVersionWarning,
                stacklevel=2,
            )
            self._warned_version = supported

        return await self._request(
            "/api/benchmark",
            BenchmarkResponse,
            params={"team": request.team is not None, "customMain": request.customMain is not None},
            body=benchmark_payload(request),
            capabilities=capabilities,
        )

    async def get_default_team(
        self, character_id: str | int | CharacterInput, *, scoring_mode: ScoringMode = "auto"
    ) -> DefaultTeamResponse:
        """Look up the preset for a character, fetch result, or exact engine ID."""
        return await self._request(
            "/api/getDefaultTeam",
            DefaultTeamResponse,
            params={"charId": _kit_id(character_id), "scoringMode": scoring_mode},
        )

    async def get_available_characters(
        self, *, include_beta: bool = True
    ) -> CharacterCatalogResponse:
        """List exact character kit IDs and their supported scoring modes."""
        return await self._request(
            "/api/availableCharacters",
            CharacterCatalogResponse,
            params={"includeBeta": include_beta},
        )

    async def get_available_lightcones(
        self, *, include_beta: bool = True
    ) -> LightConeCatalogResponse:
        """List light cones with their path, rarity, and release status."""
        return await self._request(
            "/api/availableLightcones",
            LightConeCatalogResponse,
            params={"includeBeta": include_beta},
        )

    async def get_available_paths(self) -> PathsResponse:
        """List paths for matching characters and light cones."""
        return await self._request("/api/availablePaths", PathsResponse)

    async def get_available_elements(self) -> ElementsResponse:
        """List elemental types and icons."""
        return await self._request("/api/availableElements", ElementsResponse)

    async def get_available_sets(
        self, category: Literal["all", "relic", "ornament"] = "all"
    ) -> SetsResponse:
        """List equipment set IDs and the teammate effects they support."""
        return await self._request(
            "/api/availableSets", SetsResponse, params={"category": category}
        )

    async def get_available_stats(self) -> StatsResponse:
        """List combat stat keys, display names, icons, and units."""
        return await self._request("/api/availableStats", StatsResponse)

    async def get_liveness(self) -> HealthResponse:
        """Check whether the HTTP service is running."""
        return await self._request("/health/live", HealthResponse)

    async def get_readiness(self) -> HealthResponse:
        """Return worker readiness, including the modeled HTTP 503 unavailable state."""
        return await self._request("/health/ready", HealthResponse)
