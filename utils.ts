import { processEnkaData } from './hsr-optimizer/src/lib/tabs/tabShowcase/dataProcessors'
import { CharacterConverter } from './hsr-optimizer/src/lib/importer/characterConverter'
import { prepareOrchestrator, executeOrchestrator } from './hsr-optimizer/src/lib/simulations/orchestrator/runDpsScoreBenchmarkOrchestrator'
import { getScoringMetadata } from './hsr-optimizer/src/lib/stores/scoring/scoringStore'
import { getGameMetadata } from './hsr-optimizer/src/lib/state/gameMetadata'
import { getElementalDmgFromContainer } from './hsr-optimizer/src/lib/scoring/simScoringUtils'
import { listConfigs } from './hsr-optimizer/src/lib/scoring/scoringConfig'
import { ScoringCache } from './hsr-optimizer/src/lib/relics/scoring/relicScorer'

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

function statEntry(key: string, value: number) {
    const meta = STAT_META[key] ?? { name: key, icon: '', isPercent: false }
    return { name: meta.name, icon: meta.icon, value, isPercent: meta.isPercent }
}

const BENCHMARK_TIERS = [
    { pct: 2.0, rank: 'WTF+' }, { pct: 1.9, rank: 'WTF' },
    { pct: 1.8, rank: 'SSS+' }, { pct: 1.7, rank: 'SSS' },
    { pct: 1.6, rank: 'SS+'  }, { pct: 1.5, rank: 'SS'  },
    { pct: 1.4, rank: 'S+'   }, { pct: 1.3, rank: 'S'   },
    { pct: 1.2, rank: 'A+'   }, { pct: 1.1, rank: 'A'   },
    { pct: 1.0, rank: 'B+'   }, { pct: 0.9, rank: 'B'   },
    { pct: 0.8, rank: 'C+'   }, { pct: 0.7, rank: 'C'   },
    { pct: 0.6, rank: 'D+'   }, { pct: 0.5, rank: 'D'   },
    { pct: 0.4, rank: 'F+'   }, { pct: 0.0, rank: 'F'   },
]

function percentToRank(pct: number): string {
    for (const tier of BENCHMARK_TIERS) {
        if (pct >= tier.pct) return tier.rank
    }
    return 'F'
}

interface CacheEntry { data: any; timestamp: number }

const CACHE_TTL = 5 * 60 * 1000
const enkaCache      = new Map<string, CacheEntry>()
const simResultCache = new Map<string, CacheEntry>()
const inFlightSims   = new Map<string, Promise<any>>()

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
    const cached = enkaCache.get(uid)
    if (cached && now - cached.timestamp < CACHE_TTL) return cached.data

    const resp = await fetch(`https://9di5b7zvtb.execute-api.us-west-2.amazonaws.com/prod/profile/${uid}`)
    if (!resp.ok) throw new Error(`Failed to fetch data for UID ${uid}`)
    const data = await resp.json()
    enkaCache.set(uid, { data, timestamp: now })
    return data
}


