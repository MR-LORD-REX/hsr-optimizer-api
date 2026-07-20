import { processEnkaData } from './hsr-optimizer/src/lib/tabs/tabShowcase/dataProcessors'
import { CharacterConverter } from './hsr-optimizer/src/lib/importer/characterConverter'
import { prepareOrchestrator, executeOrchestrator } from './hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { getScoringMetadata } from './hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { getGameMetadata } from './hsr-optimizer/src/lib/state/gameMetadata'
import { getElementalDmgFromContainer } from './hsr-optimizer/src/lib/scoring/simScoringUtils'
import { listConfigs } from './hsr-optimizer/src/lib/scoring/scoringConfig'

interface CacheEntry {
    data: any;
    timestamp: number;
}

const CACHE_TTL = 5 * 60 * 1000
const enkaCache = new Map<string, CacheEntry>()
const simResultCache = new Map<string, CacheEntry>()
const inFlightSims = new Map<string, Promise<any>>()

const MAX_CONCURRENT_SIMS = 6
let activeSims = 0
const simQueue: Array<() => void> = []

function acquireSemaphore(): Promise<void> {
    return new Promise((resolve) => {
        if (activeSims < MAX_CONCURRENT_SIMS) {
            activeSims++
            resolve()
        } else {
            simQueue.push(() => { activeSims++; resolve() })
        }
    })
}

function releaseSemaphore() {
    activeSims--
    if (simQueue.length > 0) simQueue.shift()!()
}

function relicHash(equipped: any): string {
    const keys = Object.keys(equipped ?? {}).sort()
    let h = ''
    for (const k of keys) {
        const r = equipped[k]
        if (!r) continue
        h += `${k}:${r.set ?? ''}:${r.enhance ?? 0}:${r.main?.stat ?? ''}:`
        const subs = [...(r.substats ?? [])].sort((a: any, b: any) => a.stat.localeCompare(b.stat))
        for (const s of subs) h += `${s.stat}=${Math.round(s.value * 10000)},`
    }
    return h
}

export async function fetchEnkaData(uid: string) {
    const now = Date.now()
    const cacheEntry = enkaCache.get(uid)
    if (cacheEntry && now - cacheEntry.timestamp < CACHE_TTL) {
        return cacheEntry.data
    }

    const resp = await fetch(`https://9di5b7zvtb.execute-api.us-west-2.amazonaws.com/prod/profile/${uid}`)
    if (!resp.ok) throw new Error(`Failed to fetch data for UID ${uid}`)
    const data = await resp.json()
    enkaCache.set(uid, { data, timestamp: now })
    return data
}

async function runSimulation(targetCharacter: any, config: any, orchestrator: any) {
    await acquireSemaphore()
    try {
        globalThis.SEQUENTIAL_BENCHMARKS = true
        await executeOrchestrator(orchestrator, { scoreOnly: true })
        orchestrator.calculateScores()
    } finally {
        releaseSemaphore()
    }
}

