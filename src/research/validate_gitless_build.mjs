// Exercise the source-pin path used by Render after it removes Git metadata.
// Installed host dependencies are reused; this is not a Docker image test.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..')
const runs = resolve(root, 'src/runs')
const optimizer = realpathSync(resolve(root, 'hsr-optimizer'))
const record = JSON.parse(readFileSync(resolve(root, 'src/deploy/engine-pin.json'), 'utf8'))
const temporary = mkdtempSync(join(runs, '.gitless-build-'))
const fixture = join(temporary, 'repo')
const contained = (base, path) => {
  const local = relative(base, path)
  return local === '' || (!isAbsolute(local) && local !== '..' && !local.startsWith(`..${sep}`))
}
const environment = Object.fromEntries(Object.entries(process.env).filter(([key]) => key.toLowerCase() !== 'path' && key !== 'HSR_ENGINE_REVISION'))
environment.PATH = ''

try {
  assert(record.sourceFiles?.length, 'The checked-in pin must describe its source files.')
  for (const name of record.sourceFiles) {
    assert(typeof name === 'string' && !name.includes('\\') && !isAbsolute(name) && !name.split('/').includes('..'), 'Source paths must be relative and canonical.')
    assert(!name.split('/').some(part => part === '.git' || part === 'node_modules'), 'Git metadata and dependencies are not source-pin inputs.')
    const from = realpathSync(resolve(optimizer, name))
    assert(contained(optimizer, from), 'The pin must not read outside the optimizer checkout.')
    const to = resolve(fixture, 'hsr-optimizer', name)
    mkdirSync(dirname(to), { recursive: true })
    copyFileSync(from, to)
  }
  for (const name of ['engine_pin.mjs', 'engine_revision.mjs', 'engine-pin.json']) {
    const to = resolve(fixture, 'src/deploy', name)
    mkdirSync(dirname(to), { recursive: true })
    copyFileSync(resolve(root, 'src/deploy', name), to)
  }
  assert(!existsSync(resolve(fixture, '.git')) && !existsSync(resolve(fixture, 'hsr-optimizer/.git')), 'The Render-like fixture must have no Git metadata.')
  const revision = spawnSync(process.execPath, [resolve(fixture, 'src/deploy/engine_revision.mjs'), '--root', fixture], {
    cwd: fixture, env: environment, encoding: 'utf8', timeout: 30000,
  })
  assert.equal(revision.status, 0, revision.stderr || String(revision.error))
  assert.equal(revision.stdout.trim(), record.revision)
  const git = spawnSync('git', ['--version'], { cwd: fixture, env: environment, encoding: 'utf8' })
  assert(git.error, 'Git must be unavailable during this validation.')

  // This is the same Vite invocation behind `npm --prefix src run build`.
  // The resolver above checked a copied, Git-free real-source snapshot; build
  // the identical host source without Git executable access using that pin.
  const build = spawnSync(process.execPath, [resolve(root, 'src/node_modules/vite/bin/vite.js'), 'build', '--config', resolve(root, 'src/worker/vite.config.ts')], {
    cwd: resolve(root, 'src'), env: { ...environment, HSR_ENGINE_REVISION: revision.stdout.trim() },
    encoding: 'utf8', timeout: 120000, maxBuffer: 8 * 1024 * 1024,
  })
  assert.equal(build.status, 0, (build.stdout + build.stderr).slice(-4000) || String(build.error))
  const report = {
    sourceFiles: record.sourceFiles.length,
    engineRevision: record.revision,
    sourceDigest: record.sourceDigest,
    sourceFingerprintVerified: true,
    copiedOptimizerHasGitMetadata: false,
    gitExecutableAvailable: false,
    revisionResolvedWithoutOverride: true,
    nodeBuildSucceeded: true,
    testedNodeVersion: process.version,
    bundleBytes: statSync(resolve(root, 'src/worker/dist/main.mjs')).size,
    buildOutput: (build.stdout + build.stderr).trim().split(/\r?\n/).slice(-4),
    scope: 'Real optimizer source copied without Git metadata; checked pin resolved there, then identical host source built with the same Vite pipeline and Git unavailable. Host dependencies reused; no Docker image was built.',
  }
  writeFileSync(resolve(runs, 'gitless-build-validation.json'), JSON.stringify(report, null, 2) + '\n')
  console.log(JSON.stringify({ gitlessBuildValidation: 'passed', engineRevision: record.revision, sourceFiles: record.sourceFiles.length }))
} finally {
  assert(contained(runs, temporary) && temporary !== runs, 'Temporary cleanup must stay inside src/runs.')
  rmSync(temporary, { recursive: true, force: true })
}
