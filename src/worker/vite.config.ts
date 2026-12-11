import { defineConfig } from 'vite'
import { resolve } from 'node:path'
import { execFileSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import tsconfigPaths from 'vite-tsconfig-paths'
const root = resolve(import.meta.dirname, '../..')
const hsrRoot = resolve(root, 'hsr-optimizer')
// Docker resolves the supplied checkout's minimal Git metadata before invoking
// Vite. Local builds retain Git discovery; an archive must specify its exact pin.
const engineRevision = process.env.HSR_ENGINE_REVISION ?? execFileSync('git', ['-C', hsrRoot, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim()
if (!/^[0-9a-f]{40}$/.test(engineRevision)) throw new Error('HSR_ENGINE_REVISION must be the exact 40-character submodule commit.')
const relicIconIds = readdirSync(resolve(hsrRoot, 'public/assets/icon/relic')).filter(name => name.endsWith('.webp')).map(name => name.slice(0, -5))
export default defineConfig({
  root, define: { __HSR_ENGINE_REVISION__: JSON.stringify(engineRevision), __HSR_RELIC_ICON_IDS__: JSON.stringify(relicIconIds) }, plugins: [tsconfigPaths({ root: hsrRoot })],
  resolve: {
    alias: {
      lib: resolve(hsrRoot, 'src/lib'), data: resolve(hsrRoot, 'src/data'), types: resolve(hsrRoot, 'src/types'), 'cross-fetch': resolve(hsrRoot, 'src/lib/utils/nativeFetch.ts'),
      'colorthief-pipeline': resolve(hsrRoot, 'node_modules/colorthief/src/pipeline.ts'),
      'colorthief-swatches': resolve(hsrRoot, 'node_modules/colorthief/src/swatches.ts'),
      'colorthief-mmcq': resolve(hsrRoot, 'node_modules/colorthief/src/quantizers/mmcq.ts')
    }
  },
  ssr: { noExternal: true }, worker: { format: 'es' },
  build: {
    ssr: resolve(import.meta.dirname, 'main.ts'), outDir: resolve(import.meta.dirname, 'dist'),
    emptyOutDir: true, target: 'node22', minify: false, rollupOptions: { output: { entryFileNames: 'main.mjs' } }
  }
})