export async function calculateCharacterStats(enkaData: any, slot: number) {
    let enkaDataClone = JSON.parse(JSON.stringify(enkaData))
    let characters = processEnkaData(enkaDataClone)

    const validCharacters = characters.filter((c: any) => {
        const relics = c.relics ?? []
        return relics.every((r: any) => Array.isArray(r.subAffixList))
    })

    let converted = validCharacters.map((c: any) => CharacterConverter.convert(c))

    if (slot < 0 || slot >= converted.length) {
        throw new Error(`Slot out of range. Valid slots: 0 to ${converted.length - 1}`)
    }

    let targetCharacter = converted[slot]

    const scoringMetadata = getScoringMetadata(targetCharacter.id)
    const configs = listConfigs(scoringMetadata)
    if (configs.length === 0) throw new Error(`No scoring config available for character ${targetCharacter.id}`)
    const config = configs[0]

    const simKey = `${targetCharacter.id}:${config.configType}:${relicHash(targetCharacter.equipped)}`
    const now = Date.now()

    const cached = simResultCache.get(simKey)
    if (cached && now - cached.timestamp < CACHE_TTL) {
        return cached.data
    }

    const existing = inFlightSims.get(simKey)
    if (existing) return existing

    const compute = (async () => {
        const orchestrator = prepareOrchestrator(
            targetCharacter as any,
            config,
            targetCharacter.equipped as any,
            {} as any
        )

        const baseStats = orchestrator.originalSimResult.x.c
        const combatStats = orchestrator.originalSimResult.x.toComputedStatsObject()

        await runSimulation(targetCharacter, config, orchestrator)

        const result = {
        characterId: targetCharacter.id,
        defaultTeammatesUsed: config.simulation.teammates.map(t => ({
            characterId: t.characterId,
            icon: `https://github.com/fribbels/hsr-optimizer/raw/main/public/assets/icon/avatar/${t.characterId}.webp`,
            eidolon: t.characterEidolon,
            lightConeId: t.lightCone,
            lightConeIcon: t.lightCone ? `https://github.com/fribbels/hsr-optimizer/raw/main/public/assets/icon/light_cone/${t.lightCone}.webp` : null,
            superimposition: t.lightConeSuperimposition
        })),
        percent: orchestrator.percent,
        configType: orchestrator.configType,
        
        scores: {
            originalSimScore: orchestrator.originalSimResult.simScore,
            benchmarkSimScore: orchestrator.benchmarkSimScore,
            perfectionSimScore: orchestrator.perfectionSimScore,
            benchmarkBaselineScore: orchestrator.benchmarkBaselineScore,
        },
        
        baseStats: {
            hp: baseStats.HP.get(),
            atk: baseStats.ATK.get(),
            def: baseStats.DEF.get(),
            spd: baseStats.SPD.get(),
            critRate: baseStats.CR.get(),
            critDmg: baseStats.CD.get(),
            dmgPercent: baseStats.ELEMENTAL_DMG?.get() || 0,
            // additional stats from BasicKey
            hpPercent: baseStats.HP_P.get(),
            atkPercent: baseStats.ATK_P.get(),
            defPercent: baseStats.DEF_P.get(),
            spdPercent: baseStats.SPD_P.get(),
            ehr: baseStats.EHR.get(),
            res: baseStats.RES.get(),
            be: baseStats.BE.get(),
            err: baseStats.ERR.get(),
            ohb: baseStats.OHB.get(),
            physicalDmgBoost: baseStats.PHYSICAL_DMG_BOOST.get(),
            fireDmgBoost: baseStats.FIRE_DMG_BOOST.get(),
            iceDmgBoost: baseStats.ICE_DMG_BOOST.get(),
            lightningDmgBoost: baseStats.LIGHTNING_DMG_BOOST.get(),
            windDmgBoost: baseStats.WIND_DMG_BOOST.get(),
            quantumDmgBoost: baseStats.QUANTUM_DMG_BOOST.get(),
            imaginaryDmgBoost: baseStats.IMAGINARY_DMG_BOOST.get(),
            elation: baseStats.ELATION?.get() || 0,
        },

        combatStats: {
            hp: combatStats['HP'],
            atk: combatStats['ATK'],
            def: combatStats['DEF'],
            spd: combatStats['SPD'],
            critRate: orchestrator.originalSimResult.primaryActionStats?.sourceEntityCR || combatStats['CRIT Rate'],
            critDmg: orchestrator.originalSimResult.primaryActionStats?.sourceEntityCD || combatStats['CRIT DMG'],
            dmgPercent: orchestrator.originalSimResult.primaryActionStats ? 
                (orchestrator.originalSimResult.primaryActionStats.sourceEntityElementDmgBoost + orchestrator.originalSimResult.primaryActionStats.BOOST) :
                getElementalDmgFromContainer(orchestrator.originalSimResult.x, getGameMetadata().characters[targetCharacter.id].element),
            // additional stats from toComputedStatsObject()
            hpPercent: combatStats['HP%'],
            atkPercent: combatStats['ATK%'],
            defPercent: combatStats['DEF%'],
            spdPercent: combatStats['SPD%'],
            ehr: combatStats['Effect Hit Rate'],
            res: combatStats['Effect RES'],
            be: combatStats['Break Effect'],
            err: combatStats['Energy Regeneration Rate'],
            ohb: combatStats['Outgoing Healing Boost'],
            physicalDmgBoost: combatStats['Physical DMG Boost'],
            fireDmgBoost: combatStats['Fire DMG Boost'],
            iceDmgBoost: combatStats['Ice DMG Boost'],
            lightningDmgBoost: combatStats['Lightning DMG Boost'],
            windDmgBoost: combatStats['Wind DMG Boost'],
            quantumDmgBoost: combatStats['Quantum DMG Boost'],
            imaginaryDmgBoost: combatStats['Imaginary DMG Boost'],
            elation: combatStats['Elation'] || 0,
            boost: combatStats['BOOST'] || 0,
            vulnerability: combatStats['VULNERABILITY'] || 0,
            resPen: combatStats['RES_PEN'] || 0,
            defPen: combatStats['DEF_PEN'] || 0,
            ehp: combatStats['EHP'] || 0,
            dmgReduction: combatStats['DMG_RED'] || 0,
            effectResPen: combatStats['EFFECT_RES_PEN'] || 0,
        }
    }

        simResultCache.set(simKey, { data: result, timestamp: Date.now() })
        return result
    })()

    inFlightSims.set(simKey, compute)
    compute.finally(() => inFlightSims.delete(simKey))
    return compute
}
