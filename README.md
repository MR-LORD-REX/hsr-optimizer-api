# HSR Optimizer API and Python SDK

Benchmark a [hoyo-py](https://mr-lord-rex.github.io/hoyo-py/) character with Fribbels. Get a typed score, combat stat changes, individual relic grades and the effective team. Use the [hosted API](https://hsr-optimizer-api.onrender.com/docs) or your own deployment.

## Python SDK

Install the published SDK release with Python 3.11 or later. This installs the release wheel directly without cloning the repository or its submodule.

```bash
python -m pip install --upgrade https://github.com/MR-LORD-REX/hsr-optimizer-api/releases/download/sdk-v0.1.0/hsr_opt-0.1.0-py3-none-any.whl
```

To install from a repository checkout instead, run the following from its root. The SDK uses the hosted simulator by default.

```bash
python -m pip install .
python example.py
```

```python
import asyncio

from hoyo import Hoyo
from hsr_opt import Client


async def main() -> None:
    async with Hoyo.EnkaHSR() as enka:
        character = await enka.fetch_character(800556377, 1510)

    async with Client() as client:
        result = await client.benchmark(character)
        print(result.benchmark.scorePercent, result.benchmark.grade)


asyncio.run(main())
```

Use a featured character with six five-star +15 relics. A HoYoLAB single-character result or a detailed hoyo-py `Character` works too. Starting with SDK 0.1.1, `benchmark()` raises `NotEligibleError` for builds that fail the local checks before it calls the API. Set `Client(base_url="http://127.0.0.1:8080")` to use a different host. The optional `api_key` goes in `X-API-Key`.

- [Installation](docs/getting-started/installation.md) and [basic usage](docs/getting-started/basic-usage.md)
- [Teams, relic swaps and main overrides](docs/guides/advanced-usage.md)
- [Versions and errors](docs/guides/versions-and-errors.md)
- [Method and route map](docs/reference/methods.md), [request models](docs/reference/request-models.md) and [output models](docs/reference/output-models.md)

See [verification](#verify) for test commands. Preview the SDK documentation with `python -m mkdocs serve` after installing the `docs` extra.

## HTTP API

`GET /api/capabilities` reports `apiVersion` and `supportedHoyoPyVersion` alongside the worker's data and schema versions. The SDK warns when the installed hoyo-py release differs, proceeds with the benchmark and reports both releases if the character model is rejected.

`POST /api/benchmark?team=false&customMain=false` accepts a full fetched `mainCharacter` snapshot. Enable `team` for three preset teammates with selected sets, or `customMain` for main-character eidolon, light cone and superimposition overrides. Mixed sets are valid. Custom teammate stats are unsupported.

The FastAPI service uses a persistent Node worker. See the [OpenAPI contract](src/contracts/api.openapi.json), [Pydantic models](src/models) and [major game updates](src/game-updates.md).

## Local setup

Use Python 3.12, Node 26+ and npm 11+. Clone the repository with its pinned submodule and start the local service.

```powershell
git clone --recurse-submodules https://github.com/MR-LORD-REX/hsr-optimizer-api.git
cd hsr-optimizer-api
py -3.12 -m venv src/.venv
& ./src/.venv/Scripts/python.exe -m pip install -e './src[test]'
npm --prefix hsr-optimizer ci --include=dev
npm --prefix src ci
npm --prefix src run build
& ./src/.venv/Scripts/python.exe -m uvicorn api.main:app --app-dir src --host 127.0.0.1 --port 8080 --workers 1 --no-access-log
```

On Linux/macOS, use `python3.12` and `./src/.venv/bin/python` instead. Open `http://127.0.0.1:8080/docs`. For an existing clone, run `git submodule update --init --recursive` before building.

## Docker

One image contains Python, the compiled Node worker and an init process. Build from the repository root with the submodule checked out.

```sh
docker build -t hsr-optimizer-api .
docker run --rm -p 8080:8080 -e HSR_API_KEY=your-secret hsr-optimizer-api
```

The image binds to `0.0.0.0:$PORT` (default `8080`). The checked-in [optimizer pin](src/deploy/engine-pin.json) records the exact revision and verifies source content, so builds work without Git metadata. After manually changing the submodule, run `node src/deploy/engine_pin.mjs` and commit its updated record with the pointer.

## Render example

Push your commits to GitHub, then create a Render **Blueprint** from [render.yaml](render.yaml), or configure a **Web Service** manually.

- Select `MR-LORD-REX/hsr-optimizer-api` and branch `main`.
- Select **Docker** with the repository root as the build context and `./Dockerfile` as the Dockerfile path.
- Set the health check to `/health/ready`. Leave Docker Command empty to use the image startup command.
- Start with `WEB_CONCURRENCY=1`, `HSR_NODE_WORKERS=1`, `HSR_NODE_HEAP_MB=256`, `HSR_CACHE_ENTRIES=64` and `HSR_MAX_PENDING=2`.
- Set a private `HSR_API_KEY` and configure `HSR_CORS_ORIGINS` to your webapp origin when needed. Send the key as `X-API-Key`, or enter it through Swagger's **Authorize** button.

Render reads root `.gitmodules` and clones the optimizer source, but may remove its Git metadata. The image uses the checked-in pin and Render's `PORT` automatically. You can leave `HSR_ENGINE_REVISION` unset. Prefer manual deploys while testing game updates. The daily workflow commits the submodule pointer and matching pin together. After deployment, check `/health/ready` and `/docs`, then run [example.py](example.py) with `Client(base_url=...)` pointed at the new host. Supply `api_key` if required.

Two Uvicorn workers with two Node workers each start four Node processes. The 256 MB heap cap applies to each Node heap. Measure total memory use and latency before scaling. See [environment settings](src/.env.example) and [Render's Docker docs](https://render.com/docs/docker).

## SDK documentation on GitHub Pages

The [documentation workflow](.github/workflows/docs.yml) builds the [SDK documentation](https://mr-lord-rex.github.io/hsr-optimizer-api/) with MkDocs and deploys it on changes to `docs/`, `mkdocs.yml`, `pyproject.toml` or the workflow on `main`.

In **Settings → Pages → Build and deployment**, select **GitHub Actions** as the source. To publish manually, open **Actions → Deploy SDK documentation → Run workflow** and select `main`.

## Tagged releases

The [publish workflow](.github/workflows/publish.yml) creates a GitHub Release when you push a tag that matches the component version in the tagged commit.

| Tag example | Version file | Release assets |
| --- | --- | --- |
| `sdk-v0.1.1` | [SDK version](sdk/src/hsr_opt/version.py) | Python wheel and source distribution |
| `api-v1.1.0` | [API version](src/api/__init__.py) | Server archive with the compiled Fribbels worker and separate OpenAPI schema |

Both releases include `SHA256SUMS`. Use numeric `major.minor.patch` versions and push each tag separately. The workflow only publishes GitHub Releases. PyPI and Render remain separate.

To run an API release, extract the attached `hsr-optimizer-api-vX.Y.Z.tar.gz` and open the extracted directory. With Python 3.12 and Node 26 installed, run `python -m pip install -e ./src` followed by `hsr-optimizer-api`. The automatically generated GitHub source archives omit the compiled worker.

## Verify

From the repository root, use an activated Python environment to run the offline SDK tests and build the docs.

```bash
python -m pip install -e ".[test,docs]"
python -m pytest -q sdk/tests
python -m mkdocs build --strict
```

For the server and end-to-end tests, complete [local setup](#local-setup) through the worker build. Install the SDK in the same Python 3.12 environment as the API.

```powershell
& ./src/.venv/Scripts/python.exe -m pip install -e .
& ./src/.venv/Scripts/python.exe -m pytest -q -c src/pyproject.toml src/tests --ignore=src/tests/test_response_consistency.py -k "not test_http_disconnect"
& ./src/.venv/Scripts/python.exe -m pytest -q sdk/tests/integration.py
```

The integration tests start FastAPI in process and run the real Node worker with a synthetic character. They need no live server, game account or saved profile. If local request and response captures are available in `src/http/`, omit the `--ignore` and `-k` filters to run the capture-dependent API tests as well.
