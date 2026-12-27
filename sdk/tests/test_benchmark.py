import asyncio
import json
import warnings

import httpx
import pytest
from hoyo import Language, PlayerInfo
from hoyo.core.models import ResponseMeta
from hoyo.games.hsr.models.character import LightCone, Player, PlayerStats, Stat
from hoyo.games.hsr.models.characters import EnkaCharacter, OwnedCharacter
from hsr_opt import (
    APIError,
    BenchmarkRequest,
    BenchmarkResponse,
    Client,
    ConfiguredTeammate,
    CustomMain,
    HoyoVersionWarning,
    ModelMismatchError,
    NotEligibleError,
    build_request,
)
from hsr_opt.models import DeltaStatValue, RelicScore
from pydantic import ValidationError


@pytest.mark.parametrize("provider", ["enka", "hoyolab"])
async def test_provider_envelopes_and_bare_builds(character, capabilities, result, provider):
    character.provider = provider
    meta = ResponseMeta(provider=provider, language=Language.JAPANESE)
    if provider == "enka":
        player = Player(
            nickname="private", uid=123456789, level=70, stats=PlayerStats(character_count=1)
        )
        fetched = EnkaCharacter(meta=meta, uid="123456789", player=player, character=character)
    else:
        player = PlayerInfo(uid="123456789", nickname="private")
        fetched = OwnedCharacter(meta=meta, uid=player.uid, player=player, character=character)

    calls = []

    def handle(req):
        calls.append(req.url.path)
        if req.url.path == "/api/capabilities":
            return httpx.Response(200, json=capabilities)
        assert req.method == "POST"
        assert dict(req.url.params) == {"team": "false", "customMain": "false"}
        body = json.loads(req.content)
        assert set(body) == {"schemaVersion", "mainCharacter", "scoringMode"}
        assert b"private" not in req.content and b"123456789" not in req.content
        envelope = body["mainCharacter"]
        assert envelope["player"] == {}
        assert envelope["meta"] == {
            "language": "ja" if len(calls) == 2 else "en",
            "provider": provider,
            "schema_version": 1,
        }
        parsed = BenchmarkRequest.model_validate(body)
        assert parsed.mainCharacter.character.id == character.id
        assert len(parsed.mainCharacter.character.relics) == 6
        return httpx.Response(200, json={**result, "sourceProvider": provider})

    async with Client(transport=httpx.MockTransport(handle)) as client:
        for source in [fetched, fetched.character]:
            response = await client.benchmark(source)
            assert isinstance(response, BenchmarkResponse)
            assert response.sourceProvider == provider
            assert response.benchmark.scorePercent == 90
            assert isinstance(response.relicScores[0], RelicScore)
            assert isinstance(response.deltaStats["Speed"], DeltaStatValue)
    assert calls == ["/api/capabilities", "/api/benchmark", "/api/benchmark"]
    assert fetched.player.nickname == "private"


@pytest.mark.parametrize(("with_team", "with_main"), [(True, False), (False, True), (True, True)])
async def test_prepared_requests_preserve_explicit_nulls_and_flags(
    with_team,
    with_main,
    character,
    capabilities,
    result,
):
    team = [
        ConfiguredTeammate(characterId=member, relicSetId=None, ornamentSetId=None)
        for member in (1511, 1502, 1503)
    ]
    team[0].relicSetId = "121"
    team[0].relicSetState = "twoStacks"
    main = CustomMain(eidolon=2, lightcone=None, superimposition=1)
    request = build_request(
        character,
        team=team if with_team else None,
        custom_main=main if with_main else None,
        engine_character_id=1506,
        scoring_mode="dps",
    )
    request.mainCharacter.uid = "private"
    request.mainCharacter.player = {"extra": "private"}
    request.mainCharacter.extra_profile = "private"
    request.mainCharacter.meta.extra_profile = "private"

    def handle(req):
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        assert dict(req.url.params) == {
            "team": str(with_team).lower(),
            "customMain": str(with_main).lower(),
        }
        assert b"private" not in req.content
        body = json.loads(req.content)
        assert body["engineCharacterId"] == "1506"
        assert body["scoringMode"] == "dps"
        assert ("customMain" in body) == with_main
        if with_main:
            assert body["customMain"] == {"eidolon": 2, "lightcone": None, "superimposition": 1}
        assert ("team" in body) == with_team
        if with_team:
            assert body["team"][0]["relicSetState"] == "twoStacks"
            assert body["team"][1]["relicSetId"] is None
            assert body["team"][1]["ornamentSetId"] is None
        return httpx.Response(200, json=result)

    async with Client(transport=httpx.MockTransport(handle)) as client:
        await client.benchmark(request)
        with pytest.raises(ValueError, match="prepared"):
            await client.benchmark(request, custom_main=main)


