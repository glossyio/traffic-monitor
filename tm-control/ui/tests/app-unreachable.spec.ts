// The page shown when the session can't be loaded (App.vue): the error and Try again, or, when nginx says an update is
// switching, the notice that the device is updating and a page that keeps trying by itself.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useSession } from '../src/stores/session'
import { ADMIN, apiError, counts, fakeApi, report, session, status } from './fake-api'
import { mountApp } from './mount'

const SWITCH = 'GET /update-switching'
const down = apiError(502, 'x', 'The device answered with an error (HTTP 502).')

function unit(switching: unknown) {
  return fakeApi({
    'GET /api/v1/setup/status': down,
    'GET /api/v1/auth/session': down,
    [SWITCH]: switching as never,
  })
}

const asked = (api: ReturnType<typeof fakeApi>) => api.sent.filter((r) => r.path === '/update-switching')
const sessionAsks = (api: ReturnType<typeof fakeApi>) => api.sent.filter((r) => r.path === '/api/v1/auth/session')

describe('the page for a control app that is not answering', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    document.body.replaceChildren()
  })
  afterEach(() => vi.useRealTimers())

  it('says the device is updating when nginx says a switch is under way, and tries again by itself', async () => {
    const api = unit(new Response(null, { status: 204 }))
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('h1').text()).toBe('The device is updating')
    expect(wrapper.find('[role="alert"]').text()).toContain('stops answering for a few minutes')
    expect(wrapper.find('[role="alert"]').text()).toContain('keeps trying')
    expect(wrapper.text()).not.toContain("The control app isn't answering")
    expect(wrapper.findAll('button')).toHaveLength(0)
    expect(asked(api)).toHaveLength(1)
    // not through the API client: no cache, a plain fetch of the path
    expect(api.fetch.mock.calls.find(([r]) => String(r instanceof Request ? r.url : r).endsWith('/update-switching'))).toBeTruthy()

    const before = sessionAsks(api).length
    await vi.advanceTimersByTimeAsync(9_999)
    expect(sessionAsks(api)).toHaveLength(before)
    await vi.advanceTimersByTimeAsync(1)
    expect(sessionAsks(api)).toHaveLength(before + 1)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(sessionAsks(api)).toHaveLength(before + 2)
    expect(asked(api)).toHaveLength(1) // asked once
  })

  it('shows the error and Try again when no switch is under way, or the question cannot be asked', async () => {
    for (const answer of [new Response(null, { status: 404 }), (() => Promise.reject(new TypeError('offline'))) as never]) {
      document.body.replaceChildren()
      const api = unit(answer)
      const { wrapper } = await mountApp('/')
      expect(wrapper.find('h1').text()).toBe("The control app isn't answering")
      expect(wrapper.find('[role="alert"]').text()).toContain('HTTP 502')
      expect(wrapper.findAll('button').map((b) => b.text())).toEqual(['Try again'])
      const before = sessionAsks(api).length
      await vi.advanceTimersByTimeAsync(60_000)
      expect(sessionAsks(api)).toHaveLength(before)
      wrapper.unmount()
    }
  })

  it('loads the app once the session answers again', async () => {
    let up = false
    const api = fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, ADMIN)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
      'GET /api/v1/system/device': { hostname: 'tm-01', serial: '1', tm_version: '0.8.1', time: '2026-11-28T10:00:00Z', apps: [] },
    })
    const { wrapper, router } = await mountApp('/')
    expect(wrapper.find('h1').text()).toBe('The device is updating')

    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    expect(useSession().loaded).toBe(true)
    expect(wrapper.text()).not.toContain('The device is updating')
    expect(wrapper.text()).toContain('tm-01')
    expect(router.currentRoute.value.path).toBe('/')

    const after = sessionAsks(api).length
    await vi.advanceTimersByTimeAsync(60_000)
    expect(sessionAsks(api)).toHaveLength(after) // it stopped trying
  })

  it('sends a visitor without a session to the login page once the device answers', async () => {
    let up = false
    fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, null)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
    })
    const { router } = await mountApp('/account')
    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    await vi.advanceTimersByTimeAsync(100) // the navigation the guard sends
    expect(router.currentRoute.value.fullPath).toBe('/login?next=/account')
  })

  // The pages behind the login answer 401 to a visitor with no session, a moment after they ask. A page that mounts
  // before the guard has sent the visitor away gets those answers on the login page, and each would be another
  // redirect that names the page it is on, nesting `next=`.
  it('sends a visitor who opened / to the login page once, with no next= nested in it', async () => {
    let up = true
    const unauthenticated = () =>
      new Promise<Response>((resolve) => setTimeout(() => resolve(apiError(401, 'unauthenticated', 'Log in to continue.')), 200))
    fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, null)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
      'GET /api/v1/system/device': unauthenticated as never,
      'GET /api/v1/status': unauthenticated as never,
      'GET /api/v1/update/notice': unauthenticated as never,
    })
    // What a visitor with no session gets by opening / on a device that answers
    const normal = (await mountApp('/')).router.currentRoute.value.fullPath
    up = false

    document.body.replaceChildren()
    const { router } = await mountApp('/')
    expect(router.currentRoute.value.fullPath).toBe('/') // not guarded: the session never loaded
    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    await vi.advanceTimersByTimeAsync(1_000) // the navigation, and the 401s that come after it
    expect(router.currentRoute.value.fullPath).toBe(normal)
    expect(normal).toBe('/login')
  })

  it('leaves a signed-in user on the deep page they opened', async () => {
    let up = false
    const api = fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, ADMIN)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
      'GET /api/v1/status': report([counts(9, 0, 0, 0)]),
    })
    const { router, wrapper } = await mountApp('/status')
    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    await vi.advanceTimersByTimeAsync(1_000)
    expect(router.currentRoute.value.fullPath).toBe('/status')
    expect(wrapper.text()).not.toContain('The device is updating')
    expect(api.sent.filter((r) => r.path === '/api/v1/status').length).toBeGreaterThan(0)
  })
})
