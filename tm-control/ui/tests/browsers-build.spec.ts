// @vitest-environment node
// The oldest browsers the pages are built for. Vite's own default moves with each major version, and a phone too old
// for what it writes gets no layout for its width (a media query it can't read) or no map (a script it can't parse).
import { build, type Rolldown, type UserConfig } from 'vite'
import { expect, it } from 'vitest'
import homeButton from '../vite.home-button.config.ts'
import pages from '../vite.config.ts'

const SOURCES: Record<string, string> = {
  '/entry.js': "import '/style.css'; export class Colour { static black; static { this.black = new Colour() } }",
  '/style.css': '@media (min-width: 600px) { a { color: red } }',
}

async function built({ build: options }: UserConfig): Promise<string> {
  const result = (await build({
    configFile: false,
    logLevel: 'silent',
    plugins: [{ name: 'sources', resolveId: (id) => (id in SOURCES ? id : null), load: (id) => SOURCES[id] ?? null }],
    build: { target: options?.target, write: false, lib: { entry: '/entry.js', formats: ['es'], fileName: 'out' } },
  })) as Rolldown.RolldownOutput[]
  return result[0]!.output.map((file) => (file.type === 'chunk' ? file.code : String(file.source))).join('\n')
}

it.each([
  ['the pages', pages],
  ["the home button's script", homeButton],
])('writes %s for Safari 16.0, which reads no static block and no media query range', async (_name, config) => {
  const output = await built(config as UserConfig)
  expect(output).toMatch(/min-width: ?600px/)
  expect(output).toContain('black')
  expect(output).not.toMatch(/static ?\{/)
})
