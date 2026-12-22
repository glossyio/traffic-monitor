// One run's rules: which pages --only keeps, and that one page's failure doesn't stop the rest.
import assert from 'node:assert/strict'
import test from 'node:test'
import { each, wanted } from '../lib/take.mjs'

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
