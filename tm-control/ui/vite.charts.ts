// The charts library for the radar charts on the Monitoring dashboard. The dashboard's page (the template "Latest
// Observations" in container/node-red-tm/data/flows.json) loads /vendor/echarts.min.js, so the build copies the
// echarts package's own minified file there, unchanged and never bundled, with its license texts beside it. ZRender
// is built into that file, so its license is in the text file too. script/tests/test_node_red_flows.py holds the
// page's address to CHARTS_LIBRARY.
import { readFileSync } from 'node:fs'
import type { Plugin } from 'vite'

export const CHARTS_LIBRARY = 'vendor/echarts.min.js'
export const CHARTS_LICENSES = 'vendor/echarts-licenses.txt'

const installed = (path: string) => readFileSync(new URL(`./node_modules/${path}`, import.meta.url))
const version = (name: string) => JSON.parse(String(installed(`${name}/package.json`))).version as string

function part(title: string, path: string): string {
  return `${title}\n${'='.repeat(title.length)}\n\n${String(installed(path)).trimEnd()}\n`
}

function licenses(): string {
  return [
    part(`Apache ECharts ${version('echarts')}: LICENSE`, 'echarts/LICENSE'),
    part('Apache ECharts: NOTICE', 'echarts/NOTICE'),
    part('d3.js, parts of which Apache ECharts embeds: LICENSE', 'echarts/licenses/LICENSE-d3'),
    part(`ZRender ${version('zrender')}, built into the same file: LICENSE`, 'zrender/LICENSE'),
  ].join('\n')
}

export const chartsLibrary: Plugin = {
  name: 'charts-library',
  apply: 'build',
  generateBundle() {
    this.emitFile({ type: 'asset', fileName: CHARTS_LIBRARY, source: installed('echarts/dist/echarts.min.js') })
    this.emitFile({ type: 'asset', fileName: CHARTS_LICENSES, source: licenses() })
  },
}
