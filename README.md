# HSR Optimizer API

Benchmark a `hoyo-py` character build with Fribbels through FastAPI. A persistent Node worker runs the simulator; `/docs` provides Swagger. Card renderers can fetch/render the base card independently and add the returned benchmark, combat/delta stats, relic scores and teammate-set icons.

`POST /api/benchmark?team=false&customMain=false` accepts a full fetched `mainCharacter` snapshot. Enable `team` for three preset teammates with selected sets, or `customMain` for main-character eidolon/light-cone/superimposition overrides. Teammate custom stats are unsupported. Mixed sets are valid; the current adapter requires six five-star +15 relics because native benchmarks maximize main stats.

See [actual requests/responses](src/http/index.json), [models](src/models), [renderer suggestions](suggestions.md), and [major game updates](src/game-updates.md).

## Local setup

Use Python 3.12, Node 26+ and npm 11+. From a clone with its pinned submodule:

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

One image contains Python, the compiled Node worker and an init process. Build from the repository root with the submodule checked out:

```sh
docker build -t hsr-optimizer-api .
docker run --rm -p 8080:8080 -e HSR_API_KEY=your-secret hsr-optimizer-api
```

The image binds to `0.0.0.0:$PORT` (default `8080`). The checked-in [optimizer pin](src/deploy/engine-pin.json) records the exact revision and verifies source content, so builds work without Git metadata. After manually changing the submodule, run `node src/deploy/engine_pin.mjs` and commit its updated record with the pointer.

## Render example

Push your commits to GitHub, then create a Render **Blueprint** from [render.yaml](render.yaml), or create a **Web Service** with these settings:

- Repository: `MR-LORD-REX/hsr-optimizer-api`; branch: `main`.
- Runtime: **Docker**; repository root as build context; Dockerfile path: `./Dockerfile`.
- Health check: `/health/ready`; leave Docker Command empty to use the image startup command.
- Start with `WEB_CONCURRENCY=1`, `HSR_NODE_WORKERS=1`, `HSR_NODE_HEAP_MB=256`, `HSR_CACHE_ENTRIES=64` and `HSR_MAX_PENDING=2`.
- Set a private `HSR_API_KEY`; set `HSR_CORS_ORIGINS` to your webapp origin when needed. Send the key as `X-API-Key`, or enter it through Swagger's **Authorize** button.

Render reads root `.gitmodules` and clones the optimizer source, but may remove its Git metadata. No `HSR_ENGINE_REVISION` environment variable is needed: the image uses the checked-in pin and Render's `PORT` automatically. Prefer manual deploys while testing game updates; the daily workflow commits the submodule pointer and matching pin together. After deployment, check `/health/ready` and `/docs`, then submit the `body` field from one [sample request](src/http/req/benchmark_default_enka.json), using its query values.

Worker count multiplies: two Uvicorn workers × two Node workers means four Node processes. A 256 MB heap cap does not bound total service RAM; measure memory/latency before scaling. See [environment settings](src/.env.example) and [Render's Docker docs](https://render.com/docs/docker).

## Verify

```powershell
& ./src/.venv/Scripts/python.exe -B -m pytest -c src/pyproject.toml src/tests src/research/test_contract.py src/research/test_capture_hypotheses.py -q
node src/worker/smoke.mjs
node src/research/verify_worker_comparison.mjs
```

The Docker image still needs a real container/deployment test; local checks do not establish sustained-load capacity.
