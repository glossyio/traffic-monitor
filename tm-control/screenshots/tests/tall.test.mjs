// A picture is taken in a window as tall as its page, and the page gets its own window back.
import assert from 'node:assert/strict'
import test from 'node:test'
import { inTallWindow } from '../lib/tall.mjs'

// A tab whose page is `height(window height)` tall
function tab(height) {
  let size = { width: 375, height: 812 }
  const sizes = []
  return {
    sizes,
    viewportSize: () => size,
    setViewportSize: async (next) => sizes.push((size = next)),
    evaluate: async () => height(size.height),
    waitForTimeout: async () => {},
  }
}

test('makes the window as tall as the page, at the same width, and puts it back', async () => {
  const page = tab(() => 2000)
  const taken = await inTallWindow(page, async (height) => [height, page.viewportSize()])
  assert.deepEqual(taken, [2000, { width: 375, height: 2000 }])
  assert.deepEqual(page.viewportSize(), { width: 375, height: 812 })
})

test('follows a page that grows with its window, and stops', async () => {
  const once = tab((window) => (window > 812 ? 2100 : 2000))
  assert.equal(await inTallWindow(once, async (height) => height), 2100)
  const always = tab((window) => window + 50)
  await assert.rejects(inTallWindow(always, async () => {}), /window/)
  assert.deepEqual(always.viewportSize(), { width: 375, height: 812 })
})

test('leaves the window alone when the page fits in it', async () => {
  const page = tab(() => 812)
  assert.equal(await inTallWindow(page, async (height) => height), 812)
  assert.deepEqual(page.sizes, [])
})

test('puts the window back when the picture fails', async () => {
  const page = tab(() => 2000)
  await assert.rejects(inTallWindow(page, async () => { throw new Error('no picture') }), /no picture/)
  assert.deepEqual(page.viewportSize(), { width: 375, height: 812 })
})
