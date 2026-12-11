import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import tsconfigPaths from 'vite-tsconfig-paths'
import { ViteNodeServer } from 'vite-node/server'
import { ViteNodeRunner } from 'vite-node/client'

const probeDir = dirname(fileURLToPath(import.meta.url))
const root = resolve(probeDir, '../..')
const hsrRoot = resolve(root, 'hsr-optimizer')
const server = await createServer({
  configFile: false, root, logLevel: 'error', cacheDir: resolve(probeDir, '.vite-provider-comparison'),
  plugins: [tsconfigPaths({ root: hsrRoot })],
  resolve: { alias: {
    'cross-fetch': resolve(hsrRoot, 'src/lib/utils/nativeFetch.ts'),
    'colorthief-pipeline': resolve(hsrRoot, 'node_modules/colorthief/src/pipeline.ts'),
    'colorthief-swatches': resolve(hsrRoot, 'node_modules/colorthief/src/swatches.ts'),
    'colorthief-mmcq': resolve(hsrRoot, 'node_modules/colorthief/src/quantizers/mmcq.ts'),
  } },
  optimizeDeps: { noDiscovery: true, include: [] }, server: { hmr: false, watch: null },
})
try {
  await server.environments.client.pluginContainer.buildStart({})
  const node = new ViteNodeServer(server)
  const runner = new ViteNodeRunner({ root, base: server.config.base,
    fetchModule: id => node.fetchModule(id), resolveId: (id, importer) => node.resolveId(id, importer),
  })
  await runner.executeId('/@vite/env')
  await runner.executeFile(resolve(probeDir, 'compare_provider_scores.ts'))
} finally { await server.close() }
