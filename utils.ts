import { processEnkaData, APIResponse, UnconvertedCharacter, UnconvertedRelic } from './hsr-optimizer/src/lib/tabs/tabShowcase/dataProcessors'
import { CharacterConverter } from './hsr-optimizer/src/lib/importer/characterConverter'
import { prepareOrchestrator, executeOrchestrator } from './hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { calculateCustomTraces } from './hsr-optimizer/src/lib/optimization/calculateTraces'
import { getScoringMetadata } from './hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { getGameMetadata } from './hsr-optimizer/src/lib/state/gameMetadata'
import { getElementalDmgFromContainer, formatSimScore } from './hsr-optimizer/src/lib/scoring/simScoringUtils'
import { listConfigs, SCORING_CONFIG_REGISTRY } from './hsr-optimizer/src/lib/scoring/scoringConfig'
import { ScoringCache } from './hsr-optimizer/src/lib/relics/scoring/relicScorer'
import { getAKeyName, isFlatStat } from './hsr-optimizer/src/lib/optimization/engine/config/keys'
import { Character, CharacterId } from './hsr-optimizer/src/types/character'
import { ScoringConfig, SimulationMetadata } from './hsr-optimizer/src/types/metadata'
import { LightConeId } from './hsr-optimizer/src/types/lightCone'
import { Relic, PreviewRelics } from './hsr-optimizer/src/types/relic'
import { getSimScoreGrade } from './hsr-optimizer/src/lib/scoring/dpsScore'
import { BenchmarkSimulationOrchestrator } from './hsr-optimizer/src/lib/simulations/orchestrator/benchmarkSimulationOrchestrator'
import fs from 'fs'

const GH_RAW = 'https://github.com/fribbels/hsr-optimizer/raw/main/public/assets'
const ICON = `${GH_RAW}/icon`
const IMAGE = `${GH_RAW}/image`

const AVATAR_ICON    = (id: string)  => `${ICON}/avatar/${id}.webp`
const LC_ICON        = (id: string)  => `${ICON}/light_cone/${id}.webp`
const RELIC_SET_ICON = (id: string)  => `${ICON}/relic/${id}.webp`
const ELEMENT_ICON   = (el: string)  => `${ICON}/element/${el}.webp`
const PATH_ICON      = (path: string)=> `${ICON}/path/${path}.webp`
const PROPERTY_ICON  = (icon: string)=> `${ICON}/property/${icon}.webp`
const SPLASH_ART     = (id: string)  => `${IMAGE}/character_preview/${id}.webp`
const PORTRAIT_ART   = (id: string)  => `${IMAGE}/character_portrait/${id}.webp`
const LC_ART         = (id: string)  => `${IMAGE}/light_cone_portrait/${id}.webp`

