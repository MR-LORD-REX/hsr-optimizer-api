import json
from importlib.metadata import version
from pathlib import Path

import httpx
import pytest
from hsr_opt import (
    DEFAULT_BASE_URL,
    APIError,
    Client,
    InvalidResponseError,
    TransportError,
    __version__,
    build_request,
    models,
)


async def test_catalog_contracts_on_custom_host(capabilities):
    base = "https://host.example/optimizer"
    versions = {"dataVersion": "test", "engineRevision": "engine"}
    cases = [
        (
            "get_capabilities",
            {},
            "/api/capabilities",
            {},
            capabilities,
            models.CapabilitiesResponse,
        ),
        (
            "get_available_characters",
            {"include_beta": False},
            "/api/availableCharacters",
            {"includeBeta": "false"},
            {**versions, "characters": [], "includeBeta": False},
            models.CharacterCatalogResponse,
        ),
        (
            "get_available_lightcones",
            {},
            "/api/availableLightcones",
            {"includeBeta": "true"},
            {**versions, "lightCones": [], "includeBeta": True},
            models.LightConeCatalogResponse,
        ),
        (
            "get_available_elements",
            {},
            "/api/availableElements",
            {},
            {"dataVersion": "test", "elements": []},
            models.ElementsResponse,
        ),
        (
            "get_available_paths",
            {},
            "/api/availablePaths",
            {},
            {"dataVersion": "test", "paths": []},
            models.PathsResponse,
        ),
        (
            "get_available_stats",
            {},
            "/api/availableStats",
            {},
            {"dataVersion": "test", "stats": []},
            models.StatsResponse,
        ),
        (
            "get_available_sets",
            {"category": "ornament"},
            "/api/availableSets",
            {"category": "ornament"},
            {**versions, "category": "ornament", "sets": []},
            models.SetsResponse,
        ),
        (
            "get_default_team",
            {"character_id": 1510, "scoring_mode": "dps"},
            "/api/getDefaultTeam",
            {"charId": "1510", "scoringMode": "dps"},
            {
                **versions,
                "characterId": "1510",
                "selectedMode": "dps",
                "supportedModes": ["dps"],
                "available": True,
                "reason": None,
                "teammates": [],
                "configuredTeam": [
                    {"characterId": str(i), "relicSetId": None, "ornamentSetId": None}
                    for i in (1511, 1502, 1503)
                ],
            },
            models.DefaultTeamResponse,
        ),
        ("get_liveness", {}, "/health/live", {}, {"status": "live"}, models.HealthResponse),
        (
            "get_readiness",
            {},
            "/health/ready",
            {},
            {"status": "ready", "readyWorkers": 1},
            models.HealthResponse,
        ),
    ]
    # Keep route and output coverage in step with the API's checked-in schema.
    contract = Path(__file__).resolve().parents[2] / "src/contracts/api.openapi.json"
    paths = json.loads(contract.read_bytes())["paths"]
    assert {case[2] for case in cases} == {key for key, path in paths.items() if "get" in path}
    assert version("hsr-opt") == __version__ == Client.sdk_version

    def handle(req):
        assert req.method == "GET"
        assert str(req.url).split("?")[0] == base + path
        assert dict(req.url.params) == expected_params
        assert req.headers["X-API-Key"] == "test-only"
        assert req.headers["User-Agent"] == f"hsr-opt/{__version__}"
        assert req.extensions["timeout"]["read"] == 45
        assert not req.content
        return httpx.Response(200, json=body)

    async with Client(
        base + "/", api_key="test-only", timeout=45, transport=httpx.MockTransport(handle)
    ) as client:
        assert client.base_url == base
        for name, kwargs, path, expected_params, body, output in cases:
            response = await getattr(client, name)(**kwargs)
            assert isinstance(response, output)
            contract_model = paths[path]["get"]["responses"]["200"]["content"]["application/json"][
                "schema"
            ]
            assert contract_model["$ref"].endswith("/" + output.__name__)
            if isinstance(response, models.DefaultTeamResponse):
                assert isinstance(response.configuredTeam[0], models.ConfiguredTeammate)


