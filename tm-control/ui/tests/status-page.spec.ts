// The Status page: the verdict, the checks refreshing while the page is visible, and an admin's restart and re-scan.
import { mdiCircleOutline } from '@mdi/js'
import { flushPromises } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ADMIN,
  NETWORK_STATE,
  WIFI_NETWORKS,
  HARDWARE_RESCAN,
  RESCAN,
  SERVICES,
  VIEWER,
  apiError,
  type Check,
  type Group,
  counts,
  json,
  report,
  signedIn,
  stepsReport,
} from './fake-api'
import { button, click, clickInDialog, dialogText, mountApp, setVisibility } from './mount'

const STATUS = '/api/v1/status'

function statusCalls(sent: { method: string; path: string }[]) {
  return sent.filter((r) => r.method === 'GET' && r.path === STATUS).length
}

describe('the Status page', () => {
  beforeEach(() => document.body.replaceChildren())
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    Reflect.deleteProperty(document, 'visibilityState')
  })

  it.each([
    [[5, 0, 0, 0, 0], 'Everything is working'],
    [[5, 0, 0, 0, 4], 'No problems found. 4 steps left to set up.'],
    [[5, 0, 0, 0, 1], 'No problems found. 1 step left to set up.'],
    [[5, 1, 0, 0, 0], 'Working, with 1 thing to look at'],
    [[5, 2, 0, 0, 0], 'Working, with 2 things to look at'],
    [[5, 2, 0, 0, 4], 'Working, with 2 things to look at. 4 steps left to set up.'],
    [[5, 0, 3, 0, 0], '3 problems need attention'],
    [[5, 1, 1, 1, 0], '1 problem needs attention'],
    [[5, 0, 1, 0, 4], '1 problem needs attention. 4 steps left to set up.'],
    [[5, 0, 0, 2, 0], "Some checks couldn't run"],
    [[5, 0, 0, 2, 3], "Some checks couldn't run. 3 steps left to set up."],
  ])('sums up %j as "%s"', async ([ok, warn, error, unknown, todo], verdict) => {
    signedIn(VIEWER, { [`GET ${STATUS}`]: report([counts(ok, warn, error, unknown, todo)]) })
    const { wrapper } = await mountApp('/status')
    expect(wrapper.find('[role="status"]').text()).toBe(verdict)
  })

  it('draws the open circle beside a report with only steps to do', async () => {
    signedIn(VIEWER, { [`GET ${STATUS}`]: report([counts(9, 0, 0, 0, 4)]) })
    const { wrapper } = await mountApp('/status')
    expect(wrapper.find('[role="status"]').element.previousElementSibling?.querySelector('path')?.getAttribute('d')).toBe(
      mdiCircleOutline,
    )
  })

  it('checks again every 10 seconds while the page is visible', async () => {
    vi.useFakeTimers()
    const api = signedIn(VIEWER, { [`GET ${STATUS}`]: report([SERVICES]) })
    await mountApp('/status')
    const first = statusCalls(api.sent)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(statusCalls(api.sent)).toBe(first + 1)
  })

  it("doesn't check while the page is hidden, and checks as soon as it's visible again", async () => {
    vi.useFakeTimers()
    const api = signedIn(VIEWER, { [`GET ${STATUS}`]: report([SERVICES]) })
    await mountApp('/status')
    setVisibility('hidden')
    const calls = statusCalls(api.sent)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(statusCalls(api.sent)).toBe(calls)

    setVisibility('visible')
    await flushPromises()
    expect(statusCalls(api.sent)).toBe(calls + 1)
  })

  it('stops checking once the page is left', async () => {
    vi.useFakeTimers()
    const api = signedIn(VIEWER, { [`GET ${STATUS}`]: report([SERVICES]) })
    const { wrapper } = await mountApp('/status')
    wrapper.unmount()
    const calls = statusCalls(api.sent)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(statusCalls(api.sent)).toBe(calls)
  })

  it('says how long ago the device was checked', async () => {
    vi.useFakeTimers()
    let answer: Response | object = report([SERVICES])
    signedIn(VIEWER, { [`GET ${STATUS}`]: () => (answer instanceof Response ? answer : json(200, answer)) })
    const { wrapper } = await mountApp('/status')
    expect(wrapper.text()).toContain('Checked just now')
    answer = apiError(500, 'internal', 'The device answered with an error (HTTP 500).')
    await vi.advanceTimersByTimeAsync(25_000)
    expect(wrapper.text()).toContain('Checked 20 seconds ago')
  })

  it("keeps the last checks when the device doesn't answer, and says so", async () => {
    vi.useFakeTimers()
    let down = false
    signedIn(VIEWER, {
      [`GET ${STATUS}`]: () => (down ? Promise.reject(new TypeError('Failed to fetch')) : json(200, report([SERVICES]))),
    })
    const { wrapper } = await mountApp('/status')
    down = true
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.text()).toContain("The device didn't answer.")
    expect(wrapper.text()).toContain('Stopped after a failure.')
  })

  it('restarts a unit only after the admin confirms, from the button the API named', async () => {
    const api = signedIn(ADMIN, {
      [`GET ${STATUS}`]: report([SERVICES]),
      'POST /api/v1/services/frigate.service/restart': json(202, { unit: 'frigate.service' }),
    })
    const { wrapper } = await mountApp('/status')
    await click(wrapper, 'Restart Frigate')
    expect(dialogText()).toContain('Restart Frigate?')
    expect(dialogText()).toContain('The camera view stops for about a minute while Frigate restarts.')
    expect(api.sent.some((r) => r.method === 'POST')).toBe(false)

    await clickInDialog('Restart Frigate')
    expect(api.sent.filter((r) => r.method === 'POST').map((r) => r.path)).toEqual([
      '/api/v1/services/frigate.service/restart',
    ])
    expect(wrapper.text()).toContain('Frigate is restarting.')
  })

  it("forgets a restart's result once the check no longer offers the restart", async () => {
    vi.useFakeTimers()
    let frigate: Check = SERVICES.checks[1]
    signedIn(ADMIN, {
      [`GET ${STATUS}`]: () => json(200, report([{ ...SERVICES, checks: [SERVICES.checks[0], frigate] }])),
      'POST /api/v1/services/frigate.service/restart': json(202, { unit: 'frigate.service' }),
    })
    const { wrapper } = await mountApp('/status')
    await click(wrapper, 'Restart Frigate')
    await clickInDialog('Restart Frigate')
    frigate = { ...SERVICES.checks[1], status: 'ok', detail: 'Running since 14:40.', fix: null }
    await vi.advanceTimersByTimeAsync(10_000)
    frigate = SERVICES.checks[1] // it fails again later
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.text()).toContain('Stopped after a failure.')
    expect(wrapper.text()).not.toContain('Frigate is restarting.')
  })

  it("shows the API's message under the button when a restart is refused", async () => {
    signedIn(ADMIN, {
      [`GET ${STATUS}`]: report([SERVICES]),
      'POST /api/v1/services/frigate.service/restart': apiError(404, 'not_found', 'There is no such service to restart.'),
    })
    const { wrapper } = await mountApp('/status')
    await click(wrapper, 'Restart Frigate')
    await clickInDialog('Restart Frigate')
    expect(wrapper.text()).toContain('There is no such service to restart.')
  })

  it('re-scans the hardware and shows the new checks in place', async () => {
    const found: Check = { ...HARDWARE_RESCAN.checks[0], status: 'ok', detail: 'Found it.', fix: null }
    const fresh = report([{ ...HARDWARE_RESCAN, checks: [found] }])
    const api = signedIn(ADMIN, {
      [`GET ${STATUS}`]: report([HARDWARE_RESCAN]),
      'POST /api/v1/status/rescan': fresh,
    })
    const { wrapper } = await mountApp('/status')
    expect(button(wrapper, RESCAN.text)).toBeTruthy()
    await click(wrapper, RESCAN.text)
    expect(api.sent.filter((r) => r.method === 'POST').map((r) => r.path)).toEqual(['/api/v1/status/rescan'])
    expect(wrapper.text()).toContain('Found it.')
    expect(wrapper.find('[role="status"]').text()).toBe('Everything is working')
  })

  it('shows a viewer the checks with no buttons but Refresh', async () => {
    signedIn(VIEWER, { [`GET ${STATUS}`]: report([SERVICES, HARDWARE_RESCAN]) })
    const { wrapper } = await mountApp('/status')
    expect(wrapper.text()).toContain('Stopped after a failure.')
    expect(wrapper.findAll('button').map((b) => b.text().trim())).toEqual(['Refresh'])
  })

  describe('the setup steps, hidden on Home', () => {
    const HIDDEN = 'The setup steps are hidden on Home.'
    const SHOW = 'Show the setup steps on Home'
    // a step left to do, and the list hidden or not
    const left = (hidden: boolean) => stepsReport({ 'config.zones': 'todo' }, {}, { steps_hidden: hidden })

    it('tells an administrator the steps are hidden and offers to show them', async () => {
      signedIn(ADMIN, { [`GET ${STATUS}`]: left(true) })
      const { wrapper } = await mountApp('/status')
      expect(wrapper.text()).toContain(HIDDEN)
      expect(button(wrapper, SHOW)).toBeTruthy()
    })

    it('shows an administrator neither while the steps are shown', async () => {
      signedIn(ADMIN, { [`GET ${STATUS}`]: left(false) })
      const { wrapper } = await mountApp('/status')
      expect(wrapper.text()).not.toContain(HIDDEN)
      expect(wrapper.text()).not.toContain(SHOW)
    })

    it('shows an administrator neither once the six steps are done, because Home has no list to show', async () => {
      signedIn(ADMIN, { [`GET ${STATUS}`]: stepsReport({}, {}, { steps_hidden: true }) })
      const { wrapper } = await mountApp('/status')
      expect(wrapper.text()).not.toContain(HIDDEN)
      expect(wrapper.text()).not.toContain(SHOW)
    })

    it.each([
      [false, 'neither'],
      [true, 'both'],
    ])('with the list hidden, a step unknown, and steps_open %s, shows an administrator %s', async (open) => {
      signedIn(ADMIN, { [`GET ${STATUS}`]: stepsReport({ 'config.zones': 'unknown' }, {}, { steps_hidden: true, steps_open: open }) })
      const { wrapper } = await mountApp('/status')
      expect(wrapper.text().includes(HIDDEN)).toBe(open)
      expect(wrapper.text().includes(SHOW)).toBe(open)
    })

    it('shows a viewer neither, hidden or not', async () => {
      signedIn(VIEWER, { [`GET ${STATUS}`]: left(true) })
      const { wrapper } = await mountApp('/status')
      expect(wrapper.text()).not.toContain(HIDDEN)
      expect(wrapper.text()).not.toContain(SHOW)
    })

    it('sends hidden false, then goes to the home page', async () => {
      const api = signedIn(ADMIN, {
        [`GET ${STATUS}`]: left(true),
        'PUT /api/v1/status/steps': { hidden: false },
      })
      const { wrapper, router } = await mountApp('/status')
      await click(wrapper, SHOW)
      await flushPromises()
      const puts = api.sent.filter((r) => r.method === 'PUT')
      expect(puts).toEqual([{ method: 'PUT', path: '/api/v1/status/steps', body: { hidden: false } }])
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/'))
    })

    it("shows the API's message under the button when it refuses, and stays on the page", async () => {
      signedIn(ADMIN, {
        [`GET ${STATUS}`]: left(true),
        'PUT /api/v1/status/steps': apiError(409, 'no_place', 'This device has no place in use yet.'),
      })
      const { wrapper, router } = await mountApp('/status')
      await click(wrapper, SHOW)
      await flushPromises()
      expect(wrapper.text()).toContain('This device has no place in use yet.')
      expect(button(wrapper, SHOW)).toBeTruthy()
      expect(router.currentRoute.value.path).toBe('/status')
    })
  })

  it("follows the hotspot check's Set a password link to the Network page's open Hotspot panel", async () => {
    const group: Group = {
      id: 'network',
      title: 'Network',
      checks: [
        {
          id: 'network.hotspot',
          title: 'Hotspot',
          status: 'error',
          detail: 'On as TM-AB12, with no password: anyone nearby can join it.',
          fix: { kind: 'link', text: 'Set a password', href: '/network#hotspot', external: false },
        },
      ],
    }
    signedIn(ADMIN, {
      [`GET ${STATUS}`]: report([group]),
      'GET /api/v1/network': NETWORK_STATE,
      'GET /api/v1/network/wifi': WIFI_NETWORKS,
      'GET /api/v1/network/join': json(200, null),
    })
    const { wrapper, router } = await mountApp('/status')
    await wrapper.find('a[href="/network#hotspot"]').trigger('click')
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/network'))
    await flushPromises()
    expect(router.currentRoute.value.hash).toBe('#hotspot')
    expect(wrapper.find('#hotspot button[aria-expanded]').attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('#this-device button[aria-expanded]').attributes('aria-expanded')).toBe('false')
  })
})