const STAT_META: Record<string, { name: string, icon: string, isPercent: boolean }> = {
    'HP':                     { name: 'HP',               icon: PROPERTY_ICON('IconMaxHP'),                    isPercent: false },
    'ATK':                    { name: 'ATK',              icon: PROPERTY_ICON('IconAttack'),                   isPercent: false },
    'DEF':                    { name: 'DEF',              icon: PROPERTY_ICON('IconDefence'),                  isPercent: false },
    'SPD':                    { name: 'SPD',              icon: PROPERTY_ICON('IconSpeed'),                    isPercent: false },
    'CRIT Rate':              { name: 'CRIT Rate',        icon: PROPERTY_ICON('IconCriticalChance'),           isPercent: true  },
    'CRIT DMG':               { name: 'CRIT DMG',         icon: PROPERTY_ICON('IconCriticalDamage'),           isPercent: true  },
    'HP%':                    { name: 'HP%',              icon: PROPERTY_ICON('IconMaxHP'),                    isPercent: true  },
    'ATK%':                   { name: 'ATK%',             icon: PROPERTY_ICON('IconAttack'),                   isPercent: true  },
    'DEF%':                   { name: 'DEF%',             icon: PROPERTY_ICON('IconDefence'),                  isPercent: true  },
    'SPD%':                   { name: 'SPD%',             icon: PROPERTY_ICON('IconSpeed'),                    isPercent: true  },
    'Effect Hit Rate':        { name: 'Effect HIT',       icon: PROPERTY_ICON('IconStatusProbability'),        isPercent: true  },
    'Effect RES':             { name: 'Effect RES',       icon: PROPERTY_ICON('IconStatusResistance'),         isPercent: true  },
    'Break Effect':           { name: 'Break Effect',     icon: PROPERTY_ICON('IconBreakUp'),                  isPercent: true  },
    'Energy Regeneration Rate':{ name: 'ERR',             icon: PROPERTY_ICON('IconEnergyRecovery'),           isPercent: true  },
    'Outgoing Healing Boost': { name: 'Healing Boost',   icon: PROPERTY_ICON('IconHealRatio'),                isPercent: true  },
    'Physical DMG Boost':     { name: 'Physical DMG',    icon: PROPERTY_ICON('IconPhysicalAddedRatio'),       isPercent: true  },
    'Fire DMG Boost':         { name: 'Fire DMG',        icon: PROPERTY_ICON('IconFireAddedRatio'),           isPercent: true  },
    'Ice DMG Boost':          { name: 'Ice DMG',         icon: PROPERTY_ICON('IconIceAddedRatio'),            isPercent: true  },
    'Lightning DMG Boost':    { name: 'Lightning DMG',   icon: PROPERTY_ICON('IconThunderAddedRatio'),        isPercent: true  },
    'Wind DMG Boost':         { name: 'Wind DMG',        icon: PROPERTY_ICON('IconWindAddedRatio'),           isPercent: true  },
    'Quantum DMG Boost':      { name: 'Quantum DMG',     icon: PROPERTY_ICON('IconQuantumAddedRatio'),        isPercent: true  },
    'Imaginary DMG Boost':    { name: 'Imaginary DMG',   icon: PROPERTY_ICON('IconImaginaryAddedRatio'),      isPercent: true  },
    'Elation':                { name: 'Elation',          icon: PROPERTY_ICON('IconElation'),                  isPercent: true  },
}

function statEntry(key: string, value: number, isDelta: boolean = false) {
    const meta = STAT_META[key] ?? { name: key, icon: '', isPercent: false }
    return { name: meta.name, icon: meta.icon, value, isPercent: meta.isPercent, isDelta }
}



interface BasicStat { get: () => number }
type BaseStats = Record<string, BasicStat> & {
    HP: BasicStat, ATK: BasicStat, DEF: BasicStat, SPD: BasicStat,
    CR: BasicStat, CD: BasicStat, HP_P: BasicStat, ATK_P: BasicStat, DEF_P: BasicStat,
    EHR: BasicStat, RES: BasicStat, BE: BasicStat, ERR: BasicStat, OHB: BasicStat,
    ELATION?: BasicStat, ELEMENTAL_DMG?: BasicStat
}

function buildBaseStats(baseStats: BaseStats, elementDmgKey?: string | null) {
    return {
        hp:        statEntry('HP',       baseStats.HP.get()),
        atk:       statEntry('ATK',      baseStats.ATK.get()),
        def:       statEntry('DEF',      baseStats.DEF.get()),
        spd:       statEntry('SPD',      baseStats.SPD.get()),
        critRate:  statEntry('CRIT Rate',baseStats.CR.get()),
        critDmg:   statEntry('CRIT DMG', baseStats.CD.get()),
        hpPercent: statEntry('HP%',      baseStats.HP_P.get()),
        atkPercent:statEntry('ATK%',     baseStats.ATK_P.get()),
        defPercent:statEntry('DEF%',     baseStats.DEF_P.get()),
        ehr:       statEntry('Effect Hit Rate',         baseStats.EHR.get()),
        res:       statEntry('Effect RES',              baseStats.RES.get()),
        be:        statEntry('Break Effect',            baseStats.BE.get()),
        err:       statEntry('Energy Regeneration Rate',baseStats.ERR.get()),
        ohb:       statEntry('Outgoing Healing Boost',  baseStats.OHB.get()),
        elation:   statEntry('Elation',                 baseStats.ELATION?.get() ?? 0),
        ...(elementDmgKey ? { dmgBoost: statEntry(elementDmgKey, baseStats.ELEMENTAL_DMG?.get() || 0) } : {}),
    }
}

