// The dialog that changes how one place shows on the public map (PUT /surveys/{id}/map): the control for a place with
// its choices open, Save and Cancel, and a question first when a listed place would change between an area and its
// street block.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import PlaceMapDialog from '../src/modules/location/PlaceMapDialog.vue'
import { apiError, fakeApi, MAP_ON, MAP_USED_NONE_ID, placeOut, type SurveyOut } from './fake-api'
import { clickInDialog, dialogButtons, dialogText, mountAlone } from './mount'

type MapState = components['schemas']['MapState']

const PLACE_ID = 'a1b2c3d4-si'
const SET = `PUT /api/v1/surveys/${PLACE_ID}/map`
const NONE = 'No location'
const APPROXIMATE = 'An approximate location'
const EXACT = 'The exact location'
const USED_EXACT_NOTE =
  "The street block is chosen while the device is at the place. If you change it here, it can't be chosen again."
const ASK_TITLE = 'Change how it shows?'
const ASK_AREA =
  'This place has been shown as an approximate location. Someone who saw both can put them together, which narrows down where the device is. Change it?'
const ASK_BLOCK =
  'This place has been shown as its street block. Someone who saw both can put them together, which narrows down where the device is. Change it?'

// The maintainer's server receiving the exact location: every choice is on offer
const EXACT_LEVEL: MapState = { ...MAP_ON.public_map, limit: { display: 'exact', size: 1 } }

const listedArea = placeOut({
  id: PLACE_ID,
  description: 'Front of the school',
  status: 'in_use',
  map: { display: 'area', size: 4, listed: true },
})
const usedBlock = placeOut({
  id: PLACE_ID,
  description: 'Corner by the park',
  status: 'used',
  map: { display: 'exact', size: 4, listed: true },
})

function mountDialog(place: SurveyOut, map: MapState = MAP_ON.public_map) {
  return mountAlone(PlaceMapDialog, { open: true, place, map })
}

const dialog = () => document.querySelector('.v-overlay-container .v-dialog')!
const radio = (label: string) => {
  const found = [...dialog().querySelectorAll('label[for]')].filter((l) => l.textContent?.trim() === label)
  expect(found.length, `one choice labelled "${label}"`).toBe(1)
  return document.getElementById(found[0].getAttribute('for')!) as HTMLInputElement
}
async function pick(label: string) {
  radio(label).click()
  await flushPromises()
}
async function pickSize(size: number) {
  dialog().querySelector<HTMLButtonElement>(`[data-size="${size}"]`)!.click()
  await flushPromises()
}
// The question's own dialog is the last one opened
const question = () => [...document.querySelectorAll('.v-overlay-container .v-dialog')].at(-1)!.textContent ?? ''

