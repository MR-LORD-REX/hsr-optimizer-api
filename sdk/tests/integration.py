"""Optional local integration checks using the installed API and built Node worker.

Run explicitly with python -m pytest sdk/tests/integration.py after server setup.
"""

import hoyo
import httpx
import pytest
from hsr_opt import (
    Client,
    CustomMain,
    HoyoVersionWarning,
    ModelMismatchError,
    build_request,
)

from api.main import create_app
from api.settings import Settings


@pytest.fixture
async def client():
    app = create_app(Settings(api_key="test-only", cache_entries=0))
    async with (
        app.router.lifespan_context(app),
        Client(
            "http://testserver",
            api_key="test-only",
            transport=httpx.ASGITransport(app=app),
        ) as optimizer,
    ):
        yield optimizer


async def test_default_and_configured_builds(client, character):
    assert (await client.get_readiness()).status == "ready"
    info = await client.get_capabilities()
    assert info.supportedHoyoPyVersion == client.hoyo_py_version
    assert (await client.get_liveness()).status == "live"

    preset = await client.get_default_team(character)
    assert preset.available and len(preset.configuredTeam) == 3
    first = await client.benchmark(character)
    assert first.teamMode == "default"
    assert first.engineRevision == info.engineRevision
    assert len(first.relicScores) == 6

    sets = await client.get_available_sets("relic")
    choice = next(
        item
        for item in sets.sets
        if any(option.state == "twoStacks" for option in item.teammateOptions)
    )
    team = preset.configuredTeam
    team[0].relicSetId = choice.id
    team[0].relicSetState = "twoStacks"
    main = CustomMain(eidolon=1, lightcone=None, superimposition=1)
    result = await client.benchmark(character, team, character.relics, main)
    assert result.teamMode == "configured"
    assert result.teamUsed[0].selectedRelicsSet.state == "twoStacks"
    assert result.mainCharacterUsed.eidolon == 1
    assert result.mainCharacterChanges.changedFields == ["eidolon"]
    assert result.requestId != first.requestId
    assert character.eidolons_unlocked == 0


async def test_rejected_source_schema_includes_versions(client, character):
    request = build_request(character)
    request.mainCharacter.meta.schema_version = 99
    with pytest.raises(ModelMismatchError) as exc:
        await client.benchmark(request)
    assert exc.value.code == "UNSUPPORTED_FETCH_SCHEMA"
    assert exc.value.hoyo_py_version == client.hoyo_py_version
    assert (
        exc.value.supported_hoyo_py_version
        == (await client.get_capabilities()).supportedHoyoPyVersion
    )


async def test_hoyolab_character_uses_the_same_worker(client, character):
    character.provider = "hoyolab"
    result = await client.benchmark(character)
    assert result.sourceProvider == "hoyolab"
    assert len(result.relicScores) == 6
    assert any(issue.code == "DISPLAY_PRECISION" for issue in result.warnings)


async def test_changed_character_model_warns_then_reports_rejected_field(
    client, character, monkeypatch
):
    server_version = (await client.get_capabilities()).supportedHoyoPyVersion
    monkeypatch.setattr(hoyo, "__version__", "99.0.0")
    # Simulate a future normalized character that omits a required wire field.
    del character.traces
    with pytest.warns(HoyoVersionWarning), pytest.raises(ModelMismatchError) as exc:
        await client.benchmark(character)
    assert exc.value.status_code == 422
    assert exc.value.hoyo_py_version == "99.0.0"
    assert exc.value.supported_hoyo_py_version == server_version
    assert exc.value.path.startswith("body.mainCharacter.character.")
    assert server_version in str(exc.value) and "99.0.0" in str(exc.value)
