// The review before reference pictures go into a database download: every stored picture as a closed row, grouped by
// place; a row's two views load only when it is opened, and its tick works only once both have loaded.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import ArchivePictures from '../src/modules/sharing/ArchivePictures.vue'
import { ADMIN, apiError, pictureOut, signedIn } from './fake-api'
import { buttonsIn, dialogText, fieldIn, mountAlone } from './mount'

const PICTURES = 'GET /api/v1/pictures'
const SURVEYS = 'GET /api/v1/surveys'

const PARK = '3f9a1c2e-si'
const BARE = 'aa11bb22-si' // a place with no description
const A = '000000000000000a' // at the park, the oldest
const B = '000000000000000b' // at the park, a person
const C = '000000000000000c' // at the bare place, the newest of all
const D = '000000000000000d' // at the bare place, older

const NEWEST = pictureOut({ id: C, survey_id: BARE, taken_at: '2026-11-20T10:00:00Z', camera: 'camera_2_77aa10', reason: 'daylight' })
const OLDER = pictureOut({ id: D, survey_id: BARE, taken_at: '2026-11-10T10:00:00Z', camera: 'camera_2_77aa10', reason: 'setup' })
const PERSON_ONE = pictureOut({ id: B, survey_id: PARK, taken_at: '2026-11-19T10:00:00Z', mark: 'person', reason: 'mounting' })
const OLDEST = pictureOut({ id: A, survey_id: PARK, taken_at: '2026-11-18T10:00:00Z', reason: 'deployed' })
// As the API gives them, newest first
const STORED = [NEWEST, PERSON_ONE, OLDEST, OLDER]

const place = (id: string, description: string | null) => ({ id, description })
const SURVEYS_ANSWER = { surveys: [place(PARK, 'Corner by the park'), place(BARE, null)] }

const TITLE = 'Choose the pictures that leave the device with this download'
const INTRO =
  "Each picture shows your street and whoever was in view. Open a picture, look at both views, and tick it to include it. A picture you don't tick stays on the device and out of the download."
const STREET =
  'These pictures show the street. Whoever has them may be able to tell where the unit is, whatever location the copy carries.'
const TICK = 'Include this picture. I have looked at both views.'
const WAITING = 'You can tick this once both views have loaded.'
const VIEW_FAILED = "A view didn't load. Close this and open it again."
const TRY_AGAIN = 'Close this and try again.'

const answers = (extra: Record<string, unknown> = {}) => ({
  [PICTURES]: { pictures: STORED, stored: 4, stored_bytes: 0, limit: 200, waiting: [] },
  [SURVEYS]: SURVEYS_ANSWER,
  ...extra,
})

async function review(location: 'none' | 'approximate' | 'exact' = 'exact', extra: Record<string, unknown> = {}) {
  const api = signedIn(ADMIN, answers(extra))
  const wrapper = mountAlone(ArchivePictures, { open: true, location })
  await flushPromises()
  return { api, wrapper }
}

const dialog = () => document.querySelector('.v-overlay-container .v-dialog')
const row = (id: string) => dialog()!.querySelector<HTMLElement>(`[data-picture="${id}"]`)!
const imagesIn = (root: Element | null) => [...(root?.querySelectorAll('img') ?? [])]

async function openRow(id: string) {
  row(id).querySelector<HTMLElement>('.v-expansion-panel-title')!.click()
  await flushPromises()
}

async function loadViews(id: string) {
  for (const img of imagesIn(row(id))) img.dispatchEvent(new Event('load'))
  await flushPromises()
}

const tickOf = (id: string) => fieldIn(row(id), TICK)

async function tick(id: string) {
  await openRow(id)
  await loadViews(id)
  tickOf(id).click()
  await flushPromises()
}

const countLine = () => dialog()!.querySelector('[data-count]')?.textContent
const continueButton = () => {
  const found = buttonsIn(dialog(), 'Continue')
  expect(found).toHaveLength(1)
  return found[0]
}

