// The Location page: the place in use and the list of places, for admins only.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { components } from '../src/api/schema'
import {
  ADMIN,
  VIEWER,
  apiError,
  json,
  pictureOut,
  referenceOut,
  signedIn,
  waitingOut,
  PLACE_MAP_NONE,
  PUBLIC_MAP_OFF,
  MAP_ON,
} from './fake-api'
import * as download from '../src/components/download'
import CorrectDialog from '../src/modules/location/CorrectDialog.vue'
import PlaceForm from '../src/modules/location/PlaceForm.vue'
import { button, click, clickInDialog, dialogButtons, dialogField, dialogText, mountApp, typeInto } from './mount'

type PlacesState = components['schemas']['PlacesState']
type SurveyOut = components['schemas']['SurveyOut']

const SURVEYS = 'GET /api/v1/surveys'
const DAY = 86400 * 1000

function place(changes: Partial<SurveyOut>): SurveyOut {
  return {
    id: 'a1b2c3d4-si',
    description: null,
    lat: null,
    lon: null,
    status: 'used',
    source: 'ui',
    created_at: '2026-10-01T12:00:00+00:00',
    updated_at: '2026-10-01T12:00:00+00:00',
    headings: [],
    timezone: null,
    keep_pictures: false,
    stored_lat: null,
    stored_lon: null,
    first_used: null,
    last_used: null,
    open_count: 0,
    deployment_count: 0,
    imported: false,
    pictures: 0,
    areas: [],
    map: PLACE_MAP_NONE,
    map_start: null,
    ...changes,
  }
}

const IN_USE = place({
  id: 'a1b2c3d4-si',
  description: 'Front of the school',
  lat: 45.52252,
  lon: -122.6912,
  stored_lat: 45.5,
  stored_lon: -122.7,
  status: 'in_use',
  first_used: Date.now() - 3 * DAY,
  open_count: 2,
  deployment_count: 2,
})
const PLANNED = place({
  id: '0f0e0d0c-si',
  description: 'Corner by the park',
  lat: 45.0,
  lon: -122.0,
  stored_lat: 45.0,
  stored_lon: -122.0,
  status: 'planned',
})
const USED = place({
  id: 'c0ffee01-si',
  lat: 45.0,
  lon: -122.0,
  stored_lat: 45.0,
  stored_lon: -122.0,
  status: 'used',
  source: 'imported_backup',
  imported: true,
  first_used: Date.now() - 40 * DAY,
  last_used: Date.now() - 5 * DAY,
  deployment_count: 3,
})

const PLACES: PlacesState = {
  in_use: IN_USE.id,
  sensors: [
    { sensor_type: 'cameras', sensor_name: 'picam_h265', heading_deg: 0 },
    { sensor_type: 'radars', sensor_name: 'TM_RADAR_SERIAL_PORT_00', heading_deg: null },
  ],
  sharing: { kind: 'none', target: null, size: null },
  surveys: [IN_USE, PLANNED, USED],
  unassigned: null,
  reconcile: 'done',
  nodered: true,
  map: { style_url: 'https://tiles.example.invalid/style' },
  public_map: PUBLIC_MAP_OFF,
  clock_timezone: null,
}

// A deployment of the used place, as GET /surveys/{id}/deployments lists it
const DEPLOYMENT = {
  id: '1790000000000-0a1b2c3d-d',
  started: 1790000000000,
  ended: 1790500000000,
  lat: 45.0,
  lon: -122.0,
  heading_deg: 45,
  sensor_type: 'cameras',
  sensor_name: 'picam_h265',
  location_precision: 1,
}

// The title (a button) of the place's panel, found by the text it starts with
function panel(wrapper: VueWrapper, title: string) {
  const found = wrapper.findAll('.v-expansion-panel-title').filter((t) => t.text().trim().startsWith(title))
  expect(found.length, `one panel titled "${title}…"`).toBe(1)
  return found[0]
}

// Open a place's panel and wait for what it asks the API
async function expand(wrapper: VueWrapper, title: string) {
  await panel(wrapper, title).trigger('click')
  await flushPromises()
}

function menu(wrapper: VueWrapper) {
  return wrapper.findAll('.v-navigation-drawer .v-list-item-title').map((t) => t.text().trim())
}

