import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { Metadata } from '../../hsr-optimizer/src/lib/state/metadataInitializer'
import { getGameMetadata } from '../../hsr-optimizer/src/lib/state/gameMetadata'
import { getDefaultScoringMetadata } from '../../hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { listConfigs } from '../../hsr-optimizer/src/lib/scoring/scoringConfig'
import { getSimScoreGrade } from '../../hsr-optimizer/src/lib/scoring/dpsScore'
import { CharacterConverter, partConversion, statConversion, tidOverrides } from '../../hsr-optimizer/src/lib/importer/characterConverter'
import { ScoringCache } from '../../hsr-optimizer/src/lib/relics/scoring/relicScorer'
import { prepareOrchestrator, executeOrchestrator } from '../../hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { runComputeOptimalSimulationInline } from '../../hsr-optimizer/src/lib/worker/computeOptimalSimulationWorkerRunner'
import { GlobalRegister } from '../../hsr-optimizer/src/lib/optimization/engine/config/keys'
import { Parts, Stats, Sets, CURRENT_OPTIMIZER_VERSION, CURRENT_DATA_VERSION } from '../../hsr-optimizer/src/lib/constants/constants'
import { getTeammateOption } from '../../hsr-optimizer/src/lib/sets/setConfigRegistry'
import { getPenalizedStats, StatsToStatKey } from '../../hsr-optimizer/src/lib/scoring/simScoringUtils'
import { hasMainStat, mainStatWeight } from '../../hsr-optimizer/src/lib/relics/scoring/substatScoring'
import { exFlagsFromEidolonIds, getSupportedFlags } from '../../hsr-optimizer/src/lib/conditionals/exEidolons'
import { getCharacterConfig } from '../../hsr-optimizer/src/lib/conditionals/resolver/characterConfigRegistry'

