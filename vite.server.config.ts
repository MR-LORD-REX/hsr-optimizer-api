import { defineConfig } from 'vite'
import { resolve } from 'node:path'
import tsconfigPaths from 'vite-tsconfig-paths'

const hsrRoot = resolve(import.meta.dirname, 'hsr-optimizer')

export default defineConfig({
  plugins: [
    // Reads hsr-optimizer/tsconfig.json and applies its path aliases
    tsconfigPaths({ root: hsrRoot }),
  ],
  resolve: {
    alias: {
      'cross-fetch': resolve(hsrRoot, 'src/lib/utils/nativeFetch.ts'),
      'colorthief-pipeline': resolve(hsrRoot, 'node_modules/colorthief/src/pipeline.ts'),
      'colorthief-swatches': resolve(hsrRoot, 'node_modules/colorthief/src/swatches.ts'),
      'colorthief-mmcq': resolve(hsrRoot, 'node_modules/colorthief/src/quantizers/mmcq.ts'),
    },
  },
})
