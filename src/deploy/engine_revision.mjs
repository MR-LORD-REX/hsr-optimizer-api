// Resolve only checkout metadata: no Git executable, history, or remote clone.
import { existsSync, readFileSync, statSync } from 'node:fs'
import { dirname, isAbsolute, relative, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { computeSourceDigest, ENGINE_PIN_PATH, validateEnginePin } from './engine_pin.mjs'

const validRevision = /^[0-9a-f]{40}$/i

function contained(root, candidate) {
  const path = relative(root, candidate)
  return path === '' || (!isAbsolute(path) && path !== '..' && !path.startsWith(`..${sep}`))
}

function readRevision(directory) {
  const headFile = resolve(directory, 'HEAD')
  if (!existsSync(headFile)) return null
  const head = readFileSync(headFile, 'utf8').trim()
  if (validRevision.test(head)) return head.toLowerCase()
  const match = /^ref: (refs\/[A-Za-z0-9._/-]+)$/.exec(head)
  if (!match || match[1].split('/').includes('..')) throw new Error('Submodule HEAD metadata is invalid.')
  const reference = match[1]
  const loose = resolve(directory, reference)
  if (!contained(directory, loose)) throw new Error('Submodule reference escaped its metadata directory.')
  if (existsSync(loose)) {
    const revision = readFileSync(loose, 'utf8').trim()
    if (!validRevision.test(revision)) throw new Error('Submodule reference is invalid.')
    return revision.toLowerCase()
  }
  const packed = resolve(directory, 'packed-refs')
  if (existsSync(packed)) {
    for (const line of readFileSync(packed, 'utf8').split(/\r?\n/)) {
      const entry = /^([0-9a-f]{40}) (refs\/\S+)$/.exec(line)
      if (entry?.[2] === reference) return entry[1]
    }
  }
  throw new Error('Submodule HEAD reference cannot be resolved from the build context.')
}

export function resolveEngineRevision(root, override = process.env.HSR_ENGINE_REVISION) {
  root = resolve(root)
  const normalized = override?.trim()
  if (normalized && !validRevision.test(normalized)) throw new Error('HSR_ENGINE_REVISION must be the exact 40-character submodule commit.')
  const directories = []
  const marker = resolve(root, 'hsr-optimizer/.git')
  if (existsSync(marker)) {
    if (statSync(marker).isDirectory()) directories.push(marker)
    else {
      const match = /^gitdir: (.+)$/.exec(readFileSync(marker, 'utf8').trim())
      if (!match) throw new Error('Submodule gitdir marker is invalid.')
      const directory = resolve(dirname(marker), match[1])
      if (contained(root, directory)) directories.push(directory)
    }
  }
  directories.push(resolve(root, '.git/modules/hsr-optimizer'))
  let actual
  for (const directory of directories) {
    actual = readRevision(directory)
    if (actual) break
  }
  const recordPath = resolve(root, ENGINE_PIN_PATH)
  let recorded
  if (existsSync(recordPath)) {
    const record = validateEnginePin(JSON.parse(readFileSync(recordPath, 'utf8')))
    if (computeSourceDigest(root, record.sourceFiles) !== record.sourceDigest) throw new Error('Engine pin source digest does not match the supplied optimizer build inputs; regenerate the pin from a clean checkout.')
    if (actual && actual !== record.revision) throw new Error('Engine pin revision disagrees with the supplied submodule checkout.')
    if (normalized && normalized.toLowerCase() !== record.revision) throw new Error('HSR_ENGINE_REVISION disagrees with the checked-in engine pin.')
    recorded = record.revision
  }
  if (actual && normalized && actual !== normalized.toLowerCase()) throw new Error('HSR_ENGINE_REVISION disagrees with the supplied submodule checkout.')
  if (recorded) return recorded
  if (actual) return actual
  if (normalized) return normalized.toLowerCase()
  throw new Error('Optimizer revision metadata and checked-in engine pin are missing. Generate src/deploy/engine-pin.json from a clean checkout, or supply the exact HSR_ENGINE_REVISION build argument for an unrecorded archive.');
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  try {
    const args = process.argv.slice(2)
    if (args.length && (args.length !== 2 || args[0] !== '--root')) throw new Error('Usage: engine_revision.mjs [--root REPOSITORY]')
    console.log(resolveEngineRevision(args[1] ?? process.cwd()))
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
