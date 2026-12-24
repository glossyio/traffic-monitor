// One run at a time in an output folder.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { locked } from '../lib/lock.mjs'

const folder = () => fs.mkdtempSync(path.join(os.tmpdir(), 'shots-lock-'))

test('a second run in a folder is refused while the first goes on, and let in when it has ended', async () => {
  const out = folder()
  try {
    await locked(out, async () => {
      await assert.rejects(locked(out, async () => {}), /Another run is using/)
      assert.equal(fs.readFileSync(path.join(out, 'lock'), 'utf8'), String(process.pid))
    })
    assert.equal(await locked(out, async () => 'taken'), 'taken')
    assert.deepEqual(fs.readdirSync(out), [])
  } finally {
    fs.rmSync(out, { recursive: true, force: true })
  }
})

test('a run that fails lets go of its folder', async () => {
  const out = folder()
  try {
    await assert.rejects(locked(out, async () => { throw new Error('a page fell over') }), /a page fell over/)
    assert.deepEqual(fs.readdirSync(out), [])
  } finally {
    fs.rmSync(out, { recursive: true, force: true })
  }
})

test('a lock left by a run that was killed is taken over, and one still being written is not', async () => {
  const out = folder()
  try {
    const gone = spawnSync(process.execPath, ['-e', '']).pid
    fs.writeFileSync(path.join(out, 'lock'), String(gone))
    assert.equal(await locked(out, async () => 'taken'), 'taken')
    fs.writeFileSync(path.join(out, 'lock'), '')
    await assert.rejects(locked(out, async () => {}), /Another run is using/)
  } finally {
    fs.rmSync(out, { recursive: true, force: true })
  }
})
