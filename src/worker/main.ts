import { createInterface } from 'node:readline'
import { operation, WorkerError } from './engine'

// Native reference-search diagnostics must not share the RPC output stream.
for (const method of ['log', 'info', 'debug', 'warn'] as const) console[method] = (...args: unknown[]) => console.error(...args)
const MAX_FRAME_BYTES = 2 * 1024 * 1024
const input = createInterface({ input: process.stdin, terminal: false, crlfDelay: Infinity })
function send(value: unknown) { process.stdout.write(JSON.stringify(value) + '\n') }
async function main() {
  await operation('health')
  for await (const line of input) {
    let id: unknown = null
    try {
      if (Buffer.byteLength(line) > MAX_FRAME_BYTES) throw new WorkerError('FRAME_TOO_LARGE', 'Worker request is too large.')
      const frame = JSON.parse(line)
      id = frame.id
      if (typeof id !== 'string' || typeof frame.operation !== 'string') throw new WorkerError('INVALID_FRAME', 'RPC requires string id and operation.')
      const result = await operation(frame.operation, frame.payload)
      send({ id, ok: true, result })
    } catch (error) {
      if (error instanceof WorkerError) send({ id, ok: false, error: { code: error.code, message: error.message, path: error.path, status: error.status } })
      else {
        // Never print the request body or exception messages from an upstream parser.
        console.error(JSON.stringify({ event: 'worker_job_failed', id, type: error instanceof Error ? error.name : 'unknown' }))
        send({ id, ok: false, error: { code: 'SIMULATION_FAILED', message: 'The pinned engine could not complete the simulation.', status: 500 } })
      }
    }
  }
}
main().catch(error => {
  console.error(JSON.stringify({ event: 'worker_startup_failed', type: error instanceof Error ? error.name : 'unknown' }))
  process.exitCode = 1
})