function buildBaseStatsFromMeta(charId: CharacterId, lcId: string | null, lcSuperimpose: number) {
    const meta     = getGameMetadata()
    const charMeta = meta.characters[charId]
    const lcMeta   = lcId ? meta.lightCones[lcId] : null

    const charStats  = charMeta?.stats ?? {}
    const traceStats = calculateCustomTraces(charMeta)
    const lcStats    = lcMeta?.stats ?? {}
    const lcImpose   = (lcMeta && charMeta?.path === lcMeta?.path)
        ? (lcMeta?.superimpositions?.[lcSuperimpose] ?? {})
        : {}

    const sum = (key: string) =>
        (charStats[key] ?? 0) + (traceStats[key] ?? 0) + (lcStats[key] ?? 0) + (lcImpose[key] ?? 0)

    return {
        hp:        statEntry('HP',                      sum('HP')),
        atk:       statEntry('ATK',                     sum('ATK')),
        def:       statEntry('DEF',                     sum('DEF')),
        spd:       statEntry('SPD',                     sum('SPD')),
        critRate:  statEntry('CRIT Rate',               sum('CRIT Rate')),
        critDmg:   statEntry('CRIT DMG',                sum('CRIT DMG')),
        hpPercent: statEntry('HP%',                     sum('HP%')),
        atkPercent:statEntry('ATK%',                    sum('ATK%')),
        defPercent:statEntry('DEF%',                    sum('DEF%')),
        ehr:       statEntry('Effect Hit Rate',         sum('Effect Hit Rate')),
        res:       statEntry('Effect RES',              sum('Effect RES')),
        be:        statEntry('Break Effect',            sum('Break Effect')),
        err:       statEntry('Energy Regeneration Rate',sum('Energy Regeneration Rate')),
        ohb:       statEntry('Outgoing Healing Boost',  sum('Outgoing Healing Boost')),
        elation:   statEntry('Elation',                 sum('Elation')),
    }
}

export interface CharacterStatsResult {
    uid: string | null
    hasBenchmark: boolean
    configType: string | null
    character: {
        id: string
        name: string
        eidolon: number
        level: number
        rarity: number
        element: { name: string, icon: string }
        path: { name: string, icon: string }
        icon: string
        splashArt: string
        portrait: string
    }
    lightCone: {
        id: string
        name: string
        rarity: number
        icon: string
        art: string
        superimpose: number
    } | null
    benchmark: { percent: number | null, rank: string | null }
    teammates: {
        characterId: string
        icon: string
        eidolon: number
        lightConeId: string | null
        lightConeIcon: string | null
        superimposition: number
    }[]
    scores: {
        originalSimScore: number | null
        benchmarkSimScore: number | null
        perfectionSimScore: number | null
        benchmarkBaselineScore: number | null
    }
    baseStats: Record<string, { name: string, icon: string, value: number, isPercent: boolean, isDelta: boolean }>
    combatStats: Record<string, { name: string, icon: string, value: number, isPercent: boolean, isDelta: boolean } | null>
    benchmarkStats: Record<string, { name: string, icon: string, value: number, isPercent: boolean, isDelta: boolean } | null>
    relics: {
        part: string
        set: string
        icon: string
        charIcon: string
        lvl: number
        isMaxed: boolean
        grade: number
        mainStat: { name: string, icon: string, value: number, isPercent: boolean, isDelta: boolean }
        substats: { name: string, icon: string, value: number, isPercent: boolean, isDelta: boolean, rolledTimes: number }[]
        score: { value: number, rank: string }
    }[]
    actions: { actionType: string, actionName: string, damage: number, buffStat?: string }[]
    benchmarkDisplay: { value: number | null, type: 'flat' | 'percent' | 'dmg' | null, name: string | null }
}

interface CacheEntry<T> { data: T; timestamp: number }

const CACHE_TTL = 5 * 60 * 1000
const enkaCache      = new Map<string, CacheEntry<APIResponse>>()
const simResultCache = new Map<string, CacheEntry<CharacterStatsResult>>()
const inFlightSims   = new Map<string, Promise<CharacterStatsResult>>()

const MAX_CONCURRENT_SIMS = 6
let activeSims = 0
const simQueue: Array<() => void> = []

