// Two runs side by side: nothing is dropped, nothing unequal is called the same, and the largest change comes first.
import assert from 'node:assert/strict'
import test from 'node:test'
import { judge, order, pair } from '../lib/compare.mjs'

const record = (page, shots, state = 'admin', viewport = 'phone') => ({ state, page, viewport, shots })
const shot = (page, kind, height) => ({ file: `admin/${page}-phone-${kind}.png`, height })

test('pairs by state, page, width, and kind, and keeps what only one side has', () => {
  const before = [record('time', { full: shot('time', 'full', 900) }), record('users', { full: shot('users', 'full', 700) })]
  const after = [
    record('time', { full: shot('time', 'full', 960), open: shot('time', 'open', 1400) }),
    record('air', { full: shot('air', 'full', 800) }),
  ]
  const rows = pair(before, after)
  assert.deepEqual(rows.map((row) => [row.key, row.status]).sort(), [
    ['admin/air/phone/full', 'new'],
    ['admin/time/phone/full', 'both'],
    ['admin/time/phone/open', 'new'],
    ['admin/users/phone/full', 'gone'],
  ])
  const time = rows.find((row) => row.key === 'admin/time/phone/full')
  assert.deepEqual([time.before.height, time.after.height], [900, 960])
  assert.equal(rows.find((row) => row.status === 'gone').after, null)
})

test('equal bytes are the same and are never counted; anything else is changed, with its share when it could be counted', async () => {
  const records = ['a', 'b', 'c'].map((page) => record(page, { full: shot(page, 'full', 500) }))
  const counted = []
  const judged = await judge(pair(records, records), {
    same: (row) => row.page === 'a',
    count: (row) => {
      counted.push(row.page)
      if (row.page === 'c') throw new Error('too tall to count')
      return { changed: 25, total: 1000 }
    },
  })
  assert.deepEqual(counted, ['b', 'c'])
  assert.deepEqual(judged.map((row) => [row.page, row.status, row.share ?? null]), [
    ['a', 'same', null],
    ['b', 'changed', 0.025],
    ['c', 'changed', null],
  ])
})

test('orders by what a reviewer should see first', () => {
  const row = (key, status, more = {}) => ({ key, status, before: { height: 100 }, after: { height: 100 }, ...more })
  const ordered = order([
    row('same', 'same'),
    row('gone', 'gone', { after: null }),
    row('new', 'new', { before: null }),
    row('small', 'changed', { share: 0.001 }),
    row('large', 'changed', { share: 0.4 }),
    row('uncounted', 'changed', { share: null }),
    row('taller', 'changed', { share: 0.01, after: { height: 180 } }),
    row('much-taller', 'changed', { share: 0.01, after: { height: 900 } }),
  ])
  assert.deepEqual(ordered.map((r) => r.key), ['much-taller', 'taller', 'uncounted', 'large', 'small', 'new', 'gone', 'same'])
})
