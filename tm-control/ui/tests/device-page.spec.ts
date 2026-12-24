// The Device page: the device card, software, and for admins the tokens and keys, the diagnostics, and the power buttons.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ADMIN, NETWORK_STATE, RADAR_ON, RADAR_SETTINGS, SYSTEM_INFO, VIEWER, apiError, json, signedIn } from './fake-api'
import { button, click, clickInDialog, dialogText, field, mountApp } from './mount'

const INFO = 'GET /api/v1/system/info'
const SECRETS = 'GET /api/v1/secrets'
const RADARS = 'GET /api/v1/radars/settings'
const NO_SECRETS = { secrets: [] }
const FOUR_SECRETS = [
  { name: 'thingsboard_access_token', title: 'ThingsBoard access token', set: true, restarts: ['node-red-tm.service'] },
  { name: 'frigate_plus_api_key', title: 'Frigate+ API key', set: false, restarts: ['frigate.service'] },
  { name: 'plate_recognizer_token', title: 'Plate Recognizer API token', set: false, restarts: ['plate-recognizer.service', 'node-red-tm.service'] },
  { name: 'plate_recognizer_license_key', title: 'Plate Recognizer license key', set: true, restarts: ['plate-recognizer.service'] },
]
const DIAGNOSTICS = 'tm-control diagnostics\nhostname: tm-fake\n'

function headings(wrapper: VueWrapper) {
  return wrapper.findAll('h2').map((h) => h.text().trim())
}

function diagnosticsFile() {
  return new Response(DIAGNOSTICS, {
    status: 200,
    headers: {
      'Content-Type': 'text/plain; charset=utf-8',
      'Content-Disposition': 'attachment; filename="tm-diagnostics-tm-fake-20261028-143200.txt"',
    },
  })
}