describe('the Location page', () => {
  beforeEach(() => document.body.replaceChildren())

  it('is in the menu for admins only and sends a viewer home', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const admin = await mountApp('/location')
    expect(menu(admin.wrapper)).toContain('Location')
    expect(admin.router.currentRoute.value.path).toBe('/location')
    admin.wrapper.unmount()

    const api = signedIn(VIEWER)
    const viewer = await mountApp('/location')
    expect(viewer.router.currentRoute.value.path).toBe('/')
    expect(menu(viewer.wrapper)).not.toContain('Location')
    expect(api.sent.some((r) => r.path === '/api/v1/surveys')).toBe(false)
  })

  it('shows the place in use with its stored and exact coordinates and the headings', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.find('h1').text()).toBe('Location')
    const card = wrapper.find('.v-card')
    expect(card.find('h2').text()).toBe('Front of the school')
    const text = card.text()
    expect(text).toContain('In use')
    expect(text).toContain('a1b2c3d4-si')
    expect(text).toContain('Stored in the database')
    expect(text).toContain('45.50, -122.70')
    expect(text).toContain('Exact location')
    expect(text).toContain('45.52252, -122.69120')
    expect(text).toContain('Not sharing')
    expect(text).toContain('Facing, picam_h265')
    expect(text).toContain('N (0°)')
    expect(text).toContain('Facing, TM_RADAR_SERIAL_PORT_00')
    expect(text).toContain('Not set')
    expect(text).not.toMatch(/bearing/i)
  })

  it.each([
    ['none', 'Not sharing'],
    ['no_location', 'Data, with no location'],
    ['approximate', 'Data, with an approximate location'],
    ['exact', 'Data and the exact location'],
  ] as [PlacesState['sharing']['kind'], string][])('says what is shared in the summary: %s', async (kind, words) => {
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, sharing: { kind, target: 'maintainer', size: kind === 'approximate' ? 8 : null } } })
    const { wrapper } = await mountApp('/location')
    const line = wrapper.find('.v-card').findAll('.text-body-2').find((d) => d.text() === 'Sharing')
    expect(line?.element.nextElementSibling?.textContent?.trim()).toBe(words)
    wrapper.unmount()
  })

  it('says By file in the summary', async () => {
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, sharing: { kind: 'file', target: 'file', size: null } } })
    const { wrapper } = await mountApp('/location')
    const line = wrapper.find('.v-card').findAll('.text-body-2').find((d) => d.text() === 'Sharing')
    expect(line?.element.nextElementSibling?.textContent?.trim()).toBe('By file')
    wrapper.unmount()
  })

  describe('Exact locations', () => {
    afterEach(() => vi.restoreAllMocks())
    const EXPORT = 'GET /api/v1/surveys/export'
    const CSV = 'id,lat,lon\na1b2c3d4-si,45.52252,-122.69120\n'
    const csvFile = () =>
      new Response(CSV, {
        status: 200,
        headers: {
          'Content-Type': 'text/csv; charset=utf-8',
          'Content-Disposition': 'attachment; filename="traffic-monitor-places.csv"',
        },
      })

    it('sits below Places and says what the file is', async () => {
      signedIn(ADMIN, { [SURVEYS]: PLACES })
      const { wrapper } = await mountApp('/location')
      const headings = wrapper.findAll('section > h2').map((h) => h.text())
      expect(headings).toEqual(['Places', 'Exact locations'])
      const note = wrapper.findAll('section > h2')[1].element.nextElementSibling as HTMLElement
      expect(note.textContent?.replace(/\s+/g, ' ').trim()).toBe(
        "The database stores each place's location rounded to about 1 km (0.6 mi). To keep a location out of the data, " +
          'enter none for the place, or choose No location when you download a copy. ' +
          "You can save each place's exact location as a list here. To download the database with the exact locations in it, " +
          'go to Sharing.',
      )
      expect(button(wrapper, 'Export exact locations')).toBeDefined()
    })

    it('asks first, and fetches nothing until the admin confirms', async () => {
      const api = signedIn(ADMIN, { [SURVEYS]: PLACES, [EXPORT]: csvFile })
      const save = vi.spyOn(download, 'saveBlob').mockImplementation(() => {})
      const { wrapper } = await mountApp('/location')
      await click(wrapper, 'Export exact locations')
      expect(dialogText()).toContain(
        'This file says exactly where the device has been. Anyone you give it to can match it to the database by place id.',
      )
      expect(api.sent.some((r) => r.path === '/api/v1/surveys/export')).toBe(false)
      expect(save).not.toHaveBeenCalled()

      await clickInDialog('Export')
      expect(api.sent.filter((r) => r.path === '/api/v1/surveys/export')).toHaveLength(1)
      expect(save).toHaveBeenCalledTimes(1)
      const [blob, name] = save.mock.calls[0]
      expect(name).toBe('traffic-monitor-places.csv')
      expect(await (blob as Blob).text()).toBe(CSV)
    })

    it('fetches nothing when the admin cancels', async () => {
      const api = signedIn(ADMIN, { [SURVEYS]: PLACES, [EXPORT]: csvFile })
      const save = vi.spyOn(download, 'saveBlob').mockImplementation(() => {})
      const { wrapper } = await mountApp('/location')
      await click(wrapper, 'Export exact locations')
      await clickInDialog('Cancel')
      expect(api.sent.some((r) => r.path === '/api/v1/surveys/export')).toBe(false)
      expect(save).not.toHaveBeenCalled()
    })

    it("shows the API's message and saves nothing when the export fails", async () => {
      signedIn(ADMIN, {
        [SURVEYS]: PLACES,
        [EXPORT]: apiError(500, 'error', 'The places could not be read.'),
      })
      const save = vi.spyOn(download, 'saveBlob').mockImplementation(() => {})
      const { wrapper } = await mountApp('/location')
      await click(wrapper, 'Export exact locations')
      await clickInDialog('Export')
      expect(wrapper.text()).toContain('The places could not be read.')
      expect(save).not.toHaveBeenCalled()
    })

    it('has no database download', async () => {
      // A unit with no located place: neither the button nor the line that explained its being off is left
      const unlocated = place({ id: 'bbbbbbbb-si', status: 'used', lat: null, lon: null })
      signedIn(ADMIN, { [SURVEYS]: { ...PLACES, in_use: null, surveys: [PLANNED, unlocated] } })
      const { wrapper } = await mountApp('/location')
      expect(wrapper.findAll('button').filter((b) => b.text().includes('Download the database'))).toHaveLength(0)
      expect(wrapper.text()).not.toContain('No place this device has been at has an exact location yet.')
      expect(button(wrapper, 'Export exact locations')).toBeDefined()
    })

    it('points to the Sharing page for the database', async () => {
      signedIn(ADMIN, { [SURVEYS]: PLACES })
      const { wrapper } = await mountApp('/location')
      const exact = wrapper.findAll('section > h2')[1].element.nextElementSibling as HTMLElement
      expect(exact.querySelector('a')?.getAttribute('href')).toBe('/sharing')
      expect(exact.querySelector('a')?.textContent).toBe('Sharing')
      expect(wrapper.text()).not.toContain('Include each place')
    })

      it('keeps Export exact locations as it was', async () => {
        const api = signedIn(ADMIN, { [SURVEYS]: PLACES, [EXPORT]: csvFile })
        const save = vi.spyOn(download, 'saveBlob').mockImplementation(() => {})
        const { wrapper } = await mountApp('/location')
        await click(wrapper, 'Export exact locations')
        expect(dialogText()).toContain('Export the exact locations?')
        await clickInDialog('Export')
        expect(api.sent.filter((r) => r.path === '/api/v1/surveys/export')).toHaveLength(1)
        expect(save).toHaveBeenCalledTimes(1)
        expect(api.sent.some((r) => r.path === '/api/v1/surveys/database-copy')).toBe(false)
      })
  })

  it('lists the places in use, planned, then used, and marks the imported one', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    const titles = wrapper.findAll('.v-expansion-panel-title').map((t) => t.text())
    expect(titles).toHaveLength(3)
    expect(titles[0]).toContain('Front of the school')
    expect(titles[0]).toContain('In use')
    expect(titles[0]).toContain('45.50, -122.70')
    expect(titles[1]).toContain('Corner by the park')
    expect(titles[1]).toContain('Planned')
    expect(titles[1]).toContain('45.00, -122.00')
    expect(titles[2]).toContain('No description')
    expect(titles[2]).toContain('c0ffee01-si')
    expect(titles[2]).toContain('Used')
    expect(button(wrapper, 'Add a place').exists()).toBe(true)
    expect(button(wrapper, 'Import places').exists()).toBe(true)

    await expand(wrapper, 'No description')
    expect(wrapper.text()).toContain('Imported from your previous settings')
  })

  it('loads the events when a place is expanded', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 120, first_event: 1790000000, last_event: 1790500000 },
      'GET /api/v1/surveys/c0ffee01-si/deployments': {
        deployments: [
          {
            id: '1790000000000-0a1b2c3d-d',
            started: 1790000000000,
            ended: 1790500000000,
            lat: 45.0,
            lon: -122.0,
            heading_deg: 45,
            sensor_type: 'cameras',
            sensor_name: 'picam_h265',
            location_precision: 1,
          },
        ],
      },
    })
    const { wrapper } = await mountApp('/location')
    expect(api.sent.some((r) => r.path.endsWith('/events'))).toBe(false) // nothing until a panel opens
    await expand(wrapper, 'No description')
    expect(wrapper.text()).toContain('120 events from')
    expect(wrapper.text()).toContain('picam_h265')
    expect(wrapper.text()).toContain('Deployments (1)')
    expect(wrapper.text()).toContain('Facing NE')
    expect(button(wrapper, 'Re-deploy here').exists()).toBe(true)
    expect(button(wrapper, 'Correct location').exists()).toBe(true)
    expect(wrapper.findAll('button').some((b) => b.text().trim() === 'Edit')).toBe(false) // a used place is corrected
  })

  it('asks before deleting and sends DELETE', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      'DELETE /api/v1/surveys/c0ffee01-si': json(204, null),
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Delete')
    expect(dialogText()).toContain('exact location')
    expect(api.sent.some((r) => r.method === 'DELETE')).toBe(false)
    await clickInDialog('Delete')
    expect(api.sent.filter((r) => r.method === 'DELETE').map((r) => r.path)).toEqual(['/api/v1/surveys/c0ffee01-si'])
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2) // reloaded
  })

  describe('the delete confirmation names the pictures that go with the place', () => {
    const USED_TEXT =
      'Its exact location is deleted with it. The database keeps the rounded location stored with each of its records.'
    const PLANNED_TEXT = "It's removed from the list of places."
    const UNDONE = "This can't be undone."
    const ONE = 'Its reference picture is deleted from the device with it.'
    const THREE = 'Its 3 reference pictures are deleted from the device with it.'

    async function confirmation(kind: 'used' | 'planned', pictures: number) {
      const used = kind === 'used'
      const places = {
        ...PLACES,
        surveys: [IN_USE, used ? PLANNED : { ...PLANNED, pictures }, used ? { ...USED, pictures } : USED],
      }
      signedIn(ADMIN, {
        [SURVEYS]: places,
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, used ? 'No description' : 'Corner by the park')
      await click(wrapper, 'Delete')
      return dialogText().replace(/\s+/g, ' ')
    }

    it.each([
      ['used', 1, `${USED_TEXT} ${ONE} ${UNDONE}`],
      ['used', 3, `${USED_TEXT} ${THREE} ${UNDONE}`],
      ['used', 0, `${USED_TEXT} ${UNDONE}`],
      ['planned', 1, `${PLANNED_TEXT} ${ONE} ${UNDONE}`],
      ['planned', 3, `${PLANNED_TEXT} ${THREE} ${UNDONE}`],
      ['planned', 0, `${PLANNED_TEXT} ${UNDONE}`],
    ] as const)('a %s place with %d stored pictures', async (kind, pictures, expected) => {
      expect(await confirmation(kind, pictures)).toContain(expected)
    })
  })

  it('has no precision setting', async () => {
    const api = signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.findAll('h2').map((h) => h.text())).not.toContain('Precision')
    expect(wrapper.text()).not.toContain('Change the precision')
    expect(wrapper.text()).not.toContain('About 10 km')
    expect(wrapper.text()).not.toContain('tick Include')
    expect(api.sent.some((r) => r.path.endsWith('/precision'))).toBe(false)
    const card = wrapper.find('.v-card').element
    expect(card.nextElementSibling?.tagName).toBe('SECTION') // nothing else between the card and the places
  })

  it('says what the database stores', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    const sentences =
      "The database stores each place's location rounded to about 1 km (0.6 mi). To keep a location out of the data, " +
      'enter none for the place, or choose No location when you download a copy.'
    expect(wrapper.text().replace(/\s+/g, ' ')).toContain(sentences)
  })

  it('shows the stored location to two places', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    const card = wrapper.find('.v-card').text()
    expect(card).toContain('Stored in the database')
    expect(card).toContain('45.50, -122.70') // stored at 45.5, -122.7
    expect(card).not.toContain('45.5, -122.7')
  })

  it('says when Node-RED has not answered', async () => {
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, reconcile: 'waiting_nodered' } })
    const { wrapper } = await mountApp('/location')
    const alert = wrapper.get('.v-main .v-alert')
    expect(alert.text()).toBe(
      "Node-RED hasn't answered yet, so past places may be missing. The page checks again when you reload it.",
    )
    expect(alert.find('a').exists()).toBe(false)
  })

  it("links the Status page, which says what's wrong, when config.yml can't be read", async () => {
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, reconcile: 'config_unreadable' } })
    const { wrapper } = await mountApp('/location')
    const alert = wrapper.get('.v-main .v-alert')
    expect(alert.text()).toBe(
      "Node-RED's config.yml couldn't be read, so the place in use may be missing. The Location check on the Status " +
        "page says what's wrong with the file.",
    )
    expect(alert.findAll('a').map((a) => [a.text(), a.attributes('href')])).toEqual([['Status page', '/status']])
  })

  it('says the unit records against one place when there is only the default place, with no location', async () => {
    const only = place({ id: 'a1b2c3d4-si', description: 'First location', status: 'in_use', source: 'default' })
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, surveys: [only] } })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.text()).toContain(
      'This unit records against one place. Add a location only if you plan to move the unit or share data.',
    )
  })

  it('lists the deployments from before any place was recorded', async () => {
    const unassigned = { deployment_count: 4, first_start: Date.now() - 90 * DAY, last_end: Date.now() - 60 * DAY }
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, unassigned } })
    const { wrapper } = await mountApp('/location')
    const titles = wrapper.findAll('.v-expansion-panel-title').map((t) => t.text())
    expect(titles.at(-1)).toContain('4 deployments') // after the places
    await expand(wrapper, 'Before any place was recorded')
    expect(wrapper.text()).toContain('recorded before the unit had a place')
    expect(wrapper.text()).toContain('60 days ago')
  })

  it('the time zones are asked for once', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: { ...PLACES, clock_timezone: 'America/New_York' },
      'GET /api/v1/time/timezones': ['America/New_York', 'Asia/Tokyo', 'Europe/Berlin'],
      'POST /api/v1/surveys': json(201, PLANNED),
    })
    const { wrapper } = await mountApp('/location')
    await click(wrapper, 'Add a place')
    await clickInDialog('Save') // the places load again after a save
    await click(wrapper, 'Add a place')
    const asked = () => api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/time/timezones')
    expect(asked()).toHaveLength(1)
    expect(dialogText()).toContain("America/New_York, the same as the unit's clock")
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
  })

  it("a list of time zones that can't be loaded leaves the form working", async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: { ...PLACES, clock_timezone: null },
      'GET /api/v1/time/timezones': apiError(500, 'internal', 'The list is unavailable.'),
      'POST /api/v1/surveys': json(201, PLANNED),
    })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.text()).toContain('Front of the school') // the page itself loaded
    await click(wrapper, 'Add a place')
    expect(dialogText()).toContain('The list is unavailable.') // no clock time zone: the list shows at once, disabled
    await clickInDialog('Save')
    expect(api.sent.filter((r) => r.method === 'POST')).toHaveLength(1)
  })

  it('opens the form from Add a place and reloads the list after saving', async () => {
    const api = signedIn(ADMIN, { [SURVEYS]: PLACES, 'POST /api/v1/surveys': json(201, PLANNED) })
    const { wrapper } = await mountApp('/location')
    expect(dialogText()).toBe('')
    await click(wrapper, 'Add a place')
    expect(dialogText()).toContain('Add a place')
    await typeInto(dialogField('Description'), 'Corner by the park')
    await clickInDialog('Save')
    expect(api.sent.filter((r) => r.method === 'POST').map((r) => r.path)).toEqual(['/api/v1/surveys'])
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2) // reloaded
  })

  it('the dialogs get the map sources and the place in use as the centre', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    const form = wrapper.findComponent(PlaceForm)
    expect(form.props('map')).toEqual(PLACES.map)
    expect(form.props('centre')).toEqual({ lat: 45.52252, lon: -122.6912 })

    await expand(wrapper, 'No description')
    await click(wrapper, 'Correct location')
    const correct = wrapper.findComponent(CorrectDialog)
    expect(correct.props('map')).toEqual(PLACES.map)
    expect(correct.props('centre')).toEqual({ lat: 45.52252, lon: -122.6912 })
  })

  it('has no centre when the place in use has no point', async () => {
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, surveys: [{ ...IN_USE, lat: null, lon: null }, PLANNED, USED] } })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.findComponent(PlaceForm).props('centre')).toBeNull()
  })

  it("opens the form from Edit with the planned place's values", async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/0f0e0d0c-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/0f0e0d0c-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'Corner by the park')
    await click(wrapper, 'Edit')
    expect(dialogField('Description').value).toBe('Corner by the park')
    expect(dialogField('Coordinates').value).toBe('45.00000, -122.00000')
  })

  it('opens the review from Re-deploy here on a used place', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Re-deploy here')
    expect(dialogText()).toContain('c0ffee01-si')
    expect(dialogText()).toContain('New deployment starts')
    expect(dialogText()).toContain('Counts from now on attach to the new deployment.')
  })

  it('offers Mounting on the place in use, which opens the Mounting page', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/a1b2c3d4-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'Front of the school')
    const buttons = wrapper
      .findAll('.v-expansion-panel-text a, .v-expansion-panel-text button')
      .map((b) => b.text().trim())
    expect(buttons).not.toContain('Deploy here')
    expect(buttons).not.toContain('Modify deployment')
    const mounting = wrapper.findAll('.v-expansion-panel-text a').filter((a) => a.text().trim() === 'Mounting')
    expect(mounting.map((a) => a.attributes('href'))).toEqual(['/location/mounting'])
  })

  it('offers Correct heading on a running deployment whose sensor the Mounting page does not list', async () => {
    const running = (id: string, type: string, name: string) => ({
      ...DEPLOYMENT,
      id,
      ended: null,
      sensor_type: type,
      sensor_name: name,
    })
    const camera = { sensor_type: 'cameras', sensor_name: 'picam_h265', heading_deg: 0, previous: null }
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/a1b2c3d4-si/mounting': { sensors: [camera], mounts: [], nodered: true },
      'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/a1b2c3d4-si/deployments': {
        deployments: [running('cam', 'cameras', 'picam_h265'), running('radar', 'radars', 'TM_RADAR_SERIAL_PORT_00')],
      },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'Front of the school')
    const actions = (id: string) =>
      wrapper
        .find(`[data-deployment="${id}"]`)
        .findAll('a, button')
        .map((b) => b.text().trim())
    expect(actions('cam')).toEqual(['Mounting'])
    expect(actions('radar')).toEqual(['Correct heading'])
  })

  it('keeps the warning about last time until the newest answer about the mounting says otherwise', async () => {
    const WAITING = 'This place has mounting values from the last time the unit was here.'
    const previous = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch', mount: 'pole' }
    const mountingWith = (last: object | null) => ({
      sensors: [{ sensor_type: 'cameras', sensor_name: 'picam_h265', heading_deg: 0, previous: last }],
      mounts: [],
      nodered: true,
    })
    const held: ((response: Response) => void)[] = []
    let gets = 0
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/a1b2c3d4-si/mounting': () => {
        gets += 1
        if (gets === 1) return json(200, mountingWith(previous))
        return new Promise<Response>((resolve) => held.push(resolve))
      },
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      'DELETE /api/v1/surveys/c0ffee01-si': json(204, null),
    })
    const { wrapper } = await mountApp('/location')
    expect(wrapper.text()).toContain(WAITING)

    // Two loads of the page, each a delete that loads it again; the first answers last
    await expand(wrapper, 'No description')
    for (const load of [2, 3]) {
      await click(wrapper, 'Delete')
      await clickInDialog('Delete')
      expect(gets).toBe(load)
      expect(wrapper.text()).toContain(WAITING) // kept until the new answer arrives
    }
    held[1](json(200, mountingWith(null)))
    await flushPromises()
    expect(wrapper.text()).not.toContain(WAITING)
    held[0](json(200, mountingWith(previous)))
    await flushPromises()
    expect(wrapper.text()).not.toContain(WAITING) // an older answer, arriving late, is dropped
  })

  it('offers Deploy here on a planned place', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/0f0e0d0c-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/0f0e0d0c-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'Corner by the park')
    await click(wrapper, 'Deploy here')
    expect(document.querySelector('.v-overlay-container .v-dialog')?.getAttribute('aria-label')).toBe('Deploy here')
    expect(dialogButtons('Deploy')).toHaveLength(1)
  })

  it('keeps the import dialog open on a click beside it, so its result is seen', async () => {
    signedIn(ADMIN, { [SURVEYS]: PLACES })
    const { wrapper } = await mountApp('/location')
    await click(wrapper, 'Import places')
    const dialog = wrapper
      .findAllComponents({ name: 'VDialog' })
      .find((found) => found.vm.$attrs['aria-label'] === 'Import places')
    expect(dialog?.props('persistent')).toBe(true)
  })

  it('loads the places again when a deploy is refused because config.yml changed', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      'POST /api/v1/surveys/c0ffee01-si/deploy': apiError(
        409,
        'config_changed',
        'config.yml changed since it was read. Reload the page and try again.',
      ),
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Re-deploy here')
    await clickInDialog('Re-deploy')
    expect(dialogText()).toContain('config.yml changed since it was read.')
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
  })

  it('keeps the review in the dialog while it closes', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Re-deploy here')
    await clickInDialog('Cancel')
    // The dialog fades out; until it's gone it still shows the review, not an empty box
    expect(dialogText()).toContain('c0ffee01-si')
  })

  it('loads the places and the open panel again after a deploy', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      'POST /api/v1/surveys/c0ffee01-si/deploy': {
        deployed_at: 1762000000000,
        reloaded: false,
        deployments: [],
        previous: [],
      },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Re-deploy here')
    await clickInDialog('Re-deploy')
    expect(dialogText()).toContain("Don't deploy again.")
    const gets = (path: string) => api.sent.filter((r) => r.method === 'GET' && r.path === path)
    expect(gets('/api/v1/surveys')).toHaveLength(2)
    expect(gets('/api/v1/surveys/c0ffee01-si/deployments')).toHaveLength(2)
  })

  it("opens the location correction from Correct location, starting at the place's point", async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Correct location')
    expect(dialogText()).toContain('Use this only if the location was entered wrong.')
    expect(dialogField('Coordinates').value).toBe('45.00000, -122.00000')
  })

  it('offers no Correct location for a used place with no point', async () => {
    const pointless = place({ id: 'c0ffee01-si', status: 'used', deployment_count: 1 })
    signedIn(ADMIN, {
      [SURVEYS]: { ...PLACES, surveys: [IN_USE, pointless] },
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    expect(button(wrapper, 'Re-deploy here').exists()).toBe(true)
    expect(wrapper.findAll('button').some((b) => b.text().trim() === 'Correct location')).toBe(false)
  })

  describe("a place's time zone", () => {
    const CLOCK = 'America/New_York'
    const LIST = [CLOCK, 'Asia/Tokyo', 'Europe/Berlin']
    const SET_TIME_ZONE = 'PUT /api/v1/surveys/c0ffee01-si/timezone'
    const NO_DETAILS = {
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
      'GET /api/v1/surveys/0f0e0d0c-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/0f0e0d0c-si/deployments': { deployments: [] },
      'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
      'GET /api/v1/surveys/a1b2c3d4-si/deployments': { deployments: [] },
    }
    const names = (wrapper: VueWrapper) => wrapper.findAll('button').map((b) => b.text().trim())

    it('a used place has a Time zone button, after Correct location', async () => {
      signedIn(ADMIN, { [SURVEYS]: { ...PLACES, clock_timezone: CLOCK }, ...NO_DETAILS })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      const buttons = names(wrapper)
      expect(buttons).toContain('Time zone')
      expect(buttons.indexOf('Time zone')).toBeGreaterThan(buttons.indexOf('Correct location'))
      expect(buttons.indexOf('Time zone')).toBeLessThan(buttons.indexOf('Delete'))
    })

    it('the place in use has one too', async () => {
      signedIn(ADMIN, { [SURVEYS]: { ...PLACES, clock_timezone: CLOCK }, ...NO_DETAILS })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(names(wrapper)).toContain('Time zone')
    })

    it('a planned place has none', async () => {
      signedIn(ADMIN, { [SURVEYS]: { ...PLACES, clock_timezone: CLOCK }, ...NO_DETAILS })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Corner by the park')
      expect(names(wrapper)).toContain('Edit')
      expect(names(wrapper)).not.toContain('Time zone')
    })

    it("opens the dialog at the place's time zone, with the clock's passed to the panel", async () => {
      const tokyo = { ...USED, timezone: 'Asia/Tokyo' }
      signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, surveys: [IN_USE, PLANNED, tokyo], clock_timezone: CLOCK },
        'GET /api/v1/time/timezones': LIST,
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      await click(wrapper, 'Time zone')
      expect(dialogText()).toContain("Changing it corrects this place's stored deployments.")
      expect(dialogText()).toContain('This place is in a different time zone')
    })

    it('saving the time zone loads the places again', async () => {
      const api = signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, clock_timezone: CLOCK },
        'GET /api/v1/time/timezones': LIST,
        [SET_TIME_ZONE]: { ...USED, timezone: CLOCK },
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      await click(wrapper, 'Time zone')
      await clickInDialog('Save')
      expect(api.sent.filter((r) => r.method === 'PUT').map((r) => [r.path, r.body])).toEqual([
        ['/api/v1/surveys/c0ffee01-si/timezone', { timezone: CLOCK }],
      ])
      const gets = (path: string) => api.sent.filter((r) => r.method === 'GET' && r.path === path)
      expect(gets('/api/v1/surveys')).toHaveLength(2)
    })

    it('an empty clock time zone reaches every control as unknown', async () => {
      const tokyo = { ...IN_USE, timezone: 'Asia/Tokyo' }
      const tokyoUsed = { ...USED, timezone: 'Asia/Tokyo' }
      signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, surveys: [tokyo, PLANNED, tokyoUsed], clock_timezone: '' },
        'GET /api/v1/time/timezones': LIST,
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      // The panel: no sentence about a clock that says nothing
      await expand(wrapper, 'Front of the school')
      expect(wrapper.text()).not.toContain("The unit's clock is set to")
      // The form: no line, no box, the list at once
      await click(wrapper, 'Add a place')
      expect(dialogText()).not.toContain("the same as the unit's clock")
      expect(document.querySelector('.v-overlay-container .v-dialog input[type="checkbox"]')).toBeNull()
      expect(dialogText()).toContain('Time zone')
    })

    it('an empty clock time zone is unknown in the time zone dialog', async () => {
      signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, clock_timezone: '' },
        'GET /api/v1/time/timezones': LIST,
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      await click(wrapper, 'Time zone')
      expect(dialogText()).not.toContain("the same as the unit's clock")
      expect(document.querySelector('.v-overlay-container .v-dialog input[type="checkbox"]')).toBeNull()
    })

    it('a refused save as out of date loads the places again, and the dialog stays open', async () => {
      const api = signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, clock_timezone: CLOCK },
        'GET /api/v1/time/timezones': LIST,
        [SET_TIME_ZONE]: apiError(409, 'not_found', 'This place changed. Reload the page and try again.'),
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      await click(wrapper, 'Time zone')
      await clickInDialog('Save')
      expect(dialogText()).toContain('This place changed.')
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
    })

    it("tells the place in use when the clock's time zone differs, and links to Date and time", async () => {
      const tokyo = { ...IN_USE, timezone: 'Asia/Tokyo' }
      signedIn(ADMIN, {
        [SURVEYS]: { ...PLACES, surveys: [tokyo, PLANNED, USED], clock_timezone: CLOCK },
        ...NO_DETAILS,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(wrapper.text()).toContain("The unit's clock is set to America/New_York. Change it on Date and time.")
      expect(wrapper.find('a[href="/time"]').exists()).toBe(true)
    })
  })

  it('opens the heading correction from Correct heading on a deployment', async () => {
    signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 1, first_event: 1790000000, last_event: 1790000000 },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [DEPLOYMENT] },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Correct heading')
    expect(dialogText()).toContain('Use this only if the heading was entered wrong.')
    expect(dialogText()).toContain('picam_h265')
    expect(document.querySelector('.v-overlay-container .v-dialog')?.getAttribute('aria-label')).toBe('Correct heading')
  })

  it('loads the places and the open panel again after a correction', async () => {
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 1, first_event: 1790000000, last_event: 1790000000 },
      'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [DEPLOYMENT] },
      'POST /api/v1/surveys/c0ffee01-si/deployments/1790000000000-0a1b2c3d-d/heading': { ...DEPLOYMENT, heading_deg: 135 },
    })
    const { wrapper } = await mountApp('/location')
    await expand(wrapper, 'No description')
    await click(wrapper, 'Correct heading')
    await wrapper.findAllComponents({ name: 'VSelect' }).at(-1)!.setValue(135)
    await flushPromises()
    await clickInDialog('Correct')
    const gets = (path: string) => api.sent.filter((r) => r.method === 'GET' && r.path === path)
    expect(gets('/api/v1/surveys')).toHaveLength(2)
    expect(gets('/api/v1/surveys/c0ffee01-si/deployments')).toHaveLength(2)
  })

  it('opens the import from Import places and loads the places again after an import', async () => {
    const preview = { rows: [{ line: 2, description: 'Bus stop on the hill', lat: null, lon: null, headings: [] }] }
    const api = signedIn(ADMIN, {
      [SURVEYS]: PLACES,
      'POST /api/v1/surveys/import': async (request: Request) => {
        const body = (await request.clone().json()) as { dry_run: boolean }
        return json(200, { ...preview, errors: [], created: body.dry_run ? [] : ['0f0e0d0c-si'] })
      },
    })
    const { wrapper } = await mountApp('/location')
    await click(wrapper, 'Import places')
    expect(document.querySelector('.v-overlay-container .v-dialog')?.getAttribute('aria-label')).toBe('Import places')
    await typeInto(dialogField('Places as CSV'), 'description,lat,lon\nBus stop on the hill,,\n')
    await clickInDialog('Preview')
    await clickInDialog('Import')
    expect(dialogText()).toContain('Added 1 place')
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
  })

  describe('Reference pictures', () => {
    const PICTURES = 'GET /api/v1/pictures'
    const TAKE = 'POST /api/v1/cameras/picam_h265/reference'
    const KEEP = 'POST /api/v1/cameras/picam_h265/reference/made-up-ticket/keep'
    const withPictures = (surveys: SurveyOut[]): PlacesState => ({ ...PLACES, surveys })
    const used = (count: number) => ({ ...USED, pictures: count })
    const inUse = (count: number) => ({ ...IN_USE, pictures: count })

    // Answers GET /pictures for any place with the pictures in `byPlace`, and remembers each query
    function listing(byPlace: Record<string, ReturnType<typeof pictureOut>[]>, waiting: Record<string, ReturnType<typeof waitingOut>[]> = {}) {
      const queries: string[] = []
      const answer = (request: Request) => {
        const url = new URL(request.url)
        queries.push(url.search)
        const list = byPlace[url.searchParams.get('survey_id') ?? ''] ?? []
        return json(200, { pictures: list, stored: list.length, stored_bytes: 0, limit: 200, waiting: waiting[url.searchParams.get('survey_id') ?? ''] ?? [] })
      }
      return { answer, queries }
    }

    it("says how many pictures the device stores, above the places", async () => {
      signedIn(ADMIN, { [SURVEYS]: withPictures([inUse(2), PLANNED, used(3)]) })
      const { wrapper } = await mountApp('/location')
      const line = wrapper.findAll('p').find((p) => p.text() === 'The device stores 5 reference pictures.')
      expect(line).toBeDefined()
      const list = wrapper.find('.v-expansion-panels')
      expect(line!.element.compareDocumentPosition(list.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    })

    it('says "picture" for one, and says nothing for none', async () => {
      signedIn(ADMIN, { [SURVEYS]: withPictures([inUse(1), PLANNED, USED]) })
      const one = await mountApp('/location')
      expect(one.wrapper.text()).toContain('The device stores 1 reference picture.')
      one.wrapper.unmount()
      signedIn(ADMIN, { [SURVEYS]: PLACES })
      const none = await mountApp('/location')
      expect(none.wrapper.text()).not.toContain('The device stores')
    })

    it("loads a place's pictures when its panel opens, not before", async () => {
      const { answer, queries } = listing({ 'c0ffee01-si': [pictureOut({ id: '00000000000000aa', survey_id: 'c0ffee01-si' })] })
      signedIn(ADMIN, {
        [SURVEYS]: withPictures([IN_USE, PLANNED, used(1)]),
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
        [PICTURES]: answer,
      })
      const { wrapper } = await mountApp('/location')
      expect(queries).toEqual([])
      await expand(wrapper, 'No description')
      expect(queries).toEqual(['?survey_id=c0ffee01-si'])
      expect(wrapper.text()).toContain('Reference pictures (1)')
      expect(wrapper.findAll('[data-picture]').map((row) => row.attributes('data-picture'))).toEqual(['00000000000000aa'])
    })

    it('says so when the place has none', async () => {
      const { answer } = listing({})
      signedIn(ADMIN, {
        [SURVEYS]: PLACES,
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
        [PICTURES]: answer,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      expect(wrapper.text()).toContain('Reference pictures (0)')
      expect(wrapper.text()).toContain('No reference picture is stored for this place.')
    })

    it("shows why a place's pictures could not be loaded, without calling the place empty", async () => {
      signedIn(ADMIN, {
        [SURVEYS]: PLACES,
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
        [PICTURES]: apiError(500, 'storage', 'The pictures could not be listed.'),
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      expect(wrapper.text()).toContain('The pictures could not be listed.')
      expect(wrapper.text()).not.toContain('No reference picture is stored for this place.')
    })

    it('offers Take a reference picture at the place in use only, for its enabled cameras', async () => {
      const { answer } = listing({})
      signedIn(ADMIN, {
        [SURVEYS]: PLACES,
        'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/a1b2c3d4-si/deployments': { deployments: [] },
        'GET /api/v1/surveys/0f0e0d0c-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/0f0e0d0c-si/deployments': { deployments: [] },
        [PICTURES]: answer,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      await expand(wrapper, 'Corner by the park')
      // The one camera sensor of PLACES; its radar is no camera
      expect(wrapper.findAll('button').filter((b) => b.text().trim() === 'Take a reference picture')).toHaveLength(1)
    })

    it("shows what waits in the place's panel after a deploy with the box ticked", async () => {
      const TICKED = 'Keep reference pictures at this place'
      const WAITING = 'A picture of picam_h265 is due about 10 minutes after the last change.'
      let deployed = false
      const after: PlacesState = {
        ...PLACES,
        in_use: USED.id,
        surveys: [{ ...IN_USE, status: 'used', open_count: 0 }, PLANNED, { ...USED, status: 'in_use', keep_pictures: true }],
      }
      const { answer } = listing({}, { [USED.id]: [waitingOut({ survey_id: USED.id, camera: 'picam_h265' })] })
      const api = signedIn(ADMIN, {
        [SURVEYS]: () => json(200, deployed ? after : PLACES),
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
        [PICTURES]: (request: Request) => (deployed ? answer(request) : json(200, { pictures: [], stored: 0, stored_bytes: 0, limit: 200, waiting: [] })),
        'POST /api/v1/surveys/c0ffee01-si/deploy': () => {
          deployed = true
          return json(200, { deployed_at: 1762000000000, reloaded: true, deployments: [], previous: [] })
        },
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'No description')
      expect(wrapper.text()).not.toContain(WAITING)
      await click(wrapper, 'Re-deploy here')
      dialogField(TICKED).click()
      await flushPromises()
      await clickInDialog('Re-deploy')
      expect(api.sent.find((r) => r.method === 'POST')?.body).toMatchObject({ keep_pictures: true })
      expect(wrapper.text()).toContain(WAITING)
    })

    it("reads the place again after a failed switch, and keeps the message on show", async () => {
      let state = withPictures([inUse(1), PLANNED, USED])
      const { answer, queries } = listing({ [IN_USE.id]: [] })
      const api = signedIn(ADMIN, {
        [SURVEYS]: () => json(200, state),
        'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/a1b2c3d4-si/deployments': { deployments: [] },
        [PICTURES]: answer,
        'PUT /api/v1/surveys/a1b2c3d4-si/pictures': apiError(409, 'not_in_use', 'This place is no longer in use.'),
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(queries).toHaveLength(1)

      state = withPictures([{ ...inUse(1), status: 'used', open_count: 0 }, PLANNED, USED])
      await click(wrapper, 'Keep pictures here')
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
      expect(queries).toHaveLength(2)
      expect(wrapper.text()).toContain('This place is no longer in use.')
    })

    it('loads the places, the count, and the open panel again after a keep or a delete', async () => {
      const first = pictureOut({ id: '00000000000000aa', survey_id: IN_USE.id, camera: 'picam_h265' })
      let state = withPictures([inUse(1), PLANNED, USED])
      const { answer, queries } = listing({ [IN_USE.id]: [first] })
      const api = signedIn(ADMIN, {
        [SURVEYS]: () => json(200, state),
        'GET /api/v1/surveys/a1b2c3d4-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/a1b2c3d4-si/deployments': { deployments: [] },
        [PICTURES]: answer,
        [`DELETE /api/v1/pictures/${first.id}`]: json(204, null),
        [TAKE]: referenceOut({ camera: 'picam_h265', survey_id: IN_USE.id }),
        [KEEP]: json(201, pictureOut({ id: '00000000000000bb', survey_id: IN_USE.id })),
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(wrapper.text()).toContain('The device stores 1 reference picture.')
      expect(queries).toHaveLength(1)

      state = withPictures([inUse(2), PLANNED, USED])
      await click(wrapper, 'Take a reference picture')
      await clickInDialog('Take the pictures')
      await clickInDialog('Keep on this device')
      const gets = (path: string) => api.sent.filter((r) => r.method === 'GET' && r.path === path)
      expect(gets('/api/v1/surveys')).toHaveLength(2)
      expect(queries).toHaveLength(2)
      expect(wrapper.text()).toContain('The device stores 2 reference pictures.')
      await clickInDialog('Close')

      state = withPictures([inUse(1), PLANNED, USED])
      await click(wrapper, 'Delete')
      await clickInDialog('Delete')
      expect(gets('/api/v1/surveys')).toHaveLength(3)
      expect(queries).toHaveLength(3)
      expect(wrapper.text()).toContain('The device stores 1 reference picture.')
    })
  })

  describe('the public map', () => {
    const SET_MAP = 'PUT /api/v1/surveys/a1b2c3d4-si/map'
    // The two used places get names, so each panel can be found by its title
    const MAP_NAMED: PlacesState = {
      ...MAP_ON,
      surveys: MAP_ON.surveys.map((one) =>
        one.id === 'c0ffee01-si'
          ? { ...one, description: 'Old gate' }
          : one.id === 'd00dfeed-si'
            ? { ...one, description: 'Side road' }
            : one,
      ),
    }
    const noDetails = Object.fromEntries(
      MAP_ON.surveys.flatMap((one) => [
        [`GET /api/v1/surveys/${one.id}/events`, { event_count: 0, first_event: null, last_event: null }],
        [`GET /api/v1/surveys/${one.id}/deployments`, { deployments: [] }],
      ]),
    )
    const names = (wrapper: VueWrapper) => wrapper.findAll('button').map((b) => b.text().trim())

    it('the Public map button shows for used places and the place in use while the map is on', async () => {
      signedIn(ADMIN, { [SURVEYS]: MAP_NAMED, ...noDetails })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(names(wrapper).filter((name) => name === 'Public map')).toHaveLength(1)
      await expand(wrapper, 'Old gate')
      await expand(wrapper, 'Side road')
      expect(names(wrapper).filter((name) => name === 'Public map')).toHaveLength(3)
      // Beside Time zone, in the same row
      const buttons = names(wrapper)
      expect(buttons.indexOf('Public map')).toBe(buttons.indexOf('Time zone') + 1)
    })

    it('never for a planned place', async () => {
      signedIn(ADMIN, { [SURVEYS]: MAP_NAMED, ...noDetails })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Corner by the park')
      expect(names(wrapper)).toContain('Edit')
      expect(names(wrapper)).not.toContain('Public map')
    })

    it('never while the map is off', async () => {
      signedIn(ADMIN, {
        [SURVEYS]: { ...MAP_NAMED, public_map: { ...MAP_NAMED.public_map, on: false } },
        ...noDetails,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      await expand(wrapper, 'Old gate')
      expect(names(wrapper)).not.toContain('Public map')
      expect(wrapper.text()).not.toContain('Public map:')
    })

    it("opens at the place's choice, and a saved choice loads the places again for the place's line", async () => {
      // The route answers without asking Node-RED, so its place has no usage facts; the page must not show that answer
      const answered = {
        ...MAP_ON.surveys[0],
        first_used: null,
        last_used: null,
        open_count: 0,
        deployment_count: 0,
        map: { display: 'area', size: 8, listed: true },
      }
      const used = { first_used: Date.now() - 3 * DAY, open_count: 1, deployment_count: 1 }
      const inUse = (changes: Partial<SurveyOut>): PlacesState => ({
        ...MAP_NAMED,
        surveys: MAP_NAMED.surveys.map((one) => (one.id === 'a1b2c3d4-si' ? { ...one, ...used, ...changes } : one)),
      })
      const before = inUse({})
      const after = inUse({ map: { display: 'area', size: 8, listed: true } })
      let reads = 0
      const api = signedIn(ADMIN, {
        [SURVEYS]: () => json(200, (reads += 1) === 1 ? before : after),
        [SET_MAP]: answered,
        ...noDetails,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      expect(wrapper.text()).toContain('Public map: an approximate location, 0.42 mi (680 m) across')
      await click(wrapper, 'Public map')
      expect(dialogText()).toContain('Public map: Front of the school')
      document.querySelector<HTMLButtonElement>('.v-overlay-container [data-size="8"]')!.click()
      await flushPromises()
      await clickInDialog('Save')
      expect(api.sent.filter((r) => r.method === 'PUT').map((r) => [r.path, r.body])).toEqual([
        ['/api/v1/surveys/a1b2c3d4-si/map', { display: 'area', size: 8 }],
      ])
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
      expect(wrapper.text()).toContain('Public map: an approximate location, 0.8 mi (1.4 km) across')
      expect(wrapper.text()).not.toContain('0.42 mi (680 m) across')
      expect(wrapper.text()).not.toContain('Not used yet.')
    })

    it('a save refused as finer than the server receives loads again, and the open dialog greys the new sizes', async () => {
      const coarser: PlacesState = { ...MAP_NAMED, public_map: { ...MAP_NAMED.public_map, limit: { display: 'area', size: 8 } } }
      let reads = 0
      const api = signedIn(ADMIN, {
        [SURVEYS]: () => json(200, (reads += 1) === 1 ? MAP_NAMED : coarser),
        [SET_MAP]: apiError(422, 'validation', "A place can't show more exactly than the server receives."),
        ...noDetails,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      await click(wrapper, 'Public map')
      const size4 = () => document.querySelector<HTMLButtonElement>('.v-overlay-container [data-size="4"]')!
      expect(size4().disabled).toBe(false)
      await clickInDialog('Save')
      expect(dialogText()).toContain("A place can't show more exactly than the server receives.")
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
      expect(size4().disabled).toBe(true)
    })

    it('a save refused as map_off closes the dialog, shows the message on the place, and loads again', async () => {
      const api = signedIn(ADMIN, {
        [SURVEYS]: MAP_NAMED,
        [SET_MAP]: apiError(409, 'map_off', 'Turn on the public map on the Sharing page first.'),
        ...noDetails,
      })
      const { wrapper } = await mountApp('/location')
      await expand(wrapper, 'Front of the school')
      await click(wrapper, 'Public map')
      await clickInDialog('Save')
      expect(document.querySelector('.v-overlay--active')).toBeNull()
      expect(wrapper.text()).toContain('Turn on the public map on the Sharing page first.')
      expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
    })
  })
})
