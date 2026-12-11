# Consistency and card-renderer suggestions

Updated 11 December 2026. This document separates the response changes requested now from possible later additions. The API evaluates a preset Fribbels rotation; the fetching library remains the owner of the original character/artwork/profile data.

## Response conventions to keep

- Use the same stat dictionary keys and `type` values as `hoyo-py`/Enka: for example `MaxHP`, `Attack`, `Defence`, `Speed`, and `CriticalChance`. Render by the stable key, not the translated `name`.
- Stat objects use `base_value`, `added_value`, `value`, `name`, one `icon`, `is_percentage`, and `formatted_value`. Percentage values remain ratios; `0.852` means 85.2%. Relic and benchmark `scorePercent` and distribution `sharePercent` remain percentage points.
- For HP/ATK/DEF/SPD, `base_value` is the simulator's effective character/light-cone base contribution. `added_value = value - base_value` includes gear and battle additions. Percentage rows leave these two fields null, matching the producer model's available decomposition. Neither field alone is the amount gained in battle.
- `deltaStats` contains only changed battle stats, with their full combat-stat object and a signed `delta_value`. Compare against the simulator's effective out-of-combat build, including custom-main overrides, rather than the fetched original totals. This avoids treating an LC/eidolon swap or HoYoLAB rounding as a battle buff. Use the full numeric delta to decide increases/decreases; formatted text is for display.
- Keep main-character combat stats separate from primary-action/entity stats. A memosprite's CR/CD must not overwrite its owner's canonical stat dictionary. Preserve action/entity identity when showing action-specific values.
- `SPRatio` follows the producer's total energy-regeneration convention: native Fribbels bonus `ERR=0.194` becomes `SPRatio=1.194`. Do not display it as a 19.4% total. Canonical final stats exclude intermediate HP%/ATK%/DEF%/SPD% totals.
- Every relic score carries both numeric `type` (1 head, 2 hands, 3 body, 4 feet, 5 planar sphere, 6 link rope) and the existing `slot`. Join scores to `hoyo-py` relics by position first. Item IDs describe templates and can repeat; they are not unique owned relic instances.
- Teammate `selectedRelicsSet` and `selectedPlanarSet` contain the actual selected set's identity/name/icon and effect context. Null explicitly means no selected set. These describe preset set effects, not a fetched teammate relic inventory.
- Keep exact engine kit IDs as strings, including enhanced suffixes such as `1005b1`. Preserve the fetching library's numeric base ID separately; do not change the original model's ID to simulate a variant.

The API does not require a matching four-piece relic set or a matching two-piece planar set. Mixed gear can be benchmarked. Its current six five-star +15 requirement is an adapter fidelity/preview policy: Fribbels' benchmark reconstruction uses max five-star main stats, which can otherwise manufacture contributions for missing or unfinished gear. Ten native probes, including rainbow gear and an empty equipment map, completed; a missing head still acquired 705.6 HP. See [the measured evidence](src/runs/gear-support.json).

Combat stats describe the native final default-action self snapshot, not every moment in battle. `primaryActionStats` has its own identified action/entity. A renderer should label these contexts when the character's buffs vary by action.

## Rendering workflow

1. Fetch and retain the full `hoyo-py` character snapshot.
2. Start the base card and request the benchmark concurrently.
3. Render the base card from the original snapshot, using its preferred icons/artwork and existing relic details.
4. Use `combatStats` for a complete combat panel; use `deltaStats` for a smaller buff/debuff panel. Keep a separate indication when `customMain` changed the simulated character.
5. Join `relicScores` by numeric `type`; render the teammate's selected set icons directly from the response.
6. Apply an overlay only to the snapshot/configuration that requested it. If the API fails or times out, finish the base card and omit the simulation overlay.

## Useful future additions

- Add an explicit display-order list for canonical stats and relic positions. This lets PIL and web renderers share an order instead of relying on JSON dictionary order.
- Add localization support or a documented English-label policy. Stable stat IDs should stay unchanged when display names are translated; icons should remain valid across locales.
- Return a renderer-facing snapshot token supplied by the caller, or expose the canonical input-hash algorithm. `requestId` identifies a request, while `inputHash` and `configurationHash` identify content/configuration; none should be treated as a player ID.
- Provide a small Python client/model package for this API, or reuse generated response models in the card renderer. Keep the API's calculation models separate from the fetching library's player/build models.
- Publish a versioned stat/position mapping and response schema. The current changes are being made before deployment; once consumers depend on a contract, changes to keys, units, or delta semantics should be versioned.
- Consider returning effective out-of-combat stats if renderers need an original-versus-custom-versus-combat comparison. The existing fetched totals refer to the original build and should not be relabelled as the overridden build's totals.
- If the delta panel needs direct text without formatting, consider a separate signed `formatted_delta_value`. Keep the existing `formatted_value` as the combat total so the same stat object remains usable in a full combat panel.
- Preserve compact warnings for source precision, normalization, unsupported affinity, and breakpoint penalties. A card can show a small approximation indicator instead of implying exact parity between Enka and HoYoLAB.
- Treat benchmark grade, relic grade, and benchmark eligibility as separate concepts. A source can cross a grade boundary even when its numerical difference is small, and a breakpoint penalty is more significant than ordinary rounding drift.
- Cache downloaded images by immutable URL with a size/time budget and a local placeholder. Renderer image failure should not make a valid simulation result unusable.
- Before supporting unfinished gear, fix HoYoLAB preview filtering in `hoyo-py` and define whether benchmarking uses equipped main-stat values or explicitly maximized gear. Do not infer missing active substats or affix-quality steps from rounded display values.

These future additions are suggestions, not new required fields or custom teammate-stat functionality.
