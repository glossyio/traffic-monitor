// The home page's device card carries the Status page's verdict, as a link to it.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { appHref } from '../src/modules/home/apps'
import { ADMIN, JOIN_COUNTDOWN, VIEWER, apiError, counts, joinState, json, report, signedIn, stepsReport, updateNotice } from './fake-api'
import { button, mountApp, setVisibility } from './mount'

const DEVICE = { hostname: 'tm-fake', serial: '0000000012345678', tm_version: '0.8.0', time: '2026-10-28T14:32:00-07:00', apps: [] }

describe('the home page', () => {
  beforeEach(() => {
    vi.useRealTimers()
    document.body.replaceChildren()
  })

  it("shows the device's health as a link to the Status page", async () => {
    signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': report([counts(9, 1, 2, 0)]) })
    const { wrapper } = await mountApp('/')
    const link = wrapper.find('main a[href="/status"]')
    expect(link.text()).toBe('2 problems need attention')
  })

  it('counts the setup steps left in the health line', async () => {
    signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': report([counts(30, 0, 0, 0, 5)]) })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('main a[href="/status"]').text()).toBe('No problems found. 5 steps left to set up.')
  })

  it('leaves the health line out when the status can\'t be read', async () => {
    signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE })
    const { wrapper } = await mountApp('/')
    expect(wrapper.text()).toContain('tm-fake')
    expect(wrapper.find('main a[href="/status"]').exists()).toBe(false)
  })

  it('links an app on its own port to that port, on the name the browser used', async () => {
    const apps = [
      { id: 'frigate', path: '/frigate/', title: 'Frigate', admin_only: false, port: null },
      { id: 'cockpit', path: '/', title: 'Cockpit', admin_only: true, port: 9090 },
    ]
    signedIn(ADMIN, { 'GET /api/v1/system/device': { ...DEVICE, apps } })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('main a[href="/frigate/"]').exists()).toBe(true)
    expect(wrapper.find(`main a[href="http://${window.location.hostname}:9090/"]`).exists()).toBe(true)
  })

  it('builds a port link from any kind of hostname', () => {
    expect(appHref({ path: '/frigate/', port: null }, 'tm.local')).toBe('/frigate/')
    expect(appHref({ path: '/', port: 9090 }, 'tm.local')).toBe('http://tm.local:9090/')
    expect(appHref({ path: '/', port: 9090 }, '192.0.2.10')).toBe('http://192.0.2.10:9090/')
    expect(appHref({ path: '/', port: 9090 }, '[2001:db8::1]')).toBe('http://[2001:db8::1]:9090/')
  })

  it('links to the path when an older answer has no port', () => {
    const app = { path: '/frigate/' } as { path: string; port: number | null }
    expect(appHref(app, 'tm.local')).toBe('/frigate/')
  })

  const COCKPIT = { id: 'cockpit', path: '/', title: 'Cockpit', admin_only: true, port: 9090 }

  it('names the system account on the Cockpit tile', async () => {
    signedIn(ADMIN, { 'GET /api/v1/system/device': { ...DEVICE, system_user: 'pi', apps: [COCKPIT] } })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('main a[href$=":9090/"]').text()).toContain('Log in as pi with the system password.')
  })

  it("leaves the account's name out of the Cockpit tile when the answer has none", async () => {
    signedIn(ADMIN, { 'GET /api/v1/system/device': { ...DEVICE, system_user: null, apps: [COCKPIT] } })
    const { wrapper } = await mountApp('/')
    const tile = wrapper.find('main a[href$=":9090/"]').text()
    expect(tile).toContain('Log in with the system password.')
    expect(tile).not.toContain('Log in as')
  })

  it('shows the banner on the home page while a join waits, with a link to the Network page', async () => {
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': JOIN_COUNTDOWN })
    const { wrapper } = await mountApp('/')
    const alert = wrapper.find('[role="alert"]')
    expect(alert.text()).toContain('Neighbour works. The unit joins it in 3:12.')
    expect(alert.find('a[href="/network"]').text()).toBe('See it')
    const page = wrapper.find('main').html()
    expect(page.indexOf('Neighbour works')).toBeLessThan(page.indexOf('tm-fake'))
  })

  it('says how a finished join ended', async () => {
    const failed = joinState({ stage: 'failed', joined: false, reason: 'not_joined', seconds_left: null })
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': failed })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[role="alert"]').text()).toContain("The unit couldn't join Neighbour.")
  })

  it('shows no banner to a viewer and none without a join', async () => {
    const viewer = signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': JOIN_COUNTDOWN })
    let { wrapper } = await mountApp('/')
    expect(wrapper.text()).toContain('tm-fake')
    expect(wrapper.text()).not.toContain('Neighbour')
    expect(viewer.sent.filter((r) => r.path === '/api/v1/network/join')).toEqual([])

    document.body.replaceChildren()
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': json(200, null) })
    ;({ wrapper } = await mountApp('/'))
    expect(wrapper.text()).toContain('tm-fake')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('keeps the line current: the time moves, and a later answer changes the words without a reload', async () => {
    vi.useFakeTimers()
    let answer = joinState({ seconds_left: 252 })
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': () => json(200, answer) })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[role="alert"]').text()).toContain('The unit joins it in 4:12.')

    await vi.advanceTimersByTimeAsync(1000)
    expect(wrapper.find('[role="alert"]').text()).toContain('The unit joins it in 4:11.')

    answer = joinState({ stage: 'joined', seconds_left: null })
    await vi.advanceTimersByTimeAsync(2000)
    const text = wrapper.find('[role="alert"]').text()
    expect(text).toContain('The unit is on Neighbour.')
    expect(text).not.toContain('joins it in')
  })

  it("asks nothing on a viewer's home page, even as time passes", async () => {
    vi.useFakeTimers()
    const viewer = signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/network/join': JOIN_COUNTDOWN })
    const { wrapper } = await mountApp('/')
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.text()).not.toContain('Neighbour')
    expect(viewer.sent.filter((r) => r.path === '/api/v1/network/join')).toEqual([])
  })

  it('still shows the home page when the join state cannot be read', async () => {
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE })
    const { wrapper } = await mountApp('/')
    expect(wrapper.text()).toContain('tm-fake')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})

