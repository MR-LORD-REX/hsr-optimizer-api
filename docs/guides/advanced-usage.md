# Advanced usage

Each example takes an open `Client` and a detailed hoyo-py `Character`. If you have a single-character fetch result, its `.character` is the detailed build. You can pass the full fetch result directly to `benchmark()` to keep its language and source schema.

## Find supported builds

Choose a scoring mode advertised for the exact character kit. The engine may have multiple variants for a base character.

```python
from hsr_opt import Client


async def find_kits(client: Client, character_id: int) -> None:
    catalog = await client.get_available_characters(include_beta=False)
    for kit in catalog.characters:
        if kit.baseId == str(character_id):
            print(kit.id, kit.name, kit.supportedBenchmarkModes)
            print("Default", kit.defaultBenchmarkMode, "Deprecated", kit.deprecated)
```

With `scoring_mode="auto"`, the engine picks the default configuration. To choose another configuration, pass `"dps"`, `"buffer"`, `"heal"` or `"shield"`. If the source reports an enhanced kit without its exact ID, take the matching variant from the catalog and pass `engine_character_id=kit.id`.

## Customize a preset team

The default-team response has two views. Use `teammates` for display and `configuredTeam` for editing. A teammate has preset buffs, an optional light cone, an eidolon, and selectable relic and planar set effects. Custom teammate stat blocks are unsupported.

```python
from hoyo.games.hsr.models.character import Character
from hsr_opt import BenchmarkResponse, Client


async def try_two_stacks(
    client: Client, build: Character
) -> BenchmarkResponse:
    preset = await client.get_default_team(build)
    if not preset.available or len(preset.configuredTeam) != 3:
        raise ValueError(preset.reason or "Choose three teammates manually.")

    catalog = await client.get_available_sets("relic")
    choice = next(
        item for item in catalog.sets
        if item.teammateSelectable
        and any(option.state == "twoStacks" for option in item.teammateOptions)
    )
    team = [member.model_copy() for member in preset.configuredTeam]
    team[0].relicSetId = choice.id
    team[0].relicSetState = "twoStacks"
    return await client.benchmark(build, team=team)
```

Use the in-game `CatalogSet.id` as `relicSetId` or `ornamentSetId`. The engine resolves the corresponding `selectorId`. Use the state exactly as advertised. A selection with no state uses `None`. To clear a relic set, clear both the ID and the state.

## Build a team from scratch

This example uses a main character with ID `1506`. Choose three distinct characters who also differ from the main character. Kit variants of the same character share an identity.

```python
from hsr_opt import ConfiguredTeammate

team = [
    ConfiguredTeammate(
        characterId="1511",
        lightCone="23065",
        lightConeSuperimposition=1,
        characterEidolon=0,
        relicSetId="121",
        relicSetState="twoStacks",
        ornamentSetId="310",
    ),
    ConfiguredTeammate(characterId="1502", relicSetId=None, ornamentSetId=None),
    ConfiguredTeammate(characterId="1503", relicSetId=None, ornamentSetId=None),
]
```

Pass `team=team` to `client.benchmark(...)`. Check the live catalogs before hardcoding IDs. Filter `(await client.get_available_lightcones()).lightCones` by `cone.path.id == kit.path.id` to find compatible light cones. For planar effects, call `await client.get_available_sets("ornament")` and keep entries with `teammateSelectable`.

## Compare relics and main-character overrides

Change one variable per benchmark to see its effect. A replacement set consists of six complete hoyo-py `Relic` objects. To replace just one item, keep the other five from the current build.

```python
from hoyo.games.hsr.models.character import Character, Relic
from hsr_opt import Client, CustomMain, build_request


async def compare(client: Client, build: Character, candidate: Relic) -> None:
    original = await client.benchmark(build)

    pieces = [candidate if r.type == candidate.type else r for r in build.relics]
    alternative = build_request(build, relics=pieces)
    swapped = await client.benchmark(alternative)

    cone = build.light_cone
    overrides = CustomMain(
        eidolon=min(6, build.eidolons_unlocked + 1),
        lightcone=str(cone.id) if cone else None,
        superimposition=cone.superimpose if cone else 1,
    )
    upgraded = await client.benchmark(build, custom_main=overrides)

    for label, result in [("Current", original), ("Relic", swapped), ("Eidolon", upgraded)]:
        print(label, result.benchmark.scorePercent, result.benchmark.eligibility)
    print(upgraded.mainCharacterChanges.changedFields)
```

The SDK uses a copy for the replacement equipment. Fribbels calculates stats from those pieces. The original character remains available for comparison. To unequip the main character's light cone, set `lightcone=None` and `superimposition=1`.

!!! tip "Compare like with like"
    Use the same character kit, scoring mode, team and engine revision for relic comparisons. An eidolon or team change can also change reference values. Look at `actualValue`, `benchmarkValue` and `eligibility` together with the score.

See the [request field reference](../reference/request-models.md) for all constraints and [output models](../reference/output-models.md) for the effective team, overrides and stat changes.
