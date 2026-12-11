# Major game-update checklist

The daily workflow updates the Fribbels submodule pointer and its checked-in revision/source-digest record together. It does not prove adapter compatibility. Rebuild and verify the new revision before deploying; the bundled engine revision is fixed at build time. For a manual submodule update, run `node src/deploy/engine_pin.mjs` and commit `src/deploy/engine-pin.json` with the pointer. Render builds use that record when Git metadata is absent and reject stale source content.

## What usually updates automatically

New characters, light cones, set metadata, beta flags and default benchmark teams come from the pinned optimizer registries. Path/element catalogs also read its `PathNames`/`ElementNames`. Once upstream implements a kit and scoring mode, the service can expose it without hardcoding every new character. A known character with no scoring configuration remains unavailable for main-character benchmarking.

## New path or element

- Confirm Fribbels includes the new path/element, character and light-cone conditionals, matching-path checks and real icons. Rebuild the submodule dependencies and worker.
- Confirm `hoyo-py` recognizes producer enum values, character/light-cone metadata and icons. Update its dependency pin in `src/pyproject.toml` if the normalized models changed.
- For a **new element**, update the final stat definition and primary-action element mapping in `src/worker/statProjection.ts`. Adding only the upstream element can leave its damage-boost stat absent from the response.
- Check `/api/availablePaths`, `/api/availableElements`, `/api/availableCharacters` and `/api/availableLightcones`, plus a compatible and incompatible light-cone request.

## New stat or changed units

- Update `battleStatDefinitions` in `src/worker/statProjection.ts`: canonical `hoyo-py` key/type, engine register, name, icon, flat/ratio marker and formatting.
- Review the relic-property aliases/conversion in `src/worker/engine.ts`. New combat totals and relic inputs are different property spaces; do not map a flat relic bonus to a final stat merely because they share a label.
- Confirm the effective out-of-combat baseline contains the new stat so `deltaStats` reports real changes. Keep primary-action/entity stats separate from owner stats.
- Review special conversions such as native bonus `ERR` → total `SPRatio = 1 + ERR`, and base/added decomposition. Do not silently change ratios into percentages.
- Update `hoyo-py` parsing/enrichment and the renderer's stat display order/formatting when needed. The API's stat models allow stable string types, but a changed field or meaning may require a response-schema version.

## New sets, slots, kits or mechanics

- **Sets:** confirm upstream registry/effect/selectability and stack-state definitions. Verify selected relic/planar sets round-trip with actual icons. New selector states need updates in `src/models/common.py`, `src/api/validation/benchmark.py`, and `stateFor`/the worker resolver in `src/worker/engine.ts`; they are not new real set IDs.
- **Relic positions or rarity/enhancement rules:** review numeric type 1–6, string slots, item-ID overrides, main-stat reconstruction and `src/api/validation/benchmark.py`. Do not remove the six five-star +15 gate without a defined faithful gear/preview policy.
- **Enhanced kits:** retain exact `bN` IDs and producer `enhancement_id`; verify old/base kits remain distinct. Update provider normalization when raw variant fields change.
- **Affinitive eidolons:** review unlocked-ID conversion, supported EX masks and the worker's bit-range guard. New flag representations require coordinated engine/adapter changes.
- **Rotations, pets and scoring:** confirm native output tags/registers, primary action/entity identity, mode availability and breakpoint penalties. Recheck that damage shares reconcile within their own output category.
- **Runtime:** inspect upstream Node/npm requirements and dependency lockfiles. Update Docker base versions and package requirements when upstream changes them.

## Verification before deployment

From the repository root with the project interpreter installed:

```powershell
git submodule update --init --recursive
node src/deploy/engine_pin.mjs
npm --prefix hsr-optimizer ci --include=dev
npm --prefix src ci
npm --prefix src run build
& ./src/.venv/Scripts/python.exe -B -m pytest -c src/pyproject.toml src/tests src/research/test_contract.py src/research/test_capture_hypotheses.py -q
node src/worker/smoke.mjs
node src/research/verify_worker_comparison.mjs
& ./src/.venv/Scripts/python.exe -B src/research/generate_http_examples.py
& ./src/.venv/Scripts/python.exe -B src/research/check_assets.py
& ./src/.venv/Scripts/python.exe -B src/research/export_contract.py
```

Old retained provider controls may fail after a legitimate engine change. Investigate the difference; then refresh independent native controls/provider capture instead of weakening assertions or copying one provider's precision into the other. Add cases for the new mechanic, selected sets and custom-main overrides.

Finally build/run the Docker image, check readiness and one benchmark, then test Render memory/latency and worker replacement under load. Keep engine/data/assumptions provenance truthful, preserve third-party licenses, and deploy only the verified bundle.
