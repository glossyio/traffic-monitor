// Pictures of every page of the control app, in fake mode. How to run it: README.md.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { parseArgs } from 'node:util'
import { judge, order, pair } from './lib/compare.mjs'
import { renderIndex } from './lib/report.mjs'
import { locked } from './lib/lock.mjs'
import { take } from './lib/take.mjs'
import { leftAt } from './lib/tree.mjs'

const ROOT = path.resolve(import.meta.dirname, '../..')

const USAGE = `Pictures of every page of the control app, in fake mode.

node tm-control/screenshots/shots.mjs review    the branch a change will merge into, then the working tree, then compare
node tm-control/screenshots/shots.mjs take      one set of pictures: "after", or "before" with --ref
node tm-control/screenshots/shots.mjs compare   pairs before with after and writes index.html

  --base <git ref>      review: the branch the change will merge into (origin/dev); "before" is where this one left it
  --ref <git ref>       take: picture this commit, as "before", in place of the working tree
  --only <name,name>    review, take: these states, pages, or scenes, and keep the other pictures of an earlier run
  --out <folder>        where the pictures and the report go (.tm-control-shots at the repo's root)
  --python <path>       review, take: a Python with the backend's packages ($TM_SHOTS_PYTHON, else the repo's .venv)
  --backend-port <n>    review, take: the fake unit's backend (8290)
  --ui-port <n>         review, take: the dev server (5373)`

const PICTURES = ['only', 'out', 'python', 'backend-port', 'ui-port']
const COMMANDS = {
  review: { flags: ['base', ...PICTURES], run: runReview },
  take: { flags: ['ref', ...PICTURES], run: (values) => runTake(values, { ref: values.ref }) },
  compare: { flags: ['out'], run: runCompare },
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

async function runTake(values, { ref = null, called = ref, lenient = false }) {
  const run = await take({ ...settings(values), ref, called, lenient })
  const counts = [
    `${count(run.pictures, 'picture')} of ${count(run.views, 'page view')}`,
    count(run.issues.length, 'issue'),
    `${count(run.refused.length, 'origin')} refused`,
  ]
  console.log(`${run.label}: ${counts.join(', ')} → ${shown(run.file)}`)
  return run
}

async function runReview(values) {
  const base = values.base ?? 'origin/dev'
  const left = leftAt(ROOT, base)
  if (left.moved) console.log(`${base} has moved on since this branch left it. "Before" is where it left it: ${left.short}.`)
  const called = left.moved ? `${base} as this branch left it` : base
  const before = await runTake(values, { ref: left.commit, called, lenient: true })
  const after = await runTake(values, { lenient: true })
  for (const name of after.missing) {
    if (before.missing.includes(name)) throw new Error(`Neither side has anything to picture called "${name}".`)
  }
  for (const [label, { missing }] of Object.entries({ before, after })) {
    if (missing.length) console.log(`Not in ${label}: ${missing.join(', ')}`)
  }
  console.log(await runCompare(values))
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
    return index
  } finally {
    await browser?.close()
  }
}

try {
  const [name, ...rest] = process.argv.slice(2)
  const help = [name, ...rest].includes('--help')
  if (help || !name) {
    console.log(USAGE)
    process.exitCode = help ? 0 : 1
  } else {
    const command = Object.hasOwn(COMMANDS, name) && COMMANDS[name]
    if (!command) throw new Error(`Unknown command: ${name}\n\n${USAGE}`)
    const options = Object.fromEntries(command.flags.map((flag) => [flag, { type: 'string' }]))
    const { values } = parseArgs({ args: rest, options })
    await locked(outOf(values), () => command.run(values))
  }
} catch (error) {
  console.error(String(error.message ?? error))
  process.exitCode = 1
}
