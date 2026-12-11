import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import tsconfigPaths from 'vite-tsconfig-paths'
import { ViteNodeServer } from 'vite-node/server'
import { ViteNodeRunner } from 'vite-node/client'
const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '../..')
const hsrRoot = resolve(root, 'hsr-optimizer')
const server = await createServer({ configFile: false, root, logLevel: 'error', cacheDir: resolve(here, '.vite-gear-support'),
  plugins: [tsconfigPaths({ root: hsrRoot })], resolve: { alias: {
    'cross-fetch': resolve(hsrRoot, 'src/lib/utils/nativeFetch.ts'),
    'colorthief-pipeline': resolve(hsrRoot, 'node_modules/colorthief/src/pipeline.ts'),
    'colorthief-swatches': resolve(hsrRoot, 'node_modules/colorthief/src/swatches.ts'),
    'colorthief-mmcq': resolve(hsrRoot, 'node_modules/colorthief/src/quantizers/mmcq.ts'),
  } }, optimizeDeps: { noDiscovery: true, include: [] }, server: { hmr: false, watch: null } })
try {
  await server.environments.client.pluginContainer.buildStart({})
  const viteNode = new ViteNodeServer(server)
  const runner = new ViteNodeRunner({ root, base: server.config.base, fetchModule: id => viteNode.fetchModule(id), resolveId: (id, importer) => viteNode.resolveId(id, importer) })
  await runner.executeId('/@vite/env')
  await runner.executeFile(resolve(here, 'gear_support_probe.ts'))
} finally { await server.close() }
