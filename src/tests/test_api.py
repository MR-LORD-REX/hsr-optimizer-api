from fastapi.testclient import TestClient
import asyncio
import json
from pathlib import Path

import pytest

from api.main import create_app
from api.settings import Settings
from api.cache import ResultCache


class Pool:
    def __init__(self, settings):
        self.ready = True
        self.workers = []
        self.capabilities = {}

    async def start(self):
        pass

    async def close(self):
        self.ready = False

    async def execute(self, operation, payload):
        assert operation == "availablePaths"
        return {"dataVersion": "test", "paths": [{"id": "Hunt", "name": "Hunt", "icon": "https://assets.example/Hunt.webp"}]}


def test_health_swagger_and_catalog_contracts():
    with TestClient(create_app(Settings(), Pool)) as client:
        assert client.get("/health/live").json()["status"] == "live"
        assert client.get("/health/ready").json()["status"] == "ready"
        assert client.get("/docs").status_code == 200
        schema = client.get("/openapi.json").json()
        assert len(schema["paths"]) == 11
        assert schema["components"]["securitySchemes"]["APIKeyHeader"] == {"type": "apiKey", "in": "header", "name": "X-API-Key"}
        assert schema["paths"]["/api/benchmark"]["post"]["security"] == [{"APIKeyHeader": []}]
        assert "security" not in schema["paths"]["/health/ready"]["get"]
        assert client.get("/api/availablePaths").json()["paths"][0]["id"] == "Hunt"


def test_capabilities_report_the_versions_used_for_character_validation():
    import hoyo
    from api import __version__

    class MetadataPool(Pool):
        def __init__(self, settings):
            super().__init__(settings)
            self.capabilities = {
                "engineRevision": "test", "dataVersion": "test", "assumptionsVersion": "test",
                "sourceSchemas": {"enka": [1], "hoyolab": [1]},
                "scoringModes": ["dps"], "teamModes": ["default", "configured"],
                "normalizationPolicies": ["fribbels_max"],
            }

    with TestClient(create_app(Settings(), MetadataPool)) as client:
        capabilities = client.get("/api/capabilities").json()
        schema = client.get("/openapi.json").json()
        assert capabilities["apiVersion"] == schema["info"]["version"] == __version__
        envelope = schema["components"]["schemas"]["FetchCharacterEnvelope"]
        assert capabilities["supportedHoyoPyVersion"] == envelope["x-hoyo-py-version"] == hoyo.__version__
        assert capabilities["sourceSchemas"] == {"enka": [1], "hoyolab": [1]}
        assert "apiVersion" not in client.app.state.pool.capabilities

        # SDK consumers also rely on the versioned contract shipped in the repository.
        contract = Path(__file__).resolve().parents[1] / "contracts/api.openapi.json"
        assert schema == json.loads(contract.read_bytes()), "Regenerate the API schema per src/README.md."


def test_invalid_query_and_duplicate_keys_rejected():
    with TestClient(create_app(Settings(), Pool)) as client:
        assert client.get("/api/availablePaths?unexpected=true").status_code == 422
        assert client.get("/api/availableCharacters?includeBeta=true&includeBeta=false").status_code == 422
        assert client.post("/api/benchmark?customTeamStats=true", json={}).status_code == 422


def test_body_limit_validation_and_auth_hide_private_input():
    app = create_app(Settings(max_body_bytes=1024, api_key="private-test-key"), Pool)
    with TestClient(app) as client:
        assert client.get("/api/availablePaths").status_code == 401
        assert client.get("/api/availablePaths", headers={"X-API-Key": "private-test-key"}).status_code == 200
        assert client.post("/api/benchmark", content=b"x" * 1025).status_code == 413
        response = client.post("/api/benchmark", json={"private": "do-not-echo-this"}, headers={"X-API-Key": "private-test-key"})
        assert response.status_code == 422
        assert "do-not-echo-this" not in response.text


def test_cache_is_bounded_and_request_ids_are_never_cached():
    cache = ResultCache(1, 10)
    cache.put("first", {"requestId": "one", "value": [1]})
    first = cache.get("first")
    assert "requestId" not in first
    first["value"].append(2)
    assert cache.get("first")["value"] == [1]
    cache.put("second", {"value": [2]})
    assert cache.get("first") is None


@pytest.mark.asyncio
async def test_http_disconnect_cancels_the_admitted_calculation():
    cancelled = asyncio.Event()

    class SlowPool(Pool):
        async def execute(self, operation, payload):
            assert operation == "benchmark"
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()

    app = create_app(Settings(cache_entries=0), SlowPool)
    sample = Path(__file__).resolve().parents[1] / "http/req/benchmark_default_enka.json"
    body = json.dumps(json.loads(sample.read_text(encoding="utf-8"))["body"]).encode()
    delivered = False
    messages = []
    started = asyncio.get_running_loop().time()

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        if asyncio.get_running_loop().time() - started >= 0.15:
            return {"type": "http.disconnect"}
        await asyncio.sleep(0.05)
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/api/benchmark", "raw_path": b"/api/benchmark", "query_string": b"", "root_path": "",
        "headers": [(b"content-type", b"application/json")], "client": ("127.0.0.1", 1234), "server": ("localhost", 80)}
    async with app.router.lifespan_context(app):
        async with asyncio.timeout(2):
            await app(scope, receive, send)
    assert cancelled.is_set()
    assert next(message["status"] for message in messages if message["type"] == "http.response.start") == 499
