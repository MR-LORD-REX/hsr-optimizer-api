# Updated hoyo-py findings

Reviewed **11 December 2026** against `hoyo-py` **0.1.0b2**, commit `b9a043c1acffe0d0086702e6f852afa6676fc2ea`. The library was inspected and used for fresh live reads; no cross-repository source changes were made.

All eight common showcase builds matched observed character/kit/eidolon/light-cone/relic identities, levels, roll counts, and displayed-value intervals. Evidence is [the sanitized capture](runs/showcase-pairs.sanitized.json), [independent simulation controls](runs/provider-score-comparison.json), and [actual API examples](http/index.json). Template relic IDs are not immutable instance IDs.

## Still required: inactive relic preview handling

Raw HoYoLAB `properties` contains `is_preview`. Three unfinished relics outside the showcase, belonging to character `1201`, contain one forecast property each. The normalized model currently includes those properties in active `Relic.stats`/substats and roll counts, but loses the preview flag.

This is a real correctness issue: a consumer receiving only the normalized build cannot distinguish an equipped stat from a forecast upgrade. None of the 48 showcased +15 relics has previews, so the current comparison is unaffected. The API's initial six five-star +15 requirement prevents the captured unfinished cases; it does not fix the producer.

Update the owner parser to exclude previews from active stats and active roll counts. If rendering forecasts is useful, expose a separate `preview_sub_stats` collection preserving raw text/count/status. Do not leave count lists aligned to the old unfiltered positions. Expose a safe issue/completeness indicator if source data cannot be classified.

Acceptance:

- A +0 relic with three active properties and one preview returns three active substats.
- `main_stat`, `sub_stats`, active totals and active roll counts exclude the forecast.
- A serialized/deserialized model preserves preview status or the separate preview collection.
- A client can safely build the active character without obtaining raw HoYoLAB data again.

Relevant sources: `src/hoyo/games/hsr/parsers/characters.py`, `src/hoyo/_vendor/enka_hsr/character.py`. Capture evidence: `producerIssues.previewExamples`.

## Source precision: preserve uncertainty

HoYoLAB `times` and current `roll_count` count total contributions, including the initial stat. Upgrade arrows are `max(roll_count - 1, 0)`. The updated model exposes useful per-stat counts; preserve their association with the stat.

HoYoLAB does **not** provide exact Enka `subAffixList.step` quality. Rounded displayed values plus counts can constrain candidate affixes, but often do not identify a unique aggregate tier and never recover chronological roll history. Keep unknown step quality null; do not manufacture an Enka-format exact affix record or copy values from another provider.

For a future schema, expose numerical provenance/precision explicitly per stat: exact-affix versus displayed value, original display text, decimal resolution, and inference status if inference is added. Current models retain raw display values and useful native fields but do not supply a universal precision label; the API derives its label from retained affix/display evidence.

Do not adjust relic values to force their sum to the separately displayed character total. Those observations have different precision. For example, Silver Wolf's HoYoLAB total shows SPD 204 while the independent relic reconstruction used by Fribbels is about 202.832. Cyrene's SPD 189.2121 versus 186.3120 crosses a floored trace scaling count, causing 5.1322% damage drift. This is source precision loss, with a real simulation effect, rather than a missing-stat repair opportunity.

## Freshness and partial-build diagnostics

Keep native observation timestamps where available, and distinguish them from `ResponseMeta.fetched_at`, which marks model construction and can also change on cached transport data. Expose explicit missing metadata/build issues rather than silent placeholders. A successful response or complete-looking six-slot model alone cannot establish freshness.

The API compares source-owned snapshots independently and returns their provenance. It does not fetch accounts, merge providers, or assert exact build equivalence solely from template item IDs. Future tests should include partial gear, unlevelled characters/light cones, missing metadata, unsupported kits, and stale showcase observations.

## Fixed in the updated library

- All **48/48** owner relics resolve actual set IDs/names. The old `set_id=0` claim is obsolete for these fixtures.
- Enka and owner enhanced kits resolve `1005b1` and `1307b1`; the former `enhancedId` alias loss is fixed. Conflicting raw/canonical aliases still deserve explicit rejection at the consumer boundary.
- Per-stat `roll_count` is available; HoYoLAB counts match Enka contributions on all compared relics.
- Observed SPD formatting boundary cases, including 2.3/9.2, are fixed.
- Traces retain trained level/eidolon bonus information; affinity records retain unlocked IDs. Acheron's EX1 is applied in both controlled simulations.
- Equipped relic/planar sets and preferred stats are available for rendering. The simulator uses its own authoritative catalog/effects.

## API responsibilities

The API must apply main eidolon/light-cone/superimposition overrides consistently, intersect unlocked affinity flags with Fribbels supported flags, validate exact enhanced IDs/set effects, and disclose max character/light-cone/trace normalization. These are consumer simulation policies, not producer bugs. Matching four-piece/two-piece sets are optional. The six five-star +15 gate concerns fidelity: native benchmarking reconstructs max five-star main stats even for incomplete gear ([native probes](runs/gear-support.json)).

Response stat keys/types now follow the producer's final-stat naming, relic scores carry its numeric position `type`, and selected teammate sets include direct icons. `deltaStats` must use the effective native out-of-combat build rather than subtracting the original provider totals; this matters when an LC/eidolon override or HoYoLAB precision changes those totals.

The fetched final character stats must not be added on top of relic/light-cone/trace reconstruction. Teammates stay preset selections without custom stats. Keep the rendering and fetching library independent of simulator uptime.
