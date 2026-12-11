import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const child = spawn(
  process.execPath,
  [resolve(root, "src/worker/dist/main.mjs")],
  { cwd: root, stdio: ["pipe", "pipe", "pipe"] },
);
const replies = createInterface({ input: child.stdout })[
  Symbol.asyncIterator
]();
child.stderr.on("data", (data) => process.stderr.write(data));
let id = 0;
async function rpc(operation, payload = {}) {
  const requestId = String(++id);
  child.stdin.write(
    JSON.stringify({ id: requestId, operation, payload }) + "\n",
  );
  const reply = await replies.next();
  assert(!reply.done, "Worker must stay alive");
  const value = JSON.parse(reply.value);
  assert.equal(value.id, requestId);
  assert.equal(value.ok, true, JSON.stringify(value.error));
  return value.result;
}
try {
  const capabilities = await rpc("capabilities");
  assert.match(capabilities.engineRevision, /^[a-f0-9]{40}$/);
  const catalogs = await rpc("availableCharacters", { includeBeta: false });
  assert(catalogs.characters.length > 0);
  assert(
    catalogs.characters.every(
      (c) => !c.unreleased && c.path.icon && c.element.icon,
    ),
  );
  const sets = await rpc("availableSets");
  assert(sets.sets.some((s) => s.teammateOptions.length > 1));
  const capture = JSON.parse(
    readFileSync(resolve(root, "src/runs/showcase-pairs.sanitized.json")),
  );
  const pair =
    capture.pairs.find((p) => p.enka && p.hoyolab && p.engineId === "1506") ??
    capture.pairs.find((p) => p.enka && p.hoyolab);
  const body = {
    mainCharacter: {
      meta: { provider: "enka", schema_version: 1 },
      character: pair.enka.model,
    },
    engineCharacterId: pair.engineId,
    scoringMode: "auto",
  };
  const base = await rpc("benchmark", { body, requestId: "smoke-base" });
  assert(base.relicScores.length === 6 && base.teamUsed.length === 3);
  assert(Number.isFinite(base.comboDamage) && base.comboDamage > 0);
  assert(base.valuePrecision === "exact_affix");
  assert.equal(Object.keys(base.combatStats).length, 19);
  assert.equal(base.combatStats.MaxHP.type, "MaxHP");
  assert.equal(base.combatStats.Speed.name, "SPD");
  assert(!("icon_sources" in base.combatStats.MaxHP));
  assert(base.combatStats.SPRatio.value >= 1);
  assert.equal(base.combatStats.SPRatio.formatted_value.endsWith("%"), true);
  assert(Math.abs(base.combatStats.MaxHP.base_value + base.combatStats.MaxHP.added_value - base.combatStats.MaxHP.value) < 1e-7);
  assert.equal(base.combatStats.CriticalChance.base_value, null);
  assert(Object.keys(base.deltaStats).length > 0);
  for (const [key, stat] of Object.entries(base.deltaStats)) {
    const { delta_value, ...battle } = stat;
    assert.deepEqual(battle, base.combatStats[key]);
    assert(Math.abs(delta_value) > 1e-7);
  }
  assert.deepEqual(base.relicScores.map(relic => relic.type), [1, 2, 3, 4, 5, 6]);
  const statCatalog = await rpc("availableStats");
  assert.deepEqual(statCatalog.stats.map(stat => stat.id).sort(), Object.keys(base.combatStats).sort());
  const defaultTeam = await rpc("getDefaultTeam", { charId: pair.engineId });
  const members = defaultTeam.configuredTeam;
  members[0].ornamentSetId = "310";
  const configured = await rpc("benchmark", { body: { ...body, team: members } });
  const selectedPlanar = configured.teamUsed[0].selectedPlanarSet;
  assert.equal(selectedPlanar.id, "310");
  assert(selectedPlanar.name && selectedPlanar.icon);
  const matchingEffect = configured.teamUsed[0].setEffects.find(effect => effect.setId === "310");
  assert.equal(selectedPlanar.icon, matchingEffect.icon);
  assert.equal(selectedPlanar.selectorId, matchingEffect.selectorId);
  const selected = {
    ...body,
    customMain: {
      eidolon: Math.min(base.mainCharacterUsed.eidolon + 1, 6),
      lightcone: base.mainCharacterUsed.lightConeId,
      superimposition: base.mainCharacterUsed.superimposition ?? 1,
    },
  };
  const custom = await rpc("benchmark", {
    body: selected,
    requestId: "smoke-custom",
  });
  assert.equal(custom.mainCharacterUsed.eidolon, selected.customMain.eidolon);
  assert(custom.mainCharacterChanges.applied);
  const repeated = await rpc("benchmark", { body, requestId: "smoke-repeat" });
  assert.equal(
    repeated.comboDamage,
    base.comboDamage,
    "Custom changes cannot leak into the next request",
  );
  assert.equal(repeated.benchmark.scorePercent, base.benchmark.scorePercent);
  const owner = await rpc("benchmark", {
    body: {
      ...body,
      mainCharacter: {
        meta: { provider: "hoyolab", schema_version: 1 },
        character: pair.hoyolab.model,
      },
    },
    requestId: "smoke-owner",
  });
  assert.equal(owner.valuePrecision, "display");
  assert.equal(
    owner.configurationHash,
    base.configurationHash,
    "Provider changes cannot change the simulation configuration",
  );
  const relativeDamageLoss =
    Math.abs(owner.comboDamage / base.comboDamage - 1) * 100;
  assert(
    relativeDamageLoss < 2,
    "Current matched Silver Wolf LV.999 build agrees within the observed 2% output tolerance",
  );
  console.log(
    JSON.stringify({
      workerSmoke: "passed",
      characterId: pair.engineId,
      checks: [
        "catalogs",
        "full reference searches",
        "custom main eidolon",
        "request isolation",
        "provider precision",
        "configuration identity",
        "provider output tolerance",
        "canonical combat and delta stat rows",
        "numeric relic position identity",
        "selected teammate set roundtrip",
      ],
      relativeDamageLoss,
    }),
  );
} finally {
  child.stdin.end();
  child.kill();
}
