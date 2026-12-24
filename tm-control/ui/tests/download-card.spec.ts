// The Download your data card: the database's size, the control that asks which location the copy carries, what the copy
// would hold, the question, and the one request behind its button.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { components } from '../src/api/schema'
import * as download from '../src/components/download'
import type { Choice } from '../src/components/areas'
import DownloadCard from '../src/modules/sharing/DownloadCard.vue'
import { ADMIN, COPY_PREVIEW, DOWNLOAD_FACTS, apiError, json, pictureOut, signedIn } from './fake-api'
import { buttonsIn, clickInDialog, dialogText, field, fieldIn, mountAlone } from './mount'

type DownloadFacts = components['schemas']['DownloadFacts']

const DOWNLOAD = 'POST /api/v1/sharing/download'
const PREVIEW = 'GET /api/v1/sharing/download/preview'
const LINK = '/storefiles?files=tmdb-copy-0123456789abcdef0123456789abcdef&tm_token=abc'
const NONE = 'No location'
const NONE_NOTE = "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi."
const APPROXIMATE = 'An approximate location'
const EXACT = 'The exact location'
const EXACT_NOTE = "Whoever receives it has the device's exact spot."
const NO_SIZES = 'No place this device has been at has a location yet, so the copy holds the database as it is.'
const NO_EXACT = 'No place this device has been at has an exact location yet.'

const SUBTITLE = "Save a copy of this device's database on the computer or phone you're using. Nothing is uploaded."
const WHAT_IT_HOLDS =
  "The file holds everything in this device's database: the events, radar readings, and air quality readings it recorded, its deployments, and its watch log and setup history."
const COPY_FIRST = 'The device makes a copy first, so the download can take a few minutes to start.'
const WARNING =
  'This copy of the database includes the exact location of each place the device has been at. The database on this device keeps its rounded locations. Give the copy only to someone who should know where the device was.'
const NO_MEDIA = 'The file holds no pictures or video, and no passwords or tokens.'
const NO_EXACT_NO_MEDIA = 'The file holds no exact location, no pictures or video, and no passwords or tokens.'
// The API's own words: modules/sharing/download.py with NODERED_MESSAGES
const NOT_STARTED = "The download wasn't started. Node-RED didn't answer."
const NO_EXACT_LOCATIONS =
  "No place this device has been at has a location, so a copy can't hold an exact one."
const MAKING = 'Making the copy. This can take a few minutes for a large database.'
const NAMED = "The file's name ends in "

const answers = (extra: Record<string, unknown> = {}) => ({
  [DOWNLOAD]: { url: LINK },
  [PREVIEW]: COPY_PREVIEW,
  ...extra,
})

// Facts of a device whose places have no location: no area has a width and no exact copy can be made
const NO_LOCATIONS: DownloadFacts = { ...DOWNLOAD_FACTS, exact_places: 0, areas: [] }

const DEFAULT: Choice = { location: 'approximate', size: 8 }
function mountCard(facts: DownloadFacts = DOWNLOAD_FACTS, defaultChoice: Choice = DEFAULT, byFile?: boolean) {
  return mountAlone(DownloadCard, { facts, defaultChoice, ...(byFile === undefined ? {} : { byFile }) })
}

type Api = { sent: { method: string; path: string; body: unknown }[] }
const posts = (api: Api) => api.sent.filter((r) => r.method === 'POST' && r.path === '/api/v1/sharing/download')
const previews = (api: Api) => api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/sharing/download/preview')

// The line shows the default and hides the choices until the box is ticked
async function showChoices(wrapper: VueWrapper) {
  const box = wrapper.findAll('label').find((l) => l.text() === 'Different for this copy')
  if (!box) return
  const input = wrapper.get<HTMLInputElement>(`#${box.attributes('for')}`)
  if (!input.element.checked && !input.element.disabled) {
    await input.setValue(true)
    await flushPromises()
  }
}

const radioFor = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll('label').filter((l) => l.text() === label)
  expect(found.length, `one radio labelled "${label}"`).toBe(1)
  return wrapper.get<HTMLInputElement>(`#${found[0].attributes('for')}`)
}
async function pick(wrapper: VueWrapper, label: string) {
  await showChoices(wrapper)
  await radioFor(wrapper, label).setValue(true)
  await flushPromises()
}
async function pickSize(wrapper: VueWrapper, size: number) {
  await showChoices(wrapper)
  await wrapper.get(`[data-size="${size}"]`).trigger('click')
  await flushPromises()
}
async function openDetails(wrapper: VueWrapper) {
  await wrapper.get('.v-expansion-panel-title').trigger('click')
  await flushPromises()
}
const tables = (wrapper: VueWrapper) => wrapper.findAll('table')
const cells = (table: ReturnType<VueWrapper['get']>) =>
  table.findAll('tbody tr').map((row) => row.findAll('td').map((c) => c.text()))

function sizeShown(wrapper: VueWrapper) {
  const label = wrapper.findAll('.text-body-2').find((d) => d.text() === 'Database size')
  return label?.element.nextElementSibling?.textContent?.trim()
}

const downloadButton = (wrapper: VueWrapper) => wrapper.findAll('button').find((b) => b.text().trim() === 'Download')!

async function press(wrapper: VueWrapper, text: string) {
  const buttons = wrapper.findAll('button').filter((b) => b.text().trim() === text)
  expect(buttons.length, `one button reading "${text}"`).toBe(1)
  await buttons[0].trigger('click')
  await flushPromises()
}