@pytest.mark.parametrize("host", [DEFAULT_BASE_URL, "https://private.example"])
async def test_legacy_capabilities(host, capabilities, character, result):
    del capabilities["apiVersion"], capabilities["supportedHoyoPyVersion"]

    def handle(request):
        assert str(request.url).startswith(host + "/api/")
        assert "X-API-Key" not in request.headers
        return httpx.Response(200, json=capabilities if request.method == "GET" else result)

    kwargs = {} if host == DEFAULT_BASE_URL else {"base_url": host}
    async with Client(**kwargs, transport=httpx.MockTransport(handle)) as client:
        info = await client.get_capabilities()
        expected = ("1.0.0", "0.1.0b2") if host == DEFAULT_BASE_URL else ("unknown", "unknown")
        assert (info.apiVersion, info.supportedHoyoPyVersion) == expected
        assert (await client.benchmark(character)).characterId == "1506"


async def test_readiness_distinguishes_unavailable_from_api_failure():
    responses = [
        httpx.Response(503, json={"status": "unavailable", "readyWorkers": 0}),
        httpx.Response(
            503,
            json={"detail": {"code": "OVERLOADED", "message": "Busy."}},
            headers={"Retry-After": "2"},
        ),
        httpx.Response(502, text="<html>private</html>"),
    ]
    async with Client(transport=httpx.MockTransport(lambda _: responses.pop(0))) as client:
        assert (await client.get_readiness()).status == "unavailable"
        with pytest.raises(APIError) as exc:
            await client.get_readiness()
        assert exc.value.code == "OVERLOADED" and exc.value.retry_after == "2"
        with pytest.raises(APIError) as exc:
            await client.get_readiness()
        assert exc.value.status_code == 502 and "private" not in str(exc.value)


async def test_preflight_auth_failure_does_not_submit_character(character):
    def handle(req):
        assert req.url.path == "/api/capabilities"
        return httpx.Response(
            401, json={"detail": {"code": "UNAUTHORIZED", "message": "Key required."}}
        )

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(APIError) as exc:
            await client.benchmark(character)
        assert exc.value.code == "UNAUTHORIZED" and exc.value.status_code == 401


@pytest.mark.parametrize("payload", [b"private HTML", b'{"paths": "private"}'])
async def test_bad_success_response_is_safe(payload):
    async with Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=payload))
    ) as client:
        with pytest.raises(InvalidResponseError) as exc:
            await client.get_available_paths()
        assert "PathsResponse" in str(exc.value) and "private" not in str(exc.value)


async def test_timeout_is_distinct_from_http_error():
    def handle(req):
        raise httpx.ReadTimeout("connection timed out", request=req)

    client = Client(transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(TransportError, match="ReadTimeout"):
            await client.get_readiness()
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    "url", ["relative", "ftp://bad", "https://u:p@example.com", "https://example.com/?query=1"]
)
def test_bad_base_url(url):
    with pytest.raises(ValueError, match="base_url"):
        Client(url)


async def test_default_team_uses_character_and_variant_ids(character):
    ids = []

    def handle(req):
        kit = req.url.params["charId"]
        ids.append(kit)
        return httpx.Response(
            200,
            json={
                "characterId": kit,
                "selectedMode": None,
                "supportedModes": [],
                "engineRevision": "test",
                "dataVersion": "test",
                "available": False,
                "reason": "No preset.",
                "teammates": [],
                "configuredTeam": [],
            },
        )

    async with Client(transport=httpx.MockTransport(handle)) as client:
        await client.get_default_team(character)
        character.enhanced = True
        with pytest.raises(ValueError, match="catalog ID"):
            await client.get_default_team(character)
        character.enhancement_id = 2
        await client.get_default_team(character)
        await client.get_default_team(build_request(character).mainCharacter)
        await client.get_default_team("1506b1")
    assert ids == ["1506", "1506b2", "1506b2", "1506b1"]