def test_replacement_relics_and_local_validation(character):
    original = character.model_dump()
    replacement = character.model_copy(deep=True).relics
    replacement[0].stats[1].value = 0.0648
    req = build_request(character, relics=replacement)
    assert req.mainCharacter.character.relics[0].stats[1].value == 0.0648
    assert character.model_dump() == original
    with pytest.raises(ValueError, match="six slots"):
        build_request(character, relics=replacement[:5])
    with pytest.raises(ValueError, match="six slots"):
        build_request(character, relics=[replacement[0]] * 6)
    with pytest.raises(TypeError, match="fetch_character"):
        build_request(object())
    with pytest.raises(ValidationError):
        build_request(character, team=[])
    with pytest.raises(ValidationError):
        CustomMain(eidolon=3, lightcone=None, superimposition=2)


@pytest.mark.parametrize("source", ["character", "snapshot", "prepared", "replacement"])
@pytest.mark.parametrize("problem", ["missing", "duplicate", "unfinished", "low_rarity"])
async def test_ineligible_relics_make_no_http_requests(character, source, problem):
    relics = character.model_copy(deep=True).relics
    if problem == "missing":
        relics.pop()
    elif problem == "duplicate":
        relics[-1] = relics[0]
    elif problem == "unfinished":
        relics[0].level = 14
    else:
        relics[0].rarity = 4

    request = build_request(character) if source in {"snapshot", "prepared"} else None
    if request is not None:
        request.mainCharacter.character.relics = relics
    elif source == "character":
        character.relics = relics
    argument = request.mainCharacter if source == "snapshot" else request or character
    options = {"relics": relics} if source == "replacement" else {}

    def handle(req):
        pytest.fail(f"Unexpected HTTP request to {req.url.path}")

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(NotEligibleError, match="not eligible") as exc:
            await client.benchmark(argument, **options)

    error = exc.value
    assert isinstance(error, APIError)
    assert error.status_code == 422
    assert error.request_id is None
    if problem in {"missing", "duplicate"}:
        assert error.code == "INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS"
        assert error.path == "mainCharacter.character.relics"
    else:
        assert error.code == "UNSUPPORTED_RELIC_NORMALIZATION"
        assert error.path == "mainCharacter.character.relics[0]"


@pytest.mark.parametrize(
    "problem,code,path",
    [
        ("level", "INVALID_CHARACTER_LEVEL_OR_EIDOLON", ""),
        ("eidolon", "INVALID_CHARACTER_LEVEL_OR_EIDOLON", ""),
        ("light_cone", "INVALID_LIGHT_CONE_LEVEL", ".light_cone"),
        ("relic_shape", "INVALID_RELIC_SHAPE", ".relics[0]"),
        ("relic_stat", "NON_FINITE_STAT", ".relics[0]"),
        ("character_stat", "NON_FINITE_STAT", ".stats"),
    ],
)
async def test_other_build_checks_make_no_http_requests(character, problem, code, path):
    if problem == "level":
        character.level = 81
    elif problem == "eidolon":
        character.eidolons_unlocked = 7
    elif problem == "light_cone":
        character.light_cone = LightCone(id=23057, superimpose=1, level=81, name="Test", stats=[])
    elif problem == "relic_shape":
        character.relics[0].stats = []
    elif problem == "relic_stat":
        character.relics[0].stats[0].value = float("nan")
    else:
        character.stats = {"Speed": Stat(type="Speed", value=float("inf"))}

    def handle(req):
        pytest.fail(f"Unexpected HTTP request to {req.url.path}")

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(NotEligibleError) as exc:
            await client.benchmark(character)
    assert (exc.value.code, exc.value.path) == (code, f"mainCharacter.character{path}")


async def test_valid_replacements_can_make_an_ineligible_character_eligible(
    character, capabilities, result
):
    relics = character.relics
    character.relics = []
    character.level = 60
    calls = []

    def handle(req):
        calls.append(req.url.path)
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        parsed = BenchmarkRequest.model_validate_json(req.content)
        assert parsed.mainCharacter.character.relics == relics
        assert parsed.mainCharacter.character.level == 60
        assert parsed.mainCharacter.character.light_cone is None
        return httpx.Response(200, json=result)

    async with Client(transport=httpx.MockTransport(handle)) as client:
        await client.benchmark(character, relics=relics)

    assert calls == ["/api/capabilities", "/api/benchmark"]
    assert character.relics == []


@pytest.mark.parametrize("swap", [False, True])
def test_prepared_build_can_be_edited_independently(character, swap):
    source = build_request(character).mainCharacter
    team = [
        ConfiguredTeammate(characterId=member, relicSetId=None, ornamentSetId=None)
        for member in ("1511", "1502", "1503")
    ]
    main = CustomMain(eidolon=1, lightcone=None, superimposition=1)
    request = build_request(
        source, team=team, relics=character.relics if swap else None, custom_main=main
    )

    request.mainCharacter.meta.schema_version = 99
    request.mainCharacter.character.relics[0].stats[1].value = 0.6
    request.team[0].characterEidolon = 4
    request.customMain.eidolon = 2

    assert source.meta.schema_version == 1
    assert character.relics[0].stats[1].value == 0.11664
    assert team[0].characterEidolon == 0
    assert main.eidolon == 1


