// A copy of tm-control to picture: what goes in it, when its packages are installed again, and where its proxy points.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { leftAt, listed, lockMark, pointProxyAt } from '../lib/tree.mjs'

test("points the copy's proxy at the tool's backend", () => {
  const line = "const target = { target: 'http://127.0.0.1:8090', changeOrigin: false }"
  assert.equal(pointProxyAt(line, 8290), "const target = { target: 'http://127.0.0.1:8290', changeOrigin: false }")
})

test("stops when the backend's address is missing or there twice, so a copy never talks to port 8090", () => {
  assert.throws(() => pointProxyAt('export default {}', 8290), /vite\.config\.ts/)
  assert.throws(() => pointProxyAt("'http://127.0.0.1:8090' 'http://127.0.0.1:8090'", 8290), /vite\.config\.ts/)
  assert.throws(() => pointProxyAt("'http://127.0.0.1:8090' 'http://localhost:8090'", 8290), /besides/)
  assert.match(pointProxyAt("'http://127.0.0.1:8090' // not 18090", 8290), /8290/)
})

test("the UI's own config names the backend exactly once", () => {
  const config = fs.readFileSync(path.resolve(import.meta.dirname, '../../ui/vite.config.ts'), 'utf8')
  assert.match(pointProxyAt(config, 8290), /'http:\/\/127\.0\.0\.1:8290'/)
})

test('a lock is marked by its SHA-256', () => {
  assert.equal(lockMark('abc'), 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
})

test("lists what git would ship: tracked files that exist, and new files git doesn't ignore", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-tree-'))
  const identity = ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false']
  const git = (...args) => execFileSync('git', ['-C', root, ...identity, ...args])
  const write = (name) => {
    fs.mkdirSync(path.dirname(path.join(root, name)), { recursive: true })
    fs.writeFileSync(path.join(root, name), name)
  }
  try {
    git('init', '-q')
    for (const name of ['tm-control/ui/kept.ts', 'tm-control/ui/gone.ts', 'docs/page.md', '.gitignore']) write(name)
    fs.writeFileSync(path.join(root, '.gitignore'), 'tm-control/ui/node_modules/\n')
    git('add', '.')
    git('commit', '-q', '-m', 'first')
    fs.rmSync(path.join(root, 'tm-control/ui/gone.ts'))
    write('tm-control/ui/new.ts')
    write('tm-control/ui/node_modules/dep/index.js')
    assert.deepEqual(listed(root).sort(), ['tm-control/ui/kept.ts', 'tm-control/ui/new.ts'])
  } finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
})

test('"before" is where the branch left its base, however far the base has moved since', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-base-'))
  const identity = ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false']
  const git = (...args) => execFileSync('git', ['-C', root, ...identity, ...args]).toString().trim()
  const commit = (name) => {
    fs.writeFileSync(path.join(root, name), name)
    git('add', '.')
    git('commit', '-q', '-m', name)
    return git('rev-parse', 'HEAD')
  }
  try {
    git('init', '-q', '-b', 'base')
    const first = commit('first')
    git('switch', '-q', '-c', 'change')
    commit('mine')
    assert.deepEqual(leftAt(root, 'base'), { commit: first, short: git('rev-parse', '--short', first), moved: false })
    git('switch', '-q', 'base')
    commit('theirs')
    git('switch', '-q', 'change')
    assert.deepEqual(leftAt(root, 'base'), { commit: first, short: git('rev-parse', '--short', first), moved: true })
    assert.throws(() => leftAt(root, 'nowhere'), /"nowhere"/)
    assert.throws(() => leftAt(root, '--all'), /"--all"/)
    git('switch', '-q', '--orphan', 'apart')
    commit('alone')
    assert.throws(() => leftAt(root, 'base'), /no commit in common/)
  } finally {
    fs.rmSync(root, { recursive: true, force: true })
  }
})