async function runSimulation(orchestrator: any) {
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
    const rawCharacters = processEnkaData(JSON.parse(JSON.stringify(enkaData)))

    const validCharacters = rawCharacters.filter((c: any) => {
        const relics = c.relicList ?? []
        return relics.every((r: any) => Array.isArray(r.subAffixList))
    })

    const rawChar = validCharacters[slot]
    if (!rawChar) throw new Error(`Slot out of range. Valid slots: 0 to ${validCharacters.length - 1}`)

    const targetCharacter = CharacterConverter.convert(rawChar)

    const scoringMetadata = getScoringMetadata(targetCharacter.id)
    const configs = listConfigs(scoringMetadata)
    if (configs.length === 0) throw new Error(`No scoring config available for character ${targetCharacter.id}`)
    const config = configs[0]

    const simKey = `${targetCharacter.id}:${config.configType}:${relicHash(targetCharacter.equipped)}`
    const now = Date.now()

    const cached = simResultCache.get(simKey)
    if (cached && now - cached.timestamp < CACHE_TTL) return cached.data

    const existing = inFlightSims.get(simKey)
    if (existing) return existing

    const compute = (async () => {
        const gameMetadata = getGameMetadata()
        const charMeta = gameMetadata.characters[targetCharacter.id as any]
        const lcId = targetCharacter.form.lightCone as string | null
        const lcMeta = lcId ? gameMetadata.lightCones[lcId as any] : null

        const orchestrator = prepareOrchestrator(
            targetCharacter as any,
            config,
            targetCharacter.equipped as any,
            {} as any
        )

        const baseStats   = orchestrator.originalSimResult.x.c
        const combatStats = orchestrator.originalSimResult.x.toComputedStatsObject()

        await runSimulation(orchestrator)

        const scoringCache = new ScoringCache()
        const equippedRelics = Object.values(targetCharacter.equipped) as any[]

        const PART_INDEX: Record<string, number> = {
            Head: 0, Hands: 1, Body: 2, Feet: 3, PlanarSphere: 4, LinkRope: 5
        }

        const relics = equippedRelics.map((relic: any) => {
            const score = scoringCache.getCurrentRelicScore(relic, targetCharacter.id as any)

            const relicSets = gameMetadata.relics.relicSets
            const setEntry = Object.values(relicSets).find((s: any) => s.name === relic.set) as any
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
                substats: (relic.substats ?? []).map((s: any) => ({
                    ...statEntry(s.stat, s.value),
                    rolledTimes: (s.rolls?.high ?? 0) + (s.rolls?.mid ?? 0) + (s.rolls?.low ?? 0),
                })),
                score: {
                    value: score.percentScore,
                    rank:  score.rating,
                },
            }
        })

        const character = {
            id:       targetCharacter.id,
            name:     charMeta?.name ?? targetCharacter.id,
            eidolon:  targetCharacter.form.characterEidolon ?? 0,
            level:    (rawChar as any).level ?? 80,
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
        }

        const lightCone = lcId ? {
            id:          lcId,
            name:        lcMeta?.name ?? lcId,
            rarity:      lcMeta?.rarity ?? 4,
            icon:        LC_ICON(lcId),
            art:         LC_ART(lcId),
            superimpose: targetCharacter.form.lightConeSuperimposition ?? 1,
        } : null

        const teammates = config.simulation.teammates.map((t: any) => ({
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
            rank: percentToRank(percent),
        }

        const elementDmgKey = charMeta?.element
            ? `${charMeta.element} DMG Boost`
            : null

        const baseStatsList = {
            hp:             statEntry('HP',                    baseStats.HP.get()),
            atk:            statEntry('ATK',                   baseStats.ATK.get()),
            def:            statEntry('DEF',                   baseStats.DEF.get()),
            spd:            statEntry('SPD',                   baseStats.SPD.get()),
            critRate:       statEntry('CRIT Rate',             baseStats.CR.get()),
            critDmg:        statEntry('CRIT DMG',              baseStats.CD.get()),
            hpPercent:      statEntry('HP%',                   baseStats.HP_P.get()),
            atkPercent:     statEntry('ATK%',                  baseStats.ATK_P.get()),
            defPercent:     statEntry('DEF%',                  baseStats.DEF_P.get()),
            ehr:            statEntry('Effect Hit Rate',        baseStats.EHR.get()),
            res:            statEntry('Effect RES',             baseStats.RES.get()),
            be:             statEntry('Break Effect',           baseStats.BE.get()),
            err:            statEntry('Energy Regeneration Rate', baseStats.ERR.get()),
            ohb:            statEntry('Outgoing Healing Boost', baseStats.OHB.get()),
            ...(elementDmgKey ? { dmgBoost: statEntry(elementDmgKey, baseStats.ELEMENTAL_DMG?.get() || 0) } : {}),
        }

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

        const result = {
            uid: enkaData.detailInfo?.uid ?? null,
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
            relics,
        }

        simResultCache.set(simKey, { data: result, timestamp: Date.now() })
        return result
    })()

    inFlightSims.set(simKey, compute)
    compute.finally(() => inFlightSims.delete(simKey))
    return compute
}
