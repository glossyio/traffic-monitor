// One run: a tree's copy, its fake unit in each state, a picture of each page, and shots.json, which says what was taken.
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { ADMIN, VIEWER, addViewer, claim, signIn } from './api.mjs'
import { Servers, portsFree } from './servers.mjs'
import { prepareTree } from './tree.mjs'

// lib/browser.mjs is imported inside take(): the tests of this file run where playwright-core isn't installed.

const PAGE_WAIT = 15_000

// Whether --only keeps this page: it names the page or its state, or it's empty
export const wanted = (only, { state, page }) => only.length === 0 || only.includes(state) || only.includes(page)

// Runs `fn` for each item. What one throws is an issue, and the next still runs.
export async function each(items, where, fn, issues) {
  for (const item of items) {
    try {
      await fn(item)
    } catch (error) {
      issues.push({ where: where(item), kind: 'script', text: String(error).split('\n')[0].slice(0, 300) })
    }
  }
}

export async function take({ repoRoot, ref, out, only, python, backendPort, uiPort }) {
  const label = ref ? 'before' : 'after'
  const dir = path.join(out, label)
  const work = path.join(out, 'work', label)
  const tree = await prepareTree({ repoRoot, ref, dest: path.join(work, 'tree'), backendPort })
  const { PAGES } = await import(pathToFileURL(path.join(tree.definitions, 'pages.mjs')))
  const { VIEWPORTS, capture, launch, newContext, watch } = await import('./browser.mjs')

  await portsFree([backendPort, uiPort])
  fs.rmSync(path.join(work, 'run'), { recursive: true, force: true })
  const servers = new Servers({ tree, runDir: path.join(work, 'run'), python, backendPort, uiPort })
  const { base } = servers
  const records = []
  const issues = []
  const refused = new Set()
  const taken = new Set() // each page this run went to, `<state>/<page>/<viewport>`, whatever came of it
  let browser

  // Runs `fn` with a context of its own
  async function inContext(viewport, fn) {
    const context = await newContext(browser, viewport, refused)
    context.setDefaultTimeout(PAGE_WAIT)
    try {
      return await fn(context)
    } finally {
      await context.close()
    }
  }

  // The wanted ones of `pages`, at each width, signed in as `who`
  async function takePages(state, pages, who) {
    const kept = pages.filter((page) => wanted(only, { state, page: page.name }))
    for (const viewport of Object.keys(VIEWPORTS)) {
      const where = (page) => `${state}/${page.name}/${viewport}`
      await inContext(viewport, async (context) => {
        if (who) await signIn(context.request, base, who)
        await each(kept, where, async ({ name, path: address }) => {
          taken.add(where({ name }))
          const tab = await context.newPage()
          try {
            watch(tab, where({ name }), issues)
            await tab.goto(base + address)
            await tab.waitForSelector('#app *')
            records.push({ ...(await capture(tab, { dir, state, name, viewport })), path: address })
          } finally {
            await tab.close()
          }
        }, issues)
      })
    }
  }

  let version
  try {
    browser = await launch()
    version = browser.version()
    if (!only.length) fs.rmSync(dir, { recursive: true, force: true })
    const code = await servers.reset()
    await servers.startBackend()
    await servers.startUi()
    await inContext('desk', async ({ request }) => {
      await claim(request, base, code, ADMIN)
      await addViewer(request, base, VIEWER)
    })
    await takePages('admin', PAGES.filter((page) => page.roles.includes('admin')), ADMIN)
  } finally {
    await servers.stopAll()
    await browser?.close()
  }

  // With --only, what an earlier run took of the other pages stays
  const file = path.join(dir, 'shots.json')
  const earlier = only.length && fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null
  const key = (record) => `${record.state}/${record.page}/${record.viewport}`
  const shots = {
    made_at: new Date().toISOString(),
    tree: { ref: ref ?? null, commit: tree.commit, changed: tree.changed },
    tool: { playwright: playwrightVersion(), browser: version },
    records: [...(earlier?.records ?? []).filter((record) => !taken.has(key(record))), ...records],
    issues: [...(earlier?.issues ?? []).filter((issue) => !taken.has(issue.where)), ...issues],
    refused_origins: [...new Set([...(earlier?.refused_origins ?? []), ...refused])].sort(),
  }
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(file, `${JSON.stringify(shots, null, 1)}\n`)
  return { label, views: taken.size, pictures: records.flatMap((record) => Object.keys(record.shots)).length, issues, refused: [...refused], file }
}

function playwrightVersion() {
  const own = path.resolve(import.meta.dirname, '../node_modules/playwright-core/package.json')
  return JSON.parse(fs.readFileSync(own, 'utf8')).version
}
