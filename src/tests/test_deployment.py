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
PIN_WRITER = ROOT / "src/deploy/engine_pin.mjs"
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


def source_checkout(root):
    """A small source-only checkout resembling Render's Docker build context."""
    write(root / "hsr-optimizer/src/demo.ts", "export const version = 1;\n")
    write(root / "hsr-optimizer/package.json", '{"name":"optimizer-fixture"}\n')
    write(root / "hsr-optimizer/package-lock.json", '{"lockfileVersion":3}\n')
    icon = root / "hsr-optimizer/public/assets/icon/relic/101.webp"
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes(b"RIFF\x01\x00\x00\x00WEBPfixture")


def create_pin(root, revision=PIN):
    module = json.dumps(PIN_WRITER.as_uri())
    code = f"import {{ createEnginePin }} from {module}; console.log(JSON.stringify(await createEnginePin(process.argv[1], process.argv[2])));"
    result = subprocess.run(["node", "--input-type=module", "-e", code, str(root), revision],
        capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def save_pin(root, record):
    path = root / "src/deploy/engine-pin.json"
    write(path, json.dumps(record, indent=2) + "\n")
    return path


def run_pin_writer(root):
    module = json.dumps(PIN_WRITER.as_uri())
    code = f"import {{ writeEnginePin }} from {module}; await writeEnginePin(process.argv[1]);"
    return subprocess.run(["node", "--input-type=module", "-e", code, str(root)],
        capture_output=True, text=True, check=False)


def git(root, *arguments):
    return subprocess.run(["git", "-C", str(root), *arguments],
        capture_output=True, text=True, check=True)


def commit_fixture(repo, message):
    # Keep temporary fixture commits independent of a developer's signing/hooks.
    hooks = repo.parent / "empty-test-hooks"
    hooks.mkdir(exist_ok=True)
    git(repo, "-c", "user.name=Deployment Fixture", "-c", "user.email=deployment@example.invalid",
        "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={hooks}", "commit", "-qm", message)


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


def test_render_source_only_context_resolves_record_without_git_or_build_argument(tmp_path):
    source_checkout(tmp_path)
    record = create_pin(tmp_path)
    save_pin(tmp_path, record)
    assert not (tmp_path / ".git").exists()
    assert not (tmp_path / "hsr-optimizer/.git").exists()
    result = resolve_pin(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == PIN


@pytest.mark.parametrize("changed_file", ["src/demo.ts", "package.json", "public/assets/icon/relic/101.webp"])
def test_source_only_context_rejects_stale_record_after_source_or_asset_change(tmp_path, changed_file):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    path = tmp_path / "hsr-optimizer" / changed_file
    path.write_bytes(path.read_bytes() + b"changed")
    result = resolve_pin(tmp_path)
    assert result.returncode != 0
    assert "source" in result.stderr.lower()


def test_source_only_context_rejects_a_missing_recorded_source_file(tmp_path):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    (tmp_path / "hsr-optimizer/src/demo.ts").unlink()
    assert resolve_pin(tmp_path).returncode != 0


def test_source_fingerprint_is_stable_across_checkout_line_endings(tmp_path):
    source_checkout(tmp_path)
    source = tmp_path / "hsr-optimizer/src/demo.ts"
    source.write_bytes(b"export const version = 1;\r\n")
    record = create_pin(tmp_path)
    source.write_bytes(b"export const version = 1;\n")
    assert create_pin(tmp_path)["sourceDigest"] == record["sourceDigest"]
    save_pin(tmp_path, record)
    assert resolve_pin(tmp_path).returncode == 0


def test_shader_inputs_preserve_digest_across_windows_and_render_line_endings(tmp_path):
    source_checkout(tmp_path)
    shader = tmp_path / "hsr-optimizer/src/compute.wgsl"
    shader.write_bytes(b"@compute @workgroup_size(1)\r\nfn main() {}\r\n")
    record = create_pin(tmp_path)
    shader.write_bytes(b"@compute @workgroup_size(1)\nfn main() {}\n")
    assert create_pin(tmp_path)["sourceDigest"] == record["sourceDigest"]
    save_pin(tmp_path, record)
    assert resolve_pin(tmp_path).returncode == 0


def test_binary_asset_line_endings_remain_exact_bytes(tmp_path):
    source_checkout(tmp_path)
    icon = tmp_path / "hsr-optimizer/public/assets/icon/relic/101.webp"
    icon.write_bytes(b"RIFF\r\nWEBPbinary-fixture")
    save_pin(tmp_path, create_pin(tmp_path))
    icon.write_bytes(b"RIFF\nWEBPbinary-fixture")
    assert resolve_pin(tmp_path).returncode != 0


@pytest.mark.parametrize("field,value", [
    ("schemaVersion", 2), ("revision", "main"), ("revision", "b" * 39),
    ("sourceDigest", "not-a-digest"), ("sourceDigest", "f" * 63),
])
def test_source_only_context_rejects_malformed_pin_fields(tmp_path, field, value):
    source_checkout(tmp_path)
    record = create_pin(tmp_path)
    record[field] = value
    save_pin(tmp_path, record)
    assert resolve_pin(tmp_path).returncode != 0


@pytest.mark.parametrize("source_files", [
    [], ["../outside.ts"], ["C:/private.ts"], ["src/../private.ts"],
    ["node_modules/private.ts"], ["src/demo.ts", "src/demo.ts"],
    ["src/z.ts", "src/a.ts"],
])
def test_source_only_context_rejects_unsafe_or_ambiguous_input_lists(tmp_path, source_files):
    source_checkout(tmp_path)
    record = create_pin(tmp_path)
    record["sourceFiles"] = source_files
    save_pin(tmp_path, record)
    assert resolve_pin(tmp_path).returncode != 0


def test_source_only_context_rejects_invalid_json_in_the_record(tmp_path):
    source_checkout(tmp_path)
    write(tmp_path / "src/deploy/engine-pin.json", "{not-json")
    assert resolve_pin(tmp_path).returncode != 0


def test_explicit_revision_does_not_bypass_pinned_source_integrity(tmp_path):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    write(tmp_path / "hsr-optimizer/src/demo.ts", "export const version = 99;\n")
    assert resolve_pin(tmp_path, PIN).returncode != 0


def test_unlisted_generated_types_and_dependencies_do_not_poison_the_tracked_pin(tmp_path):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    write(tmp_path / "hsr-optimizer/src/types/resources.d.ts", "declare const generated: string;\n")
    write(tmp_path / "hsr-optimizer/node_modules/example/index.js", "module.exports = {};\n")
    result = resolve_pin(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == PIN


def test_pin_record_cannot_disagree_with_available_checkout_metadata(tmp_path):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    write(tmp_path / "hsr-optimizer/.git/HEAD", "b" * 40)
    result = resolve_pin(tmp_path)
    assert result.returncode != 0
    assert "disagree" in result.stderr.lower()


def test_explicit_build_argument_cannot_relabel_a_pinned_source_only_context(tmp_path):
    source_checkout(tmp_path)
    save_pin(tmp_path, create_pin(tmp_path))
    assert resolve_pin(tmp_path, PIN).returncode == 0
    result = resolve_pin(tmp_path, "b" * 40)
    assert result.returncode != 0
    assert "disagree" in result.stderr.lower()


def test_writer_updates_the_record_with_a_new_checkout_revision_and_is_deterministic(tmp_path):
    source_checkout(tmp_path)
    repo = tmp_path / "hsr-optimizer"
    git(repo, "init", "-q")
    git(repo, "add", "--", ".")
    commit_fixture(repo, "First fixture revision")
    first_revision = git(repo, "rev-parse", "HEAD").stdout.strip()
    result = run_pin_writer(tmp_path)
    assert result.returncode == 0, result.stderr
    pin_path = tmp_path / "src/deploy/engine-pin.json"
    first_bytes = pin_path.read_bytes()
    first = json.loads(first_bytes)
    assert first["revision"] == first_revision
    assert run_pin_writer(tmp_path).returncode == 0
    assert pin_path.read_bytes() == first_bytes

    write(repo / "src/demo.ts", "export const version = 2;\n")
    git(repo, "add", "--", "src/demo.ts")
    commit_fixture(repo, "Second fixture revision")
    second_revision = git(repo, "rev-parse", "HEAD").stdout.strip()
    assert second_revision != first_revision
    assert run_pin_writer(tmp_path).returncode == 0
    updated = json.loads(pin_path.read_text(encoding="utf-8"))
    assert updated["revision"] == second_revision
    assert updated["sourceDigest"] != first["sourceDigest"]
    assert resolve_pin(tmp_path).stdout.strip() == second_revision


def test_writer_refuses_dirty_tracked_inputs_without_overwriting_the_existing_pin(tmp_path):
    source_checkout(tmp_path)
    repo = tmp_path / "hsr-optimizer"
    git(repo, "init", "-q")
    git(repo, "add", "--", ".")
    commit_fixture(repo, "Pinned fixture revision")
    assert run_pin_writer(tmp_path).returncode == 0
    pin_path = tmp_path / "src/deploy/engine-pin.json"
    original = pin_path.read_bytes()
    write(repo / "src/demo.ts", "export const version = 99;\n")
    result = run_pin_writer(tmp_path)
    assert result.returncode != 0
    assert "modified" in result.stderr.lower()
    assert pin_path.read_bytes() == original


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
