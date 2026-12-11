// Exercise the current Node RPC worker against every captured common build.
// Compare numerical results with the independent native-controlled research run.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'
import { createInterface } from 'node:readline'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..')
const capture = JSON.parse(readFileSync(resolve(root, 'src/runs/showcase-pairs.sanitized.json'), 'utf8'))
const references = JSON.parse(readFileSync(resolve(root, 'src/runs/provider-score-comparison.json'), 'utf8'))
const child = spawn(process.execPath, ['--max-old-space-size=256', resolve(root, 'src/worker/dist/main.mjs')], { cwd: root, stdio: ['pipe', 'pipe', 'pipe'] })
// Read diagnostics so the pipe cannot block, without exposing request data.
child.stderr.on('data', () => {})
const replies = createInterface({ input: child.stdout })[Symbol.asyncIterator]()
let sequence = 0
const rows = []
const near = (actual, expected, label) => assert(Math.abs(actual - expected) <= Math.max(1e-7, Math.abs(expected) * 1e-10), `${label}: ${actual} vs ${expected}`)
async function rpc(payload) {
  const id = String(++sequence)
  child.stdin.write(JSON.stringify({ id, operation: 'benchmark', payload }) + '\n')
  const reply = await replies.next()
  assert(!reply.done, 'Worker must remain alive')
  const value = JSON.parse(reply.value)
  assert.equal(value.id, id)
  assert.equal(value.ok, true, JSON.stringify(value.error))
  return value.result
}
try {
  for (const pair of capture.pairs.filter(pair => pair.enka && pair.hoyolab)) {
    const controls = references.rows.find(row => row.engineId === pair.engineId)
    for (const mode of controls.benchmarks) {
      const responses = {}
      for (const provider of ['enka', 'hoyolab']) {
        const body = { mainCharacter: { meta: { provider, schema_version: 1 }, character: pair[provider].model },
          engineCharacterId: pair.engineId, scoringMode: mode.mode }
        const actual = await rpc({ body, requestId: `provider-verification-${sequence + 1}` })
        const expected = mode[provider]
        near(actual.comboDamage, expected.comboDamage, `${pair.engineId}/${provider}/comboDamage`)
        near(actual.benchmark.rawScorePercent, expected.scorePercent, `${pair.engineId}/${provider}/scorePercent`)
        near(actual.benchmark.actualValue, expected.references.original, `${pair.engineId}/${provider}/original`)
        near(actual.benchmark.baselineValue, expected.references.baseline, `${pair.engineId}/${provider}/baseline`)
        near(actual.benchmark.benchmarkValue, expected.references.benchmark, `${pair.engineId}/${provider}/benchmark`)
        near(actual.benchmark.perfectionValue, expected.references.perfection, `${pair.engineId}/${provider}/perfection`)
        for (const relic of actual.relicScores) {
          const target = controls.relicScores[provider].relics.find(r => String(r.itemId) === relic.itemId)
          assert(target, 'Scored relic identity matches independent capture')
          near(relic.scorePercent, target.scorePercent, `${pair.engineId}/${provider}/relic/${relic.itemId}`)
        }
        assert.equal(actual.relicScores.length, 6)
        assert.equal(actual.teamUsed.length, 3)
        responses[provider] = actual
      }
      assert.equal(responses.enka.configurationHash, responses.hoyolab.configurationHash)
      rows.push({ characterId: pair.engineId, mode: mode.mode,
        providerResultsNumericallyMatchIndependentControls: true,
        sourceConfigurationHashesEqual: true,
        enkaInputHash: responses.enka.inputHash, hoyolabInputHash: responses.hoyolab.inputHash,
        configurationHash: responses.enka.configurationHash,
        affinitiveEidolonIds: responses.enka.mainCharacterChanges.affinitiveEidolonIds })
    }
  }
  const result = { checkedClientDate: '2026-12-11', workerArtifact: 'src/worker/dist/main.mjs', nodeHeapLimitMb: 256, successfulProviderRuns: sequence, matchedModePairs: rows.length,
    controls: 'Independent real optimizer simulation with raw-Enka native controls',
    relicGradePolicy: 'Worker uses verified=false for caller-submitted JSON; research official-source controls use verified=true. Numeric scores match.', rows }
  writeFileSync(resolve(root, 'src/runs/worker-provider-verification.json'), JSON.stringify(result, null, 2) + '\n')
  console.log(JSON.stringify({ successfulProviderRuns: sequence, matchedModePairs: rows.length, numericalControlsPassed: true }))
} finally {
  child.stdin.end()
  child.kill()
}
