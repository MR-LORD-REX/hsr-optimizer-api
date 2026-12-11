"""Cross-platform Uvicorn launcher; Windows workers need a subprocess-capable loop."""
from __future__ import annotations

import argparse
import os

import uvicorn


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the HSR Optimizer FastAPI server.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8080"))
    parser.add_argument("--workers", type=int, default=os.environ.get("WEB_CONCURRENCY", "1"))
    return parser


def main(argv: list[str] | None = None):
    parser = create_parser()
    arguments = parser.parse_args(argv)
    if not 1 <= arguments.workers <= 32:
        parser.error("--workers must be between 1 and 32")
    if not 1 <= arguments.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    uvicorn.run("api.main:app", host=arguments.host, port=arguments.port, workers=arguments.workers,
        loop="auto", access_log=False)


if __name__ == "__main__":
    main()
