// A copy of tm-control/ to picture, from the working tree or a git ref. The tool runs the copy and never the checkout:
// the checkout's node_modules may have been installed for another system (the pinned Alpine image), and the fake unit's
// state belongs in the work folder.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'

const TOOL = path.resolve(import.meta.dirname, '..')
const BACKEND = "'http://127.0.0.1:8090'"
const MARK = '.shots-lock'
const MAX_OUTPUT = 512 * 1024 * 1024

const git = (repoRoot, ...args) => execFileSync('git', ['-C', repoRoot, ...args], { maxBuffer: MAX_OUTPUT })
const word = (repoRoot, ...args) => git(repoRoot, ...args).toString().trim()

// vite.config.ts with its backend on `port`. A copy whose proxy stayed on 8090 would talk to whoever is there.
export function pointProxyAt(configText, port) {
  const parts = configText.split(BACKEND)
  if (parts.length !== 2) {
    throw new Error(
      `vite.config.ts names the backend ${BACKEND} ${parts.length - 1} times, not once: lib/tree.mjs has to follow the change`,
    )
  }
  // Port 8090 written any other way, in a second address, would stay where it is
  if (parts.some((part) => /(^|\D)8090(\D|$)/.test(part))) {
    throw new Error(`vite.config.ts names port 8090 somewhere besides ${BACKEND}: lib/tree.mjs has to follow the change`)
  }
  return parts.join(`'http://127.0.0.1:${port}'`)
}

// Where HEAD's branch left `base`: the commit a pull request into `base` is compared with. With `base` itself as
// "before", a branch that is behind it would show the base's newer changes as its own, turned round.
export function leftAt(repoRoot, base) {
  const ask = (...args) => execFileSync('git', ['-C', repoRoot, ...args], { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()
  let tip
  let commit
  try {
    tip = ask('rev-parse', '--verify', '--end-of-options', `${base}^{commit}`)
  } catch {
    throw new Error(`No commit here is called "${base}". --base takes a branch, a tag, or a commit.`)
  }
  try {
    commit = ask('merge-base', tip, 'HEAD')
  } catch {
    throw new Error(`"${base}" and this branch have no commit in common, so there is no "before" to picture.`)
  }
  return { commit, short: ask('rev-parse', '--short', commit), moved: commit !== tip }
}

// The paths under tm-control/ that git tracks or would add, and that exist
export function listed(repoRoot) {
  return git(repoRoot, 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', 'tm-control')
    .toString()
    .split('\0')
    .filter((name) => name && fs.existsSync(path.join(repoRoot, name)))
}

export const lockMark = (lockText) => createHash('sha256').update(lockText).digest('hex')

function copyWorkingTree(repoRoot, dest) {
  for (const name of listed(repoRoot)) {
    fs.mkdirSync(path.dirname(path.join(dest, name)), { recursive: true })
    fs.copyFileSync(path.join(repoRoot, name), path.join(dest, name))
  }
}

function installPackages(ui) {
  const modules = path.join(ui, 'node_modules')
  const mark = path.join(modules, MARK)
  const wanted = lockMark(fs.readFileSync(path.join(ui, 'package-lock.json')))
  if (fs.existsSync(mark) && fs.readFileSync(mark, 'utf8') === wanted) return
  console.log("Installing the UI's packages in the copy (npm ci)…")
  // npm's own words go to stderr, so that stdout keeps to the tool's lines
  execFileSync('npm', ['ci', '--no-audit', '--no-fund'], { cwd: ui, stdio: ['ignore', process.stderr, process.stderr] })
  fs.writeFileSync(mark, wanted)
}

export async function prepareTree({ repoRoot, ref, dest, backendPort }) {
  dest = path.resolve(dest)
  const id = word(repoRoot, 'rev-parse', '--verify', '--end-of-options', `${ref ?? 'HEAD'}^{commit}`)
  const copy = path.join(dest, 'tm-control')
  const ui = path.join(copy, 'ui')
  const modules = path.join(ui, 'node_modules')
  const aside = path.join(dest, 'node_modules.kept')

  // The packages stay from run to run. A run cut off halfway through this leaves them aside, for the next one.
  fs.mkdirSync(dest, { recursive: true })
  if (fs.existsSync(modules)) {
    fs.rmSync(aside, { recursive: true, force: true })
    fs.renameSync(modules, aside)
  }
  fs.rmSync(copy, { recursive: true, force: true })
  if (ref) execFileSync('tar', ['-x', '-C', dest], { input: git(repoRoot, 'archive', '--format=tar', id, '--', 'tm-control') })
  else copyWorkingTree(repoRoot, dest)
  if (fs.existsSync(aside)) fs.renameSync(aside, modules)

  const config = path.join(ui, 'vite.config.ts')
  fs.writeFileSync(config, pointProxyAt(fs.readFileSync(config, 'utf8'), backendPort))
  installPackages(ui)

  const own = path.join(copy, 'screenshots')
  return {
    ui,
    backend: path.join(copy, 'backend'),
    definitions: fs.existsSync(path.join(own, 'pages.mjs')) ? own : TOOL,
    commit: word(repoRoot, 'rev-parse', '--short', id),
    changed: !ref && word(repoRoot, 'status', '--porcelain', '--', 'tm-control') !== '',
  }
}
