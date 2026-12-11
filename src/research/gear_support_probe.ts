import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { Metadata } from '../../hsr-optimizer/src/lib/state/metadataInitializer'
import { getGameMetadata } from '../../hsr-optimizer/src/lib/state/gameMetadata'
import { CharacterConverter, partConversion } from '../../hsr-optimizer/src/lib/importer/characterConverter'
import { calculateSetNames, getSimScoreGrade } from '../../hsr-optimizer/src/lib/scoring/dpsScore'
import { listConfigs } from '../../hsr-optimizer/src/lib/scoring/scoringConfig'
import { getDefaultScoringMetadata } from '../../hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { prepareOrchestrator, executeOrchestrator } from '../../hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { runComputeOptimalSimulationInline } from '../../hsr-optimizer/src/lib/worker/computeOptimalSimulationWorkerRunner'
import { GlobalRegister } from '../../hsr-optimizer/src/lib/optimization/engine/config/keys'

// These are controlled synthetic variations of a retained actual showcase build.
// None of the synthetic gear combinations is presented as the player's equipment.
const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value))
Metadata.initialize()
const meta = getGameMetadata()
const capture = JSON.parse(readFileSync(new URL('../runs/showcase-pairs.sanitized.json', import.meta.url), 'utf8'))
const pair = capture.pairs.find((row: any) => row.engineId === '1506')
const source = clone(pair.enka.raw)
const config = listConfigs(getDefaultScoringMetadata(pair.engineId))[0]
const cases: { name: string, raw: any, explanation: string }[] = []
function add(name: string, raw: any, explanation: string) { cases.push({ name, raw, explanation }) }
add('actual_showcase_control', source, 'Unmodified actual captured Enka build.')
const rainbow = clone(source)
const rainbowSetIds = ['101', '102', '103', '104', '301', '302']
rainbow.relicList.forEach((r: any) => { const slot = Number(String(r.tid).slice(4, 5)); r.tid = Number(`6${rainbowSetIds[slot - 1]}${slot}`) })
add('six_slots_no_matching_set_bonuses', rainbow, 'Six valid five-star templates: four different relic sets plus two different planar sets. Same actual source main/sub affixes.')
const twoPlusTwo = clone(source)
twoPlusTwo.relicList.forEach((r: any) => { const slot = Number(String(r.tid).slice(4, 5)); const setId = slot <= 2 ? '101' : slot <= 4 ? '102' : slot === 5 ? '301' : '302'; r.tid = Number(`6${setId}${slot}`) })
add('two_plus_two_relics_mismatched_planars', twoPlusTwo, 'Two distinct two-piece relic bonuses, no matching planar bonus.')
for (const [name, removed] of [['missing_head', [1]], ['missing_hands', [2]], ['missing_planars', [5, 6]], ['zero_relics', [1, 2, 3, 4, 5, 6]]] as const) {
  const raw = clone(source)
  raw.relicList = raw.relicList.filter((r: any) => !(removed as readonly number[]).includes(Number(String(r.tid).slice(4, 5))))
  add(name, raw, 'Controlled missing-slot case; native benchmarking can normalize missing mains and does not imply exact in-game fidelity.')
}
for (const [name, grade, enhancement, contributionCounts] of [
  ['five_star_zero_level', 5, 0, [1, 1, 1, 1]],
  ['five_star_level_12', 5, 12, [3, 3, 1, 1]],
  ['four_star_max_level_12', 4, 12, [2, 2, 2, 1]],
] as const) {
  const raw = clone(source)
  raw.relicList.forEach((r: any) => {
    r.level = enhancement
    if (grade === 4) r.tid = Number('5' + String(r.tid).slice(1))
    r.subAffixList.forEach((sub: any, index: number) => { sub.cnt = contributionCounts[index]; sub.step = 0 })
  })
  add(name, raw, 'Synthetic affix inputs with stated contribution counts and lowest aggregate tiers; native converter resolves proper grade/enhancement-dependent input mains.')
}
const rows: any[] = []
for (const testCase of cases) {
  const character = CharacterConverter.convert({ ...testCase.raw, avatarId: pair.engineId })
  const relics = character.equipped
  const inputSlots = Object.values(relics).map((r: any) => ({ slot: Number(Object.keys(partConversion).find(k => partConversion[k] === r.part)), part: r.part, grade: r.grade, enhance: r.enhance, set: r.set, main: clone(r.main), substats: clone(r.substats) }))
  const setNames = calculateSetNames(clone(relics))
  const orchestrator = prepareOrchestrator(character, clone(config), relics, {})
  const original = orchestrator.originalSimResult!
  await executeOrchestrator(orchestrator, { scoreOnly: true, searchRunner: async input => runComputeOptimalSimulationInline(input) })
  const result = {
    name: testCase.name, explanation: testCase.explanation, inputRelicCount: Object.keys(relics).length, inputSlots,
    activeSetNames: setNames,
    originalSimulationRequest: clone(orchestrator.originalSimRequest),
    nativeBenchmarkCompleted: true,
    comboDamage: original.x.getGlobalRegisterValue(GlobalRegister.COMBO_DMG),
    benchmarkPercent: orchestrator.percent! * 100,
    gradeUsingActualRelicCount: getSimScoreGrade(orchestrator.percent!, false, Object.keys(relics).length, Boolean(character.form.lightCone)),
    referenceValues: { actual: original.simScore, baseline: orchestrator.baselineSimResult!.simScore, benchmark: orchestrator.benchmarkSimScore, perfection: orchestrator.perfectionSimScore },
    basicHP: original.x.c.HP.get(), basicATK: original.x.c.ATK.get(),
  }
  assert(Object.values(result.referenceValues).every(Number.isFinite))
  assert(Number.isFinite(result.comboDamage) && Number.isFinite(result.benchmarkPercent))
  rows.push(result)
}
const noBonuses = rows.find(row => row.name === 'six_slots_no_matching_set_bonuses')
assert.deepEqual(noBonuses.activeSetNames.relicSetNames, [])
assert(!noBonuses.activeSetNames.ornamentSetName)
const noHead = rows.find(row => row.name === 'missing_head')
assert(noHead.nativeBenchmarkCompleted && noHead.gradeUsingActualRelicCount === '?')
const lowGear = rows.find(row => row.name === 'five_star_zero_level')
const lowRaw = cases.find(testCase => testCase.name === 'five_star_zero_level')!
const lowCharacter = CharacterConverter.convert({ ...clone(lowRaw.raw), avatarId: pair.engineId })
const mainPerturbed = clone(lowCharacter)
for (const r of Object.values(mainPerturbed.equipped) as any[]) {
  r.main.value = r.main.stat === 'HP' ? 705.6 : r.main.stat === 'ATK' ? 352.8 : r.main.value * 10
  r.enhance = 15; r.grade = 5
}
const perturb = prepareOrchestrator(mainPerturbed, clone(config), mainPerturbed.equipped, {})
const normalizedMainControl = {
  sourceCase: 'five_star_zero_level',
  changes: 'Changed only numerical input main values/grade/enhance while preserving main types, substat totals and set identities.',
  inputHeadMainValue: lowGear.inputSlots.find((r: any) => r.part === 'Head').main.value,
  perturbedHeadMainValue: mainPerturbed.equipped.Head.main.value,
  originalComboDamage: lowGear.comboDamage,
  perturbedComboDamage: perturb.originalSimResult!.x.getGlobalRegisterValue(GlobalRegister.COMBO_DMG),
  originalBasicHP: lowGear.basicHP,
  perturbedBasicHP: perturb.originalSimResult!.x.c.HP.get(),
}
assert.equal(normalizedMainControl.originalComboDamage, normalizedMainControl.perturbedComboDamage)
assert.equal(normalizedMainControl.originalBasicHP, normalizedMainControl.perturbedBasicHP)
const report = { checkedOn: '2026-12-11', optimizerCommit: '098033cd2f4337ee40b3df0c2905d58074560187', characterId: pair.engineId,
  hypotheses: { matchingRelicAndPlanarSetsRequired: false, sixSlotsNeededForNativeCalculation: false,
    benchmarkPreservesInputMainStatNumericValues: false, incompleteNativeBenchmarkMayNormalizeMissingMains: true,
    currentApiSixFiveStarPlus15GuardIsServicePolicy: true },
  sourceReferences: ['hsr-optimizer/src/lib/scoring/dpsScore.ts:calculateSetNames/calculateRelicSets/calculateOrnamentSets',
    'hsr-optimizer/src/lib/simulations/statSimulationUtils.ts:convertRelicsToSimulation',
    'hsr-optimizer/src/lib/simulations/statSimulation.ts:generateSimRelics',
    'hsr-optimizer/src/lib/scoring/dpsScore.ts:getSimScoreGrade'],
  caveats: ['Synthetic probe combinations are controlled research inputs, not the owner actual gear.',
    'Missing head/hands are reconstructed with 705.6 HP/352.8 ATK; lower-grade/level mains normalize to five-star maximum values.',
    'Native finite calculation does not mean faithful simulation of incomplete or unfinished gear. The service may restrict supported inputs.'],
  rows, normalizedMainControl }
writeFileSync(new URL('../runs/gear-support.json', import.meta.url), JSON.stringify(report, null, 2) + '\n')
console.log(JSON.stringify({ cases: rows.length, allNativeBenchmarksCompleted: true, noMatchingSetCaseComboDamage: noBonuses.comboDamage, normalizedMainControl }, null, 2))