describe('the home page and the update notice', () => {
  beforeEach(() => {
    vi.useRealTimers()
    document.body.replaceChildren()
  })

  it('asks for the update notice for a viewer too, and shows it above the device card', async () => {
    const viewer = signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/update/notice': updateNotice() })
    const { wrapper } = await mountApp('/')
    expect(viewer.sent.filter((r) => r.path === '/api/v1/update/notice')).toHaveLength(1)
    expect(wrapper.find('[role="alert"]').text()).toContain('An update to 0.8.1 is running.')
    expect(wrapper.find('[role="alert"] a').exists()).toBe(false)
    const page = wrapper.find('main').html()
    expect(page.indexOf('An update to 0.8.1')).toBeLessThan(page.indexOf('tm-fake'))
  })

  it('puts the update line above the Wi-Fi join line', async () => {
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/update/notice': updateNotice(),
      'GET /api/v1/network/join': JOIN_COUNTDOWN,
    })
    const { wrapper } = await mountApp('/')
    const page = wrapper.find('main').html()
    expect(page.indexOf('An update to 0.8.1')).toBeLessThan(page.indexOf('Neighbour works'))
  })
})

describe('the home page and the setup steps', () => {
  const NEW_UNIT = {
    'time.plausible': 'ok',
    'config.deployment': 'todo',
    'config.mounting': 'todo',
    'config.detection': 'todo',
    'config.zones': 'todo',
    'apps.first_count': 'todo',
  } as const
  const SIX = ['Clock', 'Location', 'Mounting', 'Detection', 'Zones', 'First count']
  const polls = (sent: { method: string; path: string }[]) => sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/status')

  beforeEach(() => {
    vi.useRealTimers()
    setVisibility('visible')
    document.body.replaceChildren()
  })

  it('shows an administrator on a new unit the list, between the device card and the apps', async () => {
    const apps = [{ id: 'frigate', path: '/frigate/', title: 'Frigate', admin_only: false, port: null }]
    signedIn(ADMIN, { 'GET /api/v1/system/device': { ...DEVICE, apps }, 'GET /api/v1/status': stepsReport({ ...NEW_UNIT, 'config.deployment': 'todo' }) })
    const { wrapper } = await mountApp('/')
    const section = wrapper.find('[data-setup-steps]')
    expect(section.exists()).toBe(true)
    const text = section.text()
    expect(text).toContain('Set up this place')
    expect(text).toContain('1 of 6 done')
    expect(text).toContain('Do these with the unit mounted where it will count.')
    const at = SIX.map((title) => text.indexOf(title))
    expect(at.every((i) => i >= 0)).toBe(true)
    expect([...at].sort((a, b) => a - b)).toEqual(at)
    expect(text).toContain('Wi-Fi (optional)')
    expect(text).toContain('Sharing (optional)')
    expect(text).toContain('Moving the unit? Add the new place and deploy there')
    expect(section.findAll('a[href="/location"]').some((a) => a.text() === 'Add the new place and deploy there')).toBe(true)
    const page = wrapper.find('main').html()
    expect(page.indexOf('tm-fake')).toBeLessThan(page.indexOf('data-setup-steps'))
    expect(page.indexOf('data-setup-steps')).toBeLessThan(page.indexOf('>Apps<'))
  })

  it('reads 0 of 6 done when nothing is set', async () => {
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': stepsReport({ ...NEW_UNIT, 'time.plausible': 'todo' }),
    })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').text()).toContain('0 of 6 done')
  })

  it('shows no list when all six are done, and asks for the status once', async () => {
    vi.useFakeTimers()
    const api = signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': stepsReport() })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(polls(api.sent)).toHaveLength(1)
  })

  it('shows no list while it is hidden, and the health line still counts the steps', async () => {
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': stepsReport({ 'config.deployment': 'todo', 'config.mounting': 'todo', 'config.detection': 'todo', 'config.zones': 'todo', 'apps.first_count': 'todo', 'time.plausible': 'todo' }, {}, { steps_hidden: true }),
    })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    expect(wrapper.find('main a[href="/status"]').text()).toBe('No problems found. 6 steps left to set up.')
  })

  it('shows a viewer no list, asks no more, and sends no PUT', async () => {
    vi.useFakeTimers()
    const api = signedIn(VIEWER, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': stepsReport({ ...NEW_UNIT }) })
    const { wrapper } = await mountApp('/')
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    expect(polls(api.sent)).toHaveLength(1)
    expect(api.sent.filter((r) => r.method === 'PUT')).toEqual([])
  })

  it('asks again every 10 seconds while the page is visible, and not while it is hidden', async () => {
    vi.useFakeTimers()
    const api = signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': stepsReport({ ...NEW_UNIT }) })
    await mountApp('/')
    expect(polls(api.sent)).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(polls(api.sent)).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(polls(api.sent)).toHaveLength(3)
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(polls(api.sent)).toHaveLength(3)
  })

  it('moves a row when a later answer changes it, with no reload', async () => {
    vi.useFakeTimers()
    let answer = stepsReport({ ...NEW_UNIT })
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': () => json(200, answer) })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').text()).toContain('1 of 6 done')
    answer = stepsReport({ ...NEW_UNIT, 'apps.first_count': 'ok' })
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[data-setup-steps]').text()).toContain('2 of 6 done')
  })

  it('takes the list away and stops asking when the last step is done', async () => {
    vi.useFakeTimers()
    let answer = stepsReport({ ...NEW_UNIT })
    const api = signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': () => json(200, answer) })
    const { wrapper } = await mountApp('/')
    answer = stepsReport()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    const asked = polls(api.sent).length
    await vi.advanceTimersByTimeAsync(30_000)
    expect(polls(api.sent)).toHaveLength(asked)
  })

  it('keeps the rows and the sentence when the device stops answering, and redraws on the next answer', async () => {
    vi.useFakeTimers()
    let calls = 0
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': () => {
        calls += 1
        if (calls === 2) return apiError(503, 'unavailable', 'Not answering.')
        return json(200, calls === 1 ? stepsReport({ ...NEW_UNIT }) : stepsReport({ ...NEW_UNIT, 'apps.first_count': 'ok' }))
      },
    })
    const { wrapper } = await mountApp('/')
    const sentence = wrapper.find('main a[href="/status"]').text()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[data-setup-steps]').text()).toContain('1 of 6 done')
    expect(wrapper.find('main a[href="/status"]').text()).toBe(sentence)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[data-setup-steps]').text()).toContain('2 of 6 done')
  })

  it('sends Hide to the device, and takes the list away on its answer', async () => {
    const api = signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': stepsReport({ ...NEW_UNIT }),
      'PUT /api/v1/status/steps': { hidden: true },
    })
    const { wrapper } = await mountApp('/')
    await button(wrapper, 'Hide').trigger('click')
    await flushPromises()
    expect(api.sent.filter((r) => r.method === 'PUT')).toEqual([{ method: 'PUT', path: '/api/v1/status/steps', body: { hidden: true } }])
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    expect(polls(api.sent)).toHaveLength(1)
  })

  it('keeps a Hide over a status read that was already on its way', async () => {
    vi.useFakeTimers()
    let calls = 0
    let release: (response: Response) => void = () => {}
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': () => {
        calls += 1
        if (calls === 1) return json(200, stepsReport({ ...NEW_UNIT }))
        return new Promise<Response>((resolve) => (release = resolve))
      },
      'PUT /api/v1/status/steps': { hidden: true },
    })
    const { wrapper } = await mountApp('/')
    await vi.advanceTimersByTimeAsync(10_000)
    expect(calls).toBe(2) // the poll's read is waiting for the device
    await button(wrapper, 'Hide').trigger('click')
    await vi.advanceTimersByTimeAsync(0)
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    release(json(200, stepsReport({ ...NEW_UNIT }, {}, { steps_hidden: false })))
    await vi.advanceTimersByTimeAsync(0)
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
  })

  it("shows the API's message beside Hide when it refuses, and keeps the list", async () => {
    signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': stepsReport({ ...NEW_UNIT }),
      'PUT /api/v1/status/steps': apiError(409, 'no_place', 'This device has no place in use yet.'),
    })
    const { wrapper } = await mountApp('/')
    await button(wrapper, 'Hide').trigger('click')
    await flushPromises()
    const section = wrapper.find('[data-setup-steps]')
    expect(section.exists()).toBe(true)
    expect(section.text()).toContain('This device has no place in use yet.')
  })

  it('shows no list on a finished unit whose steps can\'t be checked, and reads the status once', async () => {
    vi.useFakeTimers()
    const stopped = { 'config.detection': 'unknown', 'config.zones': 'unknown', 'apps.first_count': 'unknown' } as const
    const api = signedIn(ADMIN, {
      'GET /api/v1/system/device': DEVICE,
      'GET /api/v1/status': stepsReport({ ...stopped }, {}, { steps_open: false }),
    })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    expect(wrapper.find('main a[href="/status"]').exists()).toBe(true)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(polls(api.sent)).toHaveLength(1)
  })

  it('shows no list for a report with no steps, and the health line still shows', async () => {
    const old = { ...report([counts(30, 0, 0, 0, 2)]) } as Partial<ReturnType<typeof report>>
    delete old.steps
    delete old.steps_hidden
    signedIn(ADMIN, { 'GET /api/v1/system/device': DEVICE, 'GET /api/v1/status': old })
    const { wrapper } = await mountApp('/')
    expect(wrapper.find('[data-setup-steps]').exists()).toBe(false)
    expect(wrapper.find('main a[href="/status"]').text()).toBe('No problems found. 2 steps left to set up.')
  })
})
