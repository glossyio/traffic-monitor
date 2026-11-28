// Where the router sends each navigation, given what /setup/status and /auth/session say.
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import { ApiError, api } from '../src/api/client'
import { MODULES } from '../src/modules'
import { createAppRouter } from '../src/router'
import { useSession } from '../src/stores/session'
import { ADMIN, VIEWER, apiError, fakeApi, session, status } from './fake-api'

function device(claimed: boolean, user: object | null, accepted = claimed) {
  return fakeApi({
    'GET /api/v1/setup/status': status(claimed, accepted),
    'GET /api/v1/auth/session': session(claimed, user, accepted),
  })
}

async function landing(path: string) {
  const router = createAppRouter(createMemoryHistory())
  await router.push(path)
  return router.currentRoute.value.fullPath
}

describe('router', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('sends an unclaimed device to setup', async () => {
    device(false, null)
    expect(await landing('/')).toBe('/setup')
    expect(await landing('/login')).toBe('/setup')
  })

  it('sends a visitor without a session to the login page, to come back afterwards', async () => {
    device(true, null)
    expect(await landing('/account')).toBe('/login?next=/account')
    expect(await landing('/')).toBe('/login')
  })

  // Two calls can be answered 401 one after the other. The second arrives with the browser already on the login page,
  // and a login redirect from there would name the login page itself in `next=`.
  it.each(['/login', '/login?next=/account'])('leaves a visitor on %s where they are when a call answers 401 late', async (path) => {
    fakeApi({
      'GET /api/v1/setup/status': status(true),
      'GET /api/v1/auth/session': session(true, null),
      'GET /api/v1/system/device': apiError(401, 'unauthenticated', 'Log in to continue.'),
    })
    const router = createAppRouter(createMemoryHistory())
    await router.push(path)
    expect(router.currentRoute.value.fullPath).toBe(path)
    await expect(api.GET('/api/v1/system/device')).rejects.toBeInstanceOf(ApiError)
    await new Promise((resolve) => setTimeout(resolve, 50)) // a navigation the answer started would land by now
    expect(router.currentRoute.value.fullPath).toBe(path)
  })

  it("keeps a viewer off the users page", async () => {
    device(true, VIEWER)
    expect(await landing('/users')).toBe('/')
  })

  it('lets a viewer open the Status, Device, and Date and time pages', async () => {
    device(true, VIEWER)
    expect(await landing('/status')).toBe('/status')
    expect(await landing('/device')).toBe('/device')
    expect(await landing('/time')).toBe('/time')
  })

  it('keeps a viewer off the Cameras page', async () => {
    device(true, VIEWER)
    expect(await landing('/cameras')).toBe('/')
  })

  it('lets an admin open the Cameras page', async () => {
    device(true, ADMIN)
    expect(await landing('/cameras')).toBe('/cameras')
  })

  it('keeps a viewer off the Mounting page, lets an admin open it, and lists it in no menu', async () => {
    device(true, VIEWER)
    expect(await landing('/location/mounting')).toBe('/')
    setActivePinia(createPinia())
    device(true, ADMIN)
    expect(await landing('/location/mounting')).toBe('/location/mounting')
    expect(MODULES.flatMap((module) => module.nav).some((item) => item.to === '/location/mounting')).toBe(false)
  })

  it('lets a viewer open the Network page, and lists it in the menu after Device', async () => {
    device(true, VIEWER)
    expect(await landing('/network')).toBe('/network')
    const titles = MODULES.flatMap((module) => module.nav).map((item) => item.title)
    expect(titles.indexOf('Network')).toBe(titles.indexOf('Device') + 1)
  })

  it('lets a viewer open the Sharing page, and lists it in the menu after Location', async () => {
    device(true, VIEWER)
    expect(await landing('/sharing')).toBe('/sharing')
    const titles = MODULES.flatMap((module) => module.nav).map((item) => item.title)
    expect(titles.indexOf('Sharing')).toBe(titles.indexOf('Location') + 1)
  })

  it('keeps a viewer off the Software update page', async () => {
    device(true, VIEWER)
    expect(await landing('/update')).toBe('/')
  })

  it('lets an admin open the Software update page, listed for admins only after Date and time', async () => {
    device(true, ADMIN)
    expect(await landing('/update')).toBe('/update')
    const nav = MODULES.flatMap((module) => module.nav)
    const titles = nav.map((item) => item.title)
    expect(titles.indexOf('Software update')).toBe(titles.indexOf('Date and time') + 1)
    expect(nav.find((item) => item.to === '/update')?.adminOnly).toBe(true)
  })

  it('lets a viewer open the About page, and lists it last in the menu', async () => {
    device(true, VIEWER)
    expect(await landing('/about')).toBe('/about')
    const titles = MODULES.flatMap((module) => module.nav).map((item) => item.title)
    expect(titles.at(-1)).toBe('About')
  })

  it('lets an admin open the users page', async () => {
    device(true, ADMIN)
    expect(await landing('/users')).toBe('/users')
  })

  it('sends an admin to the license page while a new license is outstanding', async () => {
    device(true, ADMIN, false)
    expect(await landing('/')).toBe('/welcome')
    expect(await landing('/users')).toBe('/welcome')
  })

  it('tells a viewer to wait while a new license is outstanding', async () => {
    device(true, VIEWER, false)
    expect(await landing('/account')).toBe('/waiting')
  })

  it('shows a viewer the administrators-only page', async () => {
    device(true, VIEWER)
    const router = createAppRouter(createMemoryHistory())
    await router.push('/admin-only')
    expect(router.currentRoute.value.fullPath).toBe('/admin-only')
  })

  it('sends an admin home from the administrators-only page', async () => {
    device(true, ADMIN)
    const router = createAppRouter(createMemoryHistory())
    await router.push('/admin-only')
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('leaves setup and the license pages once they are done', async () => {
    device(true, ADMIN)
    expect(await landing('/setup')).toBe('/')
    expect(await landing('/welcome')).toBe('/')
    expect(await landing('/login')).toBe('/')
  })

  it('keeps guarding with what it last knew when a refresh fails', async () => {
    const api = device(true, VIEWER)
    const router = createAppRouter(createMemoryHistory())
    await router.push('/')
    api.fetch.mockRejectedValue(new TypeError('Failed to fetch')) // the device stops answering
    await useSession().refresh()
    expect(useSession().loadError).not.toBe('')
    await router.push('/users')
    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('loads the status (which carries the name) and the session once, not on every navigation', async () => {
    const api = device(true, ADMIN)
    const router = createAppRouter(createMemoryHistory())
    await router.push('/')
    await router.push('/account')
    await router.push('/users')
    expect(api.sent.map((r) => r.path).sort()).toEqual(['/api/v1/auth/session', '/api/v1/setup/status'])
  })
})
