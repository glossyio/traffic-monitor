// What the screenshot tool takes pictures of: the control app's pages by role, the routes it leaves out and why, and
// fake mode's other reports. tests/pages.test.mjs holds the list to the UI's routes.
//
// This file, walk.mjs, and scenes/ import nothing. When the tool pictures another tree (the "before" of a change), it
// loads that tree's copy of them, so the names and steps fit the pages they were written for.

// In the menu's order. `roles` is who the page is pictured as; `nobody` is a browser that isn't signed in.
export const PAGES = [
  { name: 'home', path: '/', roles: ['admin', 'viewer'] },
  { name: 'status', path: '/status', roles: ['admin', 'viewer'] },
  { name: 'device', path: '/device', roles: ['admin', 'viewer'] },
  { name: 'network', path: '/network', roles: ['admin', 'viewer'] },
  { name: 'detection', path: '/detection', roles: ['admin', 'viewer'] },
  { name: 'cameras', path: '/cameras', roles: ['admin'] },
  { name: 'location', path: '/location', roles: ['admin'] },
  { name: 'location-mounting', path: '/location/mounting', roles: ['admin'] },
  { name: 'sharing', path: '/sharing', roles: ['admin', 'viewer'] },
  { name: 'time', path: '/time', roles: ['admin', 'viewer'] },
  { name: 'update', path: '/update', roles: ['admin'] },
  { name: 'account', path: '/account', roles: ['admin', 'viewer'] },
  { name: 'users', path: '/users', roles: ['admin'] },
  { name: 'about', path: '/about', roles: ['admin', 'viewer'] },
  { name: 'about-agreement', path: '/about/agreement', roles: ['admin', 'viewer'] },
  { name: 'admin-only', path: '/admin-only', roles: ['viewer'] },
  { name: 'login', path: '/login', roles: ['nobody'] },
]

// Routes that setup's walk pictures (walk.mjs)
export const WALKED = ['/setup']

// Routes that aren't pictured, and why
const AGREEMENT = "Shown only while a new operator agreement waits, a state fake mode can't make."
export const NOT_TAKEN = { '/welcome': AGREEMENT, '/waiting': AGREEMENT }

// Fake mode's other reports: the setting that turns each on, and the pages it changes, taken as an administrator
export const VARIANTS = [
  { state: 'steps-new', env: { TM_CONTROL_FAKE_STEPS: 'new' }, pages: ['home', 'status'] },
  { state: 'steps-done', env: { TM_CONTROL_FAKE_STEPS: 'done' }, pages: ['home', 'status'] },
  { state: 'map-live', env: { TM_CONTROL_FAKE_MAP_LIVE: '1' }, pages: ['sharing', 'location', 'location-mounting'] },
]
