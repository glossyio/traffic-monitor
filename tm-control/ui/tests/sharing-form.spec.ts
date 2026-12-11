// The sharing form: the server, the token, the three choices, the notice, and Save (PUT /sharing).
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import SharingForm from '../src/modules/sharing/SharingForm.vue'
import {
  DOWNLOAD_FACTS,
  MAP_BY_FILE,
  MAP_IN_USE_ID,
  MAP_ON,
  SENT_PLACE,
  SHARING_BY_FILE,
  SHARING_LIVE,
  SHARING_ON,
  apiError,
  fakeApi,
  json,
  mapPreviewFor,
  placesChange,
  sentFor,
  sharingState,
} from './fake-api'
import { button, click, clickInDialog, dialogText, field, fieldIn, mountAlone, typeInto } from './mount'
import type { Choice } from '../src/components/areas'

const PUT = 'PUT /api/v1/sharing'
const NOTICE = 'GET /api/v1/sharing/notice'
const SENT = 'GET /api/v1/sharing/preview'
const HEADING = 'Location the server receives'
const NONE = 'No location'
const APPROXIMATE = 'An approximate location'
const EXACT = 'The exact location'
const WHAT_IS_SENT = 'What is sent'
const SHARE_FIRST = 'Turn on Share data first.'
const HTTPS_ONLY = 'The exact location is only sent over https.'
const NO_PLACE = 'Nothing is sent until the place in use has a location.'
const NO_AREA = 'No place this device has been at has a location yet, so no area is sent.'
const NONE_NOTE = "Sent without coordinates; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "The server receives an area this size for the place in use. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const CHANGE_SERVER = "Changing the server starts its choices again, and each place's choice for the public map."
const SURVEYS = 'GET /api/v1/surveys'
const SHARE_DATA_TEXT =
  'Counts, speeds, radar and air-quality readings, and whether each sensor was working. Turning this off stops all uploads.'
const ROUNDED = "This place's location rounded to about 1 km (0.6 mi)"
// The choice in force, as GET /sharing says it
const inForce = (location: Choice['location'], size: Choice['size'] = 8, at = '2026-11-02T12:00:00+00:00') => ({
  location,
  size,
  recorded: true,
  at,
  notice_version: '1',
})
const OWN = 'own.example.invalid'
const MAP_TEXT =
  'Each place you choose, as an approximate location or as its street block. You choose them on the Location page.'
const OWN_MAP_TEXT =
  'Each place you choose, as an approximate location. What your server does with it is up to you.'
const OWN_WORDS = "Your own server is yours to run. The notice below doesn't apply to it"

const TOKEN_SET = { ...SHARING_ON.token!, set: true }

// What a save sends: the last PUT's body
function body(api: ReturnType<typeof fakeApi>) {
  return api.sent.filter((r) => r.method === 'PUT').at(-1)?.body
}

function mountForm(changes: Partial<typeof SHARING_ON> = {}, props: Record<string, unknown> = {}) {
  return mountAlone(SharingForm, { state: sharingState({ ...changes, download: changes.download ?? DOWNLOAD_FACTS }), ...props })
}

const radio = (wrapper: ReturnType<typeof mountForm>, label: string) => field(wrapper, label).element
const picked = (wrapper: ReturnType<typeof mountForm>) =>
  [NONE, APPROXIMATE, EXACT].filter((label) => radio(wrapper, label).checked)
const sizeButton = (wrapper: ReturnType<typeof mountForm>, size: number) => wrapper.get(`[data-size="${size}"]`)
const pressed = (wrapper: ReturnType<typeof mountForm>) =>
  wrapper.findAll('[data-size]').filter((b) => b.attributes('aria-pressed') === 'true').map((b) => b.attributes('data-size'))
// The line shows the default and hides the choices until the box is ticked
async function showChoices(wrapper: ReturnType<typeof mountForm>) {
  const box = wrapper.findAll('label').find((l) => l.text() === 'Different for this server')
  if (!box) return
  const input = wrapper.get<HTMLInputElement>(`#${box.attributes('for')}`)
  if (!input.element.checked && !input.element.disabled) {
    await input.setValue(true)
    await flushPromises()
  }
}
async function pick(wrapper: ReturnType<typeof mountForm>, label: string) {
  await showChoices(wrapper)
  await field(wrapper, label).setValue(true)
  await flushPromises()
}
async function pickSize(wrapper: ReturnType<typeof mountForm>, size: number) {
  await showChoices(wrapper)
  await sizeButton(wrapper, size).trigger('click')
  await flushPromises()
}
const control = (wrapper: ReturnType<typeof mountForm>) => wrapper.get('[data-part="server-location"]')

const checked = (wrapper: ReturnType<typeof mountForm>, label: string) => field(wrapper, label).element.checked
const disabled = (wrapper: ReturnType<typeof mountForm>, label: string) => field(wrapper, label).element.disabled

