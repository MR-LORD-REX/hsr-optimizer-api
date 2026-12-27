# Output models

Import response classes from `hsr_opt.models`. The top-level package also exports `BenchmarkResponse`. All responses are Pydantic models, including nested entries.

```python
from hsr_opt import BenchmarkResponse


def summarize(result: BenchmarkResponse) -> None:
    score = result.benchmark
    if score.scorePercent is None:
        print("Score unavailable", score.unavailableReason)
    else:
        print(f"{score.mode}: {score.scorePercent:.2f}% ({score.grade})")
    for stat in result.deltaStats.values():
        print(stat.name, stat.formatted_value, stat.delta_value)
    for warning in result.warnings:
        print(warning.code, warning.message)
```

## BenchmarkResponse

| Field | Model or value | How to use it |
| --- | --- | --- |
| `benchmark` | `BenchmarkValues` | Display score, grade, mode, eligibility and reference values. |
| `mainCharacterUsed` | `MainCharacterUsed` | Effective character ID, icon, eidolon, light cone ID, light cone icon and superimposition. |
| `mainCharacterChanges` | `MainCharacterChanges` | Compare `original` and `effective` configurations, `applied`, `changedFields`, and unlocked versus supported affinity IDs. |
| `teamMode`, `teamUsed` | `"default"` or `"configured"`, list of `EffectiveTeammate` | Show the actual preset teammates and their equipment effects. |
| `combatStats` | Dictionary of `StatValue` | Main character's pre-combat totals, signed changes and simulated totals. |
| `deltaStats` | Dictionary of `DeltaStatValue` | Every combat row with a nonzero `added_value`, including decreases. |
| `primaryActionStats` | Dictionary of `StatValue` | Stats for the specific action and acting entity identified by `primaryActionId` and `primaryEntityId`. |
| `relicScores` | List of `RelicScore` | One item per equipped position. |
| `comboDamage`, `damageDistribution` | Optional number and list of `DamageStep` | See the rotation total where available and each action's contribution. |
| `assumptions`, `warnings` | Strings and `Issue` objects | Explain simulation assumptions, unsupported effects or rounded source values. Each issue has `code` and `message`. |

`characterId` is the engine kit ID. `sourceProvider` identifies Enka or HoYoLAB. `valuePrecision` can be `"exact_affix"`, `"display"`, `"mixed"` or `None`. `normalizationPolicy` is currently `"fribbels_max"`.

Record `requestId` for diagnostics. Use `inputHash`, `configurationHash`, `schemaVersion`, `engineRevision`, `dataVersion` and `assumptionsVersion` to track how a calculation was produced.

## Score and breakpoints

`BenchmarkValues.mode` selects DPS, buffer, heal or shield scoring. Read `metric` and `unit` before formatting a numeric result. `actualValue` includes scoring penalties. `rawOutputValue` can show positive output even when a hard breakpoint produces zero.

The reference values are `baselineValue`, `benchmarkValue` and `perfectionValue`. `effectiveSpeedTarget` is the speed target used when available. **Display `scorePercent` and `grade`**. A score of 100 means the benchmark reference and scores above 100 are possible. `rawScorePercent` is a diagnostic.

| `eligibility` | Interpretation |
| --- | --- |
| `eligible` | Display the score and grade directly. |
| `penalized` | A scaled penalty applies. Show the score with failed thresholds. |
| `failedBreakpoint` | A zero-output penalty gives 0% and grade F. |
| `notScoreable` | Score and grade are `None`. Display `unavailableReason`. |

`breakpointStatus` is a `BreakpointStatus` with `hardPassed` and a list of `BreakpointFailure` objects. Each failure identifies `statId`, `severity`, `threshold`, `actualValue`, `unit` and `penaltyEffect`.

## Stats, relics and action details

For a character card, read `combatStats` by hoyo-py keys such as `Speed`, `MaxHP` and `CriticalChance`. Display `formatted_value` as the headline and highlight it when `added_value != 0`. Use `name` and `icon` for the label.

