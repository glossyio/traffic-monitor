// One run's rules: which pages --only keeps, and that one page's failure doesn't stop the rest.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import fs from 'node:fs'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { each, plan, redirectIssue, states, take, wanted } from '../lib/take.mjs'
import { PAGES, VARIANTS } from '../pages.mjs'

test('with no --only everything is taken; with one, a state or a page by name', () => {
  assert.equal(wanted([], { state: 'admin', page: 'time' }), true)
  assert.equal(wanted(['time'], { state: 'viewer', page: 'time' }), true)
  assert.equal(wanted(['setup'], { state: 'setup', page: 'setup-1-welcome' }), true)
  assert.equal(wanted(['time'], { state: 'admin', page: 'device' }), false)
})

test('a page that fails is recorded, and the next one is still taken', async () => {
  const issues = []
  const taken = []
  await each(
    ['home', 'status', 'device'],
    (name) => `admin/${name}/phone`,
    async (name) => {
      if (name === 'status') throw new Error('Timeout 15000ms exceeded.\n  at somewhere')
      taken.push(name)
    },
    issues,
  )
  assert.deepEqual(taken, ['home', 'device'])
  assert.deepEqual(issues, [{ where: 'admin/status/phone', kind: 'script', text: 'Error: Timeout 15000ms exceeded.' }])
})

test('a state none of whose pages is wanted is skipped whole, and a name that matches nothing stops the run', () => {
  const all = { PAGES, VARIANTS, scenes: ['time-zone'] }
  assert.deepEqual(states([], all), ['setup', 'admin', 'nobody', 'viewer', 'steps-new', 'steps-done', 'map-live', 'scenes'])
  assert.equal(states([], { ...all, scenes: [] }).includes('scenes'), false)
  assert.deepEqual(states(['time'], all), ['admin', 'viewer'])
  assert.deepEqual(states(['sharing'], all), ['admin', 'viewer', 'map-live'])
  assert.deepEqual(states(['setup'], all), ['setup'])
  assert.deepEqual(states(['time-zone'], all), ['scenes'])
  assert.throws(() => states(['tmie'], all), /tmie/)
})

test('a page that lands on another address is an issue, and one that stays is not', () => {
  assert.deepEqual(redirectIssue({ where: 'viewer/users/phone', path: '/users', landed: '/' }), {
    where: 'viewer/users/phone', kind: 'redirect', text: '/users landed on /',
  })
  assert.equal(redirectIssue({ where: 'admin/time/desk', path: '/time', landed: '/time' }), null)
})

test('in a review, a page only the other tree has is left out, and nothing left is not everything', () => {
  const all = { PAGES, VARIANTS, scenes: [] }
  assert.deepEqual(plan(['nowhere', 'time'], all, { lenient: true }), { only: ['time'], missing: ['nowhere'], run: ['admin', 'viewer'] })
  assert.deepEqual(plan(['nowhere'], all, { lenient: true }), { only: [], missing: ['nowhere'], run: [] })
  assert.equal(plan([], all, { lenient: true }).run.length, 7)
  assert.throws(() => plan(['nowhere'], all, { lenient: false }), /nowhere/)
})

test('a taken port stops the run before it touches the files another run may be serving', async () => {
  const other = net.createServer().listen(0, '127.0.0.1')
  await once(other, 'listening')
  const { port } = other.address()
  const out = fs.mkdtempSync(path.join(os.tmpdir(), 'shots-take-'))
  const repoRoot = path.resolve(import.meta.dirname, '../../..')
  try {
    await assert.rejects(take({ repoRoot, ref: null, out, only: [], python: 'python3', backendPort: port, uiPort: port }), new RegExp(String(port)))
    assert.deepEqual(fs.readdirSync(out), [])
  } finally {
    other.close()
    fs.rmSync(out, { recursive: true, force: true })
  }
})
