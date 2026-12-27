import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { resolve } from 'node:path'
import { existsSync, readdirSync } from 'node:fs'
import { Metadata } from '../../hsr-optimizer/src/lib/state/metadataInitializer'
import { getGameMetadata, isPreNovaflare } from '../../hsr-optimizer/src/lib/state/gameMetadata'
import { getDefaultScoringMetadata } from '../../hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { listConfigs, SCORING_CONFIG_REGISTRY } from '../../hsr-optimizer/src/lib/scoring/scoringConfig'
import { getSimScoreGrade } from '../../hsr-optimizer/src/lib/scoring/dpsScore'
import { partConversion, statConversion, tidOverrides } from '../../hsr-optimizer/src/lib/importer/characterConverter'
import { ScoringCache } from '../../hsr-optimizer/src/lib/relics/scoring/relicScorer'
import { hasMainStat, mainStatWeight } from '../../hsr-optimizer/src/lib/relics/scoring/substatScoring'
import { prepareOrchestrator, executeOrchestrator } from '../../hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { runComputeOptimalSimulationInline } from '../../hsr-optimizer/src/lib/worker/computeOptimalSimulationWorkerRunner'
import { GlobalRegister, getAKeyName, isFlatStat } from '../../hsr-optimizer/src/lib/optimization/engine/config/keys'
import { AbilityMeta } from '../../hsr-optimizer/src/lib/optimization/rotation/turnAbilityConfig'
import { OutputTag } from '../../hsr-optimizer/src/lib/optimization/engine/config/tag'
import { getPenalizedStats, StatsToStatKey } from '../../hsr-optimizer/src/lib/scoring/simScoringUtils'
import { exFlagsFromEidolonIds, getSupportedFlags } from '../../hsr-optimizer/src/lib/conditionals/exEidolons'
import { getCharacterConfig } from '../../hsr-optimizer/src/lib/conditionals/resolver/characterConfigRegistry'
import { setConfigRegistry, teammateOptionValueToSetId } from '../../hsr-optimizer/src/lib/sets/setConfigRegistry'
import {
  Parts, Stats, PathNames, ElementNames, CURRENT_DATA_VERSION,
  SACERDOS_RELIVED_ORDEAL_1_STACK, SACERDOS_RELIVED_ORDEAL_2_STACK
} from '../../hsr-optimizer/src/lib/constants/constants'
import { projectCombatStats, projectPrimaryActionStats, statCatalog } from './statProjection'

