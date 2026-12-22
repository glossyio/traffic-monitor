// The report is one file a person opens from disk: no script, nothing from the internet, and no text that can act.
import assert from 'node:assert/strict'
import test from 'node:test'
import { renderIndex } from '../lib/report.mjs'

const run = (more = {}) => ({
  made_at: '2026-12-20T12:00:00Z', tree: { ref: null, commit: 'abc1234', changed: true }, records: [], issues: [], refused_origins: [], ...more,
})
const changed = {
  key: 'admin/time/phone/full', state: 'admin', page: 'time', viewport: 'phone', kind: 'full', status: 'changed',
  before: { file: 'admin/time-phone-full.png', height: 900 }, after: { file: 'admin/time-phone-full.png', height: 960 },
  changed_px: 4200, share: 0.0124,
}

test('shows a changed picture three ways, with its numbers', () => {
  const html = renderIndex({ before: run({ tree: { ref: 'origin/dev', commit: '220b45e', changed: false } }), after: run(), rows: [changed] })
  assert.match(html, /src="before\/admin\/time-phone-full\.png"/)
  assert.match(html, /src="after\/admin\/time-phone-full\.png"/)
  assert.match(html, /900.*960/s)
  assert.match(html, /1\.2%/)
  assert.match(html, /origin\/dev.*220b45e/s)
})

test('carries no script and no address off the machine, and escapes what a page said', () => {
  const after = run({
    issues: [{ where: 'admin/time/phone', kind: 'console', text: '<script>alert(1)</script> https://example.invalid/x' }],
    refused_origins: ['https://fonts.example.invalid'],
  })
  const html = renderIndex({ before: null, after, rows: [] })
  assert.doesNotMatch(html, /<script/i)
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(html, /(src|href)="https?:/)
  assert.match(html, /fonts\.example\.invalid/)
})

test('says which pages scroll sideways on a phone, and says so when none does', () => {
  const wide = {
    state: 'admin', page: 'cameras', viewport: 'phone', h1: 'Cameras', h2_count: 0, overflow_x: 37, folds_opened: 0,
    shots: { full: { file: 'admin/cameras-phone-full.png', height: 2000 } },
  }
  assert.match(renderIndex({ before: null, after: run({ records: [wide] }), rows: [] }), /admin \/ cameras.*37 px/s)
  assert.match(renderIndex({ before: null, after: run(), rows: [] }), /No page scrolls sideways at 375 px\./)
})
