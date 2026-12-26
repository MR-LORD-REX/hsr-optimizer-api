# Installation

The Python package is `hsr-opt`. Import it as `hsr_opt`. Use Python 3.11 or later. The hosted service runs the simulator, so the SDK installation only needs Python.

## Install from the repository

From the repository root, create a virtual environment and install the package.

```bash
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in a POSIX shell. Then run

```bash
python -m pip install .
python -c "import hsr_opt, hoyo; print(hsr_opt.__version__, hoyo.__version__)"
```

The SDK depends on `hoyo-py>=0.1.0b2`, Pydantic 2, HTTPX and packaging. Installing a newer hoyo-py is allowed. See [version checks](../guides/versions-and-errors.md) for how the SDK compares versions before a benchmark.

## Check the connection

```python
import asyncio

from hsr_opt import Client


async def main() -> None:
    async with Client() as client:
        status = await client.get_readiness()
        print(client.base_url, status.status, status.readyWorkers)


asyncio.run(main())
```

A ready worker can calculate benchmarks. The public host may need time to wake up.

## Use your own host

By default `Client()` connects to `https://hsr-optimizer-api.onrender.com`. Set `base_url` to your deployment root. A path prefix such as `https://example.org/optimizer/` is supported. The client appends `/api/...` and `/health/...` itself.

```python
import os

from hsr_opt import Client


async def check_host() -> None:
    async with Client(
        base_url="http://127.0.0.1:8080",
        api_key=os.getenv("HSR_API_KEY"),
        timeout=120.0,
    ) as client:
        print(await client.get_capabilities())
```

`api_key` is the optimizer host's optional `X-API-Key`. Only supply it to a trusted host. Keep HoYoLAB cookies in your hoyo-py client. Use HTTPS outside local development.

## Develop the SDK and docs

Use an editable install from the root so changes to the SDK and shared models are immediately importable.

```bash
python -m pip install -e ".[test,docs]"
python -m pytest -q
python -m mkdocs serve
```

Build a distributable wheel and validate the documentation with

```bash
python -m build
python -m mkdocs build --strict
```

The wheel goes to `dist/` and the static site goes to `site/`.

## Optional local integration tests

The default SDK suite uses HTTPX mock responses. To exercise the real simulator, follow the [server setup guide](https://github.com/MR-LORD-REX/hsr-optimizer-api#local-setup) through the Node worker build. Activate the server's Python 3.12 environment and run these commands from the repository root.

```bash
python -m pip install -e .
python -m pytest -q sdk/tests/integration.py
```

The tests start the API in process and use synthetic Enka and HoYoLAB builds to check default and configured teams, equipment overrides, version warnings and rejected models. They require no game account, running Uvicorn process or connection to the public optimizer.
