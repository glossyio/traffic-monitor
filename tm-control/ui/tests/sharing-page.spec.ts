// The Sharing page: what this device shares and with which server, for everyone, and the form for admins.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ADMIN,
  DOWNLOAD_FACTS,
  SHARING_BY_FILE,
  SHARING_ON,
  VIEWER,
  apiError,
  json,
  sharingState,
  signedIn,
  type SharingState,
} from './fake-api'
import { click, clickInDialog, field, mountApp } from './mount'

const SHARING = 'GET /api/v1/sharing'
const SAVE = 'PUT /api/v1/sharing'
const REVIEWED = 'POST /api/v1/sharing/reviewed'
const REVIEW_TEXT =
  'This device\'s upload was turned on without a choice on the Sharing page. It shares data with the location as the ' +
  'database stores it. Review the choices.'

function menu(wrapper: VueWrapper) {
  return wrapper.findAll('.v-navigation-drawer .v-list-item-title').map((t) => t.text().trim())
}

// What a viewer is sent: no token, and the host only because it is the maintainer's
const FOR_VIEWER: SharingState = { ...SHARING_ON, token: null, writable: false }

// The section "Sharing with a server": its header line (closed or open, or plain text for a viewer), and opening it
const SECTION = '[data-part="server-section"]'
const line = (wrapper: VueWrapper) => wrapper.get('[data-part="server-line"]').text()
async function openSection(wrapper: VueWrapper) {
  const title = wrapper.get(`${SECTION} .v-expansion-panel-title`)
  if (title.attributes('aria-expanded') !== 'true') await title.trigger('click')
  await flushPromises()
}
const isOpen = (wrapper: VueWrapper) => wrapper.get(`${SECTION} .v-expansion-panel-title`).attributes('aria-expanded') === 'true'
// The table's value beside a label
function row(wrapper: VueWrapper, label: string) {
  const box = wrapper.findAll('[data-row] > .text-body-2').find((d) => d.text() === label)
  expect(box, `a table row "${label}"`).toBeDefined()
  return box!.element.nextElementSibling?.firstElementChild?.textContent?.trim()
}

