// The page list against the UI's routes: every route is pictured, walked by setup, or listed with why it isn't.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { NOT_TAKEN, PAGES, VARIANTS, WALKED } from '../pages.mjs'

const HERE = path.resolve(import.meta.dirname, '..')
const MODULES = path.resolve(HERE, '../ui/src/modules')

// Each module's index.ts writes one route per line: { path: '/x', component: X, meta: { adminOnly: true } }
function routes() {
  const found = []
  let components = 0
  for (const entry of fs.readdirSync(MODULES, { withFileTypes: true })) {
    if (!entry.isDirectory()) continue
    for (const line of fs.readFileSync(path.join(MODULES, entry.name, 'index.ts'), 'utf8').split('\n')) {
      components += (line.match(/\bcomponent:/g) ?? []).length
      const route = line.match(/\bpath: '([^']+)'.*\bcomponent:/)
      if (route) found.push({ path: route[1], adminOnly: /adminOnly: true/.test(line), bare: /bare: true/.test(line) })
    }
  }
  assert.equal(found.length, components, 'a route is written over several lines; this test reads one route per line')
  return found
}

test('every route is pictured, walked by setup, or listed with the reason it is not', () => {
  const accounted = [...PAGES.map((page) => page.path), ...WALKED, ...Object.keys(NOT_TAKEN)].sort()
  assert.deepEqual(accounted, routes().map((route) => route.path).sort())
  for (const [route, reason] of Object.entries(NOT_TAKEN)) assert.ok(reason.length > 20, `${route} needs a reason`)
})

test("an administrator's page is pictured as an administrator only, because a viewer is sent Home", () => {
  for (const route of routes().filter((r) => r.adminOnly)) {
    assert.deepEqual(PAGES.find((page) => page.path === route.path)?.roles, ['admin'], route.path)
  }
})

test('a page shown without the menu is walked, listed, or pictured signed out', () => {
  for (const route of routes().filter((r) => r.bare)) {
    const page = PAGES.find((p) => p.path === route.path)
    assert.ok(WALKED.includes(route.path) || route.path in NOT_TAKEN || String(page?.roles) === 'nobody', route.path)
  }
})

test('names are unique, and each other report names pages an administrator has', () => {
  const names = PAGES.map((page) => page.name)
  assert.equal(new Set(names).size, names.length)
  assert.deepEqual(VARIANTS.map((v) => v.state), ['steps-new', 'steps-done', 'map-live'])
  for (const variant of VARIANTS) {
    for (const name of variant.pages) assert.ok(PAGES.find((p) => p.name === name)?.roles.includes('admin'), name)
  }
})

test('the list is the one the plan has', () => {
  const taken = (role) => PAGES.filter((page) => page.roles.includes(role)).map((page) => page.name)
  assert.equal(taken('admin').length, 15)
  assert.deepEqual(taken('viewer'), [
    'home', 'status', 'device', 'network', 'detection', 'sharing', 'time', 'account', 'about', 'about-agreement', 'admin-only',
  ])
  assert.deepEqual(taken('nobody'), ['login'])
})

test("the definitions import nothing, so an older tree's copy runs under a newer script", () => {
  const scenes = path.join(HERE, 'scenes')
  const files = ['pages.mjs', 'walk.mjs', ...(fs.existsSync(scenes) ? fs.readdirSync(scenes).map((f) => `scenes/${f}`) : [])]
  for (const file of files.filter((f) => fs.existsSync(path.join(HERE, f)))) {
    assert.doesNotMatch(fs.readFileSync(path.join(HERE, file), 'utf8'), /^\s*import\b|\bimport\(/m, file)
  }
})