describe('the Download your data card', () => {
  beforeEach(() => {
    document.body.replaceChildren()
    localStorage.clear()
  })
  afterEach(() => vi.restoreAllMocks())

  it('says where a by-file copy goes', () => {
    const wrapper = mountCard(DOWNLOAD_FACTS, DEFAULT, true)
    expect(wrapper.text()).toContain('You share by file. Download a copy here and send it yourself.')
    expect(wrapper.text()).toContain(SUBTITLE) // the card's own words stay
  })

  it.each([[undefined], [false]])('says nothing about by file otherwise (%s)', (byFile) => {
    expect(mountCard(DOWNLOAD_FACTS, DEFAULT, byFile).text()).not.toContain('by file')
  })

  it('names its control "Location in this copy"', async () => {
    const wrapper = mountCard()
    await showChoices(wrapper)
    expect(wrapper.get('[role="radiogroup"]').attributes('aria-label')).toBe('Location in this copy')
    expect(wrapper.get('h3').text()).toBe('Location in this copy')
  })

  it("shows the database's size", () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard()
    expect(wrapper.find('h2').text()).toBe('Download your data')
    expect(wrapper.text()).toContain(SUBTITLE)
    const label = wrapper.findAll('.text-body-2').find((d) => d.text() === 'Database size')
    expect(label?.element.nextElementSibling?.textContent?.trim()).toBe('700 MB')
  })

  it('shows no size when the device has none', () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard({ ...DOWNLOAD_FACTS, database_bytes: null })
    expect(wrapper.text()).not.toContain('Database size')
    expect(wrapper.text()).toContain(SUBTITLE)
    expect(wrapper.findAll('button').some((b) => b.text() === 'Download')).toBe(true)
  })

  describe('the default', () => {
    const DIFFERENT = 'Different for this copy'
    const NONE_DEFAULT: Choice = { location: 'none', size: 8 }

    it('starts at the default, with the line', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, NONE_DEFAULT)
      expect(wrapper.text()).toContain('No location, the same as the default')
      expect(wrapper.find('[role="radiogroup"]').exists()).toBe(false)
      expect(field(wrapper, DIFFERENT).element.checked).toBe(false)
      await press(wrapper, 'Download')
      expect(dialogText()).toContain('Download the database without locations?')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'none', size: 8 }])
    })

    it('says the default with its width, and asks for that size', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, { location: 'approximate', size: 2 })
      expect(wrapper.text()).toContain('An approximate location, 0.21 mi (340 m), the same as the default')
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 2 }])
    })

    it('sends the default when the box is never ticked', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, { location: 'approximate', size: 4 })
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 4 }])
    })

    it('sends the exact location only after the box is ticked and exact is chosen', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard()
      await field(wrapper, DIFFERENT).setValue(true)
      expect(radioFor(wrapper, APPROXIMATE).element.checked).toBe(true) // starts at the default
      await pick(wrapper, EXACT)
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'exact', size: 8 }])
    })

    it('sends the default again when the box is unticked after choosing the exact location', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, NONE_DEFAULT)
      await field(wrapper, DIFFERENT).setValue(true)
      await pick(wrapper, EXACT)
      await field(wrapper, DIFFERENT).setValue(false)
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'none', size: 8 }])
    })
  })

  describe('a default that changes while the page is open', () => {
    const DIFFERENT = 'Different for this copy'

    it('is followed by an unticked box', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, { location: 'approximate', size: 8 })
      await wrapper.setProps({ defaultChoice: { location: 'none', size: 8 } })
      expect(wrapper.text()).toContain('No location, the same as the default')
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'none', size: 8 }])
    })

    it('is not followed by a ticked box, which keeps its own choice', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(DOWNLOAD_FACTS, { location: 'approximate', size: 8 })
      await field(wrapper, DIFFERENT).setValue(true)
      await wrapper.get('[data-size="2"]').trigger('click')
      await wrapper.setProps({ defaultChoice: { location: 'none', size: 8 } })
      expect(field(wrapper, DIFFERENT).element.checked).toBe(true)
      expect(wrapper.get('[data-size="2"]').attributes('aria-pressed')).toBe('true')
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 2 }])
    })
  })

  describe('the box for reference pictures', () => {
    const BOX = (n: number) => `Include reference pictures (${n} stored)`
    const WHEN_TICKED = 'You choose the pictures, and look at each one, after you press Download.'
    const NONE_STORED = 'No reference picture is stored on this device.'
    const OLD_LINE = "They aren't part of this download. Download or delete them under each place on the Location page."
    const boxW = (wrapper: VueWrapper, n: number) => field(wrapper, BOX(n))
    const box = (wrapper: VueWrapper, n: number) => boxW(wrapper, n).element

    it('shows the count, and is off when the page opens', () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 3 })
      expect(box(wrapper, 3).checked).toBe(false)
      expect(box(wrapper, 3).disabled).toBe(false)
      expect(wrapper.text()).not.toContain(WHEN_TICKED)
    })

    it('says, once ticked, that the pictures are chosen after Download', async () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 3 })
      await boxW(wrapper, 3).setValue(true)
      expect(wrapper.text()).toContain(WHEN_TICKED)
    })

    it('is under the location control and above the button', async () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 3 })
      await showChoices(wrapper)
      const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)
      expect(before(wrapper.get('[data-size="8"]').element, box(wrapper, 3))).toBe(true)
      expect(before(box(wrapper, 3), downloadButton(wrapper).element)).toBe(true)
    })

    it('is greyed, with its line, when no picture is stored', () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 0 })
      expect(box(wrapper, 0).disabled).toBe(true)
      expect(box(wrapper, 0).checked).toBe(false)
      expect(wrapper.text()).toContain(NONE_STORED)
    })

    it('replaces the old item and its line', () => {
      signedIn(ADMIN, answers())
      for (const pictures of [0, 3]) {
        const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures })
        expect(wrapper.text()).not.toContain('Reference pictures stored')
        expect(wrapper.text()).not.toContain(OLD_LINE)
      }
    })

    it('shows the box on a device whose database has no size', () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, database_bytes: null, exact_places: 0, areas: [], pictures: 1 })
      expect(box(wrapper, 1).disabled).toBe(false)
    })

    it('follows the facts the page reads again, and is off when none are left', async () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 2 })
      await boxW(wrapper, 2).setValue(true)
      await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, pictures: 0 } })
      expect(box(wrapper, 0).disabled).toBe(true)
      expect(box(wrapper, 0).checked).toBe(false)
      expect(wrapper.text()).not.toContain(WHEN_TICKED)
    })

    it('keeps the box off after a download has started', async () => {
      signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard({ ...DOWNLOAD_FACTS, pictures: 3 })
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(box(wrapper, 3).disabled).toBe(true)
    })
  })

  describe('a download with reference pictures', () => {
    const A = '000000000000000a'
    const B = '000000000000000b'
    const C = '000000000000000c'
    const STORED = [
      pictureOut({ id: C, taken_at: '2026-11-20T10:00:00Z' }),
      pictureOut({ id: B, taken_at: '2026-11-19T10:00:00Z', mark: 'person' }),
      pictureOut({ id: A, taken_at: '2026-11-18T10:00:00Z' }),
    ]
    const withPictures = (extra: Record<string, unknown> = {}) =>
      answers({
        'GET /api/v1/pictures': { pictures: STORED, stored: 3, stored_bytes: 0, limit: 200, waiting: [] },
        'GET /api/v1/surveys': { surveys: [{ id: '3f9a1c2e-si', description: 'Corner by the park' }] },
        ...extra,
      })
    const REVIEW_TITLE = 'Choose the pictures that leave the device with this download'
    const TICK = 'Include this picture. I have looked at both views.'
    const FACTS: DownloadFacts = { ...DOWNLOAD_FACTS, pictures: 3 }
    const BOX = 'Include reference pictures (3 stored)'
    const ADDED = (n: string) =>
      `It also holds the ${n} you included, in a folder named reference-pictures. Each has its two views, a data file, and a drawing of the zones.`

    const dialogs = () => [...document.querySelectorAll('.v-overlay-container .v-dialog')]
    const review = () => dialogs().find((d) => d.textContent?.includes(REVIEW_TITLE))
    const question = () => dialogs().find((d) => d.querySelector('.v-card-title')?.textContent?.includes('Download the database'))

    async function mountTicked(extra: Record<string, unknown> = {}) {
      const api = signedIn(ADMIN, withPictures(extra))
      const wrapper = mountCard(FACTS)
      await field(wrapper, BOX).setValue(true)
      return { api, wrapper }
    }

    // Open a row of the review, say its views loaded, and tick it
    async function tickRow(id: string) {
      const row = review()!.querySelector<HTMLElement>(`[data-picture="${id}"]`)!
      row.querySelector<HTMLElement>('.v-expansion-panel-title')!.click()
      await flushPromises()
      for (const img of row.querySelectorAll('img')) img.dispatchEvent(new Event('load'))
      await flushPromises()
      fieldIn(row, TICK).click()
      await flushPromises()
    }

    it('asks the question, and posts no pictures, with the box off', async () => {
      const api = signedIn(ADMIN, withPictures())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(FACTS)
      await press(wrapper, 'Download')
      expect(review()).toBeUndefined()
      expect(question()).toBeDefined()
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 8 }])
      expect(api.sent.some((r) => r.path === '/api/v1/pictures')).toBe(false)
    })

    it('opens the review instead of the question, with the box on', async () => {
      const { api, wrapper } = await mountTicked()
      await press(wrapper, 'Download')
      expect(review()).toBeDefined()
      expect(question()).toBeUndefined()
      expect(api.sent.filter((r) => r.method === 'POST')).toEqual([])
    })

    it('asks the question with the count once the review confirms, and posts the ticked ids and looked: true', async () => {
      const { api, wrapper } = await mountTicked()
      const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      await press(wrapper, 'Download')
      await tickRow(C)
      await tickRow(B)
      await clickInDialog('Continue')
      expect(question()).toBeDefined()
      expect(question()!.querySelector('.v-card-title')?.textContent?.trim()).toBe(
        'Download the database with approximate locations and 2 reference pictures?',
      )
      expect(api.sent.filter((r) => r.method === 'POST')).toEqual([])
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([
        { location: 'approximate', size: 8, pictures: [C, B], looked: true },
      ])
      expect(open).toHaveBeenCalledWith(LINK)
    })

    it('posts the choice with the ids (exact locations)', async () => {
      const { api, wrapper } = await mountTicked()
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      await pick(wrapper, EXACT)
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'exact', size: 8, pictures: [A], looked: true }])
    })

    it('shows the street line in the review for an approximate copy and not for the exact one', async () => {
      const STREET =
        'These pictures show the street. Whoever has them may be able to tell where the unit is, whatever location the copy carries.'
      const { wrapper } = await mountTicked()
      await press(wrapper, 'Download')
      expect(review()!.textContent).toContain(STREET)
      buttonsIn(review()!, 'Close')[0].click()
      await flushPromises()
      await pick(wrapper, EXACT)
      await press(wrapper, 'Download')
      expect(review()!.textContent).not.toContain(STREET)
    })

    it('posts nothing when the review is closed, and asks no question', async () => {
      const { api, wrapper } = await mountTicked()
      const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      await press(wrapper, 'Download')
      await tickRow(A)
      buttonsIn(review()!, 'Close')[0].click()
      await flushPromises()
      expect(question()).toBeUndefined()
      expect(api.sent.filter((r) => r.method === 'POST')).toEqual([])
      expect(open).not.toHaveBeenCalled()
      expect(wrapper.text()).not.toContain(MAKING)
    })

    it('posts nothing when the question is cancelled, and asks the review again from nothing', async () => {
      const { api, wrapper } = await mountTicked()
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      await clickInDialog('Cancel')
      expect(api.sent.filter((r) => r.method === 'POST')).toEqual([])
      await press(wrapper, 'Download')
      expect(review()).toBeDefined()
      expect(review()!.querySelector('[data-count]')?.textContent).toBe('0 of 3 included')
    })

    it('sends no pictures when the box is turned off after a review', async () => {
      const { api, wrapper } = await mountTicked()
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      await clickInDialog('Cancel')
      await field(wrapper, BOX).setValue(false)
      await press(wrapper, 'Download')
      expect(question()!.querySelector('.v-card-title')?.textContent?.trim()).toBe(
        'Download the database with approximate locations?',
      )
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 8 }])
    })

    it.each([
      ['with pictures', 'approximate' as const, 'tmdb-approximate-locations-with-pictures.tar.gz'],
      ['with pictures and the exact location', 'exact' as const, 'tmdb-exact-locations-with-pictures.tar.gz'],
      ['with pictures and no location', 'none' as const, 'tmdb-no-locations-with-pictures.tar.gz'],
    ])('names the file as ending -with-pictures.tar.gz after a download %s', async (_n, location, file) => {
      const { wrapper } = await mountTicked()
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      if (location !== 'approximate') await pick(wrapper, location === 'exact' ? EXACT : NONE)
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      await clickInDialog('Download')
      expect(wrapper.text()).toContain(MAKING)
      expect(wrapper.text()).toContain(`${NAMED}${file}.`)
    })

    it('names the file as before after a download without pictures, with pictures stored', async () => {
      signedIn(ADMIN, withPictures())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard(FACTS)
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(wrapper.text()).toContain(MAKING)
      expect(wrapper.text()).toContain(`${NAMED}tmdb-approximate-locations.tar.gz.`)
    })

    it.each([
      ['picture_gone', 'One of the pictures is no longer on the device. Start again.'],
      ['no_space', "There isn't room on the device for the pictures."],
      ['same_name', 'Two of the pictures would have the same name.'],
      ['nodered_old', 'Node-RED is older than this app. Update it first.'],
    ])("shows the API's message for %s, and Download works again", async (code, message) => {
      const { api, wrapper } = await mountTicked({ [DOWNLOAD]: apiError(409, code, message) })
      const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      await clickInDialog('Download')
      expect(wrapper.text()).toContain(message)
      expect(open).not.toHaveBeenCalled()
      expect(wrapper.text()).not.toContain(MAKING)
      expect(downloadButton(wrapper).element.disabled).toBe(false)
      // Download asks for the pictures again, from the list as it is now
      await press(wrapper, 'Download')
      expect(review()).toBeDefined()
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/pictures')).toHaveLength(2)
    })

    const COPY_NONE =
      "This copy holds no location: each place's latitude and longitude are left out. Each place's id and time zone stay. The database on this device still stores each location rounded to about 1 km (0.6 mi)."
    const cases: [string, string | null, string, string, string[]][] = [
      [
        'none',
        NONE,
        'Download the database without locations, with 3 reference pictures?',
        '3 reference pictures',
        [COPY_NONE, 'The file holds no video, and no passwords or tokens.'],
      ],
      [
        'approximate',
        null,
        'Download the database with approximate locations and 3 reference pictures?',
        '3 reference pictures',
        [
          "Each place's location is in it rounded to about 1 km (0.6 mi), as the database stores it. The file holds no exact location, no video, and no passwords or tokens.",
        ],
      ],
      [
        'exact',
        EXACT,
        'Download the database with exact locations and 3 reference pictures?',
        '3 reference pictures',
        [WARNING, 'The file holds no video, and no passwords or tokens.'],
      ],
    ]
    it.each(cases)('says "no video" and adds the pictures paragraph before the last (%s)', async (_n, label, title, count, between) => {
      const { wrapper } = await mountTicked()
      if (label) await pick(wrapper, label)
      await press(wrapper, 'Download')
      for (const id of [A, B, C]) await tickRow(id)
      await clickInDialog('Continue')
      expect(question()!.querySelector('.v-card-title')?.textContent?.trim()).toBe(title)
      const paragraphs = [...question()!.querySelectorAll('.v-card-text p')].map((p) => p.textContent)
      expect(paragraphs).toEqual([WHAT_IT_HOLDS, ...between, ADDED(count), COPY_FIRST])
      expect(question()!.textContent).not.toContain('no pictures or video')
    })

    it('puts the public map\'s paragraph after the pictures paragraph and before the copy first', async () => {
      const { wrapper } = await mountTicked()
      // The card's own facts, with the map's choices in the file
      await wrapper.setProps({ facts: { ...FACTS, map_choices: true } })
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      const paragraphs = [...question()!.querySelectorAll('.v-card-text p')].map((p) => p.textContent)
      expect(paragraphs.slice(-3)).toEqual([
        ADDED('1 reference picture'),
        "It also holds what you chose for the public map: whether the map is on, the kind of server that choice is for, and the places you chose to show, none more exactly than this copy's location.",
        COPY_FIRST,
      ])
    })

    it('says "1 reference picture" for one', async () => {
      const { wrapper } = await mountTicked()
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      expect(question()!.querySelector('.v-card-title')?.textContent?.trim()).toBe(
        'Download the database with approximate locations and 1 reference picture?',
      )
      expect([...question()!.querySelectorAll('.v-card-text p')].map((p) => p.textContent)).toContain(ADDED('1 reference picture'))
    })

    it('keeps the bold parts of the question as they were', async () => {
      const { wrapper } = await mountTicked()
      await press(wrapper, 'Download')
      await tickRow(A)
      await clickInDialog('Continue')
      expect([...question()!.querySelectorAll('.v-card-text strong')].map((s) => s.textContent)).toEqual([
        'rounded to about 1 km (0.6 mi)',
        'no exact location',
      ])
    })
  })

  it('has the heading and the control, started at the default with the line and its box', async () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard()
    expect(wrapper.text()).toContain('Location in this copy')
    expect(wrapper.text()).toContain('An approximate location, 0.8 mi (1.4 km), the same as the default')
    expect(wrapper.find('[role="radiogroup"]').exists()).toBe(false)
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(2) // Different for this copy, and the pictures
    await showChoices(wrapper)
    expect(wrapper.findAll('.v-radio .v-label').map((l) => l.text())).toEqual([NONE, APPROXIMATE, EXACT])
    expect(radioFor(wrapper, APPROXIMATE).element.checked).toBe(true)
    expect(wrapper.findAll('[data-size]').map((b) => b.attributes('aria-pressed'))).toEqual([
      'false',
      'false',
      'false',
      'true',
      'false',
    ])
    expect(wrapper.text()).toContain(NONE_NOTE)
    expect(wrapper.text()).toContain(EXACT_NOTE)
    expect(wrapper.text()).toContain('Area size')
    expect(wrapper.text()).toContain(
      "The copy holds an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude.",
    )
    // The line's box, and the one for the reference pictures, under the control
    expect(wrapper.findAll('input[type="checkbox"]')).toHaveLength(2)
  })

  it("labels the sizes with the unit the Mounting page remembers", async () => {
    signedIn(ADMIN, answers())
    const feet = mountCard()
    await showChoices(feet)
    expect(feet.findAll('[data-size]').map((b) => b.text())).toEqual([
      '0.11 mi (170 m)',
      '0.21 mi (340 m)',
      '0.42 mi (680 m)',
      '0.8 mi (1.4 km)',
      '3.4 mi (5.5 km)',
    ])
    localStorage.setItem('tm.mounting.unit', 'm')
    const metres = mountCard()
    await showChoices(metres)
    expect(metres.findAll('[data-size]').map((b) => b.text())).toEqual([
      '170 m (0.11 mi)',
      '340 m (0.21 mi)',
      '680 m (0.42 mi)',
      '1.4 km (0.8 mi)',
      '5.5 km (3.4 mi)',
    ])
  })

  it('offers no sizes and no exact copy when no place has a location', async () => {
    const api = signedIn(ADMIN, answers())
    vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard(NO_LOCATIONS)
    await showChoices(wrapper)
    expect(wrapper.findAll('[data-size]')).toHaveLength(0)
    expect(wrapper.text()).not.toContain('Area size')
    expect(wrapper.text()).toContain(NO_SIZES)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(true)
    expect(wrapper.text()).toContain(NO_EXACT)
    // The approximate copy is the database as it is, at the database's own size
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 8 }])
  })

  it('does not say the exact location is off when a place has one', async () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard()
    await showChoices(wrapper)
    expect(wrapper.text()).not.toContain(NO_EXACT)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
  })

  describe('the question before a download', () => {
    const TITLE_NONE = 'Download the database without locations?'
    const TITLE_APPROXIMATE = 'Download the database with approximate locations?'
    const TITLE_EXACT = 'Download the database with exact locations?'
    const ROUNDED_8 =
      "Each place's location is in it rounded to about 1 km (0.6 mi), as the database stores it. The file holds no exact location, no pictures or video, and no passwords or tokens."
    const CLOSER = 'Give the copy only to someone who may know where the device is that closely.'
    const cases: [string, string | null, number | null, string, string[], string[]][] = [
      [
        'none',
        NONE,
        null,
        TITLE_NONE,
        [
          "This copy holds no location: each place's latitude and longitude are left out. Each place's id and time zone stay. The database on this device still stores each location rounded to about 1 km (0.6 mi).",
          NO_MEDIA,
        ],
        [WARNING, CLOSER, 'rounded to about 1 km (0.6 mi), as the database stores it'],
      ],
      ['size 8', null, 8, TITLE_APPROXIMATE, [ROUNDED_8], [WARNING, CLOSER, 'This copy adds', 'This copy holds, for each']],
      [
        'size 4',
        null,
        4,
        TITLE_APPROXIMATE,
        [
          'This copy adds, for each place the device has been at, an area 0.42 mi (680 m) across that holds the device. That is closer than the rounded location the database stores. ' +
            CLOSER,
          NO_EXACT_NO_MEDIA,
        ],
        [WARNING, ROUNDED_8],
      ],
      [
        'size 32',
        null,
        32,
        TITLE_APPROXIMATE,
        [
          'This copy holds, for each place the device has been at, an area 3.4 mi (5.5 km) across that holds the device. The rounded location is left out, because it is closer than that.',
          NO_EXACT_NO_MEDIA,
        ],
        [WARNING, CLOSER, ROUNDED_8],
      ],
      ['exact', EXACT, null, TITLE_EXACT, [WARNING, NO_MEDIA], [NO_EXACT_NO_MEDIA, CLOSER, ROUNDED_8]],
    ]

    it.each(cases)('asks in words for the choice (%s)', async (_name, label, size, title, between, absent) => {
      const api = signedIn(ADMIN, answers())
      const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard()
      if (label) await pick(wrapper, label)
      if (size !== null) await pickSize(wrapper, size)
      await press(wrapper, 'Download')
      const text = dialogText()
      expect(document.querySelector('.v-overlay-container .v-dialog .v-card-title')?.textContent?.trim()).toBe(title)
      // The paragraphs, in order: what the file holds, the ones for this choice, and the copy first
      const paragraphs = [...document.querySelectorAll('.v-overlay-container .v-dialog .v-card-text p')].map(
        (p) => p.textContent,
      )
      expect(paragraphs).toEqual([WHAT_IT_HOLDS, ...between, COPY_FIRST])
      for (const words of absent) expect(text).not.toContain(words)
      expect(api.sent.some((r) => r.method === 'POST')).toBe(false)
      expect(open).not.toHaveBeenCalled()
    })

    // The words are the same as above; only these pieces of them are in <strong>
    const BOLD: Record<string, string[]> = {
      none: ['no location'],
      'size 8': ['rounded to about 1 km (0.6 mi)', 'no exact location'],
      'size 4': ['0.42 mi (680 m)', 'no exact location'],
      'size 32': ['3.4 mi (5.5 km)', 'The rounded location is left out', 'no exact location'],
      exact: ['the exact location'],
    }
    it.each(cases)('puts in bold the part of the question that changes with the choice (%s)', async (name, label, size, _title, between) => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard()
      if (label) await pick(wrapper, label)
      if (size !== null) await pickSize(wrapper, size)
      await press(wrapper, 'Download')
      const body = document.querySelector('.v-overlay-container .v-dialog .v-card-text')!
      expect([...body.querySelectorAll('strong')].map((s) => s.textContent)).toEqual(BOLD[name])
      // Each paragraph reads as it did before, whatever is in bold
      expect([...body.querySelectorAll('p')].map((p) => p.textContent)).toEqual([WHAT_IT_HOLDS, ...between, COPY_FIRST])
      expect(body.querySelector('p')!.innerHTML).not.toContain('<')
    })

    describe('the public map\'s choices', () => {
      const MAP_CHOICES =
        "It also holds what you chose for the public map: whether the map is on, the kind of server that choice is for, and the places you chose to show, none more exactly than this copy's location."
      const FACTS: DownloadFacts = { ...DOWNLOAD_FACTS, map_choices: true }
      const paragraphsShown = () =>
        [...document.querySelectorAll('.v-overlay-container .v-dialog .v-card-text p')].map((p) => p.textContent)

      it.each([
        ['an approximate copy', null, 4],
        ['an exact copy', EXACT, null],
      ] as [string, string | null, number | null][])(
        'says the copy holds the map choices, after the location and before the copy first (%s)',
        async (_name, label, size) => {
          signedIn(ADMIN, answers())
          const wrapper = mountCard(FACTS)
          if (label) await pick(wrapper, label)
          if (size !== null) await pickSize(wrapper, size)
          await press(wrapper, 'Download')
          const paragraphs = paragraphsShown()
          expect(paragraphs.filter((p) => p === MAP_CHOICES)).toHaveLength(1)
          expect(paragraphs.at(-1)).toBe(COPY_FIRST)
          expect(paragraphs.at(-2)).toBe(MAP_CHOICES)
          expect(paragraphs.indexOf(MAP_CHOICES)).toBeGreaterThan(1) // after what the file holds and the location's words
        },
      )

      it('says nothing about the map for a copy with no location', async () => {
        signedIn(ADMIN, answers())
        const wrapper = mountCard(FACTS)
        await pick(wrapper, NONE)
        await press(wrapper, 'Download')
        expect(paragraphsShown()).toEqual([WHAT_IT_HOLDS, expect.any(String), NO_MEDIA, COPY_FIRST])
        expect(dialogText()).not.toContain('public map')
      })

      it('says nothing about the map when the facts say no', async () => {
        signedIn(ADMIN, answers())
        const wrapper = mountCard(DOWNLOAD_FACTS)
        await pick(wrapper, EXACT)
        await press(wrapper, 'Download')
        expect(dialogText()).not.toContain('public map')
      })
    })

    it('says nothing about plate numbers', async () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard()
      await press(wrapper, 'Download')
      expect(dialogText().toLowerCase()).not.toContain('plate')
    })
  })

  it('sends nothing when the question is cancelled', async () => {
    const api = signedIn(ADMIN, answers())
    const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await press(wrapper, 'Download')
    await clickInDialog('Cancel')
    expect(api.sent.some((r) => r.method === 'POST')).toBe(false)
    expect(open).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain(MAKING)
  })

  it.each([
    ['none', NONE, null, { location: 'none', size: 8 }, 'tmdb-no-locations.tar.gz'],
    ['the starting choice', null, null, { location: 'approximate', size: 8 }, 'tmdb-approximate-locations.tar.gz'],
    ['size 2', null, 2, { location: 'approximate', size: 2 }, 'tmdb-approximate-locations.tar.gz'],
    ['size 32', null, 32, { location: 'approximate', size: 32 }, 'tmdb-approximate-locations.tar.gz'],
    ['exact', EXACT, null, { location: 'exact', size: 8 }, 'tmdb-exact-locations.tar.gz'],
  ])('asks the one route with the choice and opens its link (%s)', async (_name, label, size, body, file) => {
    const api = signedIn(ADMIN, answers())
    const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    if (size !== null) await pickSize(wrapper, size)
    if (label) await pick(wrapper, label)
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(posts(api).map((r) => r.body)).toEqual([body])
    expect(api.sent.filter((r) => r.method === 'POST')).toHaveLength(1)
    expect(open).toHaveBeenCalledTimes(1)
    expect(open).toHaveBeenCalledWith(LINK)
    expect(wrapper.text()).toContain(MAKING)
    expect(wrapper.text()).toContain(`${NAMED}${file}.`)
  })

  it('keeps Download and the control off after a download has started', async () => {
    const api = signedIn(ADMIN, answers())
    const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(downloadButton(wrapper).element.disabled).toBe(true)
    for (const radio of wrapper.findAll<HTMLInputElement>('input[type="radio"]')) expect(radio.element.disabled).toBe(true)
    for (const size of wrapper.findAll('[data-size]')) expect(size.element.hasAttribute('disabled')).toBe(true)
    await downloadButton(wrapper).trigger('click')
    await flushPromises()
    expect(document.querySelector('.v-overlay--active')).toBeNull() // no question opened again
    expect(api.sent.filter((r) => r.method === 'POST')).toHaveLength(1)
    expect(open).toHaveBeenCalledTimes(1)
  })

  it('keeps the waiting line and leaves Download and the control off when the page reads new facts', async () => {
    signedIn(ADMIN, answers())
    vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, database_bytes: 1 } })
    expect(wrapper.text()).toContain(MAKING)
    expect(wrapper.text()).toContain(`${NAMED}tmdb-approximate-locations.tar.gz.`)
    expect(downloadButton(wrapper).element.disabled).toBe(true)
    for (const radio of wrapper.findAll<HTMLInputElement>('input[type="radio"]')) expect(radio.element.disabled).toBe(true)
    expect(sizeShown(wrapper)).toBe('less than 1 MB')
  })

  it("keeps a refused download's message when the page reads new facts", async () => {
    signedIn(ADMIN, answers({ [DOWNLOAD]: apiError(502, 'nodered_error', NOT_STARTED) }))
    const wrapper = mountCard()
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, database_bytes: 1 } })
    expect(wrapper.text()).toContain(NOT_STARTED)
    expect(wrapper.find('[data-part="waiting"]').exists()).toBe(false)
  })

  it('keeps the choice when the page reads new facts', async () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard()
    await pickSize(wrapper, 2)
    await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, database_bytes: 1, areas: DOWNLOAD_FACTS.areas.map((a) => ({ ...a })) } })
    expect(wrapper.get('[data-size="2"]').attributes('aria-pressed')).toBe('true')
    await pick(wrapper, NONE)
    await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, database_bytes: 2 } })
    expect(radioFor(wrapper, NONE).element.checked).toBe(true)
  })

  it('reads an approximate copy as size 8 when the page reads the state again with no sizes, and remembers the size', async () => {
    const urls: string[] = []
    const api = signedIn(
      ADMIN,
      answers({
        [PREVIEW]: (request: Request) => {
          urls.push(request.url)
          return json(200, COPY_PREVIEW)
        },
      }),
    )
    vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await pickSize(wrapper, 4)
    await openDetails(wrapper)
    await wrapper.setProps({ facts: NO_LOCATIONS })
    await flushPromises()
    // The section says the size 8 sentence, and asked again for size 8
    const section = wrapper.get('.v-expansion-panel-text').text()
    expect(section).toContain("Each place's location rounded to about 1 km (0.6 mi), as the database stores it.")
    expect(section).not.toContain('null')
    expect(urls.map((u) => new URL(u).search)).toEqual([
      '?location=approximate&size=4',
      '?location=approximate&size=8',
    ])
    // The question says the size 8 words
    await press(wrapper, 'Download')
    const paragraphs = [...document.querySelectorAll('.v-overlay-container .v-dialog .v-card-text p')].map(
      (p) => p.textContent,
    )
    expect(paragraphs[1]).toBe(
      "Each place's location is in it rounded to about 1 km (0.6 mi), as the database stores it. " + NO_EXACT_NO_MEDIA,
    )
    expect(dialogText()).not.toContain('null')
    await clickInDialog('Download')
    expect(posts(api).map((r) => r.body)).toEqual([{ location: 'approximate', size: 8 }])
    expect(wrapper.text()).not.toContain('null')
  })

  it('goes back to the size that was chosen when the sizes come back', async () => {
    signedIn(ADMIN, answers())
    const wrapper = mountCard()
    await pickSize(wrapper, 4)
    await wrapper.setProps({ facts: NO_LOCATIONS })
    await wrapper.setProps({ facts: DOWNLOAD_FACTS })
    expect(wrapper.get('[data-size="4"]').attributes('aria-pressed')).toBe('true')
    await openDetails(wrapper)
    expect(wrapper.get('.v-expansion-panel-text').text()).toContain('a 0.42 mi (680 m) area that holds the device')
  })

  it('leaves a chosen exact copy usable when the count of places drops to 0, so it can be left', async () => {
    const api = signedIn(ADMIN, answers())
    const wrapper = mountCard()
    await pick(wrapper, EXACT)
    await wrapper.setProps({ facts: NO_LOCATIONS })
    expect(radioFor(wrapper, EXACT).element.checked).toBe(true)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
    expect(wrapper.text()).toContain(NO_EXACT)
    await pick(wrapper, APPROXIMATE)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(true)
    expect(wrapper.text()).toContain(NO_SIZES)
    await press(wrapper, 'Download')
    expect(document.querySelector('.v-overlay-container .v-dialog .v-card-title')?.textContent?.trim()).toBe(
      'Download the database with approximate locations?',
    )
    expect(api.sent.some((r) => r.method === 'POST')).toBe(false)
  })

  it.each([
    ['an approximate copy (502)', null, 502, 'nodered_error', NOT_STARTED],
    ['the exact copy (409)', EXACT, 409, 'no_exact_locations', NO_EXACT_LOCATIONS],
  ])("shows the API's message and opens nothing when the download can't start (%s)", async (_n, label, status, code, message) => {
    const api = signedIn(ADMIN, answers({ [DOWNLOAD]: apiError(status, code, message) }))
    const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await showChoices(wrapper)
    if (label) await pick(wrapper, label)
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(wrapper.text()).toContain(message)
    expect(wrapper.text()).not.toContain(MAKING)
    expect(open).not.toHaveBeenCalled()
    // it can be tried again, and the control is still on
    expect(downloadButton(wrapper).element.disabled).toBe(false)
    expect(radioFor(wrapper, NONE).element.disabled).toBe(false)
    expect(api.sent.filter((r) => r.method === 'POST')).toHaveLength(1)
  })

  it('clears an earlier message when the admin tries again', async () => {
    let calls = 0
    signedIn(
      ADMIN,
      answers({ [DOWNLOAD]: () => (++calls === 1 ? apiError(502, 'nodered_error', NOT_STARTED) : json(200, { url: LINK })) }),
    )
    const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
    const wrapper = mountCard()
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(wrapper.text()).toContain(NOT_STARTED)
    await press(wrapper, 'Download')
    await clickInDialog('Download')
    expect(wrapper.text()).not.toContain(NOT_STARTED)
    expect(open).toHaveBeenCalledWith(LINK)
    expect(wrapper.text()).toContain(MAKING)
  })

  describe('the wait after a download has started', () => {
    beforeEach(() => vi.useFakeTimers({ now: new Date('2026-12-20T12:00:00Z') }))
    afterEach(() => vi.useRealTimers())

    async function start() {
      signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard()
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      return wrapper
    }

    it('shows what is happening and the time so far, in place of the note', async () => {
      const wrapper = await start()
      const waiting = wrapper.get('[data-part="waiting"]')
      expect(waiting.get('[role="status"]').text()).toBe(MAKING)
      expect(waiting.get('[data-elapsed]').text()).toBe('0:00 so far.')
      await vi.advanceTimersByTimeAsync(72_000)
      expect(waiting.get('[data-elapsed]').text()).toBe('1:12 so far.')
      expect(wrapper.text()).not.toContain('The device is making a copy of the database.')
      expect(waiting.find('.v-alert').exists()).toBe(false)
    })

    it("says the page isn't told when the download starts, names the file, and says why Download stays off", async () => {
      const text = (await start()).get('[data-part="waiting"]').text()
      expect(text).toContain(
        "The download starts by itself when the copy is ready. Look for it in this browser's downloads: this page isn't told when it starts, so the time above keeps counting.",
      )
      expect(text).toContain(`${NAMED}tmdb-approximate-locations.tar.gz.`)
      expect(text).toContain(
        'Download and the choices above stay off until you reload this page, because each download makes a full copy of the database on the unit.',
      )
    })

    it('keeps counting when the page reads new facts', async () => {
      const wrapper = await start()
      await vi.advanceTimersByTimeAsync(10_000)
      await wrapper.setProps({ facts: { ...DOWNLOAD_FACTS, database_bytes: 1 } })
      await vi.advanceTimersByTimeAsync(5_000)
      expect(wrapper.get('[data-elapsed]').text()).toBe('0:15 so far.')
    })

    it('stops counting after 30 minutes and points at the Status page', async () => {
      const wrapper = await start()
      await vi.advanceTimersByTimeAsync(30 * 60 * 1000)
      const waiting = wrapper.get('[data-part="waiting"]')
      expect(waiting.find('[data-elapsed]').exists()).toBe(false)
      expect(waiting.get('[role="status"]').text()).toBe(
        "This page stopped counting after 30 minutes. If this browser didn't start the download, look at the Status page, then reload this page and try again.",
      )
      expect(waiting.text()).not.toContain('so the time above keeps counting')
      expect(waiting.text()).toContain(
        "The download starts by itself when the copy is ready. Look for it in this browser's downloads: this page isn't told when it starts. The file's name ends in tmdb-approximate-locations.tar.gz.",
      )
      expect(waiting.get('[role="status"] a').attributes('href')).toBe('/status')
      expect(downloadButton(wrapper).element.disabled).toBe(true)
    })
  })

  describe('what this copy holds', () => {
    const OPEN_TITLE = 'What this copy holds'

    it('asks only when the section is opened', async () => {
      const api = signedIn(ADMIN, answers())
      const wrapper = mountCard()
      await flushPromises()
      expect(wrapper.get('.v-expansion-panel-title').text()).toBe(OPEN_TITLE)
      expect(previews(api)).toHaveLength(0)
      await pick(wrapper, NONE) // a change while it is closed asks nothing either
      expect(previews(api)).toHaveLength(0)
      await openDetails(wrapper)
      expect(previews(api)).toHaveLength(1)
    })

    it('asks with the choice', async () => {
      const urls: string[] = []
      signedIn(
        ADMIN,
        answers({
          [PREVIEW]: (request: Request) => {
            urls.push(request.url)
            return json(200, COPY_PREVIEW)
          },
        }),
      )
      const wrapper = mountCard()
      await pickSize(wrapper, 4)
      await openDetails(wrapper)
      expect(urls.map((u) => new URL(u).search)).toEqual(['?location=approximate&size=4'])
    })

    it('shows the rows the copy would hold, with a dash for an empty cell', async () => {
      signedIn(
        ADMIN,
        answers({
          [PREVIEW]: {
            tables: [
              {
                name: 'deployment',
                columns: ['survey_id', 'lat', 'lon', 'location_precision'],
                rows: [
                  ['0a1b2c3d-si', 45.52, -122.69, 2],
                  ['0a1b2c3d-si', null, null, null],
                ],
              },
              {
                name: 'survey_approximate_location',
                columns: ['survey_id', 'lat', 'lon', 'radius_m'],
                rows: [['0a1b2c3d-si', 45.5225, -122.6925, 340]],
              },
            ],
            more_places: 0,
          },
        }),
      )
      const wrapper = mountCard()
      await pickSize(wrapper, 4)
      await openDetails(wrapper)
      expect(tables(wrapper).map((t) => t.get('caption').text())).toEqual(['deployment', 'survey_approximate_location'])
      expect(tables(wrapper)[0].findAll('thead th').map((c) => c.text())).toEqual([
        'survey_id',
        'lat',
        'lon',
        'location_precision',
      ])
      expect(cells(tables(wrapper)[0])).toEqual([
        ['0a1b2c3d-si', '45.52', '-122.69', '2'],
        ['0a1b2c3d-si', '—', '—', '—'],
      ])
      expect(cells(tables(wrapper)[1])).toEqual([['0a1b2c3d-si', '45.5225', '-122.6925', '340']])
      expect(wrapper.text()).not.toContain('more place')
    })

    it('shows a table that holds no row for a place the database does not name', async () => {
      signedIn(
        ADMIN,
        answers({
          [PREVIEW]: {
            tables: [{ name: 'deployment', columns: ['survey_id', 'lat', 'lon', 'location_precision'], rows: [] }],
            more_places: 0,
          },
        }),
      )
      const wrapper = mountCard()
      await openDetails(wrapper)
      expect(tables(wrapper)).toHaveLength(1)
      expect(cells(tables(wrapper)[0])).toEqual([])
    })

    it.each([
      ['none', NONE, null, "No location: each place's latitude and longitude are left out."],
      [
        'size 1',
        null,
        1,
        "Each place's location rounded to about 1 km (0.6 mi), and a 0.11 mi (170 m) area that holds the device.",
      ],
      [
        'size 4',
        null,
        4,
        "Each place's location rounded to about 1 km (0.6 mi), and a 0.42 mi (680 m) area that holds the device.",
      ],
      ['size 8', null, 8, "Each place's location rounded to about 1 km (0.6 mi), as the database stores it."],
      ['size 32', null, 32, 'A 3.4 mi (5.5 km) area that holds the device, and no rounded location.'],
      [
        'exact',
        EXACT,
        null,
        "Each place's location rounded to about 1 km (0.6 mi), and its exact location.",
      ],
    ])('starts with the sentence for the choice (%s)', async (_n, label, size, sentence) => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard()
      if (size !== null) await pickSize(wrapper, size)
      if (label) await pick(wrapper, label)
      await openDetails(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toContain(sentence)
    })

    it('uses the size 8 sentence, with no width, when no place has a location', async () => {
      signedIn(ADMIN, answers())
      const wrapper = mountCard(NO_LOCATIONS)
      await openDetails(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toContain(
        "Each place's location rounded to about 1 km (0.6 mi), as the database stores it.",
      )
    })

    it('asks again when the choice changes while the section is open', async () => {
      const urls: string[] = []
      const api = signedIn(
        ADMIN,
        answers({
          [PREVIEW]: (request: Request) => {
            urls.push(request.url)
            return json(200, COPY_PREVIEW)
          },
        }),
      )
      const wrapper = mountCard()
      await openDetails(wrapper)
      await pickSize(wrapper, 2)
      await pick(wrapper, NONE)
      await pick(wrapper, EXACT)
      expect(urls.map((u) => new URL(u).search)).toEqual([
        '?location=approximate&size=8',
        '?location=approximate&size=2',
        '?location=none&size=2',
        '?location=exact&size=2',
      ])
      // Closing and opening it again asks once more; closed, a change asks nothing
      await openDetails(wrapper)
      await pick(wrapper, APPROXIMATE)
      expect(urls).toHaveLength(4)
      await openDetails(wrapper)
      expect(urls).toHaveLength(5)
      expect(previews(api)).toHaveLength(5)
    })

    it('shows the answer to the latest choice when an earlier answer comes late', async () => {
      const resolvers: ((r: Response) => void)[] = []
      signedIn(
        ADMIN,
        answers({
          [PREVIEW]: () => new Promise<Response>((resolve) => resolvers.push(resolve)),
        }),
      )
      const wrapper = mountCard()
      await openDetails(wrapper) // asks for size 8
      await pickSize(wrapper, 2) // asks for size 2
      const table = (name: string) => ({
        tables: [{ name, columns: ['survey_id'], rows: [['x']] }],
        more_places: 0,
      })
      resolvers[1](json(200, table('second')))
      await flushPromises()
      resolvers[0](json(200, table('first')))
      await flushPromises()
      expect(tables(wrapper).map((t) => t.get('caption').text())).toEqual(['second'])
    })

    it.each([
      [1, 'and 1 more place'],
      [4, 'and 4 more places'],
    ])('says how many more places the copy holds (%i)', async (more, words) => {
      signedIn(ADMIN, answers({ [PREVIEW]: { ...COPY_PREVIEW, more_places: more } }))
      const wrapper = mountCard()
      await openDetails(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toContain(words)
    })

    it('keeps the card working when the preview can\'t be read', async () => {
      const api = signedIn(
        ADMIN,
        answers({ [PREVIEW]: apiError(502, 'nodered_error', "Node-RED didn't answer.") }),
      )
      const open = vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard()
      await openDetails(wrapper)
      const section = wrapper.get('.v-expansion-panel-text')
      expect(section.text()).toContain("Node-RED didn't answer.")
      expect(tables(wrapper)).toHaveLength(0)
      // the rest of the card is as it was: no error above the button, and the download works
      expect(wrapper.text().split("Node-RED didn't answer.")).toHaveLength(2)
      expect(downloadButton(wrapper).element.disabled).toBe(false)
      await pick(wrapper, NONE)
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      expect(posts(api).map((r) => r.body)).toEqual([{ location: 'none', size: 8 }])
      expect(open).toHaveBeenCalledWith(LINK)
    })

    it('clears a preview error when the next answer is good', async () => {
      let calls = 0
      signedIn(
        ADMIN,
        answers({
          [PREVIEW]: () => (++calls === 1 ? apiError(502, 'nodered_error', "Node-RED didn't answer.") : json(200, COPY_PREVIEW)),
        }),
      )
      const wrapper = mountCard()
      await openDetails(wrapper)
      expect(wrapper.text()).toContain("Node-RED didn't answer.")
      await pickSize(wrapper, 4)
      expect(wrapper.text()).not.toContain("Node-RED didn't answer.")
      expect(tables(wrapper)).toHaveLength(2)
    })

    it('stays readable after a download has started', async () => {
      const api = signedIn(ADMIN, answers())
      vi.spyOn(download, 'openDownload').mockImplementation(() => {})
      const wrapper = mountCard()
      await press(wrapper, 'Download')
      await clickInDialog('Download')
      await openDetails(wrapper)
      expect(previews(api)).toHaveLength(1)
      expect(tables(wrapper)).toHaveLength(2)
    })
  })
})
