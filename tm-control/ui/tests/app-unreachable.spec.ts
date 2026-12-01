// The page shown when the session can't be loaded (App.vue): the error and Try again, or, when nginx says an update is
// switching, the notice that the device is updating and a page that keeps trying by itself.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reloadPage } from '../src/reload'
import { ADMIN, apiError, fakeApi, session, status } from './fake-api'
import { mountApp } from './mount'

// A jsdom page can't be reloaded or spied on; the app reloads through this one function
vi.mock('../src/reload', () => ({ reloadPage: vi.fn() }))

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
    vi.mocked(reloadPage).mockClear()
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
    // not through the API client: a plain fetch of the path, which no cache may answer
    const [, options] = api.fetch.mock.calls.find(([r]) => String(r instanceof Request ? r.url : r).endsWith('/update-switching'))!
    expect(options).toMatchObject({ cache: 'no-store' })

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

  it('reloads the page once when the session answers, and stays the updating page until the browser has', async () => {
    let up = false
    const api = fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, ADMIN)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
    })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('h1').text()).toBe('The device is updating')
    await vi.advanceTimersByTimeAsync(10_000)
    expect(reloadPage).not.toHaveBeenCalled() // still down

    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    expect(reloadPage).toHaveBeenCalledTimes(1)
    // The reload is stubbed, so the page is still here: it says what it said, and nothing behind it has started
    expect(wrapper.find('h1').text()).toBe('The device is updating')
    expect(api.sent.filter((r) => r.path === '/api/v1/system/device')).toHaveLength(0)

    const after = sessionAsks(api).length
    await vi.advanceTimersByTimeAsync(60_000)
    expect(sessionAsks(api)).toHaveLength(after) // it stopped trying
    expect(reloadPage).toHaveBeenCalledTimes(1)
    expect(wrapper.find('h1').text()).toBe('The device is updating')
  })

  it('does not change the address in the bar itself', async () => {
    let up = false
    fakeApi({
      'GET /api/v1/setup/status': (() => (up ? Response.json(status(true)) : down)) as never,
      'GET /api/v1/auth/session': (() => (up ? Response.json(session(true, null)) : down)) as never,
      [SWITCH]: new Response(null, { status: 204 }),
    })
    const { router } = await mountApp('/account')
    up = true
    await vi.advanceTimersByTimeAsync(10_000)
    await vi.advanceTimersByTimeAsync(1_000)
    expect(reloadPage).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.fullPath).toBe('/account') // the reload starts the router's guard afresh
  })
})
