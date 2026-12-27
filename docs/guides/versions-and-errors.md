# Versions and errors

## Inspect versions

```python
from hsr_opt import Client, __version__


async def show_versions(client: Client) -> None:
    caps = await client.get_capabilities()
    print("Python SDK", __version__)
    print("HTTP API", caps.apiVersion)
    print("Installed hoyo-py", client.hoyo_py_version)
    print("API model version", caps.supportedHoyoPyVersion)
    print("Provider schemas", caps.sourceSchemas)
    print("Fribbels", caps.engineRevision, caps.dataVersion)
```

| Value | Meaning |
| --- | --- |
| `hsr_opt.__version__` or `client.sdk_version` | Installed Python SDK release. The client sends it in `User-Agent`. |
| `apiVersion` | Server release, also available as `info.version` in OpenAPI. |
| `supportedHoyoPyVersion` | Exact hoyo-py release loaded by the server for character validation. |
| `schemaVersion` | Version of the optimizer request or response structure. |
| `sourceSchemas` | Accepted integer `meta.schema_version` values by provider. |
| `engineRevision`, `dataVersion`, `assumptionsVersion` | Fribbels revision, game data and simulation policy used for the result. |

## What happens before a benchmark

1. The SDK checks the build after applying any replacement relics. It requires one five-star +15 relic per slot, valid character and light cone level bounds, valid relic stat counts, and finite stat values. A failure raises `NotEligibleError` before any network request.
2. The first eligible benchmark gets `/api/capabilities`. Concurrent calls on one client share the lookup. Catalog calls work independently.
3. The SDK compares the installed and server-side hoyo-py releases using Python version rules. A difference emits `HoyoVersionWarning` and the SDK still sends the build. Compatible changes can succeed.
4. If the server rejects the character structure or its source schema, `ModelMismatchError` shows the installed and supported hoyo-py versions, the API and SDK releases, and the API's validation details. A matching release can still produce an invalid build.
5. The server checks rules that depend on the deployed engine, including supported kits, scoring modes, and light cone paths. These rejections produce an `APIError` with the server's own code. Authentication and service failures also retain their HTTP status.

Use `await client.get_capabilities(refresh=True)` to update cached versions after a server deploy. A fresh client also starts with an empty cache.

!!! note "Older deployments"
    The original hosted API 1.0.0 omitted both version fields. For that public URL the SDK uses its known 1.0.0 and hoyo-py 0.1.0b2 contract when the fields are absent. A custom host that omits a version reports `"unknown"`. The SDK skips the comparison when the supported release is unknown. API 1.1.0 and later advertise the loaded version in capabilities and on the OpenAPI `FetchCharacterEnvelope` schema as `x-hoyo-py-version`.

## Handle a rejection

```python
from hsr_opt import (
    APIError, CharacterInput, Client, InvalidResponseError,
    ModelMismatchError, NotEligibleError, TransportError,
)


async def diagnose(client: Client, character: CharacterInput) -> None:
    try:
        result = await client.benchmark(character)
    except NotEligibleError as error:
        print(error.code, error.path, error.details[0].message)
    except ModelMismatchError as error:
        print(error.hoyo_py_version, error.supported_hoyo_py_version)
        for detail in error.details:
            print(detail.code, detail.path, detail.message)
    except APIError as error:
        print(error.status_code, error.code, error.path, error.request_id)
        if error.retry_after:
            print("Retry-After", error.retry_after)
    except TransportError as error:
        print("Connection or timeout", error)
    except InvalidResponseError as error:
        print("Unexpected response model", error)
    else:
        print(result.benchmark.grade)
```

`NotEligibleError` and `ModelMismatchError` inherit from `APIError`. Catch them first for specific handling. A local rejection has status code 422 for compatibility and has no request ID. All SDK transport and API exceptions inherit from `OptimizerError`. Pydantic validates local request models separately and can raise `ValidationError` before an HTTP request. Invalid argument combinations can raise `TypeError` or `ValueError`.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| `HoyoVersionWarning` followed by success | Keep using the result. Check the versions when planning upgrades. |
| `ModelMismatchError` | Inspect the failing field. If versions differ, try the advertised hoyo-py release in a compatible environment and fetch the build again. |
| `INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS` or `UNSUPPORTED_RELIC_NORMALIZATION` | Check for one five-star +15 piece per slot. |
| `UNSUPPORTED_SCORING_MODE` | Choose a mode in the kit's `supportedBenchmarkModes`. |
| `SET_STATE_REQUIRED` | Pick a state from the selected set's `teammateOptions`. |
| `401` | Verify the optimizer host and its `X-API-Key`. |
| `503` or `504` | Check readiness and any `Retry-After` header before resubmitting. The SDK does not replay benchmarks automatically. |