describe('the sharing form', () => {
  beforeEach(() => document.body.replaceChildren())

  it('starts with every box unchecked on a new device, the location at the default', () => {
    const wrapper = mountForm()
    expect(checked(wrapper, 'Share data')).toBe(false)
    expect(checked(wrapper, 'Different for this server')).toBe(false)
    expect(control(wrapper).text()).toContain('An approximate location, 0.8 mi (1.4 km), the same as the default')
    expect(wrapper.text()).not.toContain("I've read the notice") // nothing to read until sharing is on
  })

  it('disables Share data until a token is set', () => {
    const without = mountForm()
    expect(disabled(without, 'Share data')).toBe(true)
    expect(without.text()).toContain('Set the access token first.')
    const withToken = mountForm({ token: TOKEN_SET })
    expect(disabled(withToken, 'Share data')).toBe(false)
    expect(withToken.text()).not.toContain('Set the access token first.')
  })

  it('says only that the token is set', () => {
    // An answer that still carried an ending (an older version's) is not drawn: no part of the token shows
    const set = mountForm({ token: { ...TOKEN_SET, ends_with: '0001' } as typeof TOKEN_SET })
    expect(set.get('#token').text()).toContain('Set.')
    expect(set.text()).not.toContain('ending in')
    expect(set.text()).not.toContain('0001')
    const unset = mountForm()
    expect(unset.get('#token').text()).toContain('Not set.')
  })

  it('shows the token under its own heading, with the restart note', () => {
    const wrapper = mountForm()
    expect(wrapper.find('#token').exists()).toBe(true)
    expect(wrapper.text()).toContain(
      'The server gives each device a token. Saving it restarts Node-RED, which takes about thirty seconds.',
    )
  })

  it('needs the notice read before turning sharing on', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON), [NOTICE]: { version: '1', markdown: 'The notice.' } })
    const wrapper = mountForm({ token: TOKEN_SET })
    await field(wrapper, 'Share data').setValue(true)
    expect(wrapper.text()).toContain('Read the sharing notice (version 1)')
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()

    await field(wrapper, "I've read the notice").setValue(true)
    expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    await click(wrapper, 'Save')
    expect(body(api)).toEqual({
      target: 'maintainer',
      host: null,
      protocol: 'https',
      port: null,
      enabled: true,
      location: 'approximate',
      size: 8,
      public_map: false,
      notice_version: '1',
      confirm_places: false,
    })
    expect(wrapper.emitted('saved')?.[0]).toEqual([SHARING_ON])
  })

  it('says Saved, and stops saying it once something is edited', async () => {
    fakeApi({ [PUT]: json(200, { ...SHARING_ON, protocol: 'http' }) })
    const wrapper = mountForm(SHARING_ON)
    await click(wrapper, 'Save')
    expect(wrapper.text()).toContain('Saved.')
    await field(wrapper, 'Share data').setValue(false)
    expect(wrapper.text()).not.toContain('Saved.')
  })

  it('opens the notice from the server when asked', async () => {
    fakeApi({ [NOTICE]: { version: '1', markdown: '# What is shared\n\nCounts and speeds.' } })
    const wrapper = mountForm({ token: TOKEN_SET })
    await field(wrapper, 'Share data').setValue(true)
    await click(wrapper, 'Read the sharing notice (version 1)')
    expect(wrapper.text()).toContain('Counts and speeds.')
  })

  it('offers the notice when it has changed, without needing it for a save that only keeps what is shared', () => {
    const changed = mountForm({ ...SHARING_ON, notice_current: false })
    expect(changed.text()).toContain("I've read the notice")
    expect(checked(changed, "I've read the notice")).toBe(false)
    expect(button(changed, 'Save').attributes('disabled')).toBeUndefined()
  })

  it('shows no notice box when the notice is current and nothing is added', () => {
    const current = mountForm(SHARING_ON)
    expect(current.text()).not.toContain("I've read the notice")
    expect(button(current, 'Save').attributes('disabled')).toBeUndefined()
  })

  it('sends the current notice version when the offered box is ticked, so the grants are recorded again', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await field(wrapper, "I've read the notice").setValue(true)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, location: 'approximate', notice_version: '1' })
  })

  it('never brings the notice box back ticked after it was hidden', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await field(wrapper, "I've read the notice").setValue(true)
    await field(wrapper, 'Share data').setValue(false)
    expect(wrapper.text()).not.toContain("I've read the notice")
    await field(wrapper, 'Share data').setValue(true)
    expect(checked(wrapper, "I've read the notice")).toBe(false)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, notice_version: null })
  })

  it('never brings the notice box back ticked after the server is switched away and back', async () => {
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await field(wrapper, "I've read the notice").setValue(true)
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    expect(wrapper.text()).not.toContain("I've read the notice")
    await field(wrapper, "Traffic Monitor's server (tb.example.invalid)").setValue()
    expect(checked(wrapper, "I've read the notice")).toBe(false)
  })

  it('needs the notice for a more exact choice only after the notice changed', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await pickSize(wrapper, 4)
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
    await field(wrapper, "I've read the notice").setValue(true)
    expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ location: 'approximate', size: 4, notice_version: '1' })

    // Under a current notice the same choice needs nothing
    const current = mountForm(SHARING_ON)
    await pickSize(current, 4)
    expect(current.text()).not.toContain("I've read the notice")
    expect(button(current, 'Save').attributes('disabled')).toBeUndefined()
  })

  it('needs the notice for the exact location the same way', async () => {
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await pick(wrapper, EXACT)
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
    const none = mountForm({ ...SHARING_ON, notice_current: false, location: inForce('none') })
    await pick(none, APPROXIMATE) // size 8 is more exact than none
    expect(button(none, 'Save').attributes('disabled')).toBeDefined()
  })

  it('sends no notice version for an offered box left unticked', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, notice_version: null })
  })

  it('needs the notice only for a choice that is more exact than the one in force', async () => {
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false })
    await pick(wrapper, EXACT)
    expect(wrapper.text()).toContain("I've read the notice")
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
    await pick(wrapper, APPROXIMATE) // back to what is in force
    expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined() // still offered, no longer needed
  })

  it('coarsens under a changed notice without reading it', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, notice_current: false, location: inForce('exact') })
    await pick(wrapper, NONE)
    expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, location: 'none', notice_version: null })

    const sized = mountForm({ ...SHARING_ON, notice_current: false, location: inForce('approximate', 2) })
    await pickSize(sized, 32)
    expect(button(sized, 'Save').attributes('disabled')).toBeUndefined()
  })

  it('names the token\'s Save so it is not taken for the form\'s', () => {
    const wrapper = mountForm(SHARING_ON)
    expect(button(wrapper, 'Save token').exists()).toBe(true)
    expect(button(wrapper, 'Save').exists()).toBe(true)
  })

  it('drops "On since" for the location and the map after the server is changed', async () => {
    const wrapper = mountForm({
      ...SHARING_ON,
      location: inForce('exact', 8, new Date(Date.now() - 3 * 86_400_000).toISOString()),
      public_map: { granted: true, at: new Date(Date.now() - 2 * 86_400_000).toISOString(), notice_version: '1' },
      share_data: { granted: true, at: new Date(Date.now() - 5 * 86_400_000).toISOString(), notice_version: '1' },
    })
    expect(wrapper.text()).toContain('On since 5 days ago')
    expect(wrapper.text()).toContain('On since 2 days ago')
    expect(control(wrapper).text()).toContain('Chosen 3 days ago.')
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    expect(wrapper.text()).toContain('On since 5 days ago')
    expect(wrapper.text()).not.toContain('On since 2 days ago')
    expect(wrapper.text()).not.toContain('Chosen 3 days ago.')
  })

  describe('the default', () => {
    const DIFFERENT = 'Different for this server'
    const NOT_CHOSEN = 'Not chosen yet. Until you save, the server receives the location as the database stores it.'
    const NONE_DEFAULT = { location: 'none', size: 8 } as const
    const SIZE_2 = { location: 'approximate', size: 2 } as const

    it('starts at the default when nothing is chosen for the server', async () => {
      const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
      const wrapper = mountForm({ ...SHARING_ON, default: NONE_DEFAULT })
      expect(control(wrapper).text()).toContain('No location, the same as the default')
      expect(checked(wrapper, DIFFERENT)).toBe(false)
      expect(wrapper.find('[role="radiogroup"][aria-label="Location the server receives"]').exists()).toBe(false)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: 'none' })

      const sized = mountForm({ ...SHARING_ON, default: SIZE_2 })
      expect(control(sized).text()).toContain('An approximate location, 0.21 mi (340 m), the same as the default')
      await click(sized, 'Save')
      expect(body(api)).toMatchObject({ location: 'approximate', size: 2 })
    })

    it("shows the server's own choice, ticked, when it differs from the default", async () => {
      const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
      const wrapper = mountForm({ ...SHARING_ON, location: inForce('approximate', 4), default: NONE_DEFAULT })
      expect(checked(wrapper, DIFFERENT)).toBe(true)
      expect(picked(wrapper)).toEqual([APPROXIMATE])
      expect(pressed(wrapper)).toEqual(['4'])
      expect(control(wrapper).text()).not.toContain('the same as the default')
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: 'approximate', size: 4 })
    })

    it('shows the line, unticked, for a choice in force that equals the default', () => {
      const wrapper = mountForm({ ...SHARING_ON, location: inForce('none'), default: NONE_DEFAULT })
      expect(checked(wrapper, DIFFERENT)).toBe(false)
      expect(control(wrapper).text()).toContain('No location, the same as the default')
    })

    it('goes back to the default when the server is changed', async () => {
      const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
      const wrapper = mountForm({ ...SHARING_ON, location: inForce('approximate', 4), default: NONE_DEFAULT })
      expect(checked(wrapper, DIFFERENT)).toBe(true)
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      expect(checked(wrapper, DIFFERENT)).toBe(false)
      expect(control(wrapper).text()).toContain('No location, the same as the default')
      await field(wrapper, "Traffic Monitor's server (tb.example.invalid)").setValue()
      expect(checked(wrapper, DIFFERENT)).toBe(true) // the server in use again, at its own choice
      expect(pressed(wrapper)).toEqual(['4'])
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      await typeInto(field(wrapper, 'Host').element, OWN)
      await click(wrapper, 'Save')
      await clickInDialog('Change the server')
      expect(body(api)).toMatchObject({ target: 'own', location: 'none' })
    })

    it('goes back to the default when Share data is turned off', async () => {
      const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact'), default: SIZE_2 })
      expect(picked(wrapper)).toEqual([EXACT])
      await field(wrapper, 'Share data').setValue(false)
      expect(checked(wrapper, DIFFERENT)).toBe(false)
      expect(control(wrapper).text()).toContain('the same as the default')
      await field(wrapper, 'Share data').setValue(true)
      expect(checked(wrapper, DIFFERENT)).toBe(false) // the control starts at the default, not at the exact location
    })

    it('starts over from a default that changed, and keeps the server own choice', async () => {
      const wrapper = mountForm({ ...SHARING_ON, default: NONE_DEFAULT })
      expect(control(wrapper).text()).toContain('No location, the same as the default')
      await wrapper.setProps({ state: sharingState({ ...SHARING_ON, download: DOWNLOAD_FACTS, default: SIZE_2 }) })
      expect(control(wrapper).text()).toContain('An approximate location, 0.21 mi (340 m), the same as the default')

      const own = mountForm({ ...SHARING_ON, location: inForce('none'), default: SIZE_2 })
      expect(checked(own, DIFFERENT)).toBe(true)
      expect(picked(own)).toEqual([NONE])
      await own.setProps({ state: sharingState({ ...SHARING_ON, download: DOWNLOAD_FACTS, location: inForce('none'), default: NONE_DEFAULT }) })
      expect(checked(own, DIFFERENT)).toBe(false) // now the same as the default
      expect(control(own).text()).toContain('No location, the same as the default')
    })

    // The direction R1 exists for: a choice in force that equalled the default must not follow it to a finer one
    const SIZE_8 = { location: 'approximate', size: 8 } as const
    it.each([
      ['an approximate location at size 8', inForce('approximate', 8), SIZE_8, APPROXIMATE, ['8']],
      ['No location', inForce('none'), NONE_DEFAULT, NONE, []],
    ])('keeps %s in force when the default it equalled changes', async (_, location, before, label, sizes) => {
      const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
      const wrapper = mountForm({ ...SHARING_ON, location, default: before })
      expect(checked(wrapper, DIFFERENT)).toBe(false) // the same as the default
      await wrapper.setProps({
        state: sharingState({ ...SHARING_ON, download: DOWNLOAD_FACTS, location, default: SIZE_2 }),
      })
      await flushPromises()
      expect(checked(wrapper, DIFFERENT)).toBe(true)
      expect(picked(wrapper)).toEqual([label])
      expect(pressed(wrapper)).toEqual(sizes)
      expect(control(wrapper).text()).not.toContain('the same as the default')
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: location.location, size: location.size })
    })

    it("says the choice isn't made yet while the upload is on with none in force", () => {
      const wrapper = mountForm(SHARING_ON)
      expect(control(wrapper).text()).toContain(NOT_CHOSEN)
    })

    it("hides the note while the form's own Share data box is unticked, and shows it again when ticked", async () => {
      const wrapper = mountForm(SHARING_ON) // on, with none in force
      expect(control(wrapper).text()).toContain(NOT_CHOSEN)
      await field(wrapper, 'Share data').setValue(false) // a save would stop the upload: nothing is "until you save"
      expect(control(wrapper).text()).not.toContain(NOT_CHOSEN)
      await field(wrapper, 'Share data').setValue(true)
      expect(control(wrapper).text()).toContain(NOT_CHOSEN)
    })

    it("puts the note under the heading and above the line", () => {
      const text = control(mountForm(SHARING_ON)).text()
      expect(text.indexOf(HEADING)).toBeLessThan(text.indexOf(NOT_CHOSEN))
      expect(text.indexOf(NOT_CHOSEN)).toBeLessThan(text.indexOf('the same as the default'))
    })

    it("doesn't say it once a choice is in force or the upload is off", async () => {
      expect(control(mountForm({ ...SHARING_ON, location: inForce('approximate', 8) })).text()).not.toContain(NOT_CHOSEN)
      expect(control(mountForm({ token: TOKEN_SET })).text()).not.toContain(NOT_CHOSEN)
      // nor while the server is being changed on the form
      const wrapper = mountForm(SHARING_ON)
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      expect(control(wrapper).text()).not.toContain(NOT_CHOSEN)
    })

    it('needs the notice for a default more exact than what the server receives', async () => {
      const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
      // None is in force, so the server gets the database's size 8; the default of size 2 is more exact
      const wrapper = mountForm({ ...SHARING_ON, notice_current: false, default: SIZE_2 })
      expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
      await field(wrapper, "I've read the notice").setValue(true)
      expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: 'approximate', size: 2, notice_version: '1' })

      // A default coarser than the database's size needs nothing
      const coarse = mountForm({ ...SHARING_ON, notice_current: false, default: NONE_DEFAULT })
      expect(button(coarse, 'Save').attributes('disabled')).toBeUndefined()
    })
  })

  it('shows the control under its heading, with the notes', async () => {
    const wrapper = mountForm(SHARING_ON)
    await showChoices(wrapper)
    expect(wrapper.findAll('h3').map((h) => h.text())).toContain(HEADING)
    expect(wrapper.find('[role="radiogroup"][aria-label="Location the server receives"]').exists()).toBe(true)
    expect(control(wrapper).text()).toContain(NONE_NOTE)
    expect(control(wrapper).text()).toContain(AREA_NOTE)
    expect(control(wrapper).text()).toContain("Whoever receives it has the device's exact spot.")
    expect(wrapper.text()).not.toContain('Share the exact location')
  })

  it('words the Share data box without the location', () => {
    expect(mountForm(SHARING_ON).text()).toContain(SHARE_DATA_TEXT)
    expect(mountForm(SHARING_ON).text()).not.toContain('(about 1 km)')
  })

  it('starts the location at what the server receives now', () => {
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('approximate', 4) })
    expect(picked(wrapper)).toEqual([APPROXIMATE])
    expect(pressed(wrapper)).toEqual(['4'])
    expect(picked(mountForm({ ...SHARING_ON, location: inForce('none') }))).toEqual([NONE])
    expect(picked(mountForm({ ...SHARING_ON, location: inForce('exact') }))).toEqual([EXACT])
  })

  it("starts at the device's default when nothing is chosen yet", async () => {
    const wrapper = mountForm(SHARING_ON)
    await showChoices(wrapper)
    expect(picked(wrapper)).toEqual([APPROXIMATE])
    expect(pressed(wrapper)).toEqual(['8'])
  })

  it('turns the location off until Share data is on, and says why', async () => {
    const off = mountForm({ token: TOKEN_SET })
    expect(control(off).text()).toContain(SHARE_FIRST)
    expect(disabled(off, 'Different for this server')).toBe(true)

    await field(off, 'Share data').setValue(true)
    expect(control(off).text()).not.toContain(SHARE_FIRST)
    expect(disabled(off, 'Different for this server')).toBe(false)
    await showChoices(off)
    for (const label of [NONE, APPROXIMATE, EXACT]) expect(disabled(off, label)).toBe(false)
  })

  it('saves the default, never the exact location, when Share data is turned off and on again', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact'), default: { location: 'approximate', size: 2 } })
    await field(wrapper, 'Share data').setValue(false)
    await field(wrapper, 'Share data').setValue(true)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, location: 'approximate', size: 2 })
  })

  it('goes back to the default when Share data is turned off and on again, never to the exact location', async () => {
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    expect(picked(wrapper)).toEqual([EXACT])
    await field(wrapper, 'Share data').setValue(false)
    expect(checked(wrapper, 'Different for this server')).toBe(false)
    await field(wrapper, 'Share data').setValue(true)
    expect(checked(wrapper, 'Different for this server')).toBe(false)
    await showChoices(wrapper)
    expect(picked(wrapper)).toEqual([APPROXIMATE])
    expect(pressed(wrapper)).toEqual(['8'])
  })

  it('turns the exact choice off over http and says why', async () => {
    const http = mountForm({ ...SHARING_ON, target: 'own', host: OWN, protocol: 'http' })
    await showChoices(http)
    expect(disabled(http, EXACT)).toBe(true)
    expect(control(http).text()).toContain(HTTPS_ONLY)
    expect(disabled(http, NONE)).toBe(false)

    // A chosen exact location stays usable, so it can be left
    const chosen = mountForm({ ...SHARING_ON, target: 'own', host: OWN, protocol: 'http', location: inForce('exact') })
    expect(picked(chosen)).toEqual([EXACT])
    expect(disabled(chosen, EXACT)).toBe(false)
    expect(control(chosen).text()).toContain(HTTPS_ONLY)
    await pick(chosen, NONE)
    expect(disabled(chosen, EXACT)).toBe(true)
  })

  it('allows the exact location over https', async () => {
    const https = mountForm({ ...SHARING_ON, target: 'own', host: OWN })
    await showChoices(https)
    expect(disabled(https, EXACT)).toBe(false)
    expect(control(https).text()).not.toContain(HTTPS_ONLY)
  })

  it('says no area is sent when no place has a location', async () => {
    const wrapper = mountForm({ ...SHARING_ON, has_location: false, download: { ...DOWNLOAD_FACTS, areas: [] } })
    await showChoices(wrapper)
    expect(control(wrapper).text()).toContain(NO_AREA)
    expect(wrapper.findAll('[data-size]')).toHaveLength(0)
    expect(control(mountForm(SHARING_ON)).text()).not.toContain(NO_AREA)
  })

  it("says no area is sent only when the download facts say so, and shows no sizes when they're missing", () => {
    // Without the facts the form can't tell whether a place has a location: no note, no sizes, the choice kept
    const wrapper = mountAlone(SharingForm, {
      state: sharingState({ ...SHARING_ON, location: inForce('approximate', 4), download: null }),
    })
    expect(control(wrapper).text()).not.toContain(NO_AREA)
    expect(wrapper.findAll('[data-size]')).toHaveLength(0)
    expect(picked(wrapper)).toEqual([APPROXIMATE])
  })

  it('says nothing is sent until the place has a location', () => {
    const wrapper = mountForm({ ...SHARING_ON, has_location: false })
    expect(control(wrapper).text()).toContain(NO_PLACE)
    expect(mountForm(SHARING_ON).text()).not.toContain('Nothing is sent until')
  })

  it('says since when the choice is in force', () => {
    const at = new Date(Date.now() - 3 * 86_400_000).toISOString()
    expect(control(mountForm({ ...SHARING_ON, location: inForce('approximate', 4, at) })).text()).toContain(
      'Chosen 3 days ago.',
    )
    expect(control(mountForm(SHARING_ON)).text()).not.toContain('Chosen')
  })

  it('sends the location and the size with a save', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('approximate', 2) })
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ location: 'approximate', size: 2 })
    await pickSize(wrapper, 1)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ location: 'approximate', size: 1 })
    await pick(wrapper, NONE)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ location: 'none' })
    expect(body(api)).not.toHaveProperty('exact_location')
    await pick(wrapper, EXACT)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ location: 'exact' })
  })

  it('sends the public map as true or false', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, public_map_live: true })
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ public_map: false })
    await field(wrapper, 'Show this device on the public map').setValue(true)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ public_map: true })
  })

  it('shows the map as not live', () => {
    const wrapper = mountForm(SHARING_ON)
    expect(disabled(wrapper, 'Show this device on the public map')).toBe(true)
    expect(wrapper.text()).toContain('Not live yet.')
    const live = mountForm({ ...SHARING_ON, public_map_live: true })
    expect(disabled(live, 'Show this device on the public map')).toBe(false)
    expect(live.text()).toContain(MAP_TEXT)
    expect(live.text()).not.toContain('rounded to about 100 m')
    expect(wrapper.text()).not.toContain('rounded to about 100 m')
  })

  it('shows an example for Share data and the map, and none for the location', async () => {
    const wrapper = mountForm(SHARING_ON)
    expect(wrapper.findAll('pre')).toHaveLength(0)
    const examples = wrapper.findAll('button').filter((b) => b.text() === 'See an example')
    expect(examples).toHaveLength(2)
    await examples[1].trigger('click')
    expect(JSON.parse(wrapper.find('pre').text())).toEqual({
      public_map: { places: { '3f9a1c2e-si': { mode: 'area', lat: 45.5225, lon: -122.6925, radius_m: 340 } } },
    })
    expect(wrapper.text()).not.toContain('45.52252')
  })

  it('shows the setup history in the Share data example, without the names a person typed', async () => {
    const wrapper = mountForm(SHARING_ON)
    const examples = wrapper.findAll('button').filter((b) => b.text() === 'See an example')
    await examples[0].trigger('click')
    const shown = JSON.parse(wrapper.find('pre').text())
    expect(Object.keys(shown.setup)).toEqual(['device', 'cameras', 'radars'])
    const [device] = shown.setup.device
    const [camera] = shown.setup.cameras
    const [radar] = shown.setup.radars
    expect(device.id).toMatch(/^\d+-[0-9a-f]{8}-sd$/)
    expect(camera.id).toMatch(/^\d+-[0-9a-f]{8}-sc$/)
    expect(radar.id).toMatch(/^\d+-[0-9a-f]{8}-sr$/)
    expect(device.ended).toBeNull()
    expect(radar.ended).toBeNull()
    expect(Object.keys(radar)).toEqual([
      'id',
      'started',
      'ended',
      'radar',
      'part_number',
      'firmware_version',
      'cosine_inbound_deg',
      'cosine_outbound_deg',
      'speed_unit',
      'sampling_rate',
      'speed_min',
      'magnitude_min',
      'other_answers',
    ])
    expect(radar).not.toHaveProperty('serial_number')
    expect(camera.zones).toHaveLength(1)
    expect(camera.zones[0].corners).toHaveLength(4)
    for (const typed of ['model_title', 'model_file', 'profile', 'friendly_name']) {
      expect(wrapper.find('pre').text()).not.toContain(typed)
    }
  })

  it('shows no path or box in the Share data example', async () => {
    const wrapper = mountForm(SHARING_ON)
    const examples = wrapper.findAll('button').filter((b) => b.text() === 'See an example')
    await examples[0].trigger('click')
    expect(wrapper.text()).not.toContain('path_data')
    expect(wrapper.text()).not.toContain('"box"')
    expect(wrapper.text()).toContain('zone_times')
  })

  it("shows a radar's other answers in the Share data example", async () => {
    const wrapper = mountForm(SHARING_ON)
    const examples = wrapper.findAll('button').filter((b) => b.text() === 'See an example')
    await examples[0].trigger('click')
    expect(wrapper.find('pre').text()).toContain('other_answers')
  })

  it("shows the radar's aim in the Share data example's deployment row", async () => {
    const wrapper = mountForm(SHARING_ON)
    const examples = wrapper.findAll('button').filter((b) => b.text() === 'See an example')
    await examples[0].trigger('click')
    const shown = JSON.parse(wrapper.find('pre').text())
    expect(Object.keys(shown.deployment).slice(-8)).toEqual([
      'road_angle_deg',
      'lane_distance_m',
      'lane_width_m',
      'lanes_inbound',
      'lanes_outbound',
      'turn_lane',
      'inbound_side',
      'intersection',
    ])
  })

  it('hides the notice for your own server, shows the responsibility text, and offers the map in its own words', async () => {
    const wrapper = mountForm(SHARING_ON)
    expect(wrapper.text()).toContain('Show this device on the public map')
    expect(wrapper.text()).toContain(MAP_TEXT)
    expect(wrapper.text()).not.toContain(OWN_WORDS)

    await field(wrapper, 'Your own ThingsBoard server').setValue()
    expect(wrapper.text()).toContain(OWN_WORDS)
    expect(wrapper.text()).toContain('is your responsibility.')
    expect(wrapper.text()).toContain('Show this device on the public map')
    expect(wrapper.text()).toContain(OWN_MAP_TEXT)
    expect(wrapper.text()).not.toContain(MAP_TEXT)
    expect(wrapper.text()).not.toContain('Read the sharing notice')
    expect(wrapper.text()).not.toContain("I've read the notice")
    field(wrapper, 'Host') // the own server's fields are there
    expect(wrapper.text()).toContain("The server's name or address, with no https://, no port, and no path.")
  })

  it('sends the own server as typed, without a notice', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ token: TOKEN_SET })
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, ` ${OWN} `)
    await typeInto(field(wrapper, 'Port (optional)').element, '8443')
    await field(wrapper, 'Share data').setValue(true)
    await click(wrapper, 'Save')
    expect(body(api)).toEqual({
      target: 'own',
      host: OWN,
      protocol: 'https',
      port: 8443,
      enabled: true,
      location: 'approximate',
      size: 8,
      public_map: false,
      notice_version: null,
      confirm_places: false,
    })
  })

  it('asks before changing the server while a choice is in force', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    expect(picked(wrapper)).toEqual([EXACT])
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, OWN)
    await click(wrapper, 'Save')
    expect(dialogText()).toContain(CHANGE_SERVER)
    expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)

    await clickInDialog('Change the server')
    expect(body(api)).toMatchObject({ target: 'own', host: OWN, enabled: true, location: 'approximate', size: 8, public_map: false })
  })

  it('puts the focus back on Save when the server question closes, cancelled or confirmed', async () => {
    fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, OWN)
    await click(wrapper, 'Save')
    expect(dialogText()).toContain(CHANGE_SERVER)
    await clickInDialog('Cancel')
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    expect(document.activeElement).toBe(button(wrapper, 'Save').element)

    await click(wrapper, 'Save')
    await clickInDialog('Change the server')
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    expect(document.activeElement).toBe(button(wrapper, 'Save').element)
  })

  it('leaves the focus in the public map question when the confirmed server change is answered places_change', async () => {
    fakeApi({ [PUT]: placesChange(0, 0, 1) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, OWN)
    await click(wrapper, 'Save')
    await clickInDialog('Change the server')
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    const question = [...document.querySelectorAll('.v-overlay-container .v-dialog')].at(-1)!
    expect(question.textContent).toContain('This changes what the public map shows')
    expect(document.activeElement).not.toBe(button(wrapper, 'Save').element)
    const cancel = [...question.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent?.trim() === 'Cancel')!
    cancel.click()
    await new Promise((resolve) => setTimeout(resolve, 50))
    await flushPromises()
    expect(document.activeElement).toBe(button(wrapper, 'Save').element)
  })

  it('asks when only the public map is on, and not when nothing was chosen', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const map = mountForm({ ...SHARING_ON, public_map: { granted: true, at: '2026-11-02T12:00:00+00:00', notice_version: '1' } })
    await field(map, 'Your own ThingsBoard server').setValue()
    await typeInto(field(map, 'Host').element, OWN)
    await click(map, 'Save')
    expect(dialogText()).toContain(CHANGE_SERVER)
    await clickInDialog('Change the server')
    document.body.replaceChildren()

    const nothing = mountForm(SHARING_ON)
    await field(nothing, 'Your own ThingsBoard server').setValue()
    await typeInto(field(nothing, 'Host').element, OWN)
    await click(nothing, 'Save')
    expect(dialogText()).toBe('')
    expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(2)
  })

  it('does not ask when no server changes', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    await click(wrapper, 'Save')
    expect(dialogText()).toBe('')
    expect(body(api)).toMatchObject({ location: 'exact' })
  })

  it("goes back to the database's size when the server is changed", async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('approximate', 2) })
    expect(pressed(wrapper)).toEqual(['2'])
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    expect(pressed(wrapper)).toEqual([]) // the line shows the default, 8, with the choices hidden
    expect(control(wrapper).text()).toContain('the same as the default')
    await field(wrapper, "Traffic Monitor's server (tb.example.invalid)").setValue()
    expect(pressed(wrapper)).toEqual(['2']) // the server in use again
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, OWN)
    await click(wrapper, 'Save')
    await clickInDialog('Change the server')
    expect(body(api)).toMatchObject({ target: 'own', location: 'approximate', size: 8 })
  })

  it('withdraws by going back to a coarser choice and saving', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({ ...SHARING_ON, location: inForce('exact') })
    await pick(wrapper, APPROXIMATE)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: true, location: 'approximate', notice_version: null })
  })

  it('withdraws the exact location and the map when Share data is unticked', async () => {
    const api = fakeApi({ [PUT]: json(200, SHARING_ON) })
    const wrapper = mountForm({
      ...SHARING_ON,
      public_map_live: true,
      location: inForce('exact'),
      public_map: { granted: true, at: '2026-11-02T12:00:00+00:00', notice_version: '1' },
    })
    await field(wrapper, 'Share data').setValue(false)
    expect(checked(wrapper, 'Different for this server')).toBe(false)
    await click(wrapper, 'Save')
    expect(body(api)).toMatchObject({ enabled: false, location: 'approximate', size: 8, public_map: false })
  })

  it('says since when a choice is on', () => {
    const wrapper = mountForm({
      ...SHARING_ON,
      share_data: { granted: true, at: new Date(Date.now() - 3 * 86_400_000).toISOString(), notice_version: '1' },
    })
    expect(wrapper.text()).toContain('On since 3 days ago')
  })

  it('shows the reason for a refused save and keeps what was typed', async () => {
    fakeApi({ [PUT]: apiError(409, 'no_token', 'Set the access token first.') })
    const wrapper = mountForm(SHARING_ON)
    await click(wrapper, 'Save')
    expect(wrapper.text()).toContain('Set the access token first.')
    expect(wrapper.emitted('saved')).toBeUndefined()
  })

  it('shows a host the API refused under the field', async () => {
    const refusal = new Response(
      JSON.stringify({ error: { code: 'validation', message: "Enter the server's name or address only: no https://, no port, and no path. The port has its own field.", detail: { field: 'host' } } }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )
    fakeApi({ [PUT]: refusal })
    const wrapper = mountForm(SHARING_ON)
    await field(wrapper, 'Your own ThingsBoard server').setValue()
    await typeInto(field(wrapper, 'Host').element, 'https://x')
    await click(wrapper, 'Save')
    expect(wrapper.find('.v-input--error').text()).toContain('The port has its own field.')
  })

  it('says the file changed and asks the page to load it again', async () => {
    const message = 'config.yml changed while you were editing. Reload and try again.'
    fakeApi({ [PUT]: apiError(409, 'config_changed', message) })
    const wrapper = mountForm(SHARING_ON)
    await click(wrapper, 'Save')
    await flushPromises()
    expect(wrapper.text()).toContain(message)
    expect(wrapper.emitted('reload')).toHaveLength(1)
  })

  describe('the public map for the place in use', () => {
    const MAP_BOX = 'Show this device on the public map'
    const PLACE = '[data-part="public-map-place"]'
    const NO_PLACE_IN_USE = 'No place is in use, so nothing shows yet. You choose each place when you deploy it.'
    const KINDS =
      "An approximate location shows this place's counts and no street. The exact location names the street, shows the road's details such as its speed limit, and is what a neighbour looking for their street will find."
    const MOVED = "The place's choice changed to match what the server receives."
    const PLACE_CHANGED = 'The place in use changed. Reload the page and try again.'
    const TITLE = 'This changes what the public map shows'
    const granted = { granted: true, at: '2026-11-02T12:00:00+00:00', notice_version: '1' }
    const mountLive = (changes: Partial<typeof SHARING_ON> = {}) => mountForm({ ...SHARING_LIVE, ...changes })
    const ticked = (changes: Partial<typeof SHARING_ON> = {}) =>
      mountLive({ public_map: granted, map_places: { shown: 1, left_out: 0, stored: 1 }, ...changes })
    const tick = async (wrapper: ReturnType<typeof mountForm>, on = true) => {
      await field(wrapper, MAP_BOX).setValue(on)
      await flushPromises()
    }
    const place = (wrapper: ReturnType<typeof mountForm>) => wrapper.get(PLACE)
    const placeRadios = (wrapper: ReturnType<typeof mountForm>) =>
      [NONE, APPROXIMATE, EXACT].filter((label) => {
        const labels = place(wrapper).findAll('label').filter((l) => l.text() === label)
        return labels.length && fieldIn(place(wrapper).element, label).checked
      })
    const placeSizes = (wrapper: ReturnType<typeof mountForm>) =>
      place(wrapper)
        .findAll('[data-size]')
        .filter((b) => b.attributes('aria-pressed') === 'true')
        .map((b) => b.attributes('data-size'))
    const placeSize = async (wrapper: ReturnType<typeof mountForm>, size: number) => {
      await place(wrapper).get(`[data-size="${size}"]`).trigger('click')
      await flushPromises()
    }
    const asked = (api: ReturnType<typeof fakeApi>) => api.sent.filter((r) => r.path === '/api/v1/surveys')
    const answers = (more: Record<string, unknown> = {}) => ({ [SURVEYS]: MAP_ON, [PUT]: json(200, SHARING_LIVE), ...more })

    it('offers the box for an own server in its own words, with no exact choice in the control', async () => {
      fakeApi(answers())
      const wrapper = mountLive({ target: 'own', host: OWN })
      expect(wrapper.text()).toContain(OWN_MAP_TEXT)
      expect(disabled(wrapper, MAP_BOX)).toBe(false)
      await tick(wrapper)
      const labels = place(wrapper).findAll('label').map((l) => l.text())
      expect(labels).toContain(APPROXIMATE)
      expect(labels).not.toContain(EXACT)
      // The sentence on the two kinds describes a choice an own server doesn't have
      expect(place(wrapper).text()).not.toContain(KINDS)
    })

    it("opens the control for the place in use when the box is ticked, headed with its name, at the API's start", async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive()
      expect(wrapper.find(PLACE).exists()).toBe(false)
      expect(asked(api)).toHaveLength(0)
      await tick(wrapper)
      expect(place(wrapper).text()).toContain('Front of the school')
      expect(placeRadios(wrapper)).toEqual([APPROXIMATE])
      expect(placeSizes(wrapper)).toEqual(['4'])
      expect(asked(api)).toHaveLength(1)
      expect(place(wrapper).text()).toContain(KINDS)
    })

    it('reads the places once, and starts the control again each time the box is ticked', async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive()
      await tick(wrapper)
      await placeSize(wrapper, 32)
      expect(placeSizes(wrapper)).toEqual(['32'])
      await tick(wrapper, false)
      expect(wrapper.find(PLACE).exists()).toBe(false)
      await tick(wrapper)
      expect(placeSizes(wrapper)).toEqual(['4'])
      expect(asked(api)).toHaveLength(1)
    })

    it('says no description for a place with none, and shows what the read said when it fails', async () => {
      fakeApi(answers({ [SURVEYS]: { ...MAP_ON, surveys: MAP_ON.surveys.map((s) => ({ ...s, description: null })) } }))
      const nameless = mountLive()
      await tick(nameless)
      expect(place(nameless).text()).toContain('No description')
      document.body.replaceChildren()

      fakeApi(answers({ [SURVEYS]: apiError(502, 'nodered_error', "Node-RED didn't answer.") }))
      const failed = mountLive()
      await tick(failed)
      expect(failed.text()).toContain("Node-RED didn't answer.")
      expect(placeSizes(failed)).toEqual(['4']) // the control works with the widths of GET /sharing
      // The read failed, so the place's name isn't known: it isn't a place with no description
      expect(place(failed).text()).toContain('The place in use')
      expect(place(failed).text()).not.toContain('No description')
    })

    it("clears Saved. when the place's choice changes, and not when the page passes the saved state back", async () => {
      const after = {
        ...SHARING_LIVE,
        public_map: granted,
        map_places: { shown: 1, left_out: 0, stored: 1 },
        map_place: { ...SHARING_LIVE.map_place!, size: 8 as const },
      }
      fakeApi(answers({ [PUT]: json(200, after) }))
      let wrapper: ReturnType<typeof mountForm> | null = null
      wrapper = mountForm(
        { ...SHARING_LIVE, public_map: granted, map_places: { shown: 1, left_out: 0, stored: 1 } },
        { onSaved: (state: typeof SHARING_LIVE) => wrapper!.setProps({ state }) },
      )
      await placeSize(wrapper, 8)
      await click(wrapper, 'Save')
      expect(wrapper.text()).toContain('Saved.')
      await placeSize(wrapper, 32)
      expect(wrapper.text()).not.toContain('Saved.')
    })

    it("sends the place's choice with the place's id", async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive()
      await click(wrapper, 'Save')
      expect(body(api)).not.toHaveProperty('place_map')
      await tick(wrapper)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({
        public_map: true,
        place_map: { survey_id: MAP_IN_USE_ID, display: 'area', size: 4 },
        confirm_places: false,
      })
      await placeSize(wrapper, 32)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ place_map: { survey_id: MAP_IN_USE_ID, display: 'area', size: 32 } })
    })

    it('sends no place_map once the box is unticked', async () => {
      const api = fakeApi(answers())
      const wrapper = ticked()
      await click(wrapper, 'Save')
      expect(body(api)).toHaveProperty('place_map')
      await tick(wrapper, false)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ public_map: false })
      expect(body(api)).not.toHaveProperty('place_map')
    })

    it("shows the API's words for a place that changed and loads the page again", async () => {
      fakeApi(answers({ [PUT]: apiError(409, 'place_changed', PLACE_CHANGED) }))
      const wrapper = ticked()
      await click(wrapper, 'Save')
      expect(wrapper.text()).toContain(PLACE_CHANGED)
      expect(wrapper.emitted('reload')).toHaveLength(1)
      expect(wrapper.emitted('saved')).toBeUndefined()
    })

    it('reads the places again for a new place in use, and keeps only the latest answer', async () => {
      const NEW_ID = 'beef0001-si'
      const later = (id: string, description: string) => ({
        ...MAP_ON,
        in_use: id,
        surveys: [...MAP_ON.surveys, { ...MAP_ON.surveys[0], id, description }],
      })
      const slow: ((response: Response) => void)[] = []
      let reads = 0
      const api = fakeApi(
        answers({
          [SURVEYS]: () => (++reads === 1 ? Promise.resolve(json(200, MAP_ON)) : new Promise<Response>((r) => slow.push(r))),
          [PUT]: apiError(409, 'place_changed', PLACE_CHANGED),
        }),
      )
      const wrapper = ticked()
      await flushPromises()
      expect(place(wrapper).text()).toContain('Front of the school')
      await click(wrapper, 'Save')
      // The page read GET /sharing again: another place is in use, one the first read doesn't list
      await wrapper.setProps({ state: { ...SHARING_LIVE, public_map: granted, map_place: { ...SHARING_LIVE.map_place!, survey_id: NEW_ID } } })
      await flushPromises()
      expect(asked(api)).toHaveLength(2)
      expect(place(wrapper).text()).not.toContain('No description')
      slow[0](json(200, later(NEW_ID, 'The new corner')))
      await flushPromises()
      expect(place(wrapper).text()).toContain('The new corner')
      expect(place(wrapper).text()).not.toContain('Front of the school')
    })

    it('does not let a slow read for the old place land after the new one', async () => {
      const NEW_ID = 'beef0002-si'
      const slow: ((response: Response) => void)[] = []
      const api = fakeApi(answers({ [SURVEYS]: () => new Promise<Response>((r) => slow.push(r)) }))
      const wrapper = ticked()
      await wrapper.setProps({ state: { ...SHARING_LIVE, public_map: granted, map_place: { ...SHARING_LIVE.map_place!, survey_id: NEW_ID } } })
      await flushPromises()
      expect(asked(api)).toHaveLength(2)
      const placed = (id: string, description: string) => ({ ...MAP_ON, surveys: [{ ...MAP_ON.surveys[0], id, description }] })
      slow[1](json(200, placed(NEW_ID, 'The new corner')))
      await flushPromises()
      slow[0](json(200, placed(MAP_IN_USE_ID, 'The old place')))
      await flushPromises()
      expect(place(wrapper).text()).toContain('The new corner')
      expect(place(wrapper).text()).not.toContain('The old place')
    })

    it("moves the place's choice to a coarser server choice, and says so", async () => {
      const api = fakeApi(answers())
      const wrapper = ticked()
      expect(placeSizes(wrapper)).toEqual(['4'])
      expect(wrapper.text()).not.toContain(MOVED)
      await pickSize(wrapper, 8)
      expect(placeSizes(wrapper)).toEqual(['8'])
      expect(place(wrapper).text()).toContain(MOVED)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: 'approximate', size: 8, place_map: { display: 'area', size: 8 } })
    })

    it("raises the kept size of a place that isn't shown, and says nothing changed", async () => {
      const api = fakeApi(answers())
      const wrapper = ticked({ map_place: { ...SHARING_LIVE.map_place!, display: 'off', size: 4 } })
      expect(placeRadios(wrapper)).toEqual([NONE])
      await pickSize(wrapper, 8)
      expect(placeRadios(wrapper)).toEqual([NONE])
      expect(wrapper.text()).not.toContain(MOVED)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ place_map: { display: 'off', size: 8 } })
    })

    it('moves it to off when the server receives no location', async () => {
      fakeApi(answers())
      const wrapper = ticked()
      await showChoices(wrapper)
      fieldIn(control(wrapper).element, NONE).click()
      await flushPromises()
      expect(placeRadios(wrapper)).toEqual([NONE])
      expect(place(wrapper).text()).toContain(MOVED)
    })

    it("drops the note once the place's choice is picked by hand", async () => {
      fakeApi(answers())
      const wrapper = ticked()
      await pickSize(wrapper, 8)
      expect(place(wrapper).text()).toContain(MOVED)
      await placeSize(wrapper, 32)
      expect(wrapper.text()).not.toContain(MOVED)
    })

    it('keeps the note when a save is answered places_change and cancelled', async () => {
      fakeApi(answers({ [PUT]: placesChange(1, 0, 0) }))
      const wrapper = ticked()
      await pickSize(wrapper, 8)
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(TITLE)
      await clickInDialog('Cancel')
      expect(place(wrapper).text()).toContain(MOVED)
    })

    it("leaves the place's choice when the server's choice gets finer", async () => {
      fakeApi(answers())
      const wrapper = ticked()
      await pickSize(wrapper, 2)
      expect(placeSizes(wrapper)).toEqual(['4'])
      expect(wrapper.text()).not.toContain(MOVED)
    })

    it('turns the map on at a place with no location by sending off', async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive({ map_place: { ...SHARING_LIVE.map_place!, has_location: false } })
      await tick(wrapper)
      expect(place(wrapper).text()).toContain('This place has no location, so there is nothing to show.')
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ public_map: true, place_map: { survey_id: MAP_IN_USE_ID, display: 'off' } })
    })

    it('says nothing shows yet when no place is in use, and sends no place_map', async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive({ map_place: null })
      await tick(wrapper)
      expect(wrapper.text()).toContain(NO_PLACE_IN_USE)
      expect(wrapper.find(PLACE).exists()).toBe(false)
      expect(asked(api)).toHaveLength(0)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ public_map: true })
      expect(body(api)).not.toHaveProperty('place_map')
    })

    it("starts the place's choice again at the default when the server changes", async () => {
      fakeApi(answers())
      const wrapper = ticked({ location: inForce('approximate', 2), map_place: { ...SHARING_LIVE.map_place!, size: 2 } })
      expect(placeSizes(wrapper)).toEqual(['2'])
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      expect(wrapper.find(PLACE).exists()).toBe(false) // the map was for the old server
      await tick(wrapper)
      expect(placeRadios(wrapper)).toEqual([APPROXIMATE])
      expect(placeSizes(wrapper)).toEqual(['8']) // the device's default
      await place(wrapper).get('.v-expansion-panel-title').trigger('click')
      await flushPromises()
      expect(place(wrapper).text()).toContain('Save the new server first to see what the public map is given.')
    })

    it("gives the place's greyed choices no link, since the server's choice is the control above", async () => {
      fakeApi(answers())
      for (const location of [inForce('approximate', 4), inForce('none')]) {
        const wrapper = ticked({ location })
        await flushPromises()
        expect(place(wrapper).text()).toMatch(/The server (receives a larger area|doesn't receive a location)/)
        expect(place(wrapper).text()).not.toContain('Change what the server receives')
      }
    })

    it('starts at no location when the default is none', async () => {
      fakeApi(answers())
      const wrapper = ticked({ default: { location: 'none', size: 8 } })
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      await tick(wrapper)
      expect(placeRadios(wrapper)).toEqual([NONE])
    })

    it('opens a dialog with a line for each count when a save changes other places', async () => {
      const api = fakeApi(answers({ [PUT]: placesChange(2, 3, 4) }))
      const wrapper = ticked()
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(TITLE)
      expect(dialogText()).toContain('2 places you chose before will show again.')
      expect(dialogText()).toContain("3 places' areas become 0.42 mi (680 m) across, the size the server receives.")
      expect(dialogText()).toContain(
        "4 places shown as their street block are turned off, because the server won't receive the exact location.",
      )
      expect(wrapper.emitted('saved')).toBeUndefined()
      expect(wrapper.text()).not.toContain('Saving this changes what the public map shows.')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(1)
    })

    it('words a count of one in the singular, and leaves out a count of none', async () => {
      fakeApi(answers({ [PUT]: placesChange(1, 1, 0) }))
      const wrapper = ticked()
      await click(wrapper, 'Save')
      expect(dialogText()).toContain('1 place you chose before will show again.')
      expect(dialogText()).toContain("1 place's area becomes 0.42 mi (680 m) across, the size the server receives.")
      expect(dialogText()).not.toContain('street block')
      document.body.replaceChildren()

      fakeApi(answers({ [PUT]: placesChange(0, 0, 1) }))
      const off = ticked()
      await click(off, 'Save')
      expect(dialogText()).toContain(
        "1 place shown as its street block is turned off, because the server won't receive the exact location.",
      )
      expect(dialogText()).not.toContain('will show again')
      expect(dialogText()).not.toContain('area')
    })

    it('says places are turned off because the server won\'t receive a location, when the choice is No location', async () => {
      fakeApi(answers({ [PUT]: placesChange(0, 0, 3) }))
      const wrapper = ticked({ location: inForce('none') })
      await click(wrapper, 'Save')
      expect(dialogText()).toContain("3 places are turned off, because the server won't receive a location.")
      expect(dialogText()).not.toContain('street block')
      document.body.replaceChildren()

      fakeApi(answers({ [PUT]: placesChange(0, 0, 1) }))
      const one = ticked({ location: inForce('none') })
      await click(one, 'Save')
      expect(dialogText()).toContain("1 place is turned off, because the server won't receive a location.")
      expect(dialogText()).not.toContain('street block')
    })

    it('saves again with the confirmation when Save is pressed in the dialog', async () => {
      let tries = 0
      const api = fakeApi(answers({ [PUT]: () => (++tries === 1 ? placesChange(1, 0, 0) : json(200, SHARING_LIVE)) }))
      const wrapper = ticked()
      await placeSize(wrapper, 32)
      await click(wrapper, 'Save')
      const first = body(api) as Record<string, unknown>
      expect(first.confirm_places).toBe(false)
      await clickInDialog('Save')
      const puts = api.sent.filter((r) => r.method === 'PUT')
      expect(puts).toHaveLength(2)
      expect(puts[1].body).toEqual({ ...first, confirm_places: true })
      expect(wrapper.emitted('saved')).toHaveLength(1)
      expect(document.querySelector('.v-overlay--active')).toBeNull()
    })

    it('leaves the form as it was, and sends nothing, when the dialog is cancelled', async () => {
      const api = fakeApi(answers({ [PUT]: placesChange(1, 0, 0) }))
      const wrapper = ticked()
      await placeSize(wrapper, 32)
      await click(wrapper, 'Save')
      await clickInDialog('Cancel')
      expect(document.querySelector('.v-overlay--active')).toBeNull()
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(1)
      expect(placeSizes(wrapper)).toEqual(['32'])
      expect(wrapper.emitted('saved')).toBeUndefined()
      expect(document.activeElement).toBe(button(wrapper, 'Save').element)
    })

    it('puts the focus back on Save after the confirmed save too', async () => {
      let tries = 0
      fakeApi(answers({ [PUT]: () => (++tries === 1 ? placesChange(1, 0, 0) : json(200, SHARING_LIVE)) }))
      const wrapper = ticked()
      await click(wrapper, 'Save')
      await clickInDialog('Save')
      await flushPromises()
      expect(document.activeElement).toBe(button(wrapper, 'Save').element)
    })

    it('names the places in the note under the server, and asks when places are shown', async () => {
      const api = fakeApi(answers())
      // Nothing recorded for the server, but a place is shown: the question is asked
      const wrapper = mountLive({
        location: { location: 'approximate', size: 8, recorded: false, at: null, notice_version: null },
        map_places: { shown: 1, left_out: 0, stored: 1 },
      })
      await field(wrapper, 'Your own ThingsBoard server').setValue()
      await typeInto(field(wrapper, 'Host').element, OWN)
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(CHANGE_SERVER)
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)
    })

    it('shows the box as not live and offers no control while the map is not live', async () => {
      const api = fakeApi(answers())
      const wrapper = mountLive({ public_map_live: false, public_map: granted })
      expect(disabled(wrapper, MAP_BOX)).toBe(false) // already ticked: it can be withdrawn
      expect(wrapper.find(PLACE).exists()).toBe(false)
      expect(asked(api)).toHaveLength(0)
      const off = mountLive({ public_map_live: false })
      expect(disabled(off, MAP_BOX)).toBe(true)
      expect(off.text()).toContain('Not live yet.')
      expect(off.find(PLACE).exists()).toBe(false)
    })
  })

  describe('what is sent', () => {
    const sentAnswers = (urls: string[] = []) => ({
      [SENT]: (request: Request) => {
        urls.push(new URL(request.url).search)
        const query = new URL(request.url).searchParams
        return json(200, sentFor(query.get('location') as Choice['location'], Number(query.get('size')) as Choice['size']))
      },
    })
    const open = async (wrapper: ReturnType<typeof mountForm>) => {
      await control(wrapper).get('.v-expansion-panel-title').trigger('click')
      await flushPromises()
    }
    const panel = (wrapper: ReturnType<typeof mountForm>) => control(wrapper).get('.v-expansion-panel-text')

    it('asks what is sent only when the panel is opened', async () => {
      const urls: string[] = []
      const api = fakeApi(sentAnswers(urls))
      const wrapper = mountForm(SHARING_ON)
      expect(control(wrapper).get('.v-expansion-panel-title').text()).toBe(WHAT_IS_SENT)
      await pickSize(wrapper, 4) // a change while it is closed asks nothing either
      expect(api.sent.filter((r) => r.path === '/api/v1/sharing/preview')).toHaveLength(0)
      await open(wrapper)
      expect(urls).toEqual(['?location=approximate&size=4'])
    })

    const CASES: [string, Choice, string][] = [
      ['none', { location: 'none', size: 8 }, "This place's data, with no latitude or longitude."],
      ['size 4', { location: 'approximate', size: 4 }, `${ROUNDED}, and a 0.42 mi (680 m) area that holds the device.`],
      ['size 8', { location: 'approximate', size: 8 }, `${ROUNDED}, as the database stores it.`],
      ['size 32', { location: 'approximate', size: 32 }, 'A 3.4 mi (5.5 km) area that holds the device, and no rounded location.'],
      ['the exact location', { location: 'exact', size: 8 }, `${ROUNDED}, and its exact location.`],
    ]
    it.each(CASES)('shows the sentence and the data for the choice (%s)', async (_name, choice, sentence) => {
      fakeApi(sentAnswers())
      const wrapper = mountForm({ ...SHARING_ON, location: inForce(choice.location, choice.size) })
      await open(wrapper)
      expect(panel(wrapper).get('p').text()).toBe(sentence)
      const shown = JSON.parse(panel(wrapper).get('pre').text())
      expect(shown).toEqual(sentFor(choice.location, choice.size).payload)
      expect(panel(wrapper).get('pre').text()).toContain('\n  ') // indented
      expect(shown.deployments.deploymentTopLevel).toEqual({ survey_id: SENT_PLACE })
    })

    const NO_WIDTH: [Choice['size'], string][] = [
      [1, `${ROUNDED}, and an area that holds the device.`],
      [2, `${ROUNDED}, and an area that holds the device.`],
      [4, `${ROUNDED}, and an area that holds the device.`],
      [32, 'An area that holds the device, and no rounded location.'],
    ]
    it.each(NO_WIDTH)('says the area without a width when the form has none (size %s)', async (size, sentence) => {
      fakeApi(sentAnswers())
      const wrapper = mountAlone(SharingForm, {
        state: sharingState({ ...SHARING_ON, location: inForce('approximate', size), download: null }),
      })
      await open(wrapper)
      expect(panel(wrapper).get('p').text()).toBe(sentence)
      expect(panel(wrapper).text()).not.toMatch(/\b[Aa] an\b/)
    })

    it('asks again when the choice changes while the panel is open', async () => {
      const urls: string[] = []
      fakeApi(sentAnswers(urls))
      const wrapper = mountForm(SHARING_ON)
      await open(wrapper)
      await pickSize(wrapper, 2)
      await pick(wrapper, EXACT)
      await pick(wrapper, NONE)
      expect(urls).toEqual([
        '?location=approximate&size=8',
        '?location=approximate&size=2',
        '?location=exact&size=2',
        '?location=none&size=2',
      ])
      expect(panel(wrapper).get('p').text()).toBe("This place's data, with no latitude or longitude.")
      await open(wrapper) // closing asks nothing
      await pick(wrapper, APPROXIMATE)
      expect(urls).toHaveLength(4)
    })

    it('keeps only the latest answer', async () => {
      const slow: ((response: Response) => void)[] = []
      fakeApi({
        [SENT]: () => new Promise<Response>((resolve) => slow.push(resolve)),
      })
      const wrapper = mountForm(SHARING_ON)
      await open(wrapper)
      await pick(wrapper, NONE)
      slow[1](json(200, sentFor('none')))
      await flushPromises()
      slow[0](json(200, sentFor('approximate', 8)))
      await flushPromises()
      expect(panel(wrapper).get('p').text()).toBe("This place's data, with no latitude or longitude.")
    })

    it('asks for the choice alone, whatever the protocol', async () => {
      // The preview is for the choice as Traffic Monitor's server is sent it: the protocol is not asked with it, and a
      // change to it while the panel is open asks nothing
      const urls: string[] = []
      fakeApi(sentAnswers(urls))
      const own = mountForm({ ...SHARING_ON, target: 'own', host: OWN, protocol: 'http', location: inForce('exact') })
      await open(own)
      expect(urls).toEqual(['?location=exact&size=8'])
      await own.findComponent({ name: 'VSelect' }).setValue('https')
      await flushPromises()
      expect(urls).toHaveLength(1)
    })

    it('says so when the place in use has no location', async () => {
      fakeApi({ [SENT]: { has_location: false, payload: { deployments: { deploymentTopLevel: { survey_id: '' } } } } })
      const wrapper = mountForm({ ...SHARING_ON, has_location: false })
      await open(wrapper)
      expect(panel(wrapper).text()).toContain('The place in use has no location, so none is sent.')
      expect(panel(wrapper).text()).not.toContain(ROUNDED)
    })

    it("keeps the form working when the preview can't be read", async () => {
      const api = fakeApi({
        [SENT]: apiError(502, 'nodered_error', "Node-RED didn't answer."),
        [PUT]: json(200, SHARING_ON),
      })
      const wrapper = mountForm(SHARING_ON)
      await open(wrapper)
      expect(panel(wrapper).text()).toContain("Node-RED didn't answer.")
      expect(panel(wrapper).find('pre').exists()).toBe(false)
      await click(wrapper, 'Save')
      expect(body(api)).toMatchObject({ location: 'approximate', size: 8 })
      expect(wrapper.text()).toContain('Saved.')
    })
  })

  describe('sharing by file', () => {
    const BY_FILE = 'I send my data by file'
    const MAINTAINER = "Traffic Monitor's server (tb.example.invalid)"
    const BY_FILE_TEXT =
      'Nothing is uploaded, and no access token is needed. You download a copy of your data and send it yourself. Each copy carries the location you choose when you download it.'
    const FILE_SHARE_DATA =
      'The data in each copy you send: counts, speeds, radar and air-quality readings, and whether each sensor was working. Nothing is uploaded.'
    const FILE_LOCATION = 'Each copy carries the location you choose when you download it.'
    const COPY_LISTS = 'A copy lists them no more exactly than its own location.'
    const NOT_SHOWN_BY_FILE =
      "This place isn't on the public map. A copy you send still carries the location you choose for it."
    const MAP_NOT_LIVE = "Sharing by file isn't offered until the public map is live."
    const MAP_BOX = 'Show this device on the public map'
    const PLACE = '[data-part="public-map-place"]'
    const READ = "I've read the notice"
    const TURN_OFF = 'Turn off sharing by file?'
    const TURN_OFF_TEXT =
      "Turning it off clears each place's choice for the public map. A street block can be chosen again only while the device is at the place."
    const NO_MAP: Partial<typeof SHARING_ON> = {
      public_map: { granted: false, at: null, notice_version: null },
      map_places: { shown: 0, left_out: 0, stored: 0 },
    }
    const offered = (wrapper: ReturnType<typeof mountForm>) => wrapper.findAll('label').some((l) => l.text() === BY_FILE)
    const answers = (more: Record<string, unknown> = {}) => ({ [SURVEYS]: MAP_BY_FILE, [PUT]: json(200, SHARING_BY_FILE), ...more })
    const previews = (api: ReturnType<typeof fakeApi>) => api.sent.filter((r) => r.path === '/api/v1/sharing/preview')
    // A new device with the public map live: nothing chosen, no token
    const fresh = () => mountForm({ public_map_live: true })

    it('offers by file only while the public map is live', async () => {
      expect(offered(mountForm(SHARING_ON))).toBe(false)
      expect(offered(mountForm())).toBe(false)
      const live = mountForm(SHARING_LIVE)
      expect(offered(live)).toBe(true)
      expect(checked(live, BY_FILE)).toBe(false)
      expect(live.text()).not.toContain(BY_FILE_TEXT) // said under the choice once it is chosen
      await field(live, BY_FILE).setValue()
      expect(live.text()).toContain(BY_FILE_TEXT)
    })

    it('shows by file when it is in force though the map is not live', () => {
      fakeApi(answers())
      const wrapper = mountForm({ ...SHARING_BY_FILE, public_map_live: false })
      expect(checked(wrapper, BY_FILE)).toBe(true)
      expect(wrapper.text()).toContain(BY_FILE_TEXT)
      expect(checked(wrapper, 'Share data')).toBe(true)
      expect(disabled(wrapper, 'Share data')).toBe(false) // it can be turned off
    })

    it('keeps by file with the map unticked though the map is not live', async () => {
      const api = fakeApi(answers())
      const wrapper = mountForm({ ...SHARING_BY_FILE, public_map_live: false })
      await flushPromises()
      expect(disabled(wrapper, MAP_BOX)).toBe(false) // a ticked box can always be withdrawn
      await field(wrapper, MAP_BOX).setValue(false)
      await click(wrapper, 'Save')
      expect(dialogText()).toBe('')
      expect(body(api)).toMatchObject({ target: 'file', enabled: true, public_map: false, notice_version: null })
    })

    it('does not offer by file in first run', () => {
      expect(offered(mountForm(SHARING_LIVE, { firstRun: true }))).toBe(false)
    })

    it('loads a by-file state with Share data and the map ticked', async () => {
      fakeApi(answers())
      const wrapper = mountForm(SHARING_BY_FILE)
      await flushPromises()
      expect(checked(wrapper, BY_FILE)).toBe(true)
      expect(checked(wrapper, MAINTAINER)).toBe(false)
      expect(checked(wrapper, 'Share data')).toBe(true)
      expect(checked(wrapper, MAP_BOX)).toBe(true)
      expect(wrapper.text()).toContain(FILE_SHARE_DATA)
      expect(wrapper.text()).not.toContain(SHARE_DATA_TEXT)
      expect(wrapper.text()).toContain(`${MAP_TEXT} ${COPY_LISTS}`)
      expect(wrapper.get(PLACE).text()).toContain('Front of the school')
      expect(wrapper.text()).toContain('Read the sharing notice (version 1)') // the notice, as for the server
    })

    it('by file shows no token section and never asks for a token', async () => {
      fakeApi(answers())
      const wrapper = mountForm(SHARING_BY_FILE) // no token set
      expect(wrapper.find('#token').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('Set the access token first.')

      const chosen = fresh()
      expect(disabled(chosen, 'Share data')).toBe(true)
      await field(chosen, BY_FILE).setValue()
      expect(chosen.find('#token').exists()).toBe(false)
      expect(disabled(chosen, 'Share data')).toBe(false)
      expect(chosen.text()).not.toContain('Set the access token first.')
      await field(chosen, 'Share data').setValue(true)
      expect(checked(chosen, 'Share data')).toBe(true)
      await field(chosen, MAINTAINER).setValue() // back to the server: its token again
      expect(chosen.find('#token').exists()).toBe(true)
    })

    it('by file shows a line in place of the location control', async () => {
      const api = fakeApi(answers())
      const wrapper = mountForm(SHARING_BY_FILE)
      await flushPromises()
      const heading = wrapper.findAll('h3').find((h) => h.text() === 'Location')
      expect(heading?.exists()).toBe(true)
      expect(wrapper.text()).toContain(FILE_LOCATION)
      expect(wrapper.text()).not.toContain(HEADING)
      expect(wrapper.text()).not.toContain('Different for this server')
      expect(wrapper.text()).not.toContain(WHAT_IS_SENT)
      expect(wrapper.text()).not.toContain(NO_PLACE)
      expect(previews(api)).toHaveLength(0)
    })

    it('asks nothing of what is sent once by file is chosen, though the panel was open', async () => {
      const api = fakeApi({ ...answers(), [SENT]: json(200, sentFor('approximate', 4)) })
      const wrapper = mountForm(SHARING_LIVE)
      await control(wrapper).get('.v-expansion-panel-title').trigger('click')
      await flushPromises()
      expect(previews(api)).toHaveLength(1)
      await field(wrapper, BY_FILE).setValue()
      await flushPromises()
      expect(wrapper.text()).toContain(FILE_LOCATION)
      expect(previews(api)).toHaveLength(1)
      await field(wrapper, MAINTAINER).setValue() // back: the panel starts closed and asks nothing
      await flushPromises()
      expect(previews(api)).toHaveLength(1)
    })

    it('by file offers the street block for the place in use', async () => {
      fakeApi(answers())
      const wrapper = mountForm(SHARING_BY_FILE) // the place's choice is its street block
      await flushPromises()
      const place = wrapper.get(PLACE).element
      expect(fieldIn(place, EXACT).disabled).toBe(false)
      expect(fieldIn(place, EXACT).checked).toBe(true)
      expect(wrapper.get(PLACE).text()).not.toContain("The server doesn't receive the exact location.")
    })

    it("asks for the place's preview with no location holding it", async () => {
      const queries: string[] = []
      fakeApi(
        answers({
          [`GET /api/v1/surveys/${MAP_IN_USE_ID}/map/preview`]: (request: Request) => {
            queries.push(new URL(request.url).search)
            return json(200, mapPreviewFor(MAP_IN_USE_ID, 'block'))
          },
        }),
      )
      const wrapper = mountForm(SHARING_BY_FILE)
      await flushPromises()
      await wrapper.get(PLACE).get('.v-expansion-panel-title').trigger('click')
      await flushPromises()
      expect(queries).toHaveLength(1)
      const query = new URLSearchParams(queries[0])
      expect(query.get('display')).toBe('exact')
      expect(query.get('location')).toBe('exact')
    })

    it("says a copy still carries a location for a place that isn't shown", async () => {
      fakeApi(answers())
      const wrapper = mountForm({ ...SHARING_BY_FILE, map_place: { ...SHARING_BY_FILE.map_place!, display: 'off' } })
      await flushPromises()
      expect(wrapper.get(PLACE).text()).toContain(NOT_SHOWN_BY_FILE)
    })

    it('by file sends target file and no host', async () => {
      const api = fakeApi(answers())
      // The location and size sent are the device's default, which a by-file save ignores
      const wrapper = mountForm({ ...SHARING_BY_FILE, default: { location: 'approximate', size: 4 } })
      await flushPromises()
      await click(wrapper, 'Save')
      expect(body(api)).toEqual({
        target: 'file',
        host: null,
        protocol: 'https',
        port: null,
        enabled: true,
        location: 'approximate',
        size: 4,
        public_map: true,
        notice_version: null,
        confirm_places: false,
        place_map: { survey_id: MAP_IN_USE_ID, display: 'exact', size: 4 },
      })
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(1)
    })

    it('by file needs the notice read before it is turned on', async () => {
      const api = fakeApi(answers())
      const wrapper = fresh()
      await field(wrapper, BY_FILE).setValue()
      await field(wrapper, 'Share data').setValue(true)
      expect(wrapper.text()).toContain('Read the sharing notice (version 1)')
      expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
      await field(wrapper, READ).setValue(true)
      expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
      await click(wrapper, 'Save')
      expect(body(api)).toEqual({
        target: 'file',
        host: null,
        protocol: 'https',
        port: null,
        enabled: true,
        location: 'approximate',
        size: 8,
        public_map: false,
        notice_version: '1',
        confirm_places: false,
      })
    })

    it('a by-file state that only keeps its choices needs no notice', async () => {
      fakeApi(answers())
      const current = mountForm(SHARING_BY_FILE)
      expect(current.text()).not.toContain(READ)
      expect(button(current, 'Save').attributes('disabled')).toBeUndefined()
      document.body.replaceChildren()

      // Under a changed notice the box is offered, never needed: a default finer than the database's is no choice by file
      const changed = mountForm({ ...SHARING_BY_FILE, notice_current: false, default: { location: 'approximate', size: 2 } })
      expect(changed.text()).toContain(READ)
      expect(checked(changed, READ)).toBe(false)
      expect(button(changed, 'Save').attributes('disabled')).toBeUndefined()
    })

    it('needs the notice to turn the map on by file under a changed notice', async () => {
      fakeApi(answers())
      const wrapper = mountForm({
        ...SHARING_BY_FILE,
        notice_current: false,
        public_map: { granted: false, at: null, notice_version: null },
        map_places: { shown: 0, left_out: 0, stored: 0 },
      })
      expect(button(wrapper, 'Save').attributes('disabled')).toBeUndefined()
      await field(wrapper, MAP_BOX).setValue(true)
      await flushPromises()
      expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()
    })

    it('asks before changing to by file when a choice would be lost', async () => {
      const api = fakeApi(answers())
      const wrapper = mountForm({ ...SHARING_LIVE, default: { location: 'approximate', size: 32 } }) // a location is in force
      await field(wrapper, BY_FILE).setValue()
      await field(wrapper, READ).setValue(true) // switching to by file needs the notice
      await click(wrapper, 'Save')
      expect(dialogText()).toContain('Change the server?')
      expect(dialogText()).toContain(CHANGE_SERVER)
      await clickInDialog('Cancel')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)

      await click(wrapper, 'Save')
      await clickInDialog('Change the server')
      expect(body(api)).toMatchObject({ target: 'file', host: null, enabled: true, location: 'approximate', size: 32 })
    })

    it('asks before changing from by file', async () => {
      const api = fakeApi(answers({ [PUT]: json(200, SHARING_ON) }))
      const wrapper = mountForm(SHARING_BY_FILE) // the map is on
      await field(wrapper, MAINTAINER).setValue()
      await field(wrapper, READ).setValue(true)
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(CHANGE_SERVER)
      expect(dialogText()).not.toContain(TURN_OFF)
      await clickInDialog('Cancel')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)
      document.body.replaceChildren()

      // By file with Share data alone: nothing else would be lost, so nothing is asked
      const alone = mountForm({
        ...SHARING_BY_FILE,
        token: TOKEN_SET,
        public_map: { granted: false, at: null, notice_version: null },
        map_places: { shown: 0, left_out: 0, stored: 0 },
      })
      await field(alone, MAINTAINER).setValue()
      await field(alone, READ).setValue(true)
      await click(alone, 'Save')
      expect(dialogText()).toBe('')
      expect(body(api)).toMatchObject({ target: 'maintainer', enabled: true, notice_version: '1' })
    })

    it('unticking Share data by file unticks the map', async () => {
      const api = fakeApi(answers())
      const wrapper = mountForm(SHARING_BY_FILE)
      await flushPromises()
      await field(wrapper, 'Share data').setValue(false)
      expect(checked(wrapper, MAP_BOX)).toBe(false)
      expect(wrapper.find(PLACE).exists()).toBe(false)
      await click(wrapper, 'Save')
      await clickInDialog('Turn it off')
      expect(body(api)).toMatchObject({ target: 'file', enabled: false, public_map: false, notice_version: null })
      expect(body(api)).not.toHaveProperty('place_map')
    })

    it('asks before turning by file off when a choice for the public map would be lost', async () => {
      const api = fakeApi(answers({ [PUT]: json(200, SHARING_ON) }))
      const wrapper = mountForm(SHARING_BY_FILE) // the map is on, and a place is shown
      await flushPromises()
      await field(wrapper, 'Share data').setValue(false)
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(TURN_OFF)
      expect(dialogText()).toContain(TURN_OFF_TEXT)
      expect(dialogText()).not.toContain('Change the server?')
      await clickInDialog('Cancel')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)

      await click(wrapper, 'Save')
      await clickInDialog('Turn it off')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(1)
      expect(body(api)).toMatchObject({ target: 'file', enabled: false, public_map: false })
      document.body.replaceChildren()

      // A place shown is a choice too, with the map's box already unticked
      const shown = mountForm({ ...SHARING_BY_FILE, public_map: NO_MAP.public_map })
      await flushPromises()
      await field(shown, 'Share data').setValue(false)
      await click(shown, 'Save')
      expect(dialogText()).toContain(TURN_OFF)
    })

    it('asks before turning by file off on a device no longer live when a place still holds a choice', async () => {
      // The map withdrawn and no longer live: no place is shown, but two places hold a choice the save clears
      const notLive = { ...SHARING_BY_FILE, ...NO_MAP, public_map_live: false }
      const api = fakeApi(answers({ [PUT]: json(200, SHARING_ON) }))
      const wrapper = mountForm({ ...notLive, map_places: { shown: 0, left_out: 0, stored: 2 } })
      await flushPromises()
      await field(wrapper, 'Share data').setValue(false)
      await click(wrapper, 'Save')
      expect(dialogText()).toContain(TURN_OFF)
      expect(dialogText()).toContain(TURN_OFF_TEXT)
      await clickInDialog('Cancel')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)

      await click(wrapper, 'Save')
      await clickInDialog('Turn it off')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(1)
      expect(body(api)).toMatchObject({ target: 'file', enabled: false, public_map: false })
      document.body.replaceChildren()

      // With no choice stored, nothing would be lost, so nothing is asked
      const none = mountForm(notLive)
      await flushPromises()
      await field(none, 'Share data').setValue(false)
      await click(none, 'Save')
      expect(dialogText()).toBe('')
      expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(2)
    })

    it('turns by file off without asking when no choice for the public map would be lost', async () => {
      const api = fakeApi(answers({ [PUT]: json(200, SHARING_ON) }))
      const wrapper = mountForm({ ...SHARING_BY_FILE, ...NO_MAP })
      await flushPromises()
      await field(wrapper, 'Share data').setValue(false)
      await click(wrapper, 'Save')
      expect(dialogText()).toBe('')
      expect(body(api)).toMatchObject({ target: 'file', enabled: false, public_map: false })
    })

    it('says the refusal when by file is not offered', async () => {
      fakeApi(answers({ [PUT]: apiError(409, 'map_not_live', MAP_NOT_LIVE) }))
      const wrapper = fresh()
      await field(wrapper, BY_FILE).setValue()
      await field(wrapper, 'Share data').setValue(true)
      await field(wrapper, READ).setValue(true)
      await click(wrapper, 'Save')
      expect(wrapper.text()).toContain(MAP_NOT_LIVE)
      expect(wrapper.emitted('saved')).toBeUndefined()
    })
  })

  it('reads "Save and finish" on the first run', () => {
    expect(button(mountForm({}, { firstRun: true }), 'Save and finish').exists()).toBe(true)
  })
})
