# Request models

The SDK and API use the same Pydantic contract definitions. Methods accept Python-style keyword arguments such as `custom_main`. Model attributes keep API names such as `customMain` so they match the [Swagger examples](https://hsr-optimizer-api.onrender.com/docs).

```python
from hsr_opt import (
    BenchmarkRequest, ConfiguredTeammate, CustomMain,
    FetchCharacterEnvelope, build_request,
)
```

## BenchmarkRequest

Use `build_request()` for a fetched object. The returned request owns a deep copy of the character, team, relics and overrides, so you can edit it without changing your inputs. To reuse a saved optimizer request, load the JSON body with `BenchmarkRequest.model_validate_json(...)` and pass it to `await client.benchmark(request)`.

| Field | Type | Contract |
| --- | --- | --- |
| `schemaVersion` | `int` | Defaults to 1. |
| `mainCharacter` | `FetchCharacterEnvelope` | Required even when main overrides are present. |
| `engineCharacterId` | Optional `str` | Exact kit ID from the character catalog. |
| `scoringMode` | `ScoringMode` | Defaults to `"auto"`. |
| `team` | Optional list of `ConfiguredTeammate` | Exactly three entries when configured. |
| `customMain` | Optional `CustomMain` | Applies overrides across all reference simulations. |

## FetchCharacterEnvelope

The SDK accepts both `EnkaCharacter` and `OwnedCharacter` through the shared `CharacterSnapshot` protocol. A detailed `Character` also works. The envelope groups a hoyo-py `ResponseMeta` with the character, UID string and player object.

To work with an existing hoyo-py single-character JSON snapshot, parse the envelope first.

```python
from hsr_opt import BenchmarkRequest, FetchCharacterEnvelope, build_request


def prepare_saved_build(snapshot_json: str) -> BenchmarkRequest:
    snapshot = FetchCharacterEnvelope.model_validate_json(snapshot_json)
    return build_request(snapshot)
```

The client projects the envelope to `meta.provider`, `meta.language`, `meta.schema_version`, a redacted UID, an empty player object and the character. It keeps the original build's relic details, including the provider's precision. Avoid attaching private data to character fields. A model dump of an envelope you constructed yourself can contain your original profile.

## ConfiguredTeammate

Each teammate describes one preset. A default team's `configuredTeam` list already contains these models.

| Field | Type | Contract |
| --- | --- | --- |
| `characterId` | `str` | Required exact kit ID. |
| `characterEidolon` | `int` | 0–6, defaults to 0. |
| `lightCone` | Optional `str` | Light cone matching the character's path, or `None`. |
| `lightConeSuperimposition` | `int` | 1–5, defaults to 1. |
| `relicSetId` | `str` or `None` | Required. A selectable cavern set or an explicit empty selection. |
| `ornamentSetId` | `str` or `None` | Required. A selectable planar set or an explicit empty selection. |
| `relicSetState` | `"oneStack"`, `"twoStacks"` or `None` | Must match the chosen set's advertised state. |

## CustomMain

All three fields are required. `eidolon` is an integer from 0 to 6. `lightcone` is the light cone ID or `None`. `superimposition` is an integer from 1 to 5. Use 1 when unequipping the light cone.

```python
from hsr_opt import CustomMain

unequipped = CustomMain(eidolon=2, lightcone=None, superimposition=1)
```

Omitting `custom_main` keeps the fetched configuration. The SDK preserves an explicit null light cone when submitting an override.

## Relics

Use `Relic` from `hoyo.games.hsr.models.character`. Each piece must have the correct slot, item ID, rarity, level, main stat and up to four substats. The API requires all six slots at five stars and +15. The character's equipped items are the default. A `relics=` replacement updates `mainCharacter.character.relics` on a copy. See [comparing relics](../guides/advanced-usage.md#compare-relics-and-main-character-overrides).