describe('the Public map dialog', () => {
  beforeEach(() => document.body.replaceChildren())

  it("opens at the place's display, and at No location for a place with none", async () => {
    mountDialog(listedArea)
    await flushPromises()
    expect(dialogText()).toContain('Public map: Front of the school')
    expect(dialog().getAttribute('aria-label')).toBe('Public map')
    expect(radio(APPROXIMATE).checked).toBe(true)
    expect(dialog().querySelector('[data-size="4"]')!.getAttribute('aria-pressed')).toBe('true')
    document.body.replaceChildren()

    // No choice yet: No location at the size the server's limit allows
    const none = MAP_ON.surveys.find((place) => place.id === MAP_USED_NONE_ID)!
    const api = fakeApi({ [`PUT /api/v1/surveys/${MAP_USED_NONE_ID}/map`]: none })
    mountDialog(none)
    await flushPromises()
    expect(dialogText()).toContain('Public map: No description')
    expect(radio(NONE).checked).toBe(true)
    await clickInDialog('Save')
    expect(api.sent[0].body).toEqual({ display: 'off', size: 4 })
  })

  it('saving an area sends it and closes with the place', async () => {
    const answered = { ...listedArea, map: { display: 'area' as const, size: 8 as const, listed: true } }
    const api = fakeApi({ [SET]: answered })
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pickSize(8)
    await clickInDialog('Save')
    expect(api.sent).toEqual([{ method: 'PUT', path: `/api/v1/surveys/${PLACE_ID}/map`, body: { display: 'area', size: 8 } }])
    expect(wrapper.emitted('saved')).toEqual([[answered]])
    expect(wrapper.emitted('update:open')).toEqual([[false]])
  })

  it('Cancel closes and sends nothing', async () => {
    const api = fakeApi({})
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pickSize(8)
    await clickInDialog('Cancel')
    expect(api.sent).toEqual([])
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.emitted('saved')).toBeUndefined()
  })

  it('changing a listed place from an area to its street block asks first', async () => {
    const answered = { ...listedArea, map: { display: 'exact' as const, size: 4 as const, listed: true } }
    const api = fakeApi({ [SET]: answered })
    const wrapper = mountDialog(listedArea, EXACT_LEVEL)
    await flushPromises()
    await pick(EXACT)
    await clickInDialog('Save')
    expect(api.sent).toEqual([])
    expect(question()).toContain(ASK_TITLE)
    expect(question()).toContain(ASK_AREA)
    expect(dialogButtons('Change it')).toHaveLength(1)
    await clickInDialog('Change it')
    expect(api.sent.map((sent) => sent.body)).toEqual([{ display: 'exact', size: 4 }])
    expect(wrapper.emitted('saved')).toEqual([[answered]])
    expect(wrapper.emitted('update:open')).toEqual([[false]])
  })

  it('changing a listed place from its street block to an area asks first', async () => {
    const api = fakeApi({ [SET]: { ...usedBlock, map: { display: 'area', size: 8, listed: true } } })
    mountDialog(usedBlock, EXACT_LEVEL)
    await flushPromises()
    await pick(APPROXIMATE)
    await pickSize(8)
    await clickInDialog('Save')
    expect(api.sent).toEqual([])
    expect(question()).toContain(ASK_TITLE)
    expect(question()).toContain(ASK_BLOCK)
    await clickInDialog('Change it')
    expect(api.sent.map((sent) => sent.body)).toEqual([{ display: 'area', size: 8 }])
  })

  it('Cancel in the question keeps the dialog open, sends nothing, and gives the focus back to Save', async () => {
    const api = fakeApi({ [SET]: listedArea })
    const wrapper = mountDialog(listedArea, EXACT_LEVEL)
    await flushPromises()
    await pick(EXACT)
    const [save] = dialogButtons('Save')
    save.focus()
    save.click()
    await flushPromises()
    expect(question()).toContain(ASK_TITLE)
    // The question's Cancel is the one in the last dialog
    const cancels = [...document.querySelectorAll('.v-overlay-container .v-dialog')]
      .at(-1)!
      .querySelectorAll<HTMLButtonElement>('button')
    const cancel = [...cancels].find((b) => b.textContent?.trim() === 'Cancel')!
    cancel.focus() // as a click or a key press on it would
    expect(document.activeElement).toBe(cancel)
    cancel.click()
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    expect(api.sent).toEqual([])
    expect(wrapper.emitted('update:open')).toBeUndefined()
    expect(dialogText()).not.toContain(ASK_TITLE)
    expect(radio(EXACT).checked).toBe(true)
    expect(document.activeElement).toBe(dialogButtons('Save')[0])
  })

  it('changing a size, turning a place off, and showing an unshown place ask nothing', async () => {
    const api = fakeApi({ [SET]: listedArea })
    // A size
    mountDialog(listedArea)
    await flushPromises()
    await pickSize(32)
    await clickInDialog('Save')
    expect(api.sent.map((sent) => sent.body)).toEqual([{ display: 'area', size: 32 }])
    document.body.replaceChildren()

    // Off
    mountDialog(listedArea)
    await flushPromises()
    await pick(NONE)
    await clickInDialog('Save')
    expect(api.sent.map((sent) => sent.body).at(-1)).toEqual({ display: 'off', size: 4 })
    document.body.replaceChildren()

    // A place chosen to show that the list leaves out, or one not shown, going to its street block
    for (const place of [
      { ...listedArea, map: { display: 'area' as const, size: 4 as const, listed: false } },
      { ...listedArea, map: { display: 'off' as const, size: 4 as const, listed: false } },
    ]) {
      mountDialog(place, EXACT_LEVEL)
      await flushPromises()
      await pick(EXACT)
      await clickInDialog('Save')
      expect(api.sent.map((sent) => sent.body).at(-1)).toEqual({ display: 'exact', size: 4 })
      expect(dialogText()).not.toContain(ASK_TITLE)
      document.body.replaceChildren()
    }
    expect(api.sent).toHaveLength(4)
  })

  it("a used place's block choice warns that it can't be chosen again", async () => {
    mountDialog(usedBlock, EXACT_LEVEL)
    await flushPromises()
    expect(radio(EXACT).checked).toBe(true)
    expect(dialogText()).toContain(USED_EXACT_NOTE)
    // Leaving it to look at another choice doesn't lock it; only a save does
    await pick(NONE)
    expect(radio(EXACT).disabled).toBe(false)
    expect(dialogText()).toContain(USED_EXACT_NOTE)
    await pick(EXACT)
    expect(radio(EXACT).checked).toBe(true)
  })

  it('a used place that is not shown as its street block is not offered it', async () => {
    mountDialog({ ...usedBlock, map: { display: 'area', size: 4, listed: true } }, EXACT_LEVEL)
    await flushPromises()
    expect([...dialog().querySelectorAll('.v-radio .v-label')].map((l) => l.textContent)).toEqual([NONE, APPROXIMATE])
  })

  it('disables the control while it saves', async () => {
    fakeApi({ [SET]: () => new Promise<Response>(() => {}) })
    mountDialog(listedArea)
    await flushPromises()
    expect(radio(NONE).disabled).toBe(false)
    await pickSize(8)
    await clickInDialog('Save')
    for (const label of [NONE, APPROXIMATE]) expect(radio(label).disabled, label).toBe(true)
    for (const one of dialog().querySelectorAll<HTMLButtonElement>('[data-size]')) expect(one.disabled).toBe(true)
  })

  it("a choice finer than the server receives shows the API's message, stays open, and asks the page to load again", async () => {
    // The control never sends one from a current page: the server's choice changed elsewhere
    fakeApi({ [SET]: apiError(422, 'validation', "A place can't show more exactly than the server receives.") })
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pickSize(8)
    await clickInDialog('Save')
    expect(dialogText()).toContain("A place can't show more exactly than the server receives.")
    expect(wrapper.emitted('update:open')).toBeUndefined()
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(wrapper.emitted('stale')).toHaveLength(1)
    expect(wrapper.emitted('refused')).toBeUndefined()
    // Save works again
    expect(dialogButtons('Save')[0].disabled).toBe(false)
  })

  it('any other 409 shows the message, keeps the dialog open, and asks the page to load again', async () => {
    fakeApi({ [SET]: apiError(409, 'not_here', 'The street block is chosen while the device is at the place.') })
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pickSize(8)
    await clickInDialog('Save')
    expect(dialogText()).toContain('The street block is chosen while the device is at the place.')
    expect(wrapper.emitted('update:open')).toBeUndefined()
    expect(wrapper.emitted('stale')).toHaveLength(1)
    expect(wrapper.emitted('refused')).toBeUndefined()
  })

  it('a save refused as map_off closes the dialog and reloads', async () => {
    fakeApi({ [SET]: apiError(409, 'map_off', 'Turn on the public map on the Sharing page first.') })
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pickSize(8)
    await clickInDialog('Save')
    expect(wrapper.emitted('update:open')).toEqual([[false]])
    expect(wrapper.emitted('stale')).toHaveLength(1)
    // The page shows the message, since the dialog is gone
    expect(wrapper.emitted('refused')).toEqual([['Turn on the public map on the Sharing page first.']])
    expect(wrapper.emitted('saved')).toBeUndefined()
  })

  it('opening it again starts from the place as it is now', async () => {
    fakeApi({})
    const wrapper = mountDialog(listedArea)
    await flushPromises()
    await pick(NONE)
    expect(radio(NONE).checked).toBe(true)
    await clickInDialog('Cancel')
    await wrapper.setProps({ open: false })
    await flushPromises()
    // The place changed behind it
    await wrapper.setProps({ place: { ...listedArea, map: { display: 'area', size: 32, listed: true } } })
    await wrapper.setProps({ open: true })
    await flushPromises()
    expect(radio(APPROXIMATE).checked).toBe(true)
    expect(dialog().querySelector('[data-size="32"]')!.getAttribute('aria-pressed')).toBe('true')
  })
})
