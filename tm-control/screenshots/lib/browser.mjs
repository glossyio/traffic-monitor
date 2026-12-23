// The headless browser: contexts that can't reach the internet, waiting for a page to settle, and one page's pictures
// and measures.
import fs from 'node:fs'
import path from 'node:path'
import { chromium } from 'playwright-core'
import { inTallWindow } from './tall.mjs'

export const VIEWPORTS = { phone: { width: 375, height: 812 }, desk: { width: 1366, height: 768 } }

const LOCAL = ['127.0.0.1', 'localhost']

export function launch() {
  return chromium.launch({
    headless: true,
    executablePath: process.env.TM_SHOTS_CHROME || undefined,
    // Under each context's own refusal, which doesn't see a redirect or a web socket: no other name or address resolves
    args: [`--host-resolver-rules=MAP * ~NOTFOUND, ${LOCAL.map((host) => `EXCLUDE ${host}`).join(', ')}`],
  })
}

// A context at one of VIEWPORTS that refuses every request off the machine and adds its origin to `refused`
export async function newContext(browser, viewport, refused) {
  const context = await browser.newContext({
    viewport: VIEWPORTS[viewport],
    deviceScaleFactor: 1,
    reducedMotion: 'reduce',
    locale: 'en-US',
    timezoneId: 'America/Los_Angeles', // the fake unit's own zone
    serviceWorkers: 'block',
  })
  // Random numbers that are the same on each load: a page that picks something at random would differ in every report
  await context.addInitScript(() => {
    let seed = 1
    Math.random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  })
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (LOCAL.includes(url.hostname) || url.protocol === 'data:' || url.protocol === 'blob:') return route.continue()
    refused.add(url.origin)
    return route.abort()
  })
  return context
}

// Adds what goes wrong on the page to `issues`: its errors, and each API answer of 400 or more
export function watch(page, where, issues) {
  page.on('pageerror', (error) => issues.push({ where, kind: 'pageerror', text: String(error).slice(0, 300) }))
  page.on('console', (message) => {
    if (message.type() === 'error') issues.push({ where, kind: 'console', text: message.text().slice(0, 300) })
  })
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (response.status() >= 400 && url.pathname.startsWith('/api/')) {
      issues.push({ where, kind: `http ${response.status()}`, text: url.pathname + url.search })
    }
  })
}

// Waits for the network to be quiet and for every mark of work going on to be gone (10 s at most). A bar that shows an
// amount, such as how full the storage is, never goes and isn't waited for.
export async function settle(page, extra = 700) {
  await page.waitForLoadState('networkidle').catch(() => {})
  for (let i = 0; i < 40; i++) {
    const busy = await page.evaluate(() =>
      [...document.querySelectorAll('.v-progress-circular, .v-progress-linear')].some((el) => {
        const box = el.getBoundingClientRect()
        const style = getComputedStyle(el)
        return (
          box.width > 0 && box.height > 0 && style.visibility !== 'hidden' && style.opacity !== '0' &&
          !el.closest('.v-overlay:not(.v-overlay--active)') &&
          (el.classList.contains('v-progress-circular--indeterminate') || el.querySelector('.v-progress-linear__indeterminate'))
        )
      }),
    )
    if (!busy) break
    await page.waitForTimeout(250)
  }
  await page.waitForTimeout(extra)
}

const MARK = 'data-shots-seen'

// Opens every closed fold: what has aria-expanded="false" and isn't a menu, a select, or the drawer's own button.
// Again until nothing new opens, because a fold can hold folds. Answers how many it opened.
export async function openFolds(page) {
  let total = 0
  for (let round = 0; round < 8; round++) {
    let opened = 0
    for (const fold of await page.$$(`[aria-expanded="false"]:not([${MARK}])`)) {
      const wanted = await fold.evaluate((el, mark) => {
        el.setAttribute(mark, '1')
        if (el.closest('.v-navigation-drawer, .v-app-bar, .v-overlay, .v-menu')) return false
        if (el.getAttribute('aria-haspopup') || el.getAttribute('role') === 'combobox') return false
        if (el.closest('.v-select, .v-autocomplete, .v-combobox')) return false
        if (el.disabled || el.getAttribute('aria-disabled') === 'true') return false
        const box = el.getBoundingClientRect()
        return box.width > 0 && box.height > 0
      }, MARK)
      if (!wanted) continue
      try {
        await fold.scrollIntoViewIfNeeded({ timeout: 2000 })
        await fold.click({ timeout: 3000 })
        opened++
        await page.waitForTimeout(300)
      } catch {
        // A fold that can't be pressed stays shut
      }
    }
    if (!opened) break
    total += opened
  }
  return total
}

