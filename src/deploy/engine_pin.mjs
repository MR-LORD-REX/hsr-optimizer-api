// Record the pinned checkout's tracked build inputs before cloud builders strip Git.
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, extname, isAbsolute, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const ENGINE_PIN_PATH = 'src/deploy/engine-pin.json'
const revisionPattern = /^[0-9a-f]{40}$/i
const digestPattern = /^[0-9a-f]{64}$/i
const directories = ['src', 'public/assets/icon/relic', 'patches']
const rootFiles = ['package.json', 'package-lock.json', 'tsconfig.json', 'tsconfig.fast.json', 'postcss.config.cjs']
const textExtensions = new Set(['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.json', '.jsonc', '.css', '.scss', '.svg', '.yaml', '.yml', '.md', '.txt', '.html', '.wgsl', '.glsl', '.vert', '.frag', '.patch'])

function selected(path) {
  return rootFiles.includes(path) || directories.some(directory => path.startsWith(directory + '/'))
}

function validateSourceFiles(files) {
  if (!Array.isArray(files) || !files.length) throw new Error('Engine pin must list its tracked build input files.')
  for (let i = 0; i < files.length; i++) {
    const path = files[i]
    if (typeof path !== 'string' || !path || path.includes('\\') || path.includes(':') || path.includes('\0') || isAbsolute(path) || /^[A-Za-z]:/.test(path) ||
      path.split('/').some(part => !part || part === '.' || part === '..' || part === '.git' || part === 'node_modules') || !selected(path)) {
      throw new Error('Engine pin contains an invalid build input path.')
    }
    if (i && files[i - 1] >= path) throw new Error('Engine pin build input paths must be sorted and unique.')
  }
}

export function validateEnginePin(record) {
  if (!record || typeof record !== 'object' || Array.isArray(record) || record.schemaVersion !== 1 ||
    typeof record.revision !== 'string' || !revisionPattern.test(record.revision) ||
    typeof record.sourceDigest !== 'string' || !digestPattern.test(record.sourceDigest)) {
    throw new Error('Engine pin record is invalid or uses an unsupported schema version.')
  }
  validateSourceFiles(record.sourceFiles)
  return { schemaVersion: 1, revision: record.revision.toLowerCase(), sourceDigest: record.sourceDigest.toLowerCase(), sourceFiles: [...record.sourceFiles] }
}

function readInput(root, path) {
  let current = resolve(root, 'hsr-optimizer')
  if (!existsSync(current) || lstatSync(current).isSymbolicLink()) throw new Error('Optimizer checkout is missing or is a symbolic link.')
  for (const part of path.split('/')) {
    current = resolve(current, part)
    if (!existsSync(current)) throw new Error(`Engine pin build input is missing: ${path}`)
    if (lstatSync(current).isSymbolicLink()) throw new Error(`Engine pin build input cannot use symbolic links: ${path}`)
  }
  if (!lstatSync(current).isFile()) throw new Error(`Engine pin build input is not a file: ${path}`)
  const bytes = readFileSync(current)
  // Normalize only known text extensions. Latin-1 preserves every byte while
  // replacing CRLF, including invalid UTF-8; fonts and bitmap icons stay exact.
  return textExtensions.has(extname(path).toLowerCase()) ? Buffer.from(bytes.toString('latin1').replace(/\r\n/g, '\n'), 'latin1') : bytes
}

function discoverBuildInputs(root) {
  const checkout = resolve(root, 'hsr-optimizer')
  const files = []
  function visit(relativePath) {
    const absolute = resolve(checkout, relativePath)
    if (!existsSync(absolute)) return
    const stat = lstatSync(absolute)
    if (stat.isSymbolicLink()) throw new Error('Optimizer build inputs cannot use symbolic links.')
    if (stat.isDirectory()) {
      for (const name of readdirSync(absolute).sort()) visit(relativePath + '/' + name)
    } else if (stat.isFile()) files.push(relativePath)
  }
  for (const directory of directories) visit(directory)
  for (const file of rootFiles) if (existsSync(resolve(checkout, file))) files.push(file)
  return files.sort()
}

export function computeSourceDigest(root, sourceFiles = discoverBuildInputs(root)) {
  validateSourceFiles(sourceFiles)
  const hash = createHash('sha256').update('hsr-optimizer-build-inputs-v1\0')
  for (const path of sourceFiles) {
    const bytes = readInput(root, path)
    hash.update(`${Buffer.byteLength(path, 'utf8')}:${path}\0${bytes.length}:`).update(bytes).update('\0')
  }
  return hash.digest('hex')
}

export function createEnginePin(root, revision, sourceFiles = discoverBuildInputs(root)) {
  if (typeof revision !== 'string' || !revisionPattern.test(revision)) throw new Error('Engine pin requires the exact 40-character optimizer commit.')
  const files = [...sourceFiles].sort()
  validateSourceFiles(files)
  return { schemaVersion: 1, revision: revision.toLowerCase(), sourceDigest: computeSourceDigest(root, files), sourceFiles: files }
}

function trackedPin(root) {
  const checkout = resolve(root, 'hsr-optimizer')
  const git = (...args) => execFileSync('git', ['-C', checkout, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  const scopes = [...directories, ...rootFiles]
  const revision = git('rev-parse', 'HEAD').trim()
  const dirty = git('diff', '--name-only', 'HEAD', '--', ...scopes).trim()
  if (dirty) throw new Error('Optimizer tracked build inputs are modified; use a clean pinned checkout before recording its revision.')
  const files = git('ls-files', '-z', '--', ...scopes).split('\0').filter(Boolean).sort()
  return createEnginePin(root, revision, files)
}

export function writeEnginePin(root) {
  root = resolve(root)
  const pin = trackedPin(root)
  const output = resolve(root, ENGINE_PIN_PATH)
  mkdirSync(dirname(output), { recursive: true })
  writeFileSync(output, JSON.stringify(pin, null, 2) + '\n', 'utf8')
  return pin
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  try {
    let root = process.cwd()
    let check = false
    const args = process.argv.slice(2)
    for (let i = 0; i < args.length; i++) {
      if (args[i] === '--root' && args[i + 1]) root = args[++i]
      else if (args[i] === '--check') check = true
      else throw new Error('Usage: engine_pin.mjs [--root REPOSITORY] [--check]')
    }
    if (check) {
      const actual = validateEnginePin(JSON.parse(readFileSync(resolve(root, ENGINE_PIN_PATH), 'utf8')))
      const expected = trackedPin(root)
      if (JSON.stringify(actual) !== JSON.stringify(expected)) throw new Error('Engine pin does not match the current tracked optimizer checkout; regenerate it.')
      console.log(actual.revision)
    } else console.log(writeEnginePin(root).revision)
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
