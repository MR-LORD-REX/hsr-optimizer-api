# SDK methods and API paths

## Client

```python
from hsr_opt import Client

client = Client(
    base_url="https://hsr-optimizer-api.onrender.com",
    api_key=None,
    timeout=120.0,
)
```

Prefer `async with Client() as client:` for automatic cleanup. For a long-lived client call `await client.aclose()` on shutdown. HTTPX accepts a timeout in seconds or an `httpx.Timeout`. The optional `transport` accepts an `httpx.AsyncBaseTransport` for applications that need custom transport or offline tests.

## Route map

Await each method. The SDK preserves the API's JSON field names on its Pydantic [response models](output-models.md). Query parameter names and booleans are converted automatically.

| SDK method | HTTP route | Query parameters | Response model |
| --- | --- | --- | --- |
| `benchmark(character, ...)` | `POST /api/benchmark` | `team`, `customMain` from the body | `BenchmarkResponse` |
| `get_default_team(character_id, scoring_mode="auto")` | `GET /api/getDefaultTeam` | `charId`, `scoringMode` | `DefaultTeamResponse` |
| `get_available_characters(include_beta=True)` | `GET /api/availableCharacters` | `includeBeta` | `CharacterCatalogResponse` |
| `get_available_lightcones(include_beta=True)` | `GET /api/availableLightcones` | `includeBeta` | `LightConeCatalogResponse` |
| `get_available_paths()` | `GET /api/availablePaths` | — | `PathsResponse` |
| `get_available_elements()` | `GET /api/availableElements` | — | `ElementsResponse` |
| `get_available_sets(category="all")` | `GET /api/availableSets` | `category` | `SetsResponse` |
| `get_available_stats()` | `GET /api/availableStats` | — | `StatsResponse` |
| `get_capabilities(refresh=False)` | `GET /api/capabilities` | — | `CapabilitiesResponse` |
| `get_liveness()` | `GET /health/live` | — | `HealthResponse` |
| `get_readiness()` | `GET /health/ready` | — | `HealthResponse` |

`get_available_sets()` accepts `"all"`, `"relic"` and `"ornament"`. Pass a fetched character directly to `get_default_team()` to use its active kit, or supply a numeric ID or exact variant string from `get_available_characters()`. The client caches capabilities. The local `refresh=True` flag forces a new GET.

## Benchmark

```python
from hsr_opt import BenchmarkResponse, CharacterInput, Client


async def run(client: Client, character: CharacterInput) -> BenchmarkResponse:
    return await client.benchmark(
        character,
        team=None,
        relics=None,
        custom_main=None,
        scoring_mode="auto",
        engine_character_id=None,
    )
```

| Argument | Accepted input | Effect |
| --- | --- | --- |
| `character` | A detailed hoyo-py character, single-character fetch result, `FetchCharacterEnvelope` or `BenchmarkRequest` | Supplies the build. A prepared request must be passed on its own. |
| `team` | Three `ConfiguredTeammate` objects or `None` | Use a configured team or the default preset. |
| `relics` | Six hoyo-py `Relic` objects or `None` | Substitute equipment on a copy or use the equipped pieces. |
| `custom_main` | `CustomMain` or `None` | Override eidolon, light cone and superimposition together. |
| `scoring_mode` | `"auto"`, `"dps"`, `"buffer"`, `"heal"`, `"shield"` | Select a supported simulation. |
| `engine_character_id` | Exact character kit ID as a string or integer, or `None` | Disambiguate a variant for the same base character. |

You can also pass the first four arguments as `await client.benchmark(character, team, relics, custom_main)`. The scoring mode and engine ID are keyword-only.

The SDK checks the final build locally and raises `NotEligibleError` before making any HTTP request if the build fails. The first eligible call requests capabilities for the [version comparison](../guides/versions-and-errors.md). The SDK sends `team=true` if a team is supplied and `customMain=true` if main overrides are supplied.

## Local operations

`build_request(character, ...)` accepts the same options and returns a [BenchmarkRequest](request-models.md) without contacting the server. `client.base_url`, `client.sdk_version` and `client.hoyo_py_version` are local properties. The [live OpenAPI document](https://hsr-optimizer-api.onrender.com/openapi.json) describes the deployed HTTP interface.
