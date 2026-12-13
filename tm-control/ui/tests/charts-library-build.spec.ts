// @vitest-environment node
// The charts library for the Monitoring dashboard: the build copies the echarts package's own minified file, and its
// license texts, to fixed names under vendor/.
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import packageJson from '../package.json'
import { CHARTS_LIBRARY, CHARTS_LICENSES, chartsLibrary } from '../vite.charts'

type Emitted = { type: string; fileName: string; source: string | Uint8Array }

function emitted(): Map<string, Emitted> {
  const files = new Map<string, Emitted>()
  const generate = chartsLibrary.generateBundle as (this: unknown) => void
  generate.call({ emitFile: (file: Emitted) => files.set(file.fileName, file) })
  return files
}

const installed = (path: string) => readFileSync(new URL(`../node_modules/${path}`, import.meta.url))

it('writes two files, under the names the dashboard and the About page ask for', () => {
  expect([CHARTS_LIBRARY, CHARTS_LICENSES]).toEqual(['vendor/echarts.min.js', 'vendor/echarts-licenses.txt'])
  expect([...emitted().keys()]).toEqual([CHARTS_LIBRARY, CHARTS_LICENSES])
  for (const file of emitted().values()) expect(file.type).toBe('asset')
})

it('copies the package’s own minified file, byte for byte, at the version in package.json', () => {
  const source = Buffer.from(emitted().get(CHARTS_LIBRARY)!.source)
  expect(source.equals(installed('echarts/dist/echarts.min.js'))).toBe(true)
  expect(packageJson.dependencies.echarts).toMatch(/^\d+\.\d+\.\d+$/)
  expect(source.includes(`version="${packageJson.dependencies.echarts}"`)).toBe(true)
})

it('puts the license texts of ECharts, d3, and ZRender beside it', () => {
  const text = String(emitted().get(CHARTS_LICENSES)!.source)
  for (const part of [
    `Apache ECharts ${packageJson.dependencies.echarts}: LICENSE`,
    'Apache License',
    'Apache ECharts: NOTICE',
    'The Apache Software Foundation',
    'd3.js, parts of which Apache ECharts embeds: LICENSE',
    'Mike Bostock',
    'built into the same file: LICENSE',
    'Baidu Inc.',
  ]) {
    expect(text, part).toContain(part)
  }
  // Each part starts after an empty line, whether or not the file before it ends with a newline (NOTICE doesn't)
  for (const title of ['Apache ECharts: NOTICE', 'd3.js, parts of which Apache ECharts embeds: LICENSE', 'ZRender ']) {
    expect(text, title).toContain(`\n\n${title}`)
  }
})

it('runs in a build only, never in the dev server or the tests', () => {
  expect(chartsLibrary.apply).toBe('build')
})
