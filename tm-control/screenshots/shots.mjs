// Pictures of every page of the control app, in fake mode. How to run it: README.md.
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { parseArgs } from 'node:util'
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

function settings(values) {
  return {
    repoRoot: ROOT,
    out: path.resolve(values.out ?? path.join(ROOT, '.tm-control-shots')),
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

try {
  const [command, ...rest] = process.argv.slice(2)
  if (command !== 'take') throw new Error(`Unknown command: ${command}`)
  const { values } = parseArgs({ args: rest, options: OPTIONS })
  await runTake(values, values.ref)
} catch (error) {
  console.error(String(error.message ?? error))
  process.exitCode = 1
}