function acquireSemaphore(): Promise<void> {
    return new Promise((resolve) => {
        if (activeSims < MAX_CONCURRENT_SIMS) { activeSims++; resolve() }
        else simQueue.push(() => { activeSims++; resolve() })
    })
}

function releaseSemaphore() {
    activeSims--
    if (simQueue.length > 0) simQueue.shift()!()
}

function relicHash(equipped: Record<string, Relic>): string {
    const keys = Object.keys(equipped ?? {}).sort()
    let h = ''
    for (const k of keys) {
        const r = equipped[k]
        if (!r) continue
        h += `${k}:${r.set ?? ''}:${r.enhance ?? 0}:${r.main?.stat ?? ''}:`
        const subs = [...(r.substats ?? [])].sort((a: { stat: string }, b: { stat: string }) => a.stat.localeCompare(b.stat))
        for (const s of subs) h += `${s.stat}=${Math.round(s.value * 10000)},`
    }
    return h
}

export type CustomTeammateInput = {
    characterId: string,
    lightCone: string,
    characterEidolon?: number,
    lightConeSuperimposition?: number,
    teamRelicSet?: string,
    teamOrnamentSet?: string,
}

type SimulationTeammate = SimulationMetadata['teammates'][number]

function normalizeCustomTeammates(input: CustomTeammateInput[]): SimulationTeammate[] {
    if (!Array.isArray(input) || input.length !== 3) {
        throw new Error('teammates must be an array of exactly 3 entries')
    }

    return input.map((t, i) => {
        if (!t?.characterId) throw new Error(`teammates[${i}].characterId is required`)
        if (!t?.lightCone) throw new Error(`teammates[${i}].lightCone is required`)
        return {
            characterId: t.characterId as CharacterId,
            lightCone: t.lightCone as LightConeId,
            characterEidolon: t.characterEidolon ?? 0,
            lightConeSuperimposition: t.lightConeSuperimposition ?? 1,
            teamRelicSet: t.teamRelicSet,
            teamOrnamentSet: t.teamOrnamentSet,
        }
    })
}

function teammateHash(teammates: SimulationTeammate[]): string {
    return teammates.map((t) =>
        `${t.characterId}:${t.lightCone}:${t.characterEidolon}:${t.lightConeSuperimposition}:${t.teamRelicSet ?? ''}:${t.teamOrnamentSet ?? ''}`
    ).join('|')
}

export async function fetchEnkaData(uid: string) {
    const now = Date.now()
    const cached = enkaCache.get(uid)
    if (cached && now - cached.timestamp < CACHE_TTL) return cached.data

    const resp = await fetch(`https://9di5b7zvtb.execute-api.us-west-2.amazonaws.com/prod/profile/${uid}`)
    if (!resp.ok) throw new Error(`Failed to fetch data for UID ${uid}`)
    const data = await resp.json()
    enkaCache.set(uid, { data, timestamp: now })
    return data
}


async function runSimulation(orchestrator: BenchmarkSimulationOrchestrator) {
    await acquireSemaphore()
    try {
        globalThis.SEQUENTIAL_BENCHMARKS = true
        await executeOrchestrator(orchestrator, { scoreOnly: true })
        orchestrator.calculateScores()
    } finally {
        releaseSemaphore()
    }
}


export async function calculateCustomCharacterStats(
    enkaData: APIResponse,
    slot: number,
    teammates: CustomTeammateInput[],
    performBenchmark: boolean = true,
) {
    const normalizedTeammates = normalizeCustomTeammates(teammates)
    return calculateCharacterStats(enkaData, slot, performBenchmark, normalizedTeammates)
}