// To the page's top, with the mouse in the corner: where the last press left it, something would be pictured hovered
const toTop = async (page) => {
  await page.mouse.move(0, 0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.waitForTimeout(400)
}

// The whole page as it stands, in `<dir>/<file>`; answers its entry in a record's `shots`
export async function shoot(page, dir, file) {
  fs.mkdirSync(path.dirname(path.join(dir, file)), { recursive: true })
  await toTop(page)
  // `animations` finishes what moves, so that two pictures of one page don't differ by a frame
  const height = await inTallWindow(page, async (tall) => {
    await page.screenshot({ path: path.join(dir, file), fullPage: true, animations: 'disabled' })
    return tall
  })
  return { file, height }
}

// How far the page scrolls sideways, in px
const sideways = (page) =>
  page.evaluate(() => Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth))

// What a record says of the page besides its pictures. The caller adds `path`.
export async function measure(page, { state, name, viewport }) {
  const seen = await page.evaluate(() => ({
    h1: document.querySelector('h1')?.textContent.trim().replace(/\s+/g, ' ') ?? null,
    h2_count: document.querySelectorAll('h2').length,
  }))
  seen.overflow_x = await sideways(page)
  const { width, height } = VIEWPORTS[viewport]
  const landed = new URL(page.url()).pathname
  return { state, page: name, landed, viewport, width, viewport_height: height, ...seen, folds_opened: 0, shots: {} }
}

// Takes the page whole, then once more with its folds open when it has any
export async function capture(page, { dir, state, name, viewport }) {
  const file = (kind) => `${state}/${name}-${viewport}-${kind}.png`
  await settle(page)
  const record = await measure(page, { state, name, viewport })
  record.shots.full = await shoot(page, dir, file('full'))
  record.folds_opened = await openFolds(page)
  if (record.folds_opened) {
    await settle(page) // what a fold loads when it opens
    record.overflow_x = Math.max(record.overflow_x, await sideways(page)) // a fold can hold the page's widest part
    record.shots.open = await shoot(page, dir, file('open'))
  }
  return record
}

const CANVAS_MAX = 30_000 // px; a canvas holds no taller picture

// How many pixels of two PNG files differ, counted in a blank tab. Where only one of them reaches counts as different.
export async function countDifferent(page, fileA, fileB) {
  const files = [fileA, fileB].map((file) => fs.readFileSync(file).toString('base64'))
  return page.evaluate(async ([a, b, max]) => {
    const read = async (base64) => {
      const bytes = Uint8Array.from(atob(base64), (character) => character.charCodeAt(0))
      const image = await createImageBitmap(new Blob([bytes], { type: 'image/png' }))
      if (image.height > max) throw new Error(`a picture is ${image.height} px tall, too tall to count`)
      const canvas = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height })
      const context = canvas.getContext('2d', { willReadFrequently: true })
      context.drawImage(image, 0, 0)
      const { data } = context.getImageData(0, 0, image.width, image.height)
      return { width: image.width, height: image.height, pixels: new Uint32Array(data.buffer) }
    }
    const [one, two] = [await read(a), await read(b)]
    const width = Math.min(one.width, two.width)
    const height = Math.min(one.height, two.height)
    let equal = 0
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) if (one.pixels[y * one.width + x] === two.pixels[y * two.width + x]) equal++
    }
    const total = Math.max(one.width, two.width) * Math.max(one.height, two.height)
    return { changed: total - equal, total }
  }, [...files, CANVAS_MAX])
}
