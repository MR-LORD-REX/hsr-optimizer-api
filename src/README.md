# Source and verification

See the [repository guide](../README.md) for SDK installation, local API setup and deployment.

- [models/](models) contains the Pydantic request and response contracts. The SDK packages this directory as `hsr_opt.models`.
- [api/](api) contains FastAPI routes, validation and worker management.
- [worker/](worker) contains the headless Fribbels adapter and bundle build.
- [contracts/api.openapi.json](contracts/api.openapi.json) records the HTTP interface.
- [Major game updates](game-updates.md) covers engine and game data changes.

## Compatibility updates

Set the server's exact `hoyo-py` dependency in [pyproject.toml](pyproject.toml). FastAPI reads the loaded package version for `supportedHoyoPyVersion` and the OpenAPI `x-hoyo-py-version` extension on `FetchCharacterEnvelope`. The [SDK dependency](../pyproject.toml) is a lower bound. Raise it only when older models stop working with the client.

Update the API release in [api/__init__.py](api/__init__.py) and the Python SDK release in [version.py](../sdk/src/hsr_opt/version.py) independently. Package metadata uses those values.

After changing a model or server dependency, install the server requirements and regenerate the checked-in schema from the repository root.

```bash
python -m pip install -e "./src[test]"
python -c "import json, pathlib; from api.main import app; pathlib.Path('src/contracts/api.openapi.json').write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2), encoding='utf-8')"
```

Run the [SDK tests and documentation checks](../docs/getting-started/installation.md#develop-the-sdk-and-docs) alongside the server tests. The [version guide](../docs/guides/versions-and-errors.md) describes how the client handles older deployments.