export async function calculateCharacterStats(
    enkaData: APIResponse,
    slot: number,
    performBenchmark: boolean = true,
    customTeammates?: SimulationTeammate[],
): Promise<CharacterStatsResult> {
    const rawCharacters = processEnkaData(JSON.parse(JSON.stringify(enkaData)))

    const validCharacters = rawCharacters.filter((c: UnconvertedCharacter) => {
        const relics = c.relicList ?? []
        return relics.every((r: UnconvertedRelic) => Array.isArray(r.subAffixList))
    })

    const rawChar = validCharacters[slot]
    if (!rawChar) throw new Error(`Slot out of range. Valid slots: 0 to ${validCharacters.length - 1}`)

    const targetCharacter: Character = CharacterConverter.convert(rawChar)

    const scoringMetadata = getScoringMetadata(targetCharacter.id as CharacterId)
    const configs = listConfigs(scoringMetadata)
    const hasConfig = configs.length > 0
    const baseConfig = hasConfig ? configs[0] : null
    const config = baseConfig && customTeammates
        ? { ...baseConfig, simulation: { ...baseConfig.simulation, teammates: customTeammates } }
        : baseConfig

    const simKeyBase = customTeammates
        ? `sim_custom_${targetCharacter.id}_${relicHash(targetCharacter.equipped)}_${teammateHash(customTeammates)}`
        : `sim_${targetCharacter.id}_${relicHash(targetCharacter.equipped)}`
    const simKey = performBenchmark ? simKeyBase : `${simKeyBase}_nobenchmark`
    const cached = simResultCache.get(simKey)
    if (cached && Date.now() - cached.timestamp < CACHE_TTL) {
        return cached.data
    }
    
    const existing = inFlightSims.get(simKey)
    if (existing) return existing

    const compute = (async () => {
        const gameMetadata = getGameMetadata()
        const charMeta = gameMetadata.characters[targetCharacter.id as CharacterId]
        const lcId = targetCharacter.form.lightCone as string | null
        const lcMeta = lcId ? gameMetadata.lightCones[lcId] : null

        const character = {
            id:       targetCharacter.id,
            name:     charMeta?.name ?? targetCharacter.id,
            eidolon:  targetCharacter.form.characterEidolon ?? 0,
            level:    (rawChar as UnconvertedCharacter).level ?? 80,
            rarity:   charMeta?.rarity ?? 5,
            element: {
                name: charMeta?.element ?? '',
                icon: ELEMENT_ICON(charMeta?.element ?? 'None'),
            },
            path: {
                name: charMeta?.path ?? '',
                icon: PATH_ICON(charMeta?.path ?? 'None'),
            },
            icon:      AVATAR_ICON(targetCharacter.id),
            splashArt: SPLASH_ART(targetCharacter.id),
            portrait:  PORTRAIT_ART(targetCharacter.id),
        }

        const lightCone = lcId ? {
            id:          lcId,
            name:        lcMeta?.name ?? lcId,
            rarity:      lcMeta?.rarity ?? 4,
            icon:        LC_ICON(lcId),
            art:         LC_ART(lcId),
            superimpose: targetCharacter.form.lightConeSuperimposition ?? 1,
        } : null

        const PART_INDEX: Record<string, number> = {
            Head: 0, Hands: 1, Body: 2, Feet: 3, PlanarSphere: 0, LinkRope: 1
        }

        const scoringCache = hasConfig ? new ScoringCache() : null
        const equippedRelics = Object.values(targetCharacter.equipped) as Relic[]
        const relics = equippedRelics.map((relic: Relic) => {
            let score = { percentScore: 0, rating: 'F' }
            if (scoringCache) {
                try {
                    score = scoringCache.getCurrentRelicScore(relic, targetCharacter.id as CharacterId)
                } catch (e) {
                    // fallback if scoring fails
                }
            }

            const relicSets = gameMetadata.relics.relicSets
            const setEntry = Object.values(relicSets).find((s) => s.name === relic.set)
            const setId = setEntry?.id ?? ''
            const partIdx = PART_INDEX[relic.part] ?? 0
            const isMaxed = relic.enhance >= 15

            return {
                part:     relic.part,
                set:      relic.set,
                icon:     RELIC_SET_ICON(`${setId}_${partIdx}`),
                charIcon: AVATAR_ICON(targetCharacter.id),
                lvl:      relic.enhance,
                isMaxed,
                grade:    relic.grade,
                mainStat: statEntry(relic.main.stat, relic.main.value),
                substats: (relic.substats ?? []).map((s) => ({
                    ...statEntry(s.stat, s.value),
                    rolledTimes: (s.rolls?.high ?? 0) + (s.rolls?.mid ?? 0) + (s.rolls?.low ?? 0),
                })),
                score: {
                    value: score.percentScore,
                    rank:  score.rating,
                },
            }
        })

        if (!hasConfig || !performBenchmark) {
            const baseStatsList = buildBaseStatsFromMeta(
                targetCharacter.id as CharacterId,
                targetCharacter.form.lightCone as string | null,
                targetCharacter.form.lightConeSuperimposition ?? 1,
            )

            const fallbackActions: { actionType: string, actionName: string, damage: number, buffStat?: string }[] = []

            const fallbackCombatStats = {
                hp: null, atk: null, def: null, spd: null,
                critRate: null, critDmg: null, ehr: null, res: null,
                be: null, err: null, ohb: null, dmgBoost: null
            }

            const result = {
                uid: enkaData.detailInfo?.uid ?? null,
                hasBenchmark: false,
                configType: null,
                character,
                lightCone,
                benchmark: { percent: null, rank: null },
                teammates: [],
                scores: { originalSimScore: null, benchmarkSimScore: null, perfectionSimScore: null, benchmarkBaselineScore: null },
                baseStats: baseStatsList,
                combatStats: fallbackCombatStats,
                benchmarkStats: fallbackCombatStats,
                relics,
                actions: fallbackActions,
                benchmarkDisplay: { value: null, type: null, name: null },
            }
            simResultCache.set(simKey, { data: result, timestamp: Date.now() })
            return result
        }

        const orchestrator = prepareOrchestrator(
            targetCharacter,
            config!,
            targetCharacter.equipped as unknown as PreviewRelics,
            {}
        )

        const baseStats   = orchestrator.originalSimResult.x.c
        const combatStats = orchestrator.originalSimResult.x.toComputedStatsObject()

        await runSimulation(orchestrator)


        const teammates = (config?.simulation.teammates ?? []).map((t: SimulationTeammate) => ({
            characterId:    t.characterId,
            icon:           AVATAR_ICON(t.characterId),
            eidolon:        t.characterEidolon,
            lightConeId:    t.lightCone ?? null,
            lightConeIcon:  t.lightCone ? LC_ICON(t.lightCone) : null,
            superimposition: t.lightConeSuperimposition,
        }))

        const percent = orchestrator.percent ?? 0
        const benchmark = {
            percent,
            rank: getSimScoreGrade(percent, false, 6, !!lcId),
        }

        const elementDmgKey = charMeta?.element
            ? `${charMeta.element} DMG Boost`
            : null

        const baseStatsList = buildBaseStats(baseStats, elementDmgKey)

        const combatCritRate = orchestrator.originalSimResult.primaryActionStats?.sourceEntityCR ?? combatStats['CRIT Rate']
        const combatCritDmg  = orchestrator.originalSimResult.primaryActionStats?.sourceEntityCD  ?? combatStats['CRIT DMG']
        const combatDmgPct   = orchestrator.originalSimResult.primaryActionStats
            ? (orchestrator.originalSimResult.primaryActionStats.sourceEntityElementDmgBoost + orchestrator.originalSimResult.primaryActionStats.BOOST)
            : getElementalDmgFromContainer(orchestrator.originalSimResult.x, charMeta?.element)

        const combatStatsList = {
            hp:         statEntry('HP',          combatStats['HP']),
            atk:        statEntry('ATK',         combatStats['ATK']),
            def:        statEntry('DEF',         combatStats['DEF']),
            spd:        statEntry('SPD',         combatStats['SPD']),
            critRate:   statEntry('CRIT Rate',   combatCritRate),
            critDmg:    statEntry('CRIT DMG',    combatCritDmg),
            ehr:        statEntry('Effect Hit Rate',        combatStats['Effect Hit Rate'] ?? 0),
            res:        statEntry('Effect RES',             combatStats['Effect RES'] ?? 0),
            be:         statEntry('Break Effect',           combatStats['Break Effect'] ?? 0),
            err:        statEntry('Energy Regeneration Rate', combatStats['Energy Regeneration Rate'] ?? 0),
            ohb:        statEntry('Outgoing Healing Boost', combatStats['Outgoing Healing Boost'] ?? 0),
            ...(elementDmgKey ? { dmgBoost: statEntry(elementDmgKey, combatDmgPct) } : {}),
        }

        const checkDelta = (combatVal: number, baseVal: number) => Math.abs(combatVal - baseVal) > 0.0001;

        const benchmarkStatsList = {
            hp:         statEntry('HP',          combatStats['HP'], checkDelta(combatStats['HP'], baseStats.HP.get())),
            atk:        statEntry('ATK',         combatStats['ATK'], checkDelta(combatStats['ATK'], baseStats.ATK.get())),
            def:        statEntry('DEF',         combatStats['DEF'], checkDelta(combatStats['DEF'], baseStats.DEF.get())),
            spd:        statEntry('SPD',         combatStats['SPD'], checkDelta(combatStats['SPD'], baseStats.SPD.get())),
            critRate:   statEntry('CRIT Rate',   combatCritRate, checkDelta(combatCritRate, baseStats.CR.get())),
            critDmg:    statEntry('CRIT DMG',    combatCritDmg, checkDelta(combatCritDmg, baseStats.CD.get())),
            ehr:        statEntry('Effect Hit Rate',        combatStats['Effect Hit Rate'] ?? 0, checkDelta(combatStats['Effect Hit Rate'] ?? 0, baseStats.EHR.get())),
            res:        statEntry('Effect RES',             combatStats['Effect RES'] ?? 0, checkDelta(combatStats['Effect RES'] ?? 0, baseStats.RES.get())),
            be:         statEntry('Break Effect',           combatStats['Break Effect'] ?? 0, checkDelta(combatStats['Break Effect'] ?? 0, baseStats.BE.get())),
            err:        statEntry('Energy Regeneration Rate', combatStats['Energy Regeneration Rate'] ?? 0, checkDelta(combatStats['Energy Regeneration Rate'] ?? 0, baseStats.ERR.get())),
            ohb:        statEntry('Outgoing Healing Boost', combatStats['Outgoing Healing Boost'] ?? 0, checkDelta(combatStats['Outgoing Healing Boost'] ?? 0, baseStats.OHB.get())),
            elation:    statEntry('Elation',                combatStats['Elation'] ?? 0, checkDelta(combatStats['Elation'] ?? 0, baseStats.ELATION?.get() ?? 0)),
            ...(elementDmgKey ? { dmgBoost: statEntry(elementDmgKey, combatDmgPct, checkDelta(combatDmgPct, baseStats.ELEMENTAL_DMG?.get() ?? 0)) } : {}),
        }

        const actions = orchestrator.originalSimResult.rotationDamage ?? []

        const buffStat = config.simulation.buffStat
        let benchmarkDisplayName = ''
        let benchmarkDisplayType: 'flat' | 'percent' | 'dmg' = 'dmg'

        if (buffStat != null) { 
            benchmarkDisplayName = `${getAKeyName(buffStat).toUpperCase()} Buff`
            benchmarkDisplayType = isFlatStat(buffStat) ? 'flat' : 'percent'
        } else {
            if (config.configType === 'dps') benchmarkDisplayName = 'Combo DMG'
            else if (config.configType === 'heal') benchmarkDisplayName = 'Healing'
            else if (config.configType === 'shield') benchmarkDisplayName = 'Shield'
            else benchmarkDisplayName = 'Combo DMG'
            benchmarkDisplayType = 'dmg'
        }

        const benchmarkDisplay = {
            value: orchestrator.originalSimResult.simScore,
            type: benchmarkDisplayType,
            name: benchmarkDisplayName
        }

        const result = {
            uid: enkaData.detailInfo?.uid ?? null,
            hasBenchmark: true,
            configType: orchestrator.configType,
            character,
            lightCone,
            benchmark,
            teammates,
            scores: {
                originalSimScore:     orchestrator.originalSimResult.simScore,
                benchmarkSimScore:    orchestrator.benchmarkSimScore,
                perfectionSimScore:   orchestrator.perfectionSimScore,
                benchmarkBaselineScore: orchestrator.benchmarkBaselineScore,
            },
            baseStats:   baseStatsList,
            combatStats: combatStatsList,
            benchmarkStats: benchmarkStatsList,
            relics,
            actions,
            benchmarkDisplay,
        }

        simResultCache.set(simKey, { data: result, timestamp: Date.now() })
        return result
    })()

    inFlightSims.set(simKey, compute)
    compute.finally(() => inFlightSims.delete(simKey))
    return compute
}