describe('the Device page', () => {
  beforeEach(() => document.body.replaceChildren())
  afterEach(() => {
    vi.restoreAllMocks()
    Reflect.deleteProperty(document, 'execCommand') // jsdom has none; the copy tests add their own
  })

  it('shows the device card with the storage line and its bar', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const { wrapper } = await mountApp('/device')
    expect(headings(wrapper)[0]).toBe('tm-fake')
    expect(wrapper.text()).toContain('Raspberry Pi 5 Model B Rev 1.0, 8 GB memory')
    expect(wrapper.text()).toContain('Traffic Monitor 0.8.0')
    expect(wrapper.text()).toContain('0000000012345678')
    expect(wrapper.text()).toContain('7.5 GB free of 58 GB')
    const bar = wrapper.find('[role="progressbar"][aria-label="Storage: 87% used"]')
    expect(bar.attributes('aria-valuenow')).toBe('87')
    expect(wrapper.text()).toContain('53 °C')
  })

  it('shows the device ID above the serial number', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const { wrapper } = await mountApp('/device')
    const text = wrapper.text()
    expect(text).toContain('tm-63a7708f7d308c94')
    expect(text.indexOf('Device ID')).toBeGreaterThan(-1)
    expect(text.indexOf('Device ID')).toBeLessThan(text.indexOf('Serial number'))
  })

  it('shows Unknown when the device has no ID', async () => {
    signedIn(VIEWER, { [INFO]: { ...SYSTEM_INFO, device_id: null } })
    const { wrapper } = await mountApp('/device')
    const text = wrapper.text()
    expect(text).toMatch(/Device ID\s*Unknown/)
  })

  it('adds a line per connected link and a link to the Network page', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO, 'GET /api/v1/network': NETWORK_STATE })
    const { wrapper } = await mountApp('/device')
    const text = wrapper.text()
    expect(text).toContain('192.168.1.57 · 2C:CF:67:00:AB:11')
    expect(text).toContain('Its hotspot TM-AB12 · 10.42.0.1 · 2C:CF:67:00:AB:12')
    const link = wrapper.findAll('a').find((a) => a.text().trim() === 'Network details')!
    expect(link.attributes('href')).toBe('/network')
  })

  it("still shows the card when the network state can't be read", async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO, 'GET /api/v1/network': apiError(500, 'error', 'The device answered with an error.') })
    const { wrapper } = await mountApp('/device')
    expect(headings(wrapper)[0]).toBe('tm-fake')
    expect(wrapper.text()).toContain('7.5 GB free of 58 GB')
    expect(wrapper.text()).not.toContain('The device answered with an error.')
    expect(wrapper.text()).not.toContain('Ethernet')
  })

  it('lists the software versions and the commit', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const text = (await mountApp('/device')).wrapper.text()
    for (const part of ['Frigate', '0.18.1', 'Node-RED', '5.0.8', 'go2rtc', '1.9.14', 'nginx', '1.31.0', '2da617a on dev']) {
      expect(text).toContain(part)
    }
  })

  it.each([
    ['dev', '2da617a (dev, modified)'],
    ['HEAD', '2da617a (modified)'],
    ['unknown', '2da617a (modified)'],
  ])('says a modified install is modified, on branch %s', async (branch, shown) => {
    const tm = { ...SYSTEM_INFO.tm, branch, modified: true }
    signedIn(VIEWER, { [INFO]: { ...SYSTEM_INFO, tm } })
    const text = (await mountApp('/device')).wrapper.text()
    expect(text).toContain(shown)
    expect(text).not.toContain(' on dev')
  })

  it('keeps the commit as it was when the install was not modified', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const text = (await mountApp('/device')).wrapper.text()
    expect(text).toContain('2da617a on dev')
    expect(text).not.toContain('modified')
  })

  it('shows a viewer no Diagnostics or Power section', async () => {
    signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const { wrapper } = await mountApp('/device')
    expect(headings(wrapper)).not.toContain('Diagnostics')
    expect(headings(wrapper)).not.toContain('Power')
    expect(wrapper.findAll('button').map((b) => b.text().trim())).toEqual([])
  })

  it('shows a viewer no Tokens and keys section', async () => {
    const api = signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
    const { wrapper } = await mountApp('/device')
    expect(headings(wrapper)).not.toContain('Tokens and keys')
    expect(wrapper.findAll('h3')).toEqual([])
    expect(api.sent.some((r) => r.path === '/api/v1/secrets')).toBe(false) // viewers get 403 there
  })

  it('shows an admin Tokens and keys before Diagnostics, closed until its heading is tapped', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
    const { wrapper } = await mountApp('/device')
    expect(headings(wrapper)).toEqual(['tm-fake', 'Software', 'Tokens and keys', 'System password', 'Radar settings', 'Diagnostics', 'Power'])
    const toggle = button(wrapper, 'Tokens and keys')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.findAll('h3')).toEqual([])
    expect(wrapper.text()).not.toContain('Credentials this device uses')

    await click(wrapper, 'Tokens and keys')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('h3')).toHaveLength(2)
  })

  it('shows an admin one form per secret the API lists, but the Frigate+ key and the ThingsBoard token', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Tokens and keys')
    expect(wrapper.text()).toContain(
      'Credentials this device uses, kept with its other secrets. A value is never shown back; saving or removing one ' +
        'restarts the app that uses it, and counting pauses meanwhile.',
    )
    expect(wrapper.findAll('h3').map((h) => h.text().trim())).toEqual([
      'Plate Recognizer API token',
      'Plate Recognizer license key',
    ])
  })

  it("doesn't list the ThingsBoard token, and links to the Sharing page where it is", async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Tokens and keys')
    expect(wrapper.findAll('h3').map((h) => h.text().trim())).not.toContain('ThingsBoard access token')
    expect(wrapper.text()).not.toContain('ending in')
    expect(wrapper.text()).toContain('The ThingsBoard token is on the Sharing page.')
    const link = wrapper.findAll('a').find((a) => a.text().trim() === 'Sharing page')!
    expect(link.attributes('href')).toBe('/sharing')
  })

  it('no longer shows the Frigate+ key and points at the Detection page', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Tokens and keys')
    expect(wrapper.findAll('form')).toHaveLength(2)
    expect(wrapper.findAll('h3').map((h) => h.text().trim())).not.toContain('Frigate+ API key')
    expect(wrapper.text()).toContain('The Frigate+ API key is on the Detection page.')
    const link = wrapper.findAll('a').find((a) => a.text().trim() === 'Detection page')!
    expect(link.attributes('href')).toBe('/detection#frigate-plus')
  })

  it('opens Tokens and keys when a link names it', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
    const { wrapper } = await mountApp('/device#tokens-and-keys')
    expect(button(wrapper, 'Tokens and keys').attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('h3')).toHaveLength(2)
    expect(wrapper.find('#tokens-and-keys').exists()).toBe(true)
  })

  describe('opened by a link to Power', () => {
    const scrolled = vi.fn()
    beforeEach(() => {
      Element.prototype.scrollIntoView = scrolled // jsdom has none
    })
    afterEach(() => {
      scrolled.mockReset()
      delete (Element.prototype as Partial<Element>).scrollIntoView
    })

    it('scrolls to the section', async () => {
      signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: { secrets: FOUR_SECRETS } })
      const { wrapper } = await mountApp('/device#power')
      const power = wrapper.get('#power')
      expect(power.find('h2').text()).toBe('Power')
      expect(scrolled).toHaveBeenCalledOnce()
      expect(scrolled.mock.contexts[0]).toBe(power.element)
    })

    it('shows a viewer, who has no Power section, the page as usual', async () => {
      signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
      const { wrapper } = await mountApp('/device#power')
      expect(wrapper.find('h1').text()).toBe('Device')
      expect(wrapper.find('#power').exists()).toBe(false)
      expect(scrolled).not.toHaveBeenCalled()
    })
  })

  it('reloads the secrets after a save, and offers Try again when they do not load', async () => {
    let loads = 0
    const entry = { name: 'plate_recognizer_token', title: 'Plate Recognizer API token', restarts: ['plate-recognizer.service', 'node-red-tm.service'] }
    signedIn(ADMIN, {
      [INFO]: SYSTEM_INFO,
      [SECRETS]: () => {
        loads += 1
        if (loads === 1) return apiError(500, 'error', 'The device answered with an error.')
        const set = loads > 2
        // an ending, as a version before sent
        return json(200, { secrets: [{ ...entry, set, ends_with: set ? '0001' : null }] })
      },
      'POST /api/v1/secrets/plate_recognizer_token': json(202, { id: 'job1' }),
      'GET /api/v1/jobs/job1': json(200, {
        id: 'job1', name: 'set-secret', status: 'succeeded', requested_at: '2026-11-03T12:00:00+00:00',
        finished_at: '2026-11-03T12:00:30+00:00', log: [],
      }),
    })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Tokens and keys')
    expect(wrapper.text()).toContain('The device answered with an error.')
    await click(wrapper, 'Try again')
    expect(wrapper.text()).toContain('Not set.')

    await field(wrapper, 'Plate Recognizer API token').setValue('pr-placeholder-0001')
    await click(wrapper, 'Save')
    expect(loads).toBe(3)
    expect(wrapper.text()).toContain('Set.')
    expect(wrapper.text()).not.toContain('ending in')
    expect(wrapper.text()).toContain('Saved. Plate Recognizer and Node-RED restarted.')
  })

  describe('the Radar settings section', () => {
    const radarRequests = (api: ReturnType<typeof signedIn>) =>
      api.sent.filter((r) => r.path === '/api/v1/radars/settings')

    it('is closed, and asks the API nothing, until its heading is pressed', async () => {
      const api = signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, [RADARS]: RADAR_SETTINGS })
      const { wrapper } = await mountApp('/device')
      const toggle = button(wrapper, 'Radar settings')
      expect(toggle.attributes('aria-expanded')).toBe('false')
      expect(radarRequests(api)).toEqual([])
      expect(wrapper.findAll('h3')).toEqual([])

      await click(wrapper, 'Radar settings')
      expect(toggle.attributes('aria-expanded')).toBe('true')
      expect(radarRequests(api)).toHaveLength(1)
      expect(wrapper.findAll('h3').map((h) => h.text().trim())).toEqual([
        'TM_RADAR_SERIAL_PORT_00',
        'TM_RADAR_SERIAL_PORT_01',
      ])
    })

    it('does not ask again when it is closed and opened again', async () => {
      const api = signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, [RADARS]: RADAR_SETTINGS })
      const { wrapper } = await mountApp('/device')
      await click(wrapper, 'Radar settings')
      await click(wrapper, 'Radar settings')
      await click(wrapper, 'Radar settings')
      expect(radarRequests(api)).toHaveLength(1)
    })

    it('opens, and loads, when a link names it', async () => {
      const api = signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, [RADARS]: RADAR_SETTINGS })
      const { wrapper } = await mountApp('/device#radar-settings')
      expect(button(wrapper, 'Radar settings').attributes('aria-expanded')).toBe('true')
      expect(wrapper.find('#radar-settings').exists()).toBe(true)
      expect(radarRequests(api)).toHaveLength(1)
      expect(wrapper.findAll('h3')).toHaveLength(2)
      expect(button(wrapper, 'Tokens and keys').attributes('aria-expanded')).toBe('false')
    })

    it('shows a viewer no section, and asks nothing', async () => {
      const api = signedIn(VIEWER, { [INFO]: SYSTEM_INFO, [RADARS]: RADAR_SETTINGS })
      const { wrapper } = await mountApp('/device#radar-settings')
      expect(headings(wrapper)).not.toContain('Radar settings')
      expect(wrapper.find('#radar-settings').exists()).toBe(false)
      expect(radarRequests(api)).toEqual([])
    })

    it("says when the settings don't load, keeps the rest of the page, and asks again on Try again", async () => {
      let loads = 0
      const api = signedIn(ADMIN, {
        [INFO]: SYSTEM_INFO,
        [SECRETS]: NO_SECRETS,
        [RADARS]: () => (++loads === 1 ? apiError(404, 'not_found', 'Not found') : json(200, RADAR_SETTINGS)),
      })
      const { wrapper } = await mountApp('/device')
      await click(wrapper, 'Radar settings')
      expect(wrapper.text()).toContain("Couldn't load the radar settings.")
      expect(wrapper.text()).not.toContain('Not found')
      expect(headings(wrapper)).toEqual(['tm-fake', 'Software', 'Tokens and keys', 'System password', 'Radar settings', 'Diagnostics', 'Power'])
      expect(wrapper.text()).toContain('7.5 GB free of 58 GB')

      const tries = wrapper.findAll('button').filter((b) => b.text().trim() === 'Try again')
      expect(tries).toHaveLength(1)
      await tries[0].trigger('click')
      await flushPromises()
      expect(radarRequests(api)).toHaveLength(2)
      expect(wrapper.text()).not.toContain("Couldn't load the radar settings.")
      expect(wrapper.findAll('h3')).toHaveLength(2)
    })

    it('says so when the device has no radar', async () => {
      signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, [RADARS]: { ...RADAR_SETTINGS, radars: [] } })
      const { wrapper } = await mountApp('/device')
      await click(wrapper, 'Radar settings')
      expect(wrapper.text()).toContain('This device has no radar set up.')
      expect(wrapper.findAll('h3')).toEqual([])
    })

    it('shows one form per radar, in the order the API lists them', async () => {
      const second = { ...RADAR_ON, name: 'TM_RADAR_SERIAL_PORT_02', version: 'v-02-1' }
      signedIn(ADMIN, {
        [INFO]: SYSTEM_INFO,
        [SECRETS]: NO_SECRETS,
        [RADARS]: { ...RADAR_SETTINGS, radars: [second, RADAR_ON] },
      })
      const { wrapper } = await mountApp('/device')
      await click(wrapper, 'Radar settings')
      expect(wrapper.findAll('h3').map((h) => h.text().trim())).toEqual([
        'TM_RADAR_SERIAL_PORT_02',
        'TM_RADAR_SERIAL_PORT_00',
      ])
      expect(wrapper.findAll('button').filter((b) => b.text().trim() === 'Save')).toHaveLength(2)
    })
  })

  describe('the System password section', () => {
    const PASSWORD_URL = '/api/v1/system/password'
    const NEW = 'a made-up pass 12'
    const posts = (api: ReturnType<typeof signedIn>) => api.sent.filter((r) => r.path === PASSWORD_URL)
    const job = (status: string, log: string[] = []) =>
      json(200, {
        id: 'sp1', name: 'system-password', status, requested_at: '2026-12-12T12:00:00+00:00',
        finished_at: status === 'running' ? null : '2026-12-12T12:00:02+00:00', log,
      })
    const admin = (answers: Record<string, unknown> = {}) =>
      signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, [`POST ${PASSWORD_URL}`]: json(202, { id: 'sp1' }), ...answers })

    async function enter(wrapper: VueWrapper, password: string, confirm: string) {
      await field(wrapper, 'New system password').setValue(password)
      await field(wrapper, 'Confirm new system password').setValue(confirm)
    }

    afterEach(() => vi.useRealTimers())

    it('is closed, after Tokens and keys, and asks nothing', async () => {
      const api = admin()
      const { wrapper } = await mountApp('/device')
      expect(button(wrapper, 'System password').attributes('aria-expanded')).toBe('false')
      const order = headings(wrapper)
      expect(order.indexOf('System password')).toBe(order.indexOf('Tokens and keys') + 1)
      expect(posts(api)).toEqual([])
      expect(api.sent.some((r) => r.path.startsWith('/api/v1/jobs/'))).toBe(false)
    })

    it('opens when a link names it, and names the system account', async () => {
      admin()
      const { wrapper } = await mountApp('/device#system-password')
      expect(button(wrapper, 'System password').attributes('aria-expanded')).toBe('true')
      expect(wrapper.find('#system-password').exists()).toBe(true)
      expect(wrapper.find('#system-password').text()).toContain(
        'The system account, pi, is the login for Cockpit (the device\'s system tools) and SSH.',
      )
      expect(wrapper.text()).toContain('Nothing on the device shows a system password, so keep the new one somewhere safe.')
      expect(button(wrapper, 'Tokens and keys').attributes('aria-expanded')).toBe('false')
    })

    it("doesn't post two different entries", async () => {
      const api = admin()
      const { wrapper } = await mountApp('/device#system-password')
      await enter(wrapper, NEW, 'something else 12')
      await click(wrapper, 'Set system password')
      expect(posts(api)).toEqual([])
      expect(wrapper.text()).toContain("The passwords don't match.")
    })

    it('posts the password and says so when the job succeeds, emptying both fields', async () => {
      let polls = 0
      const api = admin({ 'GET /api/v1/jobs/sp1': () => job(++polls > 1 ? 'succeeded' : 'running') })
      const { wrapper } = await mountApp('/device#system-password')
      vi.useFakeTimers()
      await enter(wrapper, NEW, NEW)
      await click(wrapper, 'Set system password')
      expect(posts(api).map((r) => r.body)).toEqual([{ password: NEW }])
      expect(wrapper.text()).toContain('Setting the system password. This usually takes a few seconds.')

      await vi.advanceTimersByTimeAsync(1000)
      await flushPromises()
      expect(wrapper.text()).toContain('System password set. Log in to Cockpit as pi with it from now on.')
      expect(field(wrapper, 'New system password').element.value).toBe('')
      expect(field(wrapper, 'Confirm new system password').element.value).toBe('')
    })

    it("shows a failed job's log", async () => {
      admin({ 'GET /api/v1/jobs/sp1': job('failed', ['refused: a made-up reason']) })
      const { wrapper } = await mountApp('/device#system-password')
      await enter(wrapper, NEW, NEW)
      await click(wrapper, 'Set system password')
      await flushPromises()
      expect(wrapper.text()).toContain(
        "The system password wasn't set, so the account keeps the password it had. The device's log says:",
      )
      expect(wrapper.text()).toContain('refused: a made-up reason')
      expect(wrapper.text()).not.toContain('System password set.')
    })

    it('says what to do when the job never reports, and stops asking after two minutes', async () => {
      let polls = 0
      admin({ 'GET /api/v1/jobs/sp1': () => (polls++, job('running')) })
      const { wrapper } = await mountApp('/device#system-password')
      vi.useFakeTimers()
      await enter(wrapper, NEW, NEW)
      await click(wrapper, 'Set system password')
      await vi.advanceTimersByTimeAsync(121_000)
      await flushPromises()
      expect(wrapper.text()).toContain(
        "The device hasn't reported whether the system password changed. Try the new password in Cockpit. If it " +
          "doesn't work, the old one still does.",
      )
      const seen = polls
      await vi.advanceTimersByTimeAsync(10_000)
      expect(polls).toBe(seen)
    })

    it('shows a viewer no section, and asks nothing', async () => {
      const api = signedIn(VIEWER, { [INFO]: SYSTEM_INFO })
      const { wrapper } = await mountApp('/device#system-password')
      expect(headings(wrapper)).not.toContain('System password')
      expect(wrapper.find('#system-password').exists()).toBe(false)
      expect(posts(api)).toEqual([])
    })
  })

  it('reboots only after the admin confirms, then says so in place', async () => {
    const api = signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'POST /api/v1/system/reboot': json(202, { action: 'reboot' }) })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Reboot the device')
    expect(dialogText()).toContain('Reboot the device?')
    expect(dialogText()).toContain('The device will be unreachable for about two minutes.')
    expect(api.sent.some((r) => r.method === 'POST')).toBe(false)

    await clickInDialog('Reboot')
    expect(api.sent.filter((r) => r.method === 'POST').map((r) => r.path)).toEqual(['/api/v1/system/reboot'])
    expect(wrapper.text()).toContain('Rebooting. This page will stop answering for about two minutes.')
  })

  it('shuts down only after the admin confirms', async () => {
    const api = signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'POST /api/v1/system/power-off': json(202, { action: 'power_off' }) })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Shut down the device')
    expect(dialogText()).toContain('The device will turn off. To start it again, unplug it and plug it back in.')
    await clickInDialog('Shut down')
    expect(api.sent.filter((r) => r.method === 'POST').map((r) => r.path)).toEqual(['/api/v1/system/power-off'])
  })

  it("shows the API's message, and not \"Rebooting\", when the device can't reboot right now", async () => {
    const refused =
      "The device can't reboot right now. Something, such as an update, is holding it off, or the control app isn't " +
      'allowed to; try again in a few minutes, and download the diagnostics if it keeps happening.'
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'POST /api/v1/system/reboot': apiError(409, 'conflict', refused) })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Reboot the device')
    await clickInDialog('Reboot')
    expect(wrapper.text()).toContain(refused)
    expect(wrapper.text()).not.toContain('Rebooting.')
  })

  it("downloads the diagnostics under the server's file name", async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'GET /api/v1/system/diagnostics': diagnosticsFile })
    // jsdom's createObjectURL can't read jsdom's own Blob, so stand in for it and keep what it was given
    const blobs: Blob[] = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
      blobs.push(blob as Blob)
      return 'blob:http://localhost/diagnostics'
    })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const saved: { name: string; href: string }[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push({ name: this.download, href: this.href })
    })
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Download diagnostics')
    expect(saved).toEqual([
      { name: 'tm-diagnostics-tm-fake-20261028-143200.txt', href: 'blob:http://localhost/diagnostics' },
    ])
    expect(await blobs[0].text()).toBe(DIAGNOSTICS)
  })

  // The browser's copy command: what it would copy (the focused textarea's selected text), and whether it agrees
  function execCommandThat(agrees: boolean) {
    const copied: string[] = []
    const execCommand = vi.fn((command: string) => {
      const area = document.activeElement as HTMLTextAreaElement
      if (command === 'copy') copied.push(area.value.slice(area.selectionStart, area.selectionEnd))
      return agrees
    })
    Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
    return copied
  }

  // iOS Safari ignores select() on a read-only textarea; a page must set the selection range itself
  function selectDoesNothing() {
    vi.spyOn(HTMLTextAreaElement.prototype, 'select').mockImplementation(() => {})
  }

  it('copies the diagnostics where the clipboard API is missing (plain HTTP), and says so', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'GET /api/v1/system/diagnostics': diagnosticsFile })
    const copied = execCommandThat(true)
    selectDoesNothing()
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Copy')
    expect(copied).toEqual([DIAGNOSTICS])
    expect(wrapper.text()).toContain('Copied.')
  })

  it("shows the text, selected, to copy by hand when the browser didn't let the page copy", async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'GET /api/v1/system/diagnostics': diagnosticsFile })
    execCommandThat(false)
    selectDoesNothing()
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Copy')
    expect(wrapper.text()).toContain('Copy the text from the box below.')
    const box = wrapper.find<HTMLTextAreaElement>('main textarea')
    expect(box.element.value).toBe(DIAGNOSTICS)
    expect(box.attributes('readonly')).toBeDefined()
    expect([box.element.selectionStart, box.element.selectionEnd]).toEqual([0, DIAGNOSTICS.length])
  })

  it('hides the box again once the diagnostics are downloaded', async () => {
    signedIn(ADMIN, { [INFO]: SYSTEM_INFO, [SECRETS]: NO_SECRETS, 'GET /api/v1/system/diagnostics': diagnosticsFile })
    execCommandThat(false)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:http://localhost/diagnostics')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const { wrapper } = await mountApp('/device')
    await click(wrapper, 'Copy')
    expect(wrapper.find('main textarea').exists()).toBe(true)
    await click(wrapper, 'Download diagnostics')
    expect(wrapper.find('main textarea').exists()).toBe(false)
  })
})
