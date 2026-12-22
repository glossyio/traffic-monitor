// Pictures of every page of the control app, in fake mode. How to run it: README.md.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { parseArgs } from 'node:util'
import { judge, order, pair } from './lib/compare.mjs'
import { renderIndex } from './lib/report.mjs'
import { take } from './lib/take.mjs'

const ROOT = path.resolve(import.meta.dirname, '../..')

const OPTIONS = {
  ref: { type: 'string' },
  only: { type: 'string' },
  out: { type: 'string' },
  python: { type: 'string' },
  'backend-port': { type: 'string' },
  'ui-port': { type: 'string' },
}

const count = (number, one, many = `${one}s`) => `${number} ${number === 1 ? one : many}`
const shown = (file) => path.relative(process.cwd(), file) || '.'

function port(text, fallback, flag) {
  if (text === undefined) return fallback
  const number = Number(text)
  if (!Number.isInteger(number) || number < 1024 || number > 65535) throw new Error(`${flag} takes a port from 1024 to 65535`)
  return number
}

// A Python with the backend's packages: the one asked for, this checkout's venv, or, in a worktree, the main checkout's
function findPython(asked) {
  const chosen = asked ?? process.env.TM_SHOTS_PYTHON
  if (chosen) return chosen.includes('/') ? path.resolve(chosen) : chosen
  const git = ['-C', ROOT, 'rev-parse', '--path-format=absolute', '--git-common-dir']
  const main = path.dirname(execFileSync('git', git).toString().trim())
  const found = [ROOT, main].map((root) => path.join(root, '.venv/bin/python')).find((file) => fs.existsSync(file))
  if (!found) throw new Error("No .venv in this checkout: give --python <path>, a Python with the backend's packages")
  return found
}

const outOf = (values) => path.resolve(values.out ?? path.join(ROOT, '.tm-control-shots'))

function settings(values) {
  return {
    repoRoot: ROOT,
    out: outOf(values),
    only: (values.only ?? '').split(',').map((name) => name.trim()).filter(Boolean),
    python: findPython(values.python),
    backendPort: port(values['backend-port'], 8290, '--backend-port'),
    uiPort: port(values['ui-port'], 5373, '--ui-port'),
  }
}

async function runTake(values, ref) {
  const run = await take({ ...settings(values), ref: ref ?? null })
  const counts = [
    `${count(run.pictures, 'picture')} of ${count(run.views, 'page view')}`,
    count(run.issues.length, 'issue'),
    `${count(run.refused.length, 'origin')} refused`,
  ]
  console.log(`${run.label}: ${counts.join(', ')} → ${shown(run.file)}`)
}

async function runCompare(values) {
  const out = outOf(values)
  const read = (side) => {
    const file = path.join(out, side, 'shots.json')
    return fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null
  }
  const [before, after] = [read('before'), read('after')]
  if (!after) throw new Error(`No pictures in ${shown(path.join(out, 'after'))}: run take first`)
  const files = (row) => [path.join(out, 'before', row.before.file), path.join(out, 'after', row.after.file)]
  const { countDifferent, launch } = await import('./lib/browser.mjs')
  let browser
  let tab
  try {
    const rows = order(
      await judge(pair(before?.records ?? [], after.records), {
        same: (row) => Buffer.compare(...files(row).map((file) => fs.readFileSync(file))) === 0,
        count: async (row) => {
          browser ??= await launch()
          tab ??= await browser.newPage()
          return countDifferent(tab, ...files(row))
        },
      }),
    )
    const index = path.join(out, 'index.html')
    fs.writeFileSync(path.join(out, 'compare.json'), `${JSON.stringify(rows, null, 1)}\n`)
    fs.writeFileSync(index, renderIndex({ before, after, rows }))
    const of = (status) => rows.filter((row) => row.status === status).length
    console.log(`${of('changed')} changed, ${of('new')} new, ${of('gone')} gone, ${of('same')} same → ${shown(index)}`)
  } finally {
    await browser?.close()
  }
}

try {
  const [command, ...rest] = process.argv.slice(2)
  const { values } = parseArgs({ args: rest, options: OPTIONS })
  if (command === 'take') await runTake(values, values.ref)
  else if (command === 'compare') await runCompare(values)
  else throw new Error(`Unknown command: ${command}`)
} catch (error) {
  console.error(String(error.message ?? error))
  process.exitCode = 1
}
