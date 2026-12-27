import { type ElementName, ElementToDamage, Stats, type StatsValues } from '../../hsr-optimizer/src/lib/constants/constants'

type StatDefinition = { type: string, engineStat: StatsValues, name: string, icon: string, flat?: boolean, boostStat?: string }

// These are the final character-stat keys emitted by hoyo-py. Relic percentage
// inputs remain separate from final totals; the engine's action-level HP_P etc.
// are intermediate battle modifiers, not final character property values.
export const battleStatDefinitions: StatDefinition[] = [
  { type: 'MaxHP', engineStat: Stats.HP, name: 'HP', icon: 'IconMaxHP', flat: true },
  { type: 'Attack', engineStat: Stats.ATK, name: 'ATK', icon: 'IconAttack', flat: true },
  { type: 'Defence', engineStat: Stats.DEF, name: 'DEF', icon: 'IconDefence', flat: true },
  { type: 'Speed', engineStat: Stats.SPD, name: 'SPD', icon: 'IconSpeed', flat: true },
  { type: 'CriticalChance', engineStat: Stats.CR, name: 'CRIT Rate', icon: 'IconCriticalChance', boostStat: 'CR_BOOST' },
  { type: 'CriticalDamage', engineStat: Stats.CD, name: 'CRIT DMG', icon: 'IconCriticalDamage', boostStat: 'CD_BOOST' },
  { type: 'BreakDamageAddedRatio', engineStat: Stats.BE, name: 'Break Effect', icon: 'IconBreakUp' },
  { type: 'HealRatio', engineStat: Stats.OHB, name: 'Outgoing Healing Boost', icon: 'IconHealRatio' },
  { type: 'SPRatio', engineStat: Stats.ERR, name: 'Energy Regeneration Rate', icon: 'IconEnergyRecovery' },
  { type: 'StatusProbability', engineStat: Stats.EHR, name: 'Effect Hit Rate', icon: 'IconStatusProbability' },
  { type: 'StatusResistance', engineStat: Stats.RES, name: 'Effect RES', icon: 'IconStatusResistance' },
  { type: 'PhysicalAddedRatio', engineStat: Stats.Physical_DMG, name: 'Physical DMG Boost', icon: 'IconPhysicalAddedRatio' },
  { type: 'FireAddedRatio', engineStat: Stats.Fire_DMG, name: 'Fire DMG Boost', icon: 'IconFireAddedRatio' },
  { type: 'IceAddedRatio', engineStat: Stats.Ice_DMG, name: 'Ice DMG Boost', icon: 'IconIceAddedRatio' },
  { type: 'ThunderAddedRatio', engineStat: Stats.Lightning_DMG, name: 'Lightning DMG Boost', icon: 'IconThunderAddedRatio' },
  { type: 'WindAddedRatio', engineStat: Stats.Wind_DMG, name: 'Wind DMG Boost', icon: 'IconWindAddedRatio' },
  { type: 'QuantumAddedRatio', engineStat: Stats.Quantum_DMG, name: 'Quantum DMG Boost', icon: 'IconQuantumAddedRatio' },
  { type: 'ImaginaryAddedRatio', engineStat: Stats.Imaginary_DMG, name: 'Imaginary DMG Boost', icon: 'IconImaginaryAddedRatio' },
  { type: 'ElationDamageAddedRatio', engineStat: Stats.Elation, name: 'Elation', icon: 'IconElation' },
]

export type BattleStat = {
  type: string, base_value: number | null, added_value: number | null,
  value: number, name: string, icon: string, is_percentage: boolean, formatted_value: string,
}
export type DeltaStat = BattleStat & { delta_value: number }

function finalValue(definition: StatDefinition, value: number) {
  // Fribbels stores ERR as the additional rate. The game/Enka property is the
  // full regeneration multiplier, whose no-bonus value is 1 (100%).
  return definition.type === 'SPRatio' ? value + 1 : value
}

function row(definition: StatDefinition, value: number, base: number | null, asset: (path: string) => string): BattleStat {
  return {
    type: definition.type, base_value: base, added_value: base == null ? null : value - base,
    value, name: definition.name, icon: asset(`icon/property/${definition.icon}`), is_percentage: !definition.flat,
    formatted_value: !definition.flat ? `${(Math.floor(value * 1000) / 10).toFixed(1)}%`
      : definition.type === 'Speed' ? value.toFixed(2) : String(Math.floor(value)),
  }
}

type CombatStatInputs = {
  combat: Record<string, number>
  basic: Record<StatsValues, number>
  supplied?: Record<string, { value: number }>
  element: ElementName
  mainHitStats?: Record<string, BattleStat>
}

export function projectCombatStats(inputs: CombatStatInputs, asset: (path: string) => string) {
  const { combat, basic, supplied, element, mainHitStats } = inputs
  const combatStats: Record<string, BattleStat> = {}
  const deltaStats: Record<string, DeltaStat> = {}
  for (const definition of battleStatDefinitions) {
    const { type, engineStat } = definition
    const equipped = finalValue(definition, basic[engineStat])
    const base = supplied?.[type]?.value ?? equipped
    // Resolved hit totals already include conditional CRIT and generic damage boosts.
    const boostStat = engineStat === ElementToDamage[element] ? 'BOOST' : definition.boostStat
    const boost = boostStat ? combat[boostStat] ?? 0 : 0
    const resolved = mainHitStats?.[type]?.value ?? finalValue(definition, combat[engineStat] + boost)
    if (!Number.isFinite(base) || !Number.isFinite(resolved)) throw new Error(`Invalid combat stat: ${type}`)
    // Avoid highlighting Float32 conversion noise when the simulation left a stat alone.
    const tolerance = definition.flat ? Math.max(1e-4, Math.abs(base) * 1e-7) : 1e-7
    const value = resolved === equipped && Math.abs(resolved - base) <= tolerance ? base : resolved
    const projected = row(definition, value, base, asset)
    combatStats[type] = projected
    if (projected.added_value) deltaStats[type] = { ...projected, delta_value: projected.added_value }
  }
  return { combatStats, deltaStats }
}

export function projectPrimaryActionStats(primary: any, element: string, asset: (path: string) => string) {
  const result: Record<string, BattleStat> = {}
  if (!primary) return result
  // Fribbels displays generic (action + hit) and elemental bonuses together.
  const entries = [
    ['CriticalChance', primary.sourceEntityCR], ['CriticalDamage', primary.sourceEntityCD],
    [{ Physical: 'PhysicalAddedRatio', Fire: 'FireAddedRatio', Ice: 'IceAddedRatio', Lightning: 'ThunderAddedRatio',
      Wind: 'WindAddedRatio', Quantum: 'QuantumAddedRatio', Imaginary: 'ImaginaryAddedRatio' }[element], primary.sourceEntityElementDmgBoost + primary.BOOST],
  ]
  for (const [type, value] of entries) {
    const definition = battleStatDefinitions.find(d => d.type === type)
    if (definition && typeof value === 'number' && Number.isFinite(value)) result[definition.type] = row(definition, value, null, asset)
  }
  return result
}

export function statCatalog(asset: (path: string) => string) {
  return battleStatDefinitions.map(d => ({ id: d.type, name: d.name, unit: d.flat ? 'flat' : 'ratio', icon: asset(`icon/property/${d.icon}`) }))
}