const start = performance.now()
Metadata.initialize()
const metadata = getGameMetadata()
const captures = JSON.parse(readFileSync(new URL('../runs/showcase-pairs.sanitized.json', import.meta.url), 'utf8'))
const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value))
const flat = new Set([Stats.HP, Stats.ATK, Stats.DEF, Stats.SPD])
const aliases: Record<string, string> = {
  CriticalChance: 'CriticalChanceBase', CriticalDamage: 'CriticalDamageBase',
  StatusProbability: 'StatusProbabilityBase', StatusResistance: 'StatusResistanceBase',
  BreakDamageAddedRatio: 'BreakDamageAddedRatioBase', SPRatio: 'SPRatioBase', HealRatio: 'HealRatioBase',
}
let assertionCount = 0
function check(value: unknown, message: string) { assert(value, message); assertionCount++ }
function mapStat(kind: string): string {
  const mapped = (statConversion as Record<string, string>)[aliases[kind] ?? kind]
  if (!mapped) throw new Error(`Unsupported relic property ${kind}`)
  return mapped
}
function points(stat: any) { const key = mapStat(stat.type); return { stat: key, value: Number(stat.value) * (flat.has(key as any) ? 1 : 100) } }
function authoritativeItem(relic: any) {
  const tid = String(relic.id)
  const override = tidOverrides[tid]
  const setId = override?.set ?? tid.slice(1, 4)
  const slot = Number(override?.part ?? tid.slice(4, 5))
  const grade = ({ '6': 5, '5': 4, '4': 3, '3': 2 } as Record<string, number>)[tid[0]]
  const set = metadata.relics.relicSets[setId]?.name
  check(set && grade && partConversion[slot], `Metadata item identity must resolve for ${tid}`)
  check(slot === Number(relic.type), `Item slot and modeled slot agree for ${tid}`)
  check(grade === Number(relic.rarity), `Item rarity and modeled rarity agree for ${tid}`)
  return { setId, slot, grade, set, part: partConversion[slot] }
}
function directCharacter(pair: any, provider: 'enka' | 'hoyolab') {
  const source = pair[provider]
  const model = source.model
  const relics: any = {}
  const warnings: any[] = []
  const rawOwnerRelics = [...(source.raw.relics ?? []), ...(source.raw.ornaments ?? [])]
  for (const modeledRelic of model.relics) {
    const item = authoritativeItem(modeledRelic)
    const main = points(modeledRelic.stats[0])
    const modeledSubs = modeledRelic.stats.slice(1)
    const rawRelic = provider === 'hoyolab' ? rawOwnerRelics.find((r: any) => Number(r.pos) === item.slot && r.id === modeledRelic.id) : null
    if (provider === 'hoyolab') {
      check(!!rawRelic, `Owner raw relic must match normalized slot ${item.slot}`)
      const previews = rawRelic.properties.filter((p: any) => p.is_preview).length
      check(previews === 0, 'This comparison uses source models without raw preview repair; preview relics must be reported separately')
      if (!modeledRelic.set_id) warnings.push({ code: 'SET_RESOLVED_FROM_ITEM_METADATA', slot: item.slot, setId: item.setId })
    }
    const substats = modeledSubs.map(points)
    const augmentedStats: any = Object.fromEntries(Object.values(Stats).map(s => [s, 0]))
    augmentedStats.mainStat = main.stat
    augmentedStats.mainValue = main.value / (flat.has(main.stat as any) ? 1 : 100)
    for (const sub of substats) augmentedStats[sub.stat] = sub.value / (flat.has(sub.stat as any) ? 1 : 100)
    // Preserve source numerical values. RelicAugmenter would snap some coarse display
    // values via RelicRollFixer, which would obscure the provider precision experiment.
    relics[item.part] = { id: `${provider}:${pair.engineId}:${item.slot}:${modeledRelic.id}`,
      part: item.part, set: item.set, grade: item.grade, enhance: modeledRelic.level,
      main, substats, augmentedStats, previewSubstats: [], initialRolls: 0,
      weightScore: 0, verified: true, equippedBy: pair.engineId,
    }
    check(substats.every((s: any) => Number.isFinite(s.value)), 'Relic values must be finite')
  }
  check(Object.keys(relics).length === 6, 'Six equipped relics must survive adapter conversion')
  const resolvedId = String(model.id) + (model.enhancement_id ? `b${model.enhancement_id}` : '')
  check(resolvedId === pair.engineId, 'Each provider independently resolves the same exact kit')
  const characterEx = getSupportedFlags(exFlagsFromEidolonIds(resolvedId,
    (model.affinitive_eidolons ?? []).filter((e: any) => e.unlocked).map((e: any) => e.id)),
    getCharacterConfig(resolvedId as any)?.supportedExFlags ?? 0)
  const form = { characterId: resolvedId, characterEidolon: model.eidolons_unlocked, characterEx,
    lightCone: model.light_cone ? String(model.light_cone.id) : null,
    lightConeSuperimposition: model.light_cone?.superimpose ?? 0,
  }
  return { id: pair.engineId, form, equipped: relics, warnings }
}
function scoreRelics(character: any) {
  const scorer = new ScoringCache({ metadataResolver: getDefaultScoringMetadata })
  const relicList = Object.values(Parts).map(part => character.equipped[part])
  const meta = scorer.getMeta(character.id)
  const build = { relics: relicList.map((relic: any) => scorer.getCurrentRelicScore(relic, character.id)),
    correctMainStats: relicList.filter((r: any) => hasMainStat(r.part) && mainStatWeight(r.part, r.main.stat, meta) > 0).length }
  const relics = relicList.map((r: any, i) => ({ slot: i + 1, part: r.part,
    itemId: Number(r.id.split(':').at(-1)), main: r.main,
    scorePercent: build.relics[i].percentScore, grade: build.relics[i].rating,
  }))
  check(relics.every(r => Number.isFinite(r.scorePercent)), 'All current relic scores must be finite')
  return { totalScorePercent: relics.reduce((sum, r) => sum + r.scorePercent, 0) / 6, correctMainStats: build.correctMainStats, relics }
}
function currentModelProblems(pair: any) {
  const owner = pair.hoyolab.model
  const enka = pair.enka.model
  const result: any[] = []
  if (owner.relics.some((r: any) => !r.set_id || !r.set_name)) result.push({ code: 'OWNER_SET_PLACEHOLDERS', count: owner.relics.filter((r: any) => !r.set_id).length })
  if (pair.enka.raw.enhancedId && !enka.enhancement_id && !enka.enhanced) result.push({ code: 'ENKA_ENHANCEMENT_ALIAS_GAP', retainedRawEnhancedId: enka.enhancedId })
  const numericDiff = []
  for (const r of owner.relics) {
    const counterpart = enka.relics.find((x: any) => x.type === r.type)
    if (!counterpart) continue
    const ownSubs = r.stats.slice(1).map(points)
    const enkaSubs = counterpart.stats.slice(1).map(points)
    for (const s of ownSubs) { const e = enkaSubs.find((x: any) => x.stat === s.stat); if (e && Math.abs(e.value - s.value) > 1e-7) numericDiff.push({ slot: r.type, stat: s.stat, enkaValue: e.value, hoyolabValue: s.value }) }
  }
  if (numericDiff.length) result.push({ code: 'ROUNDED_OWNER_SUBSTAT_VALUES', count: numericDiff.length, values: numericDiff })
  return result
}
async function benchmark(character: any, config: any) {
  const started = performance.now()
  const orchestrator = prepareOrchestrator(character, clone(config), character.equipped, {})
  const original = orchestrator.originalSimResult!
  const combatStats = clone(original.x.toComputedStatsObject())
  const primaryActionStats = clone(original.primaryActionStats ?? null)
  const comboDamage = original.x.getGlobalRegisterValue(GlobalRegister.COMBO_DMG)
  const originalValue = original.simScore
  const penalizedStats = [...getPenalizedStats(original.x, orchestrator.metadata, config.configType)]
  const hardBreakpoints = (orchestrator.metadata.hardBreakpoints ?? []).map(({ stat, threshold }) => {
    const actual = original.x.getSelfValue(StatsToStatKey[stat])
    return { stat, threshold, actual, met: actual >= threshold }
  })
  let benchmarkSearches = 0, perfectionSearches = 0
  await executeOrchestrator(orchestrator, { scoreOnly: true, searchRunner: async (input, context) => {
    context.phase === 'benchmark' ? benchmarkSearches++ : perfectionSearches++
    return runComputeOptimalSimulationInline(input)
  } })
  const refs = { original: originalValue, baseline: orchestrator.baselineSimResult!.simScore,
    benchmark: orchestrator.benchmarkSimScore!, perfection: orchestrator.perfectionSimScore! }
  check(Object.values(refs).every(Number.isFinite), 'All reference values must be finite')
  check(Number.isFinite(orchestrator.percent), 'Benchmark score must be finite')
  check(benchmarkSearches > 0 && perfectionSearches > 0, 'Both reference searches must execute')
  const zeroOutputPenalty = hardBreakpoints.some(b => !b.met && b.stat === Stats.SPD)
  const scaledPenalty = penalizedStats.length > 0 && !zeroOutputPenalty
  const scoreable = refs.benchmark > refs.baseline
  const publicProjection = zeroOutputPenalty
    ? { status: 'failed', scorePercent: 0, grade: 'F', reason: 'Zero-output SPD penalty; preserve negative raw normalization separately.' }
    : !scoreable
      ? { status: 'not_scoreable', scorePercent: null, grade: null, reason: 'Benchmark reference does not exceed baseline.' }
      : { status: scaledPenalty ? 'penalized' : 'scored', scorePercent: orchestrator.percent! * 100,
        grade: getSimScoreGrade(orchestrator.percent!, false, 6, !!character.form.lightCone),
        reason: scaledPenalty ? 'Engine applies a scaled breakpoint penalty; preserve its positive result.' : null }
  const breakpointFailures = hardBreakpoints.filter(b => !b.met).map(b => ({ ...b, severity: 'hard',
    unit: flat.has(b.stat as any) ? 'flat' : 'ratio', penaltyEffect: b.stat === Stats.SPD ? 'zeroOutput' : 'scaled' }))
  return { mode: config.configType, effectiveMain: clone(character.form), references: refs, comboDamage, scoreRatio: orchestrator.percent,
    scorePercent: orchestrator.percent! * 100, grade: getSimScoreGrade(orchestrator.percent!, false, 6, !!character.form.lightCone),
    normalizationStatus: orchestrator.percent! < 0 ? 'negative_raw_score_requires_public_projection_policy' : 'scored',
    penalizedStats, hardBreakpoints,
    breakpointFailures,
    publicProjection,
    combatStats, primaryActionStats, damageDistribution: clone(original.rotationDamage ?? []), combatSpeed: combatStats.SPD,
    originalRequestSpeedRolls: orchestrator.originalSimRequest!.stats[Stats.SPD],
    matchedBenchmarkSpeed: orchestrator.benchmarkCombatSpdTarget ?? null,
    team: clone(orchestrator.metadata.teammates), benchmarkSearches, perfectionSearches,
    elapsedMs: performance.now() - started,
  }
}
function delta(enka: number, hoyolab: number) { return { enka, hoyolab, difference: hoyolab - enka, relativePercent: enka ? (hoyolab / enka - 1) * 100 : null } }
function compareScores(enka: any, owner: any) {
  const keys = ['original', 'baseline', 'benchmark', 'perfection']
  return { scorePercentagePointDifference: owner.scorePercent - enka.scorePercent,
    scorePercent: delta(enka.scorePercent, owner.scorePercent), gradeEqual: enka.grade === owner.grade,
    combatSpeed: delta(enka.combatSpeed, owner.combatSpeed),
    comboDamage: delta(enka.comboDamage, owner.comboDamage),
    references: Object.fromEntries(keys.map(k => [k, delta(enka.references[k], owner.references[k])])),
  }
}
function compareRelics(enka: any, owner: any) {
  return { totalScore: delta(enka.totalScorePercent, owner.totalScorePercent),
    correctMainStatsEqual: enka.correctMainStats === owner.correctMainStats,
    relics: enka.relics.map((e: any, i: number) => ({ slot: e.slot, itemId: e.itemId,
      score: delta(e.scorePercent, owner.relics[i].scorePercent),
      enkaGrade: e.grade, hoyolabGrade: owner.relics[i].grade, gradeEqual: e.grade === owner.relics[i].grade,
    })),
  }
}
const rows: any[] = []
for (const pair of captures.pairs) {
  const row: any = { baseId: pair.baseId, engineId: pair.engineId, name: pair.name,
    matching: pair.matching, currentModelProblems: pair.hoyolab ? currentModelProblems(pair) : [{ code: 'OWNER_BUILD_UNAVAILABLE' }],
  }
  if (!pair.hoyolab) { rows.push(row); continue }
  check(!!metadata.characters[pair.engineId], 'Resolved exact kit must exist in engine metadata')
  const enka = directCharacter(pair, 'enka')
  const owner = directCharacter(pair, 'hoyolab')
  check(JSON.stringify(enka.form) === JSON.stringify(owner.form), 'Paired runs must have identical kit/E/LC/SI')
  const native = CharacterConverter.convert({ ...clone(pair.enka.raw), avatarId: pair.engineId,
    characterEx: exFlagsFromEidolonIds(pair.engineId, pair.enka.raw.exRankList ?? []) })
  // CharacterConverter assigns generated IDs; all score comparisons remain semantic.
  for (const [part, r] of Object.entries(native.equipped) as [string, any][]) r.id = `native:${pair.engineId}:${part}:0`
  const enkaRelics = scoreRelics(enka), ownerRelics = scoreRelics(owner), nativeRelics = scoreRelics(native)
  row.relicScores = { enka: enkaRelics, hoyolab: ownerRelics, comparison: compareRelics(enkaRelics, ownerRelics) }
  row.adapterCorrections = { enka: enka.warnings, hoyolab: owner.warnings,
    shared: ['exact kit from each provider enhancement fields', 'validated item metadata resolves set/slot/rarity', 'native stat aliases normalized', 'ratio values converted to relic percentage points once'],
  }
  row.nativeEnkaRelicControl = { maxAbsoluteScoreDifference: Math.max(...enkaRelics.relics.map((r: any, i: number) => Math.abs(r.scorePercent - nativeRelics.relics[i].scorePercent))) }
  check(row.nativeEnkaRelicControl.maxAbsoluteScoreDifference <= 0.1000001, 'Direct Enka current scores must agree with native raw converter within one displayed tenth')
  row.benchmarks = []
  for (const config of listConfigs(getDefaultScoringMetadata(pair.engineId))) {
    console.log(`Benchmark ${pair.engineId} ${config.configType}: Enka, owner, native control`)
    const e = await benchmark(enka, config), h = await benchmark(owner, config), n = await benchmark(native, config)
    const control = compareScores(n, e)
    check(Math.abs(control.comboDamage.relativePercent ?? 0) < 0.002, 'Direct Enka adapter must match native converter combo within 0.002%')
    check(Math.abs(control.scorePercentagePointDifference) < 0.02, 'Direct Enka score must match native converter within 0.02 percentage points')
    row.benchmarks.push({ mode: config.configType, enka: e, hoyolab: h, comparison: compareScores(e, h), nativeEnkaControl: { native: n, directVsNative: control } })
  }
  row.defaultMode = row.benchmarks[0]?.mode ?? null
  if (!row.benchmarks.length) row.benchmarkUnavailableReason = 'No default benchmark mode in pinned engine metadata'
  rows.push(row)
}

