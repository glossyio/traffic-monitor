// One run: a tree's copy, its fake unit in each state, a picture of each page, and shots.json, which says what was taken.
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { ADMIN, VIEWER, addViewer, claim, signIn } from './api.mjs'
import { Servers, portsFree } from './servers.mjs'
import { prepareTree } from './tree.mjs'

// lib/browser.mjs is imported inside take(): the tests of this file run where playwright-core isn't installed.

const PAGE_WAIT = 15_000
const FIRST_PAGE_WAIT = 120_000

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

// The tree's scenes, by file name: each a page after a few presses
async function loadScenes(definitions) {
  const folder = path.join(definitions, 'scenes')
  const files = fs.existsSync(folder) ? fs.readdirSync(folder).filter((name) => name.endsWith('.mjs')).sort() : []
  return Promise.all(files.map(async (name) => (await import(pathToFileURL(path.join(folder, name)))).default))
}

const ROLES = ['admin', 'nobody', 'viewer']

const pagesOf = ({ PAGES, VARIANTS, scenes }) => ({
  ...Object.fromEntries(ROLES.map((role) => [role, PAGES.filter((page) => page.roles.includes(role)).map((page) => page.name)])),
  ...Object.fromEntries(VARIANTS.map((variant) => [variant.state, variant.pages])),
  scenes,
})

// The names in `only` that are no state, page, or scene of this tree
function unknown(only, all) {
  const known = new Set(['setup', ...Object.keys(pagesOf(all)), ...all.PAGES.map((page) => page.name), ...all.scenes])
  return only.filter((name) => !known.has(name))
}

// The states a run takes, in order. A name nothing has stops the run, because taking nothing would look like nothing to
// see.
export function states(only, all) {
  const [stranger] = unknown(only, all)
  if (stranger) throw new Error(`Nothing to picture is called "${stranger}". --only takes a state, a page, or a scene.`)
  // Setup's walk is one piece: it can't be started in the middle, so only its own name asks for it
  const setup = only.length === 0 || only.includes('setup') ? ['setup'] : []
  const named = Object.entries(pagesOf(all)).filter(([state, pages]) => pages.some((page) => wanted(only, { state, page })))
  return [...setup, ...named.map(([state]) => state)]
}

// What a run takes of its tree. A review pictures two trees, and a page can be new in one: `lenient` leaves out the
// names this tree doesn't have and says which.
export function plan(only, all, { lenient }) {
  const missing = lenient ? unknown(only, all) : []
  const here = only.filter((name) => !missing.includes(name))
  return { only: here, missing, run: only.length && !here.length ? [] : states(here, all) }
}

export const redirectIssue = ({ where, path: address, landed }) =>
  landed === address ? null : { where, kind: 'redirect', text: `${address} landed on ${landed}` }