describe('the Sharing page', () => {
  beforeEach(() => document.body.replaceChildren())
  afterEach(() => vi.useRealTimers())

  it('is in the menu for everyone and shows a viewer no form', async () => {
    signedIn(VIEWER, { [SHARING]: FOR_VIEWER })
    const viewer = await mountApp('/sharing')
    expect(menu(viewer.wrapper)).toContain('Sharing')
    expect(viewer.wrapper.find('h1').text()).toBe('Sharing')
    expect(viewer.wrapper.text()).toContain('An administrator chooses what this device shares.')
    expect(viewer.wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    expect(viewer.wrapper.findAll('button').some((b) => b.text() === 'Save')).toBe(false)
    viewer.wrapper.unmount()

    signedIn(ADMIN, { [SHARING]: SHARING_ON })
    const admin = await mountApp('/sharing')
    expect(menu(admin.wrapper)).toContain('Sharing')
    expect(admin.wrapper.text()).not.toContain('An administrator chooses')
    await openSection(admin.wrapper)
    field(admin.wrapper, 'Share data')
  })

  it('shows the table in place of the saved settings', async () => {
    signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, download: DOWNLOAD_FACTS } })
    const { wrapper } = await mountApp('/sharing')
    const titles = wrapper.findAll('h2').map((h) => h.text())
    expect(titles).not.toContain('Saved settings')
    expect(titles.slice(0, 2)).toEqual(['Download your data', 'Who can see where this device is'])
    expect(titles[2]).toMatch(/^Sharing with a server/)
    expect(row(wrapper, 'By default')).toBe('An approximate location, 0.8 mi (1.4 km)')
    expect(row(wrapper, "Traffic Monitor's server")).toBe('The location as the database stores it; not chosen yet')
    expect(wrapper.findAll('button').some((b) => b.text() === 'Change')).toBe(true)
  })

  it('says nothing of a copy and the map while the map is not live', async () => {
    for (const [user, state] of [
      [ADMIN, { ...SHARING_ON, download: DOWNLOAD_FACTS }],
      [VIEWER, FOR_VIEWER],
    ] as const) {
      document.body.replaceChildren()
      signedIn(user, { [SHARING]: state })
      const { wrapper } = await mountApp('/sharing')
      expect(wrapper.text()).not.toContain('matched to its place')
    }
  })

  it('says a copy can be matched to its place on the map, under the table, while the map is live', async () => {
    const SENTENCE = 'A copy of your data can be matched to its place on the public map by its counts.'
    for (const [user, state] of [
      [ADMIN, { ...SHARING_ON, public_map_live: true, download: DOWNLOAD_FACTS }],
      [VIEWER, { ...FOR_VIEWER, public_map_live: true }],
    ] as const) {
      document.body.replaceChildren()
      signedIn(user, { [SHARING]: state })
      const { wrapper } = await mountApp('/sharing')
      const sentence = wrapper.findAll('p').filter((p) => p.text() === SENTENCE)
      expect(sentence).toHaveLength(1)
      const table = wrapper.findAll('h2').find((h) => h.text() === 'Who can see where this device is')!
      const card = table.element.closest('.v-card')!
      // After the table's card, before the server's section
      expect(card.compareDocumentPosition(sentence[0].element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      const section = wrapper.get(SECTION).element
      expect(sentence[0].element.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      expect(card.contains(sentence[0].element)).toBe(false)
    }
  })

  it("keeps the server's section closed until it is opened", async () => {
    signedIn(ADMIN, { [SHARING]: SHARING_ON })
    const { wrapper } = await mountApp('/sharing')
    expect(isOpen(wrapper)).toBe(false)
    expect(wrapper.findAll('input[type="checkbox"]').length).toBe(0) // nothing of the form is on the page
    expect(wrapper.findAll('button').some((b) => b.text() === 'Save')).toBe(false)
    await openSection(wrapper)
    expect(isOpen(wrapper)).toBe(true)
    field(wrapper, 'Share data')
    expect(wrapper.text()).toContain('Access token')
    expect(wrapper.text()).toContain('The notice')
    expect(wrapper.findAll('button').some((b) => b.text() === 'Save')).toBe(true)
  })

  it('shows one "Set." line in the token section', async () => {
    signedIn(ADMIN, { [SHARING]: SHARING_ON })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    expect(wrapper.get('#token').text().match(/Set\./g)).toHaveLength(1)
  })

  describe('says the server, how it last answered, and whether data is shared, while closed', () => {
    it('for a server that answered', async () => {
      const at = new Date(Date.now() - 240_000).toISOString()
      signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, server: { state: 'ok', at } } })
      const { wrapper } = await mountApp('/sharing')
      expect(line(wrapper)).toBe("Traffic Monitor's server \u00b7 Accepted an upload 4 minutes ago \u00b7 Sharing data")
    })

    it('for an own server that is not shared with', async () => {
      signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, target: 'own', enabled: false, server: { state: 'off', at: null } } })
      expect(line((await mountApp('/sharing')).wrapper)).toBe('Your own server \u00b7 Off \u00b7 Not sharing')
    })

    it('for a device that was never asked', async () => {
      signedIn(ADMIN, { [SHARING]: sharingState() })
      expect(line((await mountApp('/sharing')).wrapper)).toBe('No server chosen \u00b7 Off \u00b7 Not sharing')
    })
  })

  it('shows a viewer the header as plain text, and no form', async () => {
    signedIn(VIEWER, { [SHARING]: FOR_VIEWER })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.find(`${SECTION} .v-expansion-panel-title`).exists()).toBe(false)
    expect(wrapper.get(SECTION).find('h2').text()).toBe('Sharing with a server')
    expect(line(wrapper)).toContain("Traffic Monitor's server")
    expect(wrapper.get(SECTION).text()).toContain('An administrator chooses what this device shares.')
    expect(wrapper.findAll('button').some((b) => b.text() === 'Change')).toBe(false)
    expect(row(wrapper, 'By default')).toBe('An approximate location')
  })

  it('asks for a review and clears it', async () => {
    let reviewed = false
    const api = signedIn(ADMIN, {
      [SHARING]: () => json(200, { ...SHARING_ON, review_needed: !reviewed }),
      [REVIEWED]: () => {
        reviewed = true
        return json(204, null)
      },
    })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).toContain(REVIEW_TEXT)
    await click(wrapper, "I've reviewed this")
    expect(api.sent.some((r) => r.method === 'POST' && r.path === '/api/v1/sharing/reviewed')).toBe(true)
    expect(wrapper.text()).not.toContain(REVIEW_TEXT)
  })

  it('shows an admin the download card first', async () => {
    signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, download: DOWNLOAD_FACTS } })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).toContain('Location in this copy')
    expect(wrapper.text()).not.toContain("Include each place's exact location")
  })

  it('shows a viewer no download card', async () => {
    signedIn(VIEWER, { [SHARING]: { ...FOR_VIEWER, download: null } })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).not.toContain('Download your data')
    expect(wrapper.findAll('button').some((b) => b.text() === 'Download')).toBe(false)
  })

  it('keeps the choice when the page reads the state again', async () => {
    let reviewed = false
    signedIn(ADMIN, {
      [SHARING]: () => json(200, { ...SHARING_ON, download: DOWNLOAD_FACTS, review_needed: !reviewed }),
      [REVIEWED]: () => {
        reviewed = true
        return json(204, null)
      },
    })
    const { wrapper } = await mountApp('/sharing')
    await field(wrapper, 'Different for this copy').setValue(true)
    await wrapper.get('[data-size="2"]').trigger('click')
    await click(wrapper, "I've reviewed this")
    expect(wrapper.text()).not.toContain(REVIEW_TEXT) // the state was read again
    expect(wrapper.get('[data-size="2"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('[data-size="8"]').attributes('aria-pressed')).toBe('false')
  })

  it("starts the card at the device's default", async () => {
    signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, download: DOWNLOAD_FACTS, default: { location: 'none', size: 8 } } })
    const { wrapper } = await mountApp('/sharing')
    const card = wrapper.findAll('.v-card').find((c) => c.find('h2').text() === 'Download your data')!
    expect(card.text()).toContain('No location, the same as the default')
    expect(card.find('[role="radiogroup"]').exists()).toBe(false)
  })

  it('stays open while the page reads the state again', async () => {
    let reviewed = false
    signedIn(ADMIN, {
      [SHARING]: () => json(200, { ...SHARING_ON, review_needed: !reviewed }),
      [REVIEWED]: () => {
        reviewed = true
        return json(204, null)
      },
    })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await field(wrapper, 'Show this device on the public map').setValue(false) // an edit that isn't lost
    await click(wrapper, "I've reviewed this")
    expect(wrapper.text()).not.toContain(REVIEW_TEXT) // the state was read again
    expect(isOpen(wrapper)).toBe(true)
    field(wrapper, 'Share data')
  })

  it('stays open after a save', async () => {
    signedIn(ADMIN, { [SHARING]: SHARING_ON, [SAVE]: json(200, SHARING_ON) })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await click(wrapper, 'Save')
    expect(wrapper.text()).toContain('Saved.')
    expect(isOpen(wrapper)).toBe(true)
  })

  it('stays closed after the page reads the state again, when the admin left it closed', async () => {
    let reviewed = false
    signedIn(ADMIN, {
      [SHARING]: () => json(200, { ...SHARING_ON, review_needed: !reviewed }),
      [REVIEWED]: () => {
        reviewed = true
        return json(204, null)
      },
    })
    const { wrapper } = await mountApp('/sharing')
    await click(wrapper, "I've reviewed this")
    expect(isOpen(wrapper)).toBe(false)
  })

  describe('opened at #token', () => {
    afterEach(() => Reflect.deleteProperty(Element.prototype, 'scrollIntoView'))

    it('opens the section and scrolls to the token', async () => {
      const scrolled = vi.fn()
      Element.prototype.scrollIntoView = scrolled
      signedIn(ADMIN, { [SHARING]: SHARING_ON })
      const { wrapper } = await mountApp('/sharing#token')
      expect(isOpen(wrapper)).toBe(true)
      await vi.waitFor(() => expect(scrolled).toHaveBeenCalledTimes(1), { timeout: 2000 }) // after the panel has grown
      expect((scrolled.mock.instances[0] as Element).id).toBe('token')
    })

    it('leaves the section closed with no hash', async () => {
      const scrolled = vi.fn()
      Element.prototype.scrollIntoView = scrolled
      signedIn(ADMIN, { [SHARING]: SHARING_ON })
      const { wrapper } = await mountApp('/sharing')
      expect(isOpen(wrapper)).toBe(false)
      expect(scrolled).not.toHaveBeenCalled()
    })
  })

  describe('the default', () => {
    it('shows the new default after it is changed, and the card that follows it', async () => {
      const none = { ...SHARING_ON, download: DOWNLOAD_FACTS, default: { location: 'none' as const, size: 8 as const } }
      const api = signedIn(ADMIN, {
        [SHARING]: { ...SHARING_ON, download: DOWNLOAD_FACTS },
        'PUT /api/v1/sharing/default': json(200, none),
      })
      const { wrapper } = await mountApp('/sharing')
      const card = () => wrapper.findAll('.v-card').find((c) => c.find('h2').text() === 'Download your data')!
      expect(row(wrapper, 'By default')).toBe('An approximate location, 0.8 mi (1.4 km)')
      expect(card().text()).toContain('the same as the default')
      await click(wrapper, 'Change')
      const input = document.getElementById(
        [...document.querySelectorAll('.v-dialog label')].find((l) => l.textContent === 'No location')!.getAttribute('for')!,
      ) as HTMLInputElement
      input.checked = true
      input.dispatchEvent(new Event('input'))
      input.dispatchEvent(new Event('change'))
      await clickInDialog('Save')
      expect(api.sent.some((r) => r.method === 'PUT' && r.path === '/api/v1/sharing/default')).toBe(true)
      expect(row(wrapper, 'By default')).toBe('No location')
      expect(card().text()).toContain('No location, the same as the default') // the unticked box follows
      expect(document.querySelector('.v-overlay--active')).toBeNull() // the dialog closed
    })

    it.each([
      ['open', true],
      ['closed', false],
    ])('leaves the section %s and starts no checking when it is saved', async (_, opened) => {
      vi.useFakeTimers()
      // An upload on and waiting: a save of the form would start checking for the first upload
      const waiting = { ...SHARING_ON, download: DOWNLOAD_FACTS, server: { state: 'waiting', at: null } }
      const api = signedIn(ADMIN, {
        [SHARING]: waiting,
        'PUT /api/v1/sharing/default': json(200, { ...waiting, default: { location: 'none', size: 8 } }),
      })
      const { wrapper } = await mountApp('/sharing')
      if (opened) await openSection(wrapper)
      await click(wrapper, 'Change')
      await clickInDialog('Save')
      expect(row(wrapper, 'By default')).toBe('No location') // the answer was taken
      await vi.advanceTimersByTimeAsync(30_000)
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing')).toHaveLength(1)
      expect(isOpen(wrapper)).toBe(opened)
    })

    it('gives a viewer no way to change it', async () => {
      signedIn(VIEWER, { [SHARING]: FOR_VIEWER })
      const { wrapper } = await mountApp('/sharing')
      expect(wrapper.findAll('button').some((b) => b.text() === 'Change')).toBe(false)
    })
  })

  it('shows a viewer the review notice without the button', async () => {
    signedIn(VIEWER, { [SHARING]: { ...FOR_VIEWER, review_needed: true } })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).toContain(REVIEW_TEXT)
    expect(wrapper.findAll('button').some((b) => b.text() === "I've reviewed this")).toBe(false)
  })

  it('shows the API error and a way to try again when the state cannot be read', async () => {
    signedIn(ADMIN, { [SHARING]: apiError(500, 'error', 'The device answered with an error (HTTP 500).') })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).toContain('The device answered with an error')
    expect(wrapper.findAll('button').some((b) => b.text() === 'Try again')).toBe(true)
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
  })

  it.each([
    ['refused', null, 'Refused the token'],
    ['rejected', null, 'Refused an upload'],
    ['server_error', null, 'Answered with an error'],
    ['unreachable', null, "Can't be reached"],
    ['waiting', null, 'Waiting for the first upload'],
    ['unknown', null, "Not known: Node-RED didn't answer"],
    ['off', null, 'Off'],
    ['ok', 300, 'Accepted an upload 5 minutes ago'],
    ['stale', 1200, 'No upload accepted since 20 minutes ago'],
    ['stale', null, 'No upload accepted for a while'],
  ] as const)('says how the server answered, to viewers too (%s)', async (state, secondsAgo, words) => {
    const at = secondsAgo === null ? null : new Date(Date.now() - secondsAgo * 1000).toISOString()
    signedIn(VIEWER, { [SHARING]: { ...FOR_VIEWER, server: { state, at } } })
    const { wrapper } = await mountApp('/sharing')
    expect(line(wrapper)).toBe(`Traffic Monitor's server \u00b7 ${words} \u00b7 Sharing data`)
  })

  it('heads the section with by file and no upload status', async () => {
    // By file the upload is off, so the page's own sentence is the one the header makes: no "Off", no "Not sharing"
    const words = "Traffic Monitor's server, by file \u00b7 Nothing is uploaded \u00b7 Sharing data"
    signedIn(ADMIN, { [SHARING]: SHARING_BY_FILE })
    const admin = await mountApp('/sharing')
    expect(line(admin.wrapper)).toBe(words)
    admin.wrapper.unmount()

    signedIn(VIEWER, { [SHARING]: { ...SHARING_BY_FILE, token: null, writable: false } })
    const viewer = await mountApp('/sharing')
    expect(line(viewer.wrapper)).toBe(words)
  })

  it('says the table shares by file, and the card where the copy goes', async () => {
    signedIn(ADMIN, { [SHARING]: SHARING_BY_FILE })
    const { wrapper } = await mountApp('/sharing')
    expect(row(wrapper, "Traffic Monitor's server, by file")).toBe('Each copy carries the location you choose for it')
    expect(wrapper.text()).toContain('You share by file. Download a copy here and send it yourself.')
  })

  it('says nothing of by file when the upload goes to a server', async () => {
    signedIn(ADMIN, { [SHARING]: { ...SHARING_ON, download: DOWNLOAD_FACTS } })
    const { wrapper } = await mountApp('/sharing')
    expect(wrapper.text()).not.toContain('by file')
  })

  it('starts no wait for a first upload after a by-file save', async () => {
    vi.useFakeTimers()
    const api = signedIn(ADMIN, { [SHARING]: SHARING_ON, [SAVE]: json(200, SHARING_BY_FILE) })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await click(wrapper, 'Save')
    expect(line(wrapper)).toBe("Traffic Monitor's server, by file \u00b7 Nothing is uploaded \u00b7 Sharing data")
    await vi.advanceTimersByTimeAsync(120_000)
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing')).toHaveLength(1)
  })

  it('checks again after a save until the first upload has an answer', async () => {
    vi.useFakeTimers()
    let reads = 0
    const waiting = { ...SHARING_ON, server: { state: 'waiting', at: null } }
    const accepted = () => ({ ...SHARING_ON, server: { state: 'ok', at: new Date().toISOString() } }) // taken just now
    const api = signedIn(ADMIN, {
      [SHARING]: () => json(200, ++reads === 1 ? waiting : accepted()), // the page's first read, then each check
      [SAVE]: json(200, { ...waiting, protocol: 'http' }), // the form starts again from this, and still says Saved
    })
    const { wrapper } = await mountApp('/sharing')
    const gets = () => api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing').length
    await vi.advanceTimersByTimeAsync(30_000)
    expect(gets()).toBe(1) // nothing was saved, so nothing is checked again

    await openSection(wrapper)
    await click(wrapper, 'Save')
    expect(wrapper.text()).toContain('Saved.')
    expect(line(wrapper)).toContain('Waiting for the first upload')
    await vi.advanceTimersByTimeAsync(5000)
    expect(gets()).toBe(2)
    expect(line(wrapper)).toContain('Accepted an upload just now')
    expect(isOpen(wrapper)).toBe(true) // the checking never closed the section
    await vi.advanceTimersByTimeAsync(30_000)
    expect(gets()).toBe(2) // an answer came, so the checking stopped
  })

  it('stops checking after a minute when the server stays silent', async () => {
    vi.useFakeTimers()
    const waiting = { ...SHARING_ON, server: { state: 'waiting', at: null } }
    const api = signedIn(ADMIN, { [SHARING]: waiting, [SAVE]: json(200, waiting) })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await click(wrapper, 'Save')
    await vi.advanceTimersByTimeAsync(120_000)
    const gets = api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing').length
    expect(gets).toBe(1 + 12) // the first read and one every 5 seconds for a minute
  })

  it('does not check again after a save that turned the upload off', async () => {
    vi.useFakeTimers()
    const off = sharingState({ ...SHARING_ON, enabled: false, server: { state: 'off', at: null } })
    const api = signedIn(ADMIN, { [SHARING]: SHARING_ON, [SAVE]: json(200, off) })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await field(wrapper, 'Share data').setValue(false)
    await click(wrapper, 'Save')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing')).toHaveLength(1)
  })

  it('stops checking when the page is left', async () => {
    vi.useFakeTimers()
    const waiting = { ...SHARING_ON, server: { state: 'waiting', at: null } }
    const api = signedIn(ADMIN, { [SHARING]: waiting, [SAVE]: json(200, waiting) })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await click(wrapper, 'Save')
    await vi.advanceTimersByTimeAsync(5000)
    const gets = () => api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing').length
    expect(gets()).toBe(2)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(gets()).toBe(2)
  })

  it('stops checking quietly when a check fails, leaving the form without an error', async () => {
    vi.useFakeTimers()
    let reads = 0
    const waiting = { ...SHARING_ON, server: { state: 'waiting', at: null } }
    const api = signedIn(ADMIN, {
      [SHARING]: () => (++reads === 1 ? json(200, waiting) : apiError(500, 'error', 'The device answered with an error.')),
      [SAVE]: json(200, waiting),
    })
    const { wrapper } = await mountApp('/sharing')
    await openSection(wrapper)
    await click(wrapper, 'Save')
    await vi.advanceTimersByTimeAsync(5000)
    expect(wrapper.text()).not.toContain('The device answered with an error.')
    expect(wrapper.find('.v-alert').exists()).toBe(false)
    expect(wrapper.text()).toContain('Saved.')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing')).toHaveLength(2)
  })
})
