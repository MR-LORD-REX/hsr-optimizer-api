"""Deployment configuration and build-time pin handling, without a Docker daemon."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from api.serve import main
from api.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
RESOLVER = ROOT / "src/deploy/engine_revision.mjs"
PIN = "a" * 40


def resolve_pin(root, override=None):
    environment = os.environ.copy()
    environment.pop("HSR_ENGINE_REVISION", None)
    if override is not None:
        environment["HSR_ENGINE_REVISION"] = override
    return subprocess.run(["node", str(RESOLVER), "--root", str(root)], env=environment,
        capture_output=True, text=True, check=False)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def test_standalone_submodule_detached_revision_uses_only_head(tmp_path):
    write(tmp_path / "hsr-optimizer/.git/HEAD", PIN + "\n")
    result = resolve_pin(tmp_path)
    assert result.returncode == 0
    assert result.stdout.strip() == PIN
    assert not (tmp_path / "hsr-optimizer/.git/config").exists()
    assert not (tmp_path / "hsr-optimizer/.git/objects").exists()


@pytest.mark.parametrize("packed", [False, True])
def test_gitdir_submodule_symbolic_revision_resolves_loose_or_packed_ref(tmp_path, packed):
    write(tmp_path / "hsr-optimizer/.git", "gitdir: ../.git/modules/hsr-optimizer\n")
    git = tmp_path / ".git/modules/hsr-optimizer"
    write(git / "HEAD", "ref: refs/heads/main\n")
    if packed:
        write(git / "packed-refs", "# pack-refs with: peeled fully-peeled sorted\n" + PIN + " refs/heads/main\n")
    else:
        write(git / "refs/heads/main", PIN)
    result = resolve_pin(tmp_path)
    assert result.returncode == 0
    assert result.stdout.strip() == PIN


def test_archive_requires_exact_explicit_revision(tmp_path):
    assert resolve_pin(tmp_path).returncode != 0
    result = resolve_pin(tmp_path, PIN)
    assert result.returncode == 0
    assert result.stdout.strip() == PIN
    assert resolve_pin(tmp_path, "main").returncode != 0


def test_explicit_revision_cannot_relabel_a_different_checkout(tmp_path):
    write(tmp_path / "hsr-optimizer/.git/HEAD", PIN)
    result = resolve_pin(tmp_path, "b" * 40)
    assert result.returncode != 0
    assert "disagrees" in result.stderr


def test_malformed_reference_cannot_read_outside_metadata(tmp_path):
    write(tmp_path / "hsr-optimizer/.git/HEAD", "ref: refs/../../private\n")
    write(tmp_path / "private", PIN)
    result = resolve_pin(tmp_path)
    assert result.returncode != 0
    assert "invalid" in result.stderr


def test_render_port_worker_environment_and_cli_override(monkeypatch):
    calls = []
    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setattr("api.serve.uvicorn.run", lambda *args, **kwargs: calls.append((args, kwargs)))
    main([])
    assert calls[-1][1]["host"] == "0.0.0.0"
    assert calls[-1][1]["port"] == 10000
    assert calls[-1][1]["workers"] == 2
    main(["--port", "8081", "--workers", "1"])
    assert calls[-1][1]["port"] == 8081
    assert calls[-1][1]["workers"] == 1


@pytest.mark.parametrize("arguments", [["--port", "0"], ["--port", "65536"], ["--workers", "0"], ["--workers", "33"]])
def test_invalid_launcher_limits_fail_before_starting_server(arguments):
    with pytest.raises(SystemExit):
        main(arguments)


def test_node_heap_is_bounded_and_custom_command_is_supported(monkeypatch):
    monkeypatch.delenv("HSR_WORKER_COMMAND", raising=False)
    monkeypatch.setenv("HSR_NODE_HEAP_MB", "256")
    assert "--max-old-space-size=256" in Settings().command
    monkeypatch.setenv("HSR_NODE_HEAP_MB", "512")
    assert "--max-old-space-size=512" in Settings().command
    monkeypatch.setenv("HSR_NODE_HEAP_MB", "1")
    with pytest.raises(ValueError):
        Settings()
    monkeypatch.setenv("HSR_WORKER_COMMAND", json.dumps(["node", "custom-worker.mjs"]))
    assert Settings().command == ("node", "custom-worker.mjs")