// Test supported configured set effects without reading or overriding teammate builds.
const critPair = captures.pairs.find((p: any) => p.engineId === '1506')
const critBuild = directCharacter(critPair, 'enka')
const baseConfig = listConfigs(getDefaultScoringMetadata(critPair.engineId))[0]
const withKeel = clone(baseConfig)
check(!!getTeammateOption(Sets.BrokenKeel), 'Broken Keel must be a supported teammate set option')
withKeel.simulation.teammates[0].teamOrnamentSet = Sets.BrokenKeel
const noKeel = clone(baseConfig)
delete noKeel.simulation.teammates[0].teamOrnamentSet
const before = prepareOrchestrator(critBuild, noKeel, critBuild.equipped, {})
const after = prepareOrchestrator(critBuild, withKeel, critBuild.equipped, {})
const setBefore = before.originalSimResult!.simScore, setAfter = after.originalSimResult!.simScore
const beforeCd = before.originalSimResult!.primaryActionStats?.sourceEntityCD
const afterCd = after.originalSimResult!.primaryActionStats?.sourceEntityCD
check(after.form!.teammate0.teamOrnamentSet === Sets.BrokenKeel, 'Configured set survives effective form construction')
check(setAfter > setBefore, 'Supported configured Broken Keel effect increases selected crit build output')
const setProbe = { mainCharacterId: critPair.engineId, selectedTeammateSlot: 0, setId: '310',
  selector: Sets.BrokenKeel, before: { originalValue: setBefore, primaryCd: beforeCd },
  after: { originalValue: setAfter, primaryCd: afterCd },
  outputDeltaPercent: (setAfter / setBefore - 1) * 100,
  policy: 'Configured set activation uses the engine preset; no teammate stats or relic inventory supplied',
}
const allModeRows = rows.flatMap(r => r.benchmarks ?? [])
const nonnegativeModeRows = allModeRows.filter(r => r.enka.scorePercent >= 0 && r.hoyolab.scorePercent >= 0)
const eligibleModeRows = allModeRows.filter(r => r.enka.publicProjection.status === 'scored' && r.hoyolab.publicProjection.status === 'scored')
const scorableModeRows = allModeRows.filter(r => ['scored', 'penalized'].includes(r.enka.publicProjection.status) && ['scored', 'penalized'].includes(r.hoyolab.publicProjection.status))
const failedModeRows = allModeRows.filter(r => r.enka.publicProjection.status === 'failed' || r.hoyolab.publicProjection.status === 'failed')
const relicComparisons = rows.flatMap(r => r.relicScores?.comparison.relics ?? [])
const summary = {
  featuredCharacters: captures.pairs.length, ownerMatchedCharacters: rows.filter(r => r.relicScores).length,
  sameObservedBuilds: rows.filter(r => r.matching.sameObservedBuild).length,
  benchmarkModePairs: allModeRows.length, completedFullBenchmarks: allModeRows.length * 3,
  scoredRelicPairs: relicComparisons.length,
  maxAbsoluteEligibleBenchmarkPercentagePointDifference: Math.max(...eligibleModeRows.map(r => Math.abs(r.comparison.scorePercentagePointDifference))),
  maxAbsoluteZeroOutputPenaltyRawPercentagePointDifference: Math.max(...failedModeRows.map(r => Math.abs(r.comparison.scorePercentagePointDifference))),
  eligibleBenchmarkModePairs: eligibleModeRows.length,
  scorableBenchmarkModePairs: scorableModeRows.length,
  zeroOutputPenaltyModePairs: failedModeRows.length,
  maxAbsoluteNonnegativeBenchmarkPercentagePointDifference: Math.max(...nonnegativeModeRows.map(r => Math.abs(r.comparison.scorePercentagePointDifference))),
  negativeRawScoreModePairs: allModeRows.filter(r => r.enka.scorePercent < 0 || r.hoyolab.scorePercent < 0).length,
  maxAbsoluteComboDamageRelativeDifferencePercent: Math.max(...allModeRows.map(r => Math.abs(r.comparison.comboDamage.relativePercent ?? 0))),
  maxAbsoluteRelicScoreDifference: Math.max(...relicComparisons.map(r => Math.abs(r.score.difference))),
  changedRelicGrades: relicComparisons.filter(r => !r.gradeEqual).length,
  changedBenchmarkGrades: allModeRows.filter(r => !r.comparison.gradeEqual).length,
  nativeAdapterControlsPassed: true, configuredSetProbePassed: true,
}
const report = { checkedOn: captures.capturedOn, optimizerVersion: CURRENT_OPTIMIZER_VERSION, dataVersion: CURRENT_DATA_VERSION,
  method: 'Separate provider-owned numeric values; max Fribbels assumptions; same kit/E/LC/SI/default mode/team/sets; native raw Enka converter control; no invented roll quality or cross-provider filling',
  currentModelGapsRequireAdapter: false,
  gradePolicy: 'Both controlled official captures use verified relics; overall benchmark grade uses the current wrapper verified=false policy',
  noBrowserWorker: typeof globalThis.Worker === 'undefined', summary, rows, configuredSetProbe: setProbe,
  assertionsPassed: assertionCount, elapsedMs: performance.now() - start,
}
writeFileSync(new URL('../runs/provider-score-comparison.json', import.meta.url), JSON.stringify(report, null, 2) + '\n')
console.log(JSON.stringify({ summary, configuredSetProbe: setProbe, assertionsPassed: assertionCount, elapsedMs: report.elapsedMs }, null, 2))