// One Node process owns one sequential stream of jobs. Upstream registries and mutable
// stores therefore never run concurrently; every job gets cloned scoring metadata.
export class WorkerError extends Error {
  constructor(public code: string, message: string, public path?: string, public status = 422) { super(message) }
}
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v))
const flat = new Set<string>([Stats.HP, Stats.ATK, Stats.DEF, Stats.SPD])
const aliases: Record<string, string> = {
  CriticalChance: 'CriticalChanceBase', CriticalDamage: 'CriticalDamageBase',
  StatusProbability: 'StatusProbabilityBase', StatusResistance: 'StatusResistanceBase',
  BreakDamageAddedRatio: 'BreakDamageAddedRatioBase', SPRatio: 'SPRatioBase', HealRatio: 'HealRatioBase',
}
const slots = ['head', 'hands', 'body', 'feet', 'planarSphere', 'linkRope']
export const assumptionsVersion = 'fribbels-max-v1'
let initialized = false
let revision: string
declare const __HSR_ENGINE_REVISION__: string | undefined
declare const __HSR_RELIC_ICON_IDS__: string[] | undefined
let relicIconIds = new Set<string>()
function initialize() {
  if (initialized) return
  Metadata.initialize()
  try {
    const checkout = [resolve(process.cwd(), 'hsr-optimizer'), resolve(process.cwd(), '../hsr-optimizer')].find(p => existsSync(p))
    revision = typeof __HSR_ENGINE_REVISION__ !== 'undefined' ? __HSR_ENGINE_REVISION__ :
      execFileSync('git', ['-C', checkout ?? resolve(process.cwd(), 'hsr-optimizer'), 'rev-parse', 'HEAD'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim()
  }
  catch {
    revision = process.env.HSR_ENGINE_REVISION ?? ''
    if (!/^[0-9a-f]{40}$/.test(revision)) throw new WorkerError('ENGINE_REVISION_UNAVAILABLE', 'Set HSR_ENGINE_REVISION to the pinned submodule commit when Git metadata is unavailable.')
  }
  if (typeof __HSR_RELIC_ICON_IDS__ !== 'undefined') relicIconIds = new Set(__HSR_RELIC_ICON_IDS__)
  else {
    const checkout = [resolve(process.cwd(), 'hsr-optimizer'), resolve(process.cwd(), '../hsr-optimizer')].find(p => existsSync(p))
    relicIconIds = new Set(readdirSync(resolve(checkout!, 'public/assets/icon/relic')).filter(name => name.endsWith('.webp')).map(name => name.slice(0, -5)))
  }
  initialized = true
}
function asset(path: string) { return `${(process.env.HSR_ASSET_BASE_URL ?? `https://raw.githubusercontent.com/fribbels/hsr-optimizer/${revision}/public/assets`).replace(/\/$/, '')}/${path}.webp` }
function setIcon(id: string) {
  // Some ornaments have piece icons only; use their sphere instead of a missing set image.
  const iconId = relicIconIds.has(id) ? id : relicIconIds.has(`${id}_0`) ? `${id}_0` : null
  return asset(iconId ? `icon/relic/${iconId}` : 'misc/blank')
}
function canonical(v: any): any {
  if (Array.isArray(v)) return v.map(canonical)
  if (v && typeof v === 'object') return Object.fromEntries(Object.keys(v).sort().map(k => [k, canonical(v[k])]))
  return v
}
function hash(v: unknown) { return createHash('sha256').update(JSON.stringify(canonical(v))).digest('hex') }
function valuePrecision(character: any) {
  const values = character.relics.flatMap((r: any) => r.stats.map((s: any) => s.value_precision ??
    (s.raw_value != null ? 'display' : r.sub_affix_list?.length && r.sub_affix_list.every((a: any) => Number.isInteger(a.cnt) && a.cnt > 0 && (a.step == null || Number.isInteger(a.step))) ? 'exact_affix' : 'mixed')))
  return values.every((v: string) => v === 'exact_affix') ? 'exact_affix' : values.every((v: string) => v === 'display') ? 'display' : 'mixed'
}
function mapStat(kind: string): string {
  const result = (statConversion as Record<string, string>)[aliases[kind] ?? kind]
  if (!result) throw new WorkerError('UNSUPPORTED_RELIC_STAT', `Relic stat ${kind} is not supported by this engine.`, 'mainCharacter.character.relics')
  return result
}
function numeric(stat: any) {
  const key = mapStat(stat.type)
  if (typeof stat.value !== 'number' || !Number.isFinite(stat.value)) throw new WorkerError('NON_FINITE_STAT', 'Relic values must be finite.')
  return { stat: key, value: stat.value * (flat.has(key) ? 1 : 100) }
}
export function resolveCharacterId(character: any, explicit?: string | null) {
  initialize()
  const base = String(character.id)
  const candidate = explicit ?? (character.enhancement_id ? `${base}b${character.enhancement_id}` : base)
  if (candidate.split('b')[0] !== base) throw new WorkerError('CHARACTER_ID_MISMATCH', 'Engine kit ID belongs to another character.', 'engineCharacterId')
  if (character.enhanced && !character.enhancement_id && !explicit) throw new WorkerError('AMBIGUOUS_KIT_VARIANT', 'Enhanced characters need the exact enhancement ID.', 'engineCharacterId')
  if (!getGameMetadata().characters[candidate]) throw new WorkerError('UNKNOWN_CHARACTER', 'Character kit is absent from the pinned engine.', 'engineCharacterId')
  return candidate
}
function supportedAffinity(id: string, ids: unknown[]) {
  const rawIds = ids.filter((value: any) => typeof value !== 'object' || value?.unlocked === true)
    .map((value: any) => Number(typeof value === 'object' ? value.id : value))
  if (rawIds.some(v => !Number.isInteger(v) || v <= 0 || Math.floor(v / 100) !== Number(id.split('b')[0]))) {
    throw new WorkerError('INVALID_AFFINITIVE_EIDOLON', 'Affinitive eidolon IDs must belong to this character.')
  }
  // JS shifts wrap modulo 32. Unsupported EX numbers above the bitmask range
  // must not accidentally enable EX1 through the upstream conversion helper.
  const maskIds = rawIds.filter(value => value % 100 >= 1 && value % 100 <= 31)
  const rawFlags = exFlagsFromEidolonIds(id, maskIds)
  const supportedFlags = getSupportedFlags(rawFlags, getCharacterConfig(id as any)?.supportedExFlags ?? 0)
  const accepted = maskIds.filter(v => {
    const flag = exFlagsFromEidolonIds(id, [v])
    return Boolean(flag & supportedFlags)
  })
  return { rawIds: rawIds.map(String), accepted: accepted.map(String), flags: supportedFlags }
}
function validateLightCone(id: string, lc: string | null, path: string) {
  if (lc == null) return
  const meta = getGameMetadata()
  if (!meta.lightCones[lc]) throw new WorkerError('UNKNOWN_LIGHT_CONE', 'Light cone is absent from the pinned engine.', path)
  if (meta.characters[id].path !== meta.lightCones[lc].path) throw new WorkerError('LIGHT_CONE_PATH_MISMATCH', 'Light cone path does not match the character.', path)
}
export function normalizeCharacter(body: any) {
  initialize()
  const model = body.mainCharacter.character
  const id = resolveCharacterId(model, body.engineCharacterId)
  const meta = getGameMetadata()
  const warnings: { code: string, message: string }[] = []
  const affinity = supportedAffinity(id, model.affinitive_eidolons ?? [])
  if (affinity.rawIds.length !== affinity.accepted.length) warnings.push({ code: 'UNSUPPORTED_AFFINITIVE_EIDOLON', message: 'Some source affinity IDs have no implementation in this engine and were excluded.' })
  const original = {
    eidolon: model.eidolons_unlocked, lightConeId: model.light_cone ? String(model.light_cone.id) : null,
    superimposition: model.light_cone?.superimpose ?? null
  }
  const effective = body.customMain ? {
    eidolon: body.customMain.eidolon, lightConeId: body.customMain.lightcone,
    superimposition: body.customMain.lightcone == null ? null : body.customMain.superimposition
  } : { ...original }
  validateLightCone(id, effective.lightConeId, body.customMain ? 'customMain.lightcone' : 'mainCharacter.character.light_cone')
  const equipped: any = {}
  if (!Array.isArray(model.relics) || model.relics.length !== 6) throw new WorkerError('INCOMPLETE_RELICS', 'Six equipped relic slots are required.')
  for (const relic of model.relics) {
    const itemId = String(relic.id)
    const override = tidOverrides[itemId]
    const setId = override?.set ?? itemId.slice(1, 4)
    const slot = Number(override?.part ?? itemId.slice(4, 5))
    const grade = ({ '6': 5, '5': 4, '4': 3, '3': 2 } as Record<string, number>)[itemId[0]]
    const set = meta.relics.relicSets[setId]?.name
    const part = partConversion[slot]
    if (!set || !grade || !part || slot !== relic.type || grade !== relic.rarity || (relic.set_id != null && String(relic.set_id) !== setId)) {
      throw new WorkerError('RELIC_METADATA_MISMATCH', 'Relic item, slot, rarity and set must agree with the pinned engine.', 'mainCharacter.character.relics')
    }
    if (equipped[part]) throw new WorkerError('DUPLICATE_RELIC_SLOT', 'Relic slots must be unique.')
    if (!Array.isArray(relic.stats) || relic.stats.length < 1 || relic.stats.length > 5) throw new WorkerError('INVALID_RELIC_STATS', 'Relics need one main stat and up to four active substats.')
    const main = numeric(relic.stats[0])
    const substats = relic.stats.slice(1).map(numeric)
    if (new Set(substats.map((s: any) => s.stat)).size !== substats.length || substats.some((s: any) => s.stat === main.stat)) throw new WorkerError('DUPLICATE_RELIC_STAT', 'Relic main and substat types must be unique.')
    const augmentedStats: any = Object.fromEntries(Object.values(Stats).map(s => [s, 0]))
    augmentedStats.mainStat = main.stat
    augmentedStats.mainValue = main.value / (flat.has(main.stat) ? 1 : 100)
    for (const s of substats) augmentedStats[s.stat] = s.value / (flat.has(s.stat) ? 1 : 100)
    // Keep display precision as reported. Snapping HoYoLAB values to possible rolls
    // would hide measurement loss and invent affix quality.
    equipped[part] = {
      id: `${id}:${slot}:${itemId}`, part, set, grade, enhance: relic.level, main, substats,
      augmentedStats, previewSubstats: [], initialRolls: 0, weightScore: 0, verified: false, equippedBy: id,
      sourceItemId: itemId, sourceSetId: setId, sourceIcon: relic.icon || null
    }
  }
  const character = {
    id, form: {
      characterId: id, characterEidolon: effective.eidolon,
      characterEx: affinity.flags, lightCone: effective.lightConeId, lightConeSuperimposition: effective.superimposition ?? 0
    }, equipped
  }
  const changedFields = ['eidolon', 'lightConeId', 'superimposition'].filter(k => (original as any)[k] !== (effective as any)[k])
  return {
    character, warnings, changes: {
      applied: Boolean(body.customMain), original, effective, changedFields,
      affinitiveEidolonIds: affinity.rawIds, supportedAffinitiveEidolonIds: affinity.accepted
    }
  }
}

function paths() { return Object.values(PathNames).map(id => ({ id, name: id, icon: asset(`icon/path/${id}`) })) }
function elements() { return Object.values(ElementNames).map(id => ({ id, name: id, icon: asset(`icon/element/${id}`) })) }
function stateFor(selector: string) { return selector === SACERDOS_RELIVED_ORDEAL_1_STACK ? 'oneStack' : selector === SACERDOS_RELIVED_ORDEAL_2_STACK ? 'twoStacks' : null }
function sets() {
  return [...setConfigRegistry.values()].map(config => ({
    id: config.info.ingameId, name: config.id, category: config.info.setType,
    icon: setIcon(config.info.ingameId), teammateSelectable: Boolean(config.conditionals.teammate?.length),
    teammateOptions: (config.conditionals.teammate ?? []).map(option => ({
      selectorId: option.value, state: stateFor(option.value),
      label: stateFor(option.value) ? `${config.id} (${stateFor(option.value) === 'oneStack' ? '1' : '2'} stacks)` : config.id,
      assumedPieces: config.info.setType === 'relic' ? 4 : 2, nonstackable: option.nonstackable
    }))
  }))
}
function resolveSet(setId: string | null, state: string | null, category: string, path: string) {
  if (setId == null) {
    if (state != null) throw new WorkerError('SET_STATE_WITHOUT_SET', 'Set state requires a selected set.', path)
    return undefined
  }
  const set = sets().find(s => s.id === setId)
  if (!set) throw new WorkerError('UNKNOWN_SET', 'Set is absent from this engine.', path)
  if (set.category !== category) throw new WorkerError('SET_CATEGORY_MISMATCH', 'Set belongs to the other category.', path)
  if (!set.teammateSelectable) throw new WorkerError('UNSUPPORTED_TEAMMATE_SET', 'This set has no supported teammate effect.', path)
  const option = set.teammateOptions.find(o => o.state === (state ?? null))
  if (!option) throw new WorkerError(state == null ? 'SET_STATE_REQUIRED' : 'UNSUPPORTED_SET_STATE', 'Select a state advertised by the set catalog.', path)
  return option.selectorId
}
function configureTeam(members: any[], mainId: string) {
  if (members.length !== 3) throw new WorkerError('INVALID_TEAM_SIZE', 'Exactly three teammates are required.', 'team')
  const used = new Set([mainId.split('b')[0]])
  return members.map((member, i) => {
    const id = String(member.characterId)
    if (!getGameMetadata().characters[id]) throw new WorkerError('UNKNOWN_CHARACTER', 'Teammate kit is absent from this engine.', `team[${i}].characterId`)
    if (used.has(id.split('b')[0])) throw new WorkerError('DUPLICATE_TEAM_MEMBER', 'Characters cannot occupy multiple team slots.', `team[${i}]`)
    used.add(id.split('b')[0])
    validateLightCone(id, member.lightCone ?? null, `team[${i}].lightCone`)
    const affinity = supportedAffinity(id, member.affinitiveEidolons ?? [])
    return {
      characterId: id, characterEidolon: member.characterEidolon,
      characterEx: affinity.flags, lightCone: member.lightCone ?? null,
      lightConeSuperimposition: member.lightCone == null ? 0 : member.lightConeSuperimposition,
      teamRelicSet: resolveSet(member.relicSetId, member.relicSetState, 'relic', `team[${i}].relicSetId`),
      teamOrnamentSet: resolveSet(member.ornamentSetId, null, 'ornament', `team[${i}].ornamentSetId`)
    }
  })
}
function projectTeam(team: any[], source: 'default' | 'configured') {
  const allSets = sets()
  return team.filter(t => t?.characterId).map(t => {
    const setEffects = [t.teamRelicSet, t.teamOrnamentSet].filter(Boolean).map(selector => {
      const setId = teammateOptionValueToSetId[selector]
      const set = allSets.find(s => s.id === setId)!
      return {
        setId, pieces: set.category === 'relic' ? 4 : 2, icon: set.icon, selectorId: selector,
        state: stateFor(selector), source
      }
    })
    const selectedSet = (selector: string | null | undefined) => {
      if (!selector) return null
      const effect = setEffects.find(item => item.selectorId === selector)!
      const set = allSets.find(item => item.id === effect.setId)!
      return { id: effect.setId, name: set.name, icon: set.icon, pieces: effect.pieces,
        selectorId: effect.selectorId, state: effect.state, source: effect.source }
    }
    return {
      characterId: t.characterId, icon: asset(`icon/avatar/${t.characterId}`), eidolon: t.characterEidolon,
      lightConeId: t.lightCone ?? null, lightConeIcon: t.lightCone ? asset(`image/light_cone_portrait/${t.lightCone}`) : null,
      superimposition: t.lightCone ? t.lightConeSuperimposition : null, setEffects,
      selectedRelicsSet: selectedSet(t.teamRelicSet), selectedPlanarSet: selectedSet(t.teamOrnamentSet), buffsSource: 'preset'
    }
  })
}
function configuredProjection(team: any[]) {
  return team.filter(t => t?.characterId).map(t => ({
    characterId: t.characterId, lightCone: t.lightCone ?? null,
    characterEidolon: t.characterEidolon, lightConeSuperimposition: t.lightCone ? t.lightConeSuperimposition : 1,
    relicSetId: t.teamRelicSet ? teammateOptionValueToSetId[t.teamRelicSet] : null,
    ornamentSetId: t.teamOrnamentSet ? teammateOptionValueToSetId[t.teamOrnamentSet] : null,
    relicSetState: t.teamRelicSet ? stateFor(t.teamRelicSet) : null
  }))
}
function selectConfig(id: string, mode: string = 'auto') {
  const configs = listConfigs(getDefaultScoringMetadata(id as any))
  return { configs, selected: mode === 'auto' ? configs[0] : configs.find(c => c.configType === mode) }
}
function breakpoints(original: any, metadata: any, mode: any) {
  const penalties = getPenalizedStats(original.x, metadata, mode)
  const entries = new Map<string, any>()
  for (const b of metadata.softBreakpoints ?? []) entries.set(b.stat, { ...b, severity: 'soft' })
  for (const b of metadata.hardBreakpoints ?? []) {
    const previous = entries.get(b.stat)
    if (!previous || b.threshold >= previous.threshold) entries.set(b.stat, { ...b, severity: 'hard' })
  }
  if (penalties.has(Stats.RES) && !entries.has(Stats.RES)) entries.set(Stats.RES, { stat: Stats.RES, threshold: 0.3, severity: 'hard' })
  const failures = [...entries.values()].filter(e => penalties.has(e.stat)).map(e => ({
    statId: e.stat, severity: e.severity,
    threshold: e.threshold, actualValue: original.x.getSelfValue(StatsToStatKey[e.stat]), unit: flat.has(e.stat) ? 'flat' : 'ratio',
    penaltyEffect: e.stat === Stats.SPD || (e.stat === Stats.RES && original.simScore === 0) ? 'zeroOutput' : 'scaled'
  }))
  return { hardPassed: !failures.some(f => f.severity === 'hard'), failures }
}
export async function benchmark(payload: any) {
  initialize()
  const body = payload.body ?? payload
  const { character, warnings, changes } = normalizeCharacter(body)
  const { selected } = selectConfig(character.id, body.scoringMode)
  if (!selected) throw new WorkerError('UNSUPPORTED_SCORING_MODE', 'Character has no benchmark configuration for this mode.', 'scoringMode')
  const config: any = clone(selected)
  if (body.team) config.simulation.teammates = configureTeam(body.team, character.id)
  const orchestrator = prepareOrchestrator(character as any, config, character.equipped, {})
  const original = orchestrator.originalSimResult!
  const breakpointStatus = breakpoints(original, orchestrator.metadata, config.configType)
  const registry = SCORING_CONFIG_REGISTRY[config.configType]
  const rawOutputValue = original.x.getGlobalRegisterValue(registry.comboRegister)
  const comboDamage = original.x.getGlobalRegisterValue(GlobalRegister.COMBO_DMG)
  // Always execute both full reference searches; there is no damage-only fallback.
  await executeOrchestrator(orchestrator, { scoreOnly: true, searchRunner: async input => runComputeOptimalSimulationInline(input) })
  const baselineValue = orchestrator.baselineSimResult!.simScore
  const benchmarkValue = orchestrator.benchmarkSimScore!
  const perfectionValue = orchestrator.perfectionSimScore!
  const scoreable = [original.simScore, baselineValue, benchmarkValue, perfectionValue, orchestrator.percent].every(Number.isFinite) && benchmarkValue > baselineValue
  const zeroPenalty = breakpointStatus.failures.some(f => f.penaltyEffect === 'zeroOutput')
  const eligibility = !scoreable ? 'notScoreable' : zeroPenalty ? 'failedBreakpoint' : breakpointStatus.failures.length ? 'penalized' : 'eligible'
  const scorePercent = !scoreable ? null : zeroPenalty ? 0 : orchestrator.percent! * 100
  const grade = !scoreable ? null : zeroPenalty ? 'F' : getSimScoreGrade(orchestrator.percent!, false, 6, Boolean(character.form.lightCone))
  const context = orchestrator.context!
  const primaryAction = context.defaultActions.find(a => a.actionName === context.primaryAbilityKey)
  const primaryHit = primaryAction?.hits?.[0]
  const primaryEntityIndex = primaryHit?.sourceEntityIndex ?? 0
  const primaryEntity = primaryAction?.config.entitiesArray[primaryEntityIndex]
  const primaryActionStats = projectPrimaryActionStats(original.primaryActionStats, context.element, asset)
  const lightConeChanged = changes.changedFields.includes('lightConeId') || changes.changedFields.includes('superimposition')
  const { combatStats, deltaStats } = projectCombatStats({
    combat: original.x.toComputedStatsObject(),
    basic: original.x.c.toBasicStatsObject(),
    supplied: lightConeChanged ? undefined : body.mainCharacter.character.stats,
    element: context.element,
    // A memosprite's hit resolves against its own stats.
    mainHitStats: primaryEntityIndex === 0 && primaryHit?.outputTag === OutputTag.DAMAGE ? primaryActionStats : undefined,
  }, asset)
  const scorer = new ScoringCache({ metadataResolver: getDefaultScoringMetadata })
  const relicScores = Object.values(Parts).map((part, i) => {
    const r = character.equipped[part]
    const score = scorer.getCurrentRelicScore(r, character.id as any)
    const meta = scorer.getMeta(character.id as any)
    return {
      slot: slots[i], type: i + 1, itemId: r.sourceItemId, setId: r.sourceSetId, icon: r.sourceIcon ?? setIcon(r.sourceSetId),
      scorePercent: Number.isFinite(score.percentScore) ? score.percentScore : null, grade: score.rating || null,
      mainStatCorrect: !hasMainStat(part) || mainStatWeight(part, r.main.stat, meta) > 0
    }
  })
  const category = (step: any) => {
    const tag = AbilityMeta[step.actionType]?.outputTag
    return tag === OutputTag.HEAL ? 'healing' : tag === OutputTag.SHIELD ? 'shield' : tag === OutputTag.BUFF ? 'buff' : 'damage'
  }
  const outputTotals: Record<string, number> = {}
  for (const step of original.rotationDamage ?? []) outputTotals[category(step)] = (outputTotals[category(step)] ?? 0) + step.damage
  const damageDistribution = (original.rotationDamage ?? []).map((step, i) => ({
    actionIndex: i,
    actionId: step.actionName, actionType: step.actionType,
    outputCategory: category(step),
    value: step.damage, sharePercent: outputTotals[category(step)] > 0 ? step.damage / outputTotals[category(step)] * 100 : null
  }))
  const assumptions = ['Character and light cone levels are normalized to 80; all traces are maximized by Fribbels.',
    'Combat changes use supplied totals. Fribbels provides pre-combat totals for missing stats and after a light cone or superimposition change.',
    'Combat stats use the final default action and include resolved CRIT and elemental damage when the main character performs the primary damage hit.',
    'Teammates use engine preset stats, conditionals and supported set effects.',
    'The benchmark uses the same effective eidolon, light cone, superimposition, affinity and team as the original simulation.',
    'Scores describe the preset rotation and configuration; timing, action advance, energy and stacking frequency are not simulated.']
  if (body.mainCharacter.meta?.provider === 'hoyolab') warnings.push({ code: 'DISPLAY_PRECISION', message: 'HoYoLAB supplies rounded relic values; small numerical and threshold differences are expected.' })
  const buffStat = orchestrator.metadata.buffStat
  const metric = config.configType === 'buffer' && buffStat != null ? getAKeyName(buffStat) : config.configType === 'dps' ? 'comboDamage' : config.configType === 'heal' ? 'comboHealing' : config.configType === 'shield' ? 'comboShield' : 'buffValue'
  const unit = config.configType === 'dps' ? 'damage' : config.configType === 'heal' ? 'healing' : config.configType === 'shield' ? 'shield' : buffStat != null && !isFlatStat(buffStat) ? 'ratio' : 'flat'
  return {
    schemaVersion: 1, requestId: payload.requestId ?? 'worker', engineRevision: revision, dataVersion: CURRENT_DATA_VERSION,
    assumptionsVersion, inputHash: hash(body), configurationHash: hash({ revision, assumptionsVersion, form: character.form, config }),
    valuePrecision: valuePrecision(body.mainCharacter.character), sourceProvider: body.mainCharacter.meta?.provider,
    characterId: character.id, teamMode: body.team ? 'configured' : 'default', normalizationPolicy: 'fribbels_max', assumptions, warnings,
    mainCharacterUsed: {
      characterId: character.id, icon: asset(`icon/avatar/${character.id}`), eidolon: changes.effective.eidolon,
      lightConeId: changes.effective.lightConeId, lightConeIcon: changes.effective.lightConeId ? asset(`image/light_cone_portrait/${changes.effective.lightConeId}`) : null,
      superimposition: changes.effective.superimposition
    }, mainCharacterChanges: changes,
    benchmark: {
      mode: config.configType, metric, unit, actualValue: original.simScore, rawOutputValue, baselineValue, benchmarkValue,
      perfectionValue, scorePercent, grade, eligibility, breakpointStatus, effectiveSpeedTarget: orchestrator.benchmarkCombatSpdTarget ?? null,
      rawScorePercent: scoreable ? orchestrator.percent! * 100 : null, unavailableReason: !scoreable ? 'undefined-normalization' : zeroPenalty ? 'hard-breakpoint' : null
    },
    teamUsed: projectTeam(orchestrator.metadata.teammates, body.team ? 'configured' : 'default'),
    primaryActionId: primaryAction?.actionName ?? null, primaryEntityId: primaryEntity?.name ?? null, combatStats, deltaStats,
    primaryActionStats, relicScores, comboDamage, damageDistribution
  }
}

export async function operation(name: string, payload: any = {}) {
  initialize()
  const meta = getGameMetadata()
  const version = { engineRevision: revision, dataVersion: CURRENT_DATA_VERSION }
  if (name === 'benchmark') return benchmark(payload)
  if (name === 'availableCharacters') return {
    ...version, includeBeta: payload.includeBeta ?? true,
    characters: Object.values(meta.characters).filter(c => payload.includeBeta !== false || !c.unreleased).map(c => {
      const modes = listConfigs(getDefaultScoringMetadata(c.id))
      return {
        id: c.id, baseId: c.id.split('b')[0], variant: c.id.includes('b') ? c.id.slice(c.id.indexOf('b')) : null,
        name: c.name, icon: asset(`icon/avatar/${c.id}`), rarity: c.rarity, path: paths().find(p => p.id === c.path),
        element: elements().find(e => e.id === c.element), unreleased: c.unreleased, deprecated: isPreNovaflare(c.id),
        supportedBenchmarkModes: modes.map(m => m.configType), defaultBenchmarkMode: modes[0]?.configType ?? null
      }
    })
  }
  if (name === 'availableLightcones') return {
    ...version, includeBeta: payload.includeBeta ?? true,
    lightCones: Object.values(meta.lightCones).filter(l => payload.includeBeta !== false || !l.unreleased).map(l => ({
      id: l.id,
      name: l.name, icon: asset(`image/light_cone_portrait/${l.id}`), rarity: l.rarity, path: paths().find(p => p.id === l.path), unreleased: l.unreleased
    }))
  }
  if (name === 'availablePaths') return { dataVersion: CURRENT_DATA_VERSION, paths: paths() }
  if (name === 'availableElements') return { dataVersion: CURRENT_DATA_VERSION, elements: elements() }
  if (name === 'availableSets') return {
    ...version, category: payload.category ?? 'all',
    sets: sets().filter(s => !payload.category || payload.category === 'all' || payload.category === s.category)
  }
  if (name === 'availableStats') return {
    dataVersion: CURRENT_DATA_VERSION, stats: statCatalog(asset)
  }
  if (name === 'getDefaultTeam') {
    const id = String(payload.charId)
    if (!meta.characters[id]) throw new WorkerError('UNKNOWN_CHARACTER', 'Character kit is absent from the pinned engine.', 'charId', 404)
    const { configs, selected } = selectConfig(id, payload.scoringMode)
    return {
      ...version, characterId: id, selectedMode: selected?.configType ?? null, supportedModes: configs.map(c => c.configType),
      available: Boolean(selected), reason: selected ? null : 'No benchmark configuration for the selected mode.',
      teammates: projectTeam(selected?.simulation.teammates ?? [], 'default'), configuredTeam: configuredProjection(selected?.simulation.teammates ?? [])
    }
  }
  if (name === 'capabilities') return {
    schemaVersion: 1, ...version, assumptionsVersion,
    sourceSchemas: { enka: [1], hoyolab: [1] }, scoringModes: ['dps', 'buffer', 'heal', 'shield'],
    teamModes: ['default', 'configured'], normalizationPolicies: ['fribbels_max'], maxTeammates: 3
  }
  if (name === 'metadata') return {
    ...version, characterIds: Object.keys(meta.characters),
    characterPaths: Object.fromEntries(Object.values(meta.characters).map(c => [c.id, c.path])),
    lightConePaths: Object.fromEntries(Object.values(meta.lightCones).map(l => [l.id, l.path])), sets: sets()
  }
  if (name === 'health') return { status: 'ready' }
  throw new WorkerError('UNKNOWN_OPERATION', 'Worker operation is unsupported.')
}