describe('the review of the reference pictures a download carries', () => {
  beforeEach(() => document.body.replaceChildren())

  it('says what it is for, and shows the street line only for a copy with an approximate location or none', async () => {
    await review('exact')
    expect(dialogText()).toContain(TITLE)
    expect(dialogText()).toContain(INTRO)
    expect(dialogText()).not.toContain(STREET)
    document.body.replaceChildren()
    await review('approximate')
    expect(dialogText()).toContain(STREET)
    document.body.replaceChildren()
    await review('none')
    expect(dialogText()).toContain(STREET)
  })

  it('lists every stored picture as a closed row, grouped by place, newest place first', async () => {
    const { api } = await review()
    // The places' descriptions, or the id for a place with none, in the order of each place's newest picture
    expect([...dialog()!.querySelectorAll('[data-group]')].map((g) => g.querySelector('h3')?.textContent)).toEqual([
      BARE,
      'Corner by the park',
    ])
    // Newest first inside a group
    expect([...dialog()!.querySelectorAll('[data-picture]')].map((r) => r.getAttribute('data-picture'))).toEqual([C, D, B, A])
    expect(imagesIn(dialog())).toHaveLength(0)
    expect(api.sent.filter((r) => r.method === 'GET').map((r) => r.path).sort()).toEqual([
      '/api/v1/pictures',
      '/api/v1/surveys',
    ])
    // A row's heading: the camera, the time, why it was taken
    expect(row(C).querySelector('.v-expansion-panel-title')?.textContent).toContain('camera_2_77aa10')
    expect(row(C).querySelector('.v-expansion-panel-title')?.textContent).toContain('Taken again in daylight')
  })

  it('sorts the rows itself, whatever order the API answers in', async () => {
    await review('exact', { [PICTURES]: { pictures: [...STORED].reverse(), stored: 4, stored_bytes: 0, limit: 200, waiting: [] } })
    expect([...dialog()!.querySelectorAll('[data-picture]')].map((r) => r.getAttribute('data-picture'))).toEqual([C, D, B, A])
  })

  it("loads a row's two views when it is opened, and no other row's", async () => {
    await review()
    await openRow(B)
    expect(imagesIn(dialog()).map((img) => img.getAttribute('src'))).toEqual([
      `/api/v1/pictures/${B}/clean.jpg`,
      `/api/v1/pictures/${B}/zones.jpg`,
    ])
    expect(imagesIn(row(B))).toHaveLength(2)
    expect(imagesIn(row(A))).toHaveLength(0)
    // More than one row may be open
    await openRow(A)
    expect(imagesIn(dialog())).toHaveLength(4)
    expect(imagesIn(row(C))).toHaveLength(0)
  })

  it("keeps a row's tick off until both of its views have loaded", async () => {
    await review()
    await openRow(A)
    expect(tickOf(A).disabled).toBe(true)
    expect(dialogText()).toContain(WAITING)
    const [clean, zones] = imagesIn(row(A))
    clean.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(tickOf(A).disabled).toBe(true)
    zones.dispatchEvent(new Event('load'))
    await flushPromises()
    expect(tickOf(A).disabled).toBe(false)
    expect(dialogText()).not.toContain(WAITING)
    // Another row's views don't count for this one
    await openRow(B)
    expect(tickOf(B).disabled).toBe(true)
  })

  it("keeps a row's tick off when one of its views fails", async () => {
    await review()
    await openRow(A)
    const [clean, zones] = imagesIn(row(A))
    clean.dispatchEvent(new Event('load'))
    zones.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(row(A).textContent).toContain(VIEW_FAILED)
    expect(tickOf(A).disabled).toBe(true)
    tickOf(A).click()
    await flushPromises()
    expect(tickOf(A).checked).toBe(false)
    expect(countLine()).toBe('0 of 4 included')
    expect(continueButton().disabled).toBe(true)
  })

  it('takes a tick away when a view fails after the row was closed and opened again', async () => {
    await review()
    await tick(A)
    expect(countLine()).toBe('1 of 4 included')
    expect(continueButton().disabled).toBe(false)
    await openRow(A) // closes it
    await openRow(A) // opens it again; its views load again
    const [clean, zones] = imagesIn(row(A))
    clean.dispatchEvent(new Event('load'))
    zones.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(row(A).textContent).toContain(VIEW_FAILED)
    expect(tickOf(A).checked).toBe(false)
    expect(countLine()).toBe('0 of 4 included')
    expect(continueButton().disabled).toBe(true)
  })

  it('starts with nothing ticked, a person picture included, and marks that row with the warning icon', async () => {
    await review()
    for (const id of [A, B, C, D]) expect(row(id).querySelector('.v-expansion-panel-title')?.textContent).not.toContain('Included')
    await openRow(B)
    await loadViews(B)
    expect(tickOf(B).checked).toBe(false)
    expect(row(B).querySelector('[data-mark]')?.textContent).toContain('Frigate was tracking a person.')
    expect(row(B).querySelector('.v-expansion-panel-title [data-person]')).not.toBeNull()
    for (const id of [A, C, D]) expect(row(id).querySelector('[data-person]')).toBeNull()
  })

  it('counts the ticks, says which rows are included, and keeps Continue off at none', async () => {
    await review()
    expect(countLine()).toBe('0 of 4 included')
    expect(continueButton().disabled).toBe(true)
    await tick(A)
    expect(countLine()).toBe('1 of 4 included')
    expect(continueButton().disabled).toBe(false)
    expect(row(A).querySelector('.v-expansion-panel-title')?.textContent).toContain('Included')
    expect(row(C).querySelector('.v-expansion-panel-title')?.textContent).not.toContain('Included')
    await tick(C)
    expect(countLine()).toBe('2 of 4 included')
    tickOf(A).click() // untick
    await flushPromises()
    tickOf(C).click()
    await flushPromises()
    expect(countLine()).toBe('0 of 4 included')
    expect(continueButton().disabled).toBe(true)
  })

  it('hands back exactly the ticked ids, in the order of the list, and closes', async () => {
    const { wrapper } = await review()
    await openRow(D) // opened and looked at, but not ticked
    await loadViews(D)
    await tick(B)
    await tick(C)
    continueButton().click()
    await flushPromises()
    expect(wrapper.emitted('confirm')).toEqual([[[C, B]]])
    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
  })

  it('has no control that ticks several', async () => {
    await review()
    expect(dialog()!.querySelectorAll('input[type="checkbox"]')).toHaveLength(0)
    for (const id of [A, B, C, D]) await openRow(id)
    expect(dialog()!.querySelectorAll('input[type="checkbox"]')).toHaveLength(4)
    for (const button of dialog()!.querySelectorAll('button')) expect(button.textContent).not.toMatch(/\ball\b/i)
    expect([...dialog()!.querySelectorAll('button')].filter((b) => b.closest('.v-card-actions')).map((b) => b.textContent?.trim())).toEqual([
      'Close',
      'Continue',
    ])
  })

  it('clears every tick, and reads the list again, when it is opened again', async () => {
    const { api, wrapper } = await review()
    await tick(A)
    expect(countLine()).toBe('1 of 4 included')
    await wrapper.setProps({ open: false })
    await flushPromises()
    await wrapper.setProps({ open: true })
    await flushPromises()
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/pictures')).toHaveLength(2)
    expect(api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/surveys')).toHaveLength(2)
    expect(imagesIn(dialog())).toHaveLength(0)
    expect(countLine()).toBe('0 of 4 included')
    await openRow(A)
    expect(tickOf(A).checked).toBe(false)
    expect(tickOf(A).disabled).toBe(true) // its views load again
  })

  it('closes without handing anything back', async () => {
    const { wrapper } = await review()
    await tick(A)
    buttonsIn(dialog(), 'Close')[0].click()
    await flushPromises()
    expect(wrapper.emitted('confirm')).toBeUndefined()
    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
  })

  it("shows the API's message when the list can't be read, and nothing to tick", async () => {
    await review('exact', { [PICTURES]: apiError(500, 'storage', 'The pictures could not be read from the card.') })
    expect(dialogText()).toContain('The pictures could not be read from the card.')
    expect(dialogText()).toContain(TRY_AGAIN)
    expect(dialog()!.querySelectorAll('[data-picture]')).toHaveLength(0)
    expect(continueButton().disabled).toBe(true)
  })

  it("shows the API's message when the places can't be read", async () => {
    await review('exact', { [SURVEYS]: apiError(500, 'internal', 'The places could not be read.') })
    expect(dialogText()).toContain('The places could not be read.')
    expect(dialogText()).toContain(TRY_AGAIN)
    expect(dialog()!.querySelectorAll('[data-picture]')).toHaveLength(0)
  })

  it('does not ask for anything while it is closed', async () => {
    const api = signedIn(ADMIN, answers())
    mountAlone(ArchivePictures, { open: false, location: 'exact' })
    await flushPromises()
    expect(api.sent).toEqual([])
  })
})
