"""Environment settings. Each Uvicorn process owns its own Node pool."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]


def integer(name: str, default: int, minimum: int, maximum: int) -> int:
    value = int(os.environ.get(name, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")
    return value


def worker_command() -> tuple[str, ...]:
    override = os.environ.get("HSR_WORKER_COMMAND")
    if override is not None:
        command = json.loads(override)
        if not isinstance(command, list):
            raise ValueError("HSR_WORKER_COMMAND must be a JSON array of command arguments.")
        return tuple(command)
    heap = integer("HSR_NODE_HEAP_MB", 256, 64, 8192)
    return ("node", f"--max-old-space-size={heap}", str(SRC / "worker" / "dist" / "main.mjs"))


@dataclass(frozen=True)
class Settings:
    worker_count: int = field(default_factory=lambda: integer("HSR_NODE_WORKERS", 1, 1, 16))
    max_pending: int = field(default_factory=lambda: integer("HSR_MAX_PENDING", 4, 1, 256))
    deadline_seconds: int = field(default_factory=lambda: integer("HSR_DEADLINE_SECONDS", 90, 1, 600))
    startup_seconds: int = field(default_factory=lambda: integer("HSR_STARTUP_SECONDS", 60, 1, 300))
    max_body_bytes: int = field(default_factory=lambda: integer("HSR_MAX_BODY_BYTES", 1048576, 1024, 8388608))
    cache_entries: int = field(default_factory=lambda: integer("HSR_CACHE_ENTRIES", 128, 0, 4096))
    cache_seconds: int = field(default_factory=lambda: integer("HSR_CACHE_SECONDS", 300, 0, 3600))
    api_key: str | None = field(default_factory=lambda: os.environ.get("HSR_API_KEY") or None, repr=False)
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(filter(None, os.environ.get("HSR_CORS_ORIGINS", "").split(","))))
    command: tuple[str, ...] = field(default_factory=worker_command)

    def __post_init__(self):
        if not self.command or any(not isinstance(value, str) for value in self.command):
            raise ValueError("HSR_WORKER_COMMAND must be a JSON array of command arguments.")