// `called` is what the report calls `ref`, when that isn't how it was asked for
export async function take({ repoRoot, ref, called = ref, out, only: asked, lenient = false, python, backendPort, uiPort }) {
  // First of all: on a taken port may be another run, serving the very files this one would replace
  await portsFree([backendPort, uiPort])
  const label = ref ? 'before' : 'after'
  const dir = path.join(out, label)
  const work = path.join(out, 'work', label)
  const tree = await prepareTree({ repoRoot, ref, dest: path.join(work, 'tree'), backendPort })
  const definition = (name) => import(pathToFileURL(path.join(tree.definitions, name)))
  const { PAGES, VARIANTS } = await definition('pages.mjs')
  const { walk } = await definition('walk.mjs')
  const scenes = await loadScenes(tree.definitions)
  const all = { PAGES, VARIANTS, scenes: scenes.map((scene) => scene.name) }
  const { only, missing, run } = plan(asked, all, { lenient })
  const { VIEWPORTS, capture, launch, measure, newContext, settle, shoot, watch } = await import('./browser.mjs')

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

  // The dev server compiles the app's styles for the first page it serves, which can take longer than a page may
  async function warmUp() {
    await inContext('desk', async (context) => {
      const tab = await context.newPage()
      await tab.goto(base, { timeout: FIRST_PAGE_WAIT })
      await tab.waitForSelector('#app *')
    })
  }

  // Takes the tab's page as it stands
  async function keep(tab, { state, name, viewport, address }) {
    const where = `${state}/${name}/${viewport}`
    taken.add(where)
    const record = { ...(await capture(tab, { dir, state, name, viewport })), path: address }
    records.push(record)
    const redirect = redirectIssue({ where, path: address, landed: record.landed })
    if (redirect) issues.push(redirect)
  }

  // Setup, walked once at each width, each time on a unit nobody has claimed
  async function takeSetup() {
    await each(Object.keys(VIEWPORTS), (viewport) => `setup/walk/${viewport}`, async (viewport) => {
      const code = await servers.reset()
      await servers.startBackend()
      await inContext(viewport, async (context) => {
        const tab = await context.newPage()
        watch(tab, `setup/walk/${viewport}`, issues)
        await tab.goto(`${base}/setup`)
        const shot = (name) => keep(tab, { state: 'setup', name, viewport, address: '/setup' })
        await walk({ page: tab, shot, code, admin: ADMIN })
      })
    }, issues)
  }

  // A unit just claimed, with a viewer
  async function claimed() {
    const code = await servers.reset()
    await servers.startBackend()
    await inContext('desk', async ({ request }) => {
      await claim(request, base, code, ADMIN)
      await addViewer(request, base, VIEWER)
    })
  }

  // The wanted ones of `pages`, at each width, signed in as `who`
  async function takePages(state, pages, who) {
    const kept = pages.filter((page) => wanted(only, { state, page: page.name }))
    for (const viewport of Object.keys(VIEWPORTS)) {
      const where = (page) => `${state}/${page.name}/${viewport}`
      await inContext(viewport, async (context) => {
        if (who) await signIn(context.request, base, who)
        await each(kept, where, async ({ name, path: address }) => {
          taken.add(where({ name })) // also when the page never comes up
          const tab = await context.newPage()
          try {
            watch(tab, where({ name }), issues)
            await tab.goto(base + address)
            await tab.waitForSelector('#app *')
            await keep(tab, { state, name, viewport, address })
          } finally {
            await tab.close()
          }
        }, issues)
      })
    }
  }

  // Each wanted scene at each width, from a unit just claimed, so that what one changes can't reach another
  async function takeScenes() {
    const kept = scenes.filter((scene) => wanted(only, { state: 'scenes', page: scene.name }))
    const items = kept.flatMap((scene) => Object.keys(VIEWPORTS).map((viewport) => ({ scene, viewport })))
    const where = ({ scene, viewport }) => `scenes/${scene.name}/${viewport}`
    await each(items, where, async ({ scene, viewport }) => {
      taken.add(where({ scene, viewport }))
      await claimed()
      await inContext(viewport, async (context) => {
        await signIn(context.request, base, scene.role === 'viewer' ? VIEWER : ADMIN)
        const tab = await context.newPage()
        watch(tab, where({ scene, viewport }), issues)
        await tab.goto(base + scene.path)
        await tab.waitForSelector('#app *')
        await settle(tab)
        const record = { ...(await measure(tab, { state: 'scenes', name: scene.name, viewport })), path: scene.path }
        records.push(record)
        const redirect = redirectIssue({ where: where({ scene, viewport }), path: scene.path, landed: record.landed })
        if (redirect) issues.push(redirect)
        const shot = async (kind) => {
          record.shots[kind] = await shoot(tab, dir, `scenes/${scene.name}-${viewport}-${kind}.png`)
        }
        await scene.run({ page: tab, shot, settle })
      })
    }, issues)
  }

  let version
  try {
    browser = await launch()
    version = browser.version()
    if (!asked.length) fs.rmSync(dir, { recursive: true, force: true })
    if (run.length) {
      await servers.reset()
      await servers.startBackend()
      await servers.startUi()
      await warmUp()
    }
    if (run.includes('setup')) await takeSetup()
    if (run.some((state) => !['setup', 'scenes'].includes(state))) await claimed()
    for (const [role, who] of [['admin', ADMIN], ['nobody', null], ['viewer', VIEWER]]) {
      if (run.includes(role)) await takePages(role, PAGES.filter((page) => page.roles.includes(role)), who)
    }
    for (const { state, env, pages } of VARIANTS.filter((variant) => run.includes(variant.state))) {
      await servers.stopBackend()
      await servers.startBackend(env)
      await takePages(state, PAGES.filter((page) => pages.includes(page.name)), ADMIN)
    }
    if (run.includes('scenes')) await takeScenes()
  } finally {
    await servers.stopAll()
    await browser?.close()
  }

  // With --only, what an earlier run took of the other pages stays
  const file = path.join(dir, 'shots.json')
  const earlier = asked.length && fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null
  const gone = (where) => where.split('/').some((part) => missing.includes(part))
  const again = (where) => taken.has(where) || (run.includes('setup') && where.startsWith('setup/')) || gone(where)
  const shots = {
    made_at: new Date().toISOString(),
    tree: { ref: called ?? null, commit: tree.commit, changed: tree.changed },
    tool: { playwright: playwrightVersion(), browser: version },
    records: [...(earlier?.records ?? []).filter((record) => !again(`${record.state}/${record.page}/${record.viewport}`)), ...records],
    issues: [...(earlier?.issues ?? []).filter((issue) => !again(issue.where)), ...issues],
    refused_origins: [...new Set([...(earlier?.refused_origins ?? []), ...refused])].sort(),
  }
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(file, `${JSON.stringify(shots, null, 1)}\n`)
  return { label, views: taken.size, pictures: records.flatMap((record) => Object.keys(record.shots)).length, issues, refused: [...refused], missing, file }
}

function playwrightVersion() {
  const own = path.resolve(import.meta.dirname, '../node_modules/playwright-core/package.json')
  return JSON.parse(fs.readFileSync(own, 'utf8')).version
}