- `base_value` is the Enka or HoYoLAB total, including equipment. Fribbels supplies any missing totals. Changing the main character's light cone or superimposition switches all bases to the recalculated Fribbels build. An eidolon-only override keeps provider totals.
- `added_value` is `value - base_value`. Each changed row also appears in `deltaStats` with the same amount in `delta_value`. Rounded HoYoLAB inputs can contribute to this difference.
- `value` is the simulated total. When `is_percentage` is true, the numeric fields use ratios. For example, a base of 0.25 and a change of 0.10 give a total of 0.35, displayed as 35.0%.

The main character's CRIT and matching elemental damage include boosts from their primary damage hit. Other totals use the final default action. When a memosprite performs the primary hit, its values appear in `primaryActionStats`. Primary action rows have null `base_value` and `added_value`.

A `RelicScore` exposes `type` (1–6), `slot`, `itemId`, `setId`, `icon`, `scorePercent`, `grade` and `mainStatCorrect`. Join by slot type to match the original character without relying on list order.

```python
from hoyo.games.hsr.models.character import Character
from hsr_opt import BenchmarkResponse


def show_relics(build: Character, result: BenchmarkResponse) -> None:
    equipped = {int(piece.type): piece for piece in build.relics}
    for score in result.relicScores:
        print(score.slot, equipped[score.type].name, score.grade)
```

If you tested replacement relics, use the prepared request's `mainCharacter.character` for this lookup. A `DamageStep` identifies the action through `actionIndex`, `actionId` and `actionType`, plus `outputCategory`, `value` and nullable `sharePercent`.

## Teams and catalogs

| Response | Fields to use |
| --- | --- |
| `DefaultTeamResponse` | `characterId`, `selectedMode`, `supportedModes`, `available`, `reason`, `teammates` and the reusable `configuredTeam`. |
| `CharacterCatalogResponse` | `characters` contains `CatalogCharacter` objects with kit `id`, `baseId`, `variant`, name, icon, rarity, path, element, release flags and benchmark modes. |
| `LightConeCatalogResponse` | `lightCones` contains `CatalogLightCone` objects with ID, name, icon, rarity, path and `unreleased`. |
| `PathsResponse` and `ElementsResponse` | `paths` and `elements` contain `PathEntry` and `ElementEntry` objects with `id`, `name` and `icon`. |
| `SetsResponse` | `sets` contains `CatalogSet` entries. Check `category`, `teammateSelectable` and `teammateOptions`. Each `SetEffectOption` gives `selectorId`, `state`, `label`, `assumedPieces` and `nonstackable`. |
| `StatsResponse` | `stats` contains `CatalogStat` entries with `id`, `name`, `icon` and `unit` (`flat` or `ratio`). |

`EffectiveTeammate` includes character and light cone IDs, icons, eidolon, superimposition, `buffsSource` and a list of `EffectiveSetEffect`. Its `selectedRelicsSet` and `selectedPlanarSet` are optional `SelectedTeammateSet` objects. Use their name, icon, pieces, state and source for display. For new requests, start from the `ConfiguredTeammate` objects in `configuredTeam`.

## Service and error models

- `CapabilitiesResponse` exposes [version information](../guides/versions-and-errors.md), scoring and team modes, normalization policies, teammate limits and supported customization flags.
- `HealthResponse.status` is `"live"`, `"ready"` or `"unavailable"`. `readyWorkers` may be `None`. The readiness endpoint's modeled 503 response returns an unavailable health object.
- `ErrorResponse.detail` contains one or more `ErrorDetail` objects. The SDK raises an [API exception](../guides/versions-and-errors.md#handle-a-rejection) with a normalized `details` list.

## Save or reload a result

```python
from hsr_opt import BenchmarkResponse


def round_trip(result: BenchmarkResponse) -> BenchmarkResponse:
    serialized = result.model_dump_json(indent=2)
    return BenchmarkResponse.model_validate_json(serialized)
```

Use `result.model_dump(mode="json")` for a JSON-compatible dictionary or `BenchmarkResponse.model_json_schema()` to inspect all nested fields.
