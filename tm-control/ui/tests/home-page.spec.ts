// The home page's device card carries the Status page's verdict, as a link to it.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { appHref } from '../src/modules/home/apps'
import { ADMIN, JOIN_COUNTDOWN, VIEWER, counts, joinState, json, report, signedIn, updateNotice } from './fake-api'
import { mountApp } from './mount'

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