async def test_version_warning_does_not_block_and_concurrent_calls_share_preflight(
    character,
    capabilities,
    result,
):
    capabilities["supportedHoyoPyVersion"] = "99.3.1"
    calls = []

    async def handle(req):
        calls.append(req.url.path)
        if req.method == "GET":
            await asyncio.sleep(0)
            return httpx.Response(200, json=capabilities)
        return httpx.Response(200, json=result)

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.warns(HoyoVersionWarning) as seen:
            outputs = await asyncio.gather(client.benchmark(character), client.benchmark(character))
        assert len(seen) == 1
        assert client.hoyo_py_version in str(seen[0].message)
        assert "99.3.1" in str(seen[0].message)
        assert outputs[0].benchmark.grade == outputs[1].benchmark.grade == "S"
        assert calls == ["/api/capabilities", "/api/benchmark", "/api/benchmark"]
        capabilities["supportedHoyoPyVersion"] = client.hoyo_py_version
        fresh = await client.get_capabilities(refresh=True)
        assert fresh.supportedHoyoPyVersion == client.hoyo_py_version
        fresh.supportedHoyoPyVersion = "edited"
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            await client.benchmark(character)
        assert calls.count("/api/capabilities") == 2


@pytest.mark.parametrize(
    "detail",
    [
        [
            {
                "path": "body.mainCharacter.character.relics.0.stats",
                "code": "missing",
                "message": "Invalid field.",
            }
        ],
        {
            "path": "mainCharacter.meta.schema_version",
            "code": "UNSUPPORTED_FETCH_SCHEMA",
            "message": "Unsupported.",
        },
    ],
)
async def test_model_rejection_includes_both_versions_and_diagnostics(
    character, capabilities, detail
):
    capabilities["supportedHoyoPyVersion"] = "0.2.0b3"

    def handle(req):
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        return httpx.Response(422, json={"detail": detail}, headers={"X-Request-ID": "request-x"})

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.warns(HoyoVersionWarning), pytest.raises(ModelMismatchError) as exc:
            await client.benchmark(character)
        error = exc.value
        assert error.hoyo_py_version == client.hoyo_py_version
        assert error.supported_hoyo_py_version == "0.2.0b3"
        assert error.api_version == capabilities["apiVersion"]
        assert error.request_id == "request-x"
        assert error.status_code == 422
        for text in (
            "model mismatch",
            client.hoyo_py_version,
            "0.2.0b3",
            capabilities["apiVersion"],
        ):
            assert text in str(error)


@pytest.mark.parametrize(
    "code,path",
    [
        ("INCOMPLETE_OR_DUPLICATE_RELIC_SLOTS", "mainCharacter.character.relics"),
        ("UNKNOWN_CHARACTER", "team[1]"),
        ("missing", "body.team.0.characterId"),
    ],
)
async def test_game_or_team_error_is_not_a_model_mismatch(character, capabilities, code, path):
    def handle(req):
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        return httpx.Response(
            422, json={"detail": {"code": code, "path": path, "message": "Rejected."}}
        )

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(APIError) as exc:
            await client.benchmark(character)
        assert type(exc.value) is APIError
        assert exc.value.code == code
        assert exc.value.path == path
        assert exc.value.details[0].message == "Rejected."


async def test_positional_team_relics_and_custom_main(character, capabilities, result):
    team = [
        ConfiguredTeammate(characterId=i, relicSetId=None, ornamentSetId=None)
        for i in (1511, 1502, 1503)
    ]
    relics = character.model_copy(deep=True).relics
    relics[0].stats[1].value = 0.234
    main = CustomMain(eidolon=3, lightcone=23057, superimposition=1)

    def handle(req):
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        parsed = BenchmarkRequest.model_validate_json(req.content)
        assert dict(req.url.params) == {"team": "true", "customMain": "true"}
        assert parsed.customMain.lightcone == "23057"
        assert parsed.team == team
        assert parsed.mainCharacter.character.relics[0].stats[1].value == 0.234
        return httpx.Response(200, json=result)

    async with Client(transport=httpx.MockTransport(handle)) as client:
        await client.benchmark(character, team, relics, main)
    assert character.relics[0].stats[1].value != 0.234


async def test_equal_pep440_versions_and_rejected_source_schema(
    character, capabilities, monkeypatch
):
    monkeypatch.setattr("hoyo.__version__", "1.0.0")
    capabilities["supportedHoyoPyVersion"] = "1.0"

    def handle(req):
        if req.method == "GET":
            return httpx.Response(200, json=capabilities)
        return httpx.Response(
            422,
            json={
                "detail": {
                    "code": "UNSUPPORTED_FETCH_SCHEMA",
                    "path": "mainCharacter.meta.schema_version",
                    "message": "Unsupported source schema.",
                }
            },
        )

    async with Client(transport=httpx.MockTransport(handle)) as client:
        with warnings.catch_warnings(), pytest.raises(ModelMismatchError) as exc:
            warnings.simplefilter("error")
            await client.benchmark(character)
        assert exc.value.hoyo_py_version == "1.0.0"
        assert exc.value.supported_hoyo_py_version == "1.0"
        assert exc.value.sdk_version == client.sdk_version
