// The control for how one place shows on the public map: LocationChoice with the place's words, the server's limit,
// and a preview of what the map is given.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import type { Choice } from '../src/components/areas'
import PlaceMapChoice from '../src/modules/location/PlaceMapChoice.vue'
import { apiError, fakeApi, json, mapPreviewFor } from './fake-api'
import { mountAlone } from './mount'

type MapChoice = components['schemas']['MapChoice']

const PLACE = 'a1b2c3d4-si'
const PREVIEW = `GET /api/v1/surveys/${PLACE}/map/preview`
const AREAS: components['schemas']['AreaSize'][] = [
  { size: 1, across_m: 170 },
  { size: 2, across_m: 340 },
  { size: 4, across_m: 680 },
  { size: 8, across_m: 1360 },
  { size: 32, across_m: 5438 },
]
const NONE = 'No location'
const APPROXIMATE = 'An approximate location'
const EXACT = 'The exact location'
const NONE_NOTE = "This place isn't on the public map. The server still receives what you chose for it."
const AREA_NOTE = 'The map shows a circle this size. Your device is somewhere in it, and can be near its edge.'
const EXACT_NOTE =
  'On the public map, Green Dormer Solutions, LLC shows the street block, never the exact spot. Its server works the block out, and a block can take a while to appear. To see it or have it corrected, contact Green Dormer.'
const FALLBACK = "Until the block is ready, or if it can't be found, show a circle this size:"
const OLD_FALLBACK = 'If no block can be shown:'
const NONE_NOTE_BY_FILE =
  "This place isn't on the public map. A copy you send still carries the location you choose for it."

const FINER_NOTE = "The server receives a larger area, so the map can't show a smaller one."
const NO_EXACT = "The server doesn't receive the exact location."
const CHANGE = 'Change what the server receives'
const NO_LOCATION = 'This place has no location, so there is nothing to show.'
const USED_EXACT_NOTE =
  "The street block is chosen while the device is at the place. If you change it here, it can't be chosen again."
const PANEL = 'What the public map is given'
const NOTHING = 'Nothing about this place.'
const SAVE_FIRST = 'Save the new server first to see what the public map is given.'

function mountMap(props: Record<string, unknown> = {}) {
  // The control may answer while it mounts (a place with no location), before there is a wrapper to give the value to
  let wrapper: VueWrapper | undefined
  const mounted = mountAlone(PlaceMapChoice, {
    modelValue: { display: 'area', size: 8 } satisfies MapChoice,
    'onUpdate:modelValue': (value: MapChoice) => wrapper?.setProps({ modelValue: value }),
    placeId: PLACE,
    areas: [...AREAS],
    limit: { display: 'exact', size: 1 },
    target: 'maintainer',
    unit: 'ft',
    ...props,
  })
  wrapper = mounted
  return mounted
}

// The last value the control gave, which a mount-time answer is, whatever its parent holds
const lastGiven = (wrapper: VueWrapper) => (wrapper.emitted('update:modelValue')?.at(-1) as [MapChoice])[0]

const value = (wrapper: VueWrapper) => (wrapper.props() as { modelValue: MapChoice }).modelValue
const radios = (wrapper: VueWrapper) => wrapper.findAll<HTMLInputElement>('input[type="radio"]')
const radioFor = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll('label').filter((l) => l.text() === label)
  expect(found.length, `one radio labelled "${label}"`).toBe(1)
  return wrapper.get<HTMLInputElement>(`#${found[0].attributes('for')}`)
}
const sizeButton = (wrapper: VueWrapper, size: number) => wrapper.get<HTMLButtonElement>(`[data-size="${size}"]`)
const sizeButtons = (wrapper: VueWrapper) => wrapper.findAll<HTMLButtonElement>('[data-size]')
const noteOf = (wrapper: VueWrapper, text: string) => wrapper.findAll('p').filter((p) => p.text() === text)
async function pick(wrapper: VueWrapper, label: string) {
  await radioFor(wrapper, label).setValue(true)
  await flushPromises()
}
const box = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>('input[type="checkbox"]')
const links = (wrapper: VueWrapper) => wrapper.findAll('a').filter((a) => a.text() === CHANGE)

async function openPanel(wrapper: VueWrapper) {
  await wrapper.get('.v-expansion-panel-title').trigger('click')
  await flushPromises()
}

describe('the control for a place on the public map', () => {
  beforeEach(() => document.body.replaceChildren())

  it("the three choices carry the place's words", () => {
    const wrapper = mountMap()
    expect(wrapper.get('[role="radiogroup"]').attributes('aria-label')).toBe('Public map')
    expect(wrapper.findAll('.v-radio .v-label').map((l) => l.text())).toEqual([NONE, APPROXIMATE, EXACT])
    expect(noteOf(wrapper, NONE_NOTE)).toHaveLength(1)
    expect(noteOf(wrapper, AREA_NOTE)).toHaveLength(1)
    expect(noteOf(wrapper, EXACT_NOTE)).toHaveLength(1)
    // The widths are the place's, in both units
    expect(sizeButtons(wrapper).map((b) => b.text())).toEqual([
      '0.11 mi (170 m)',
      '0.21 mi (340 m)',
      '0.42 mi (680 m)',
      '0.8 mi (1.4 km)',
      '3.4 mi (5.4 km)',
    ])
    expect(wrapper.get('.v-expansion-panel-title').text()).toBe(PANEL)
  })

  it('picking a choice emits the API\'s names for it', async () => {
    const wrapper = mountMap()
    await pick(wrapper, NONE)
    expect(value(wrapper)).toEqual({ display: 'off', size: 8 })
    await pick(wrapper, EXACT)
    expect(value(wrapper)).toEqual({ display: 'exact', size: 8 })
    await pick(wrapper, APPROXIMATE)
    await sizeButton(wrapper, 32).trigger('click')
    expect(value(wrapper)).toEqual({ display: 'area', size: 32 })
  })

  it('a greyed size names its reason and links to the Sharing page', () => {
    const wrapper = mountMap({ limit: { display: 'area', size: 4 } })
    expect(sizeButtons(wrapper).map((b) => b.element.disabled)).toEqual([true, true, false, false, false])
    const note = noteOf(wrapper, FINER_NOTE)
    expect(note).toHaveLength(1)
    expect(sizeButton(wrapper, 1).attributes('aria-describedby')).toBe(note[0].attributes('id'))
    const found = links(wrapper)
    expect(found.length).toBeGreaterThan(0)
    for (const link of found) expect(link.attributes('href')).toBe('/sharing')
  })

  it('in the Sharing form, where the server\'s choice is just above, the reasons stand without a link', () => {
    for (const limit of [
      { display: 'area', size: 4 },
      { display: 'off', size: null },
    ] as const) {
      const wrapper = mountMap({ limit, modelValue: { display: 'off', size: 8 }, noServerLink: true })
      expect(links(wrapper), limit.display).toHaveLength(0)
      expect(wrapper.text()).not.toContain(CHANGE)
    }
    const greyed = mountMap({ limit: { display: 'area', size: 4 }, noServerLink: true })
    expect(noteOf(greyed, FINER_NOTE)).toHaveLength(1)
    expect(noteOf(greyed, NO_EXACT)).toHaveLength(1)
  })

  it('disabled turns off every choice, the sizes, and the fallback sizes', async () => {
    const open = mountMap({ modelValue: { display: 'exact', size: 4 }, disabled: true })
    for (const one of radios(open)) expect(one.element.disabled).toBe(true)
    // The exact choice's fallback sizes
    for (const one of sizeButtons(open)) expect(one.element.disabled).toBe(true)
    const area = mountMap({ modelValue: { display: 'area', size: 4 }, disabled: true })
    for (const one of sizeButtons(area)) expect(one.element.disabled).toBe(true)
    const started = mountMap({ start: { display: 'area', size: 4, source: 'last_place' }, disabled: true })
    expect(box(started).element.disabled).toBe(true)
  })

  it('shows no reason when no size is greyed', () => {
    const wrapper = mountMap({ limit: { display: 'exact', size: 1 } })
    expect(noteOf(wrapper, FINER_NOTE)).toHaveLength(0)
    expect(links(wrapper)).toHaveLength(0)
    expect(noteOf(wrapper, NO_EXACT)).toHaveLength(0)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
  })

  it('the exact choice is greyed with its reason', () => {
    const wrapper = mountMap({ limit: { display: 'area', size: 4 } })
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(true)
    expect(noteOf(wrapper, NO_EXACT)).toHaveLength(1)
    // One link under the sizes' reason and one under the exact choice's
    expect(links(wrapper)).toHaveLength(2)
  })

  it('says what a copy carries when a place is not shown by file', () => {
    const wrapper = mountMap({ target: 'file' })
    expect(noteOf(wrapper, NONE_NOTE_BY_FILE)).toHaveLength(1)
    expect(noteOf(wrapper, NONE_NOTE)).toHaveLength(0)
    // The other targets keep the sentence about the server
    expect(noteOf(mountMap({ target: 'own', limit: { display: 'area', size: 1 } }), NONE_NOTE)).toHaveLength(1)
  })

  it('offers the street block by file', async () => {
    const wrapper = mountMap({ target: 'file', limit: { display: 'exact', size: 1 } })
    expect(radios(wrapper)).toHaveLength(3)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
    await pick(wrapper, EXACT)
    expect(value(wrapper).display).toBe('exact')
  })

  it('heads the fallback sizes with what they are for', () => {
    const wrapper = mountMap({ modelValue: { display: 'exact', size: 8 } })
    expect(noteOf(wrapper, FALLBACK)).toHaveLength(1)
    expect(noteOf(wrapper, OLD_FALLBACK)).toHaveLength(0)
    expect(wrapper.text()).not.toContain(OLD_FALLBACK)
  })

  it('an own server is offered no exact choice', () => {
    const wrapper = mountMap({ limit: { display: 'area', size: 1 }, target: 'own' })
    expect(radios(wrapper)).toHaveLength(2)
    expect(wrapper.text()).not.toContain(EXACT)
    expect(wrapper.text()).not.toContain(EXACT_NOTE)
  })

  describe('a server that receives no location', () => {
    const NO_LOCATION_AT_ALL = "The server doesn't receive a location."
    const none = () => mountMap({ limit: { display: 'off', size: null }, modelValue: { display: 'off', size: 8 } })
    const reasonsOf = (wrapper: VueWrapper, label: string) =>
      (radioFor(wrapper, label).attributes('aria-describedby') ?? '')
        .split(' ')
        .filter(Boolean)
        .map((id) => wrapper.get(`#${id}`).text())

    it('greys both the approximate and the exact choice with its reason', () => {
      const wrapper = none()
      expect(radioFor(wrapper, NONE).element.disabled).toBe(false)
      expect(radioFor(wrapper, NONE).element.checked).toBe(true)
      for (const label of [APPROXIMATE, EXACT]) {
        expect(radioFor(wrapper, label).element.disabled, label).toBe(true)
        expect(reasonsOf(wrapper, label), label).toContain(NO_LOCATION_AT_ALL)
      }
      expect(noteOf(wrapper, NO_LOCATION_AT_ALL)).toHaveLength(2)
      expect(noteOf(wrapper, NO_EXACT)).toHaveLength(0)
    })

    it('links each reason to the Sharing page', () => {
      const found = links(none())
      expect(found).toHaveLength(2)
      for (const link of found) expect(link.attributes('href')).toBe('/sharing')
    })

    it('keeps the value off, at a size the limit does not lower', async () => {
      const wrapper = none()
      await radioFor(wrapper, APPROXIMATE).setValue(true)
      await radioFor(wrapper, EXACT).setValue(true)
      await pick(wrapper, NONE)
      expect(value(wrapper)).toEqual({ display: 'off', size: 8 })
      for (const [next] of wrapper.emitted('update:modelValue') ?? []) expect((next as MapChoice).display).toBe('off')
    })
  })

  it("never lets a size under the limit's be kept beside no location", async () => {
    const wrapper = mountMap({ limit: { display: 'area', size: 4 }, modelValue: { display: 'area', size: 4 } })
    await pick(wrapper, NONE)
    expect(value(wrapper)).toEqual({ display: 'off', size: 4 })
  })

  describe('with a start', () => {
    const START = { display: 'off', size: 4, source: 'last_place' } as const
    const LINE_START = "This place won't be on the public map."
    const LINE_AREA = 'This place will show as an approximate location, 0.8 mi (1.4 km) across.'

    it('shows the line, where it came from, and the box, with the choices closed', () => {
      const wrapper = mountMap({ start: START, modelValue: { display: 'off', size: 4 } })
      expect(noteOf(wrapper, LINE_START)).toHaveLength(1)
      expect(noteOf(wrapper, 'The same as your last place.')).toHaveLength(1)
      expect(wrapper.findAll('label').map((l) => l.text())).toContain('Show this place differently')
      expect(box(wrapper).element.checked).toBe(false)
      expect(radios(wrapper)).toHaveLength(0)
    })

    it('opens the choices when ticked, keeping the kind line and dropping where it came from', async () => {
      const wrapper = mountMap({ start: START, modelValue: { display: 'off', size: 4 } })
      await box(wrapper).setValue(true)
      await flushPromises()
      expect(radios(wrapper)).toHaveLength(3)
      expect(noteOf(wrapper, LINE_START)).toHaveLength(1)
      expect(noteOf(wrapper, 'The same as your last place.')).toHaveLength(0)
      await pick(wrapper, APPROXIMATE)
      await sizeButton(wrapper, 8).trigger('click')
      expect(noteOf(wrapper, LINE_AREA)).toHaveLength(1)
      expect(noteOf(wrapper, LINE_START)).toHaveLength(0)
    })

    it('unticking puts the start back', async () => {
      const wrapper = mountMap({ start: START, modelValue: { display: 'area', size: 8 } })
      expect(box(wrapper).element.checked).toBe(true)
      expect(noteOf(wrapper, LINE_AREA)).toHaveLength(1)
      await box(wrapper).setValue(false)
      await flushPromises()
      expect(value(wrapper)).toEqual({ display: 'off', size: 4 })
      expect(noteOf(wrapper, LINE_START)).toHaveLength(1)
      expect(noteOf(wrapper, 'The same as your last place.')).toHaveLength(1)
      expect(radios(wrapper)).toHaveLength(0)
    })

    it.each([
      ['own', 'As you chose for this place before.'],
      ['default', 'The same as the default.'],
    ] as const)('says where a %s start came from', (source, words) => {
      const wrapper = mountMap({ start: { ...START, source }, modelValue: { display: 'off', size: 4 } })
      expect(noteOf(wrapper, words)).toHaveLength(1)
    })

    it('names the exact location in full', () => {
      const wrapper = mountMap({
        start: { display: 'exact', size: 4, source: 'own' },
        modelValue: { display: 'exact', size: 4 },
      })
      expect(noteOf(wrapper, 'This place will show as its street block, from the exact location.')).toHaveLength(1)
    })

    it('without a start the choices are open and there is no line or box', () => {
      const wrapper = mountMap()
      expect(radios(wrapper)).toHaveLength(3)
      expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('This place will show as')
    })
  })

  describe('under the exact choice', () => {
    it('shows the fallback size, which is the value\'s size', async () => {
      const wrapper = mountMap({ modelValue: { display: 'exact', size: 8 } })
      expect(noteOf(wrapper, FALLBACK)).toHaveLength(1)
      expect(sizeButtons(wrapper)).toHaveLength(5)
      expect(sizeButton(wrapper, 8).attributes('aria-pressed')).toBe('true')
      await sizeButton(wrapper, 2).trigger('click')
      expect(value(wrapper)).toEqual({ display: 'exact', size: 2 })
      expect(sizeButton(wrapper, 2).attributes('aria-pressed')).toBe('true')
    })

    it('greys no fallback size, because the exact choice is on offer only where none is finer', () => {
      const wrapper = mountMap({ modelValue: { display: 'exact', size: 8 }, limit: { display: 'exact', size: 1 } })
      expect(sizeButtons(wrapper).map((b) => b.element.disabled)).toEqual([false, false, false, false, false])
    })

    it('shows no fallback while another choice is on', async () => {
      const wrapper = mountMap()
      expect(noteOf(wrapper, FALLBACK)).toHaveLength(0)
      await pick(wrapper, NONE)
      expect(noteOf(wrapper, FALLBACK)).toHaveLength(0)
    })
  })

  describe('a place with no location', () => {
    it('shows the sentence and no choices, and its value is off', async () => {
      const wrapper = mountMap({ areas: [], modelValue: { display: 'area', size: 2 }, limit: { display: 'area', size: 4 } })
      await flushPromises()
      expect(noteOf(wrapper, NO_LOCATION)).toHaveLength(1)
      expect(radios(wrapper)).toHaveLength(0)
      expect(sizeButtons(wrapper)).toHaveLength(0)
      expect(lastGiven(wrapper)).toEqual({ display: 'off', size: 4 })
    })

    it('keeps a size that is already large enough, and falls back to 8 with no limit', async () => {
      const kept = mountMap({ areas: [], modelValue: { display: 'exact', size: 32 }, limit: { display: 'area', size: 4 } })
      await flushPromises()
      expect(lastGiven(kept)).toEqual({ display: 'off', size: 32 })
      const unlimited = mountMap({ areas: [], modelValue: { display: 'area', size: 2 }, limit: { display: 'off', size: null } })
      await flushPromises()
      expect(lastGiven(unlimited)).toEqual({ display: 'off', size: 8 })
    })

    it('says nothing new when the value is already off at a size that is allowed', async () => {
      const wrapper = mountMap({ areas: [], modelValue: { display: 'off', size: 8 }, limit: { display: 'area', size: 4 } })
      await flushPromises()
      expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    })
  })

  describe('a used place', () => {
    it('is offered no exact choice when it is not shown that way', () => {
      const wrapper = mountMap({ usedPlace: true, modelValue: { display: 'area', size: 4 } })
      expect(radios(wrapper)).toHaveLength(2)
      expect(wrapper.text()).not.toContain(EXACT)
    })

    it('is offered the exact choice while it is shown that way, with its warning, until a save', async () => {
      const wrapper = mountMap({ usedPlace: true, modelValue: { display: 'exact', size: 4 } })
      expect(radios(wrapper)).toHaveLength(3)
      expect(radioFor(wrapper, EXACT).element.checked).toBe(true)
      expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
      // Its note says it can't be chosen again, in place of the choice's own
      expect(noteOf(wrapper, USED_EXACT_NOTE)).toHaveLength(1)
      expect(noteOf(wrapper, EXACT_NOTE)).toHaveLength(0)
      // Looking at another choice doesn't lock it: the API takes the block back until the save
      await pick(wrapper, NONE)
      expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
      expect(noteOf(wrapper, USED_EXACT_NOTE)).toHaveLength(1)
      await pick(wrapper, EXACT)
      expect(value(wrapper)).toEqual({ display: 'exact', size: 4 })
      expect(wrapper.text()).not.toContain(CHANGE)
    })

    it('a planned or in-use place keeps the exact choice as any other', () => {
      const wrapper = mountMap({ modelValue: { display: 'area', size: 4 } })
      expect(radios(wrapper)).toHaveLength(3)
      expect(noteOf(wrapper, EXACT_NOTE)).toHaveLength(1)
    })
  })

  describe('the panel', () => {
    const asked: string[] = []
    function serve(answer: (request: Request) => Response | Promise<Response>) {
      asked.length = 0
      return fakeApi({
        [PREVIEW]: (request) => {
          asked.push(new URL(request.url).search)
          return answer(request)
        },
      })
    }
    const queryOf = (search: string) => Object.fromEntries(new URLSearchParams(search))

    it('asks the preview for the choice as it stands, once opened', async () => {
      serve(() => json(200, mapPreviewFor(PLACE)))
      const wrapper = mountMap()
      await flushPromises()
      expect(asked).toEqual([])
      await openPanel(wrapper)
      expect(asked.map(queryOf)).toEqual([{ display: 'area', size: '8' }])
      // A change while it is open asks again; a size is part of the choice
      await sizeButton(wrapper, 2).trigger('click')
      await flushPromises()
      expect(asked.map(queryOf).at(-1)).toEqual({ display: 'area', size: '2' })
      await pick(wrapper, NONE)
      expect(asked.map(queryOf).at(-1)).toEqual({ display: 'off', size: '2' })
    })

    it('passes the server as location and location_size when it is given', async () => {
      serve(() => json(200, mapPreviewFor(PLACE)))
      const server: Choice = { location: 'approximate', size: 4 }
      const wrapper = mountMap({ server })
      await openPanel(wrapper)
      expect(asked.map(queryOf)).toEqual([{ display: 'area', size: '8', location: 'approximate', location_size: '4' }])
      await wrapper.setProps({ server: { location: 'exact', size: 8 } })
      await flushPromises()
      expect(asked.map(queryOf).at(-1)).toEqual({ display: 'area', size: '8', location: 'exact', location_size: '8' })
    })

    it("shows the answer's entry for the place as lines", async () => {
      serve(() => json(200, mapPreviewFor(PLACE, 'area', 341)))
      const wrapper = mountMap()
      await openPanel(wrapper)
      const text = wrapper.get('.v-expansion-panel-text').text()
      expect(text).toContain('mode: area')
      expect(text).toContain('lat: 45')
      expect(text).toContain('lon: -122')
      expect(text).toContain('radius_m: 341')
      expect(text).not.toContain(NOTHING)
    })

    it('the panel says when nothing is given', async () => {
      serve(() => json(200, mapPreviewFor(PLACE, null)))
      const wrapper = mountMap({ modelValue: { display: 'off', size: 8 } })
      await openPanel(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toBe(NOTHING)
    })

    it('says nothing is given when the answer has no entry for the place', async () => {
      serve(() => json(200, { listed: true, payload: { public_map: { places: { other: { mode: 'area', lat: 45, lon: -122, radius_m: 1 } } } } }))
      const wrapper = mountMap()
      await openPanel(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toBe(NOTHING)
    })

    it("a failed preview shows the API's message", async () => {
      serve(() => apiError(422, 'invalid', 'A place can\'t show more exactly than the server receives.'))
      const wrapper = mountMap()
      await openPanel(wrapper)
      expect(wrapper.get('.v-expansion-panel-text').text()).toContain(
        "A place can't show more exactly than the server receives.",
      )
    })

    it('keeps only the latest answer', async () => {
      let release: (() => void) | null = null
      let calls = 0
      serve(() => {
        calls++
        if (calls === 1) {
          return new Promise<Response>((resolve) => {
            release = () => resolve(json(200, mapPreviewFor(PLACE, 'area', 111)))
          })
        }
        return json(200, mapPreviewFor(PLACE, 'area', 222))
      })
      const wrapper = mountMap()
      await openPanel(wrapper)
      await sizeButton(wrapper, 2).trigger('click')
      await flushPromises()
      release!()
      await flushPromises()
      const text = wrapper.get('.v-expansion-panel-text').text()
      expect(text).toContain('radius_m: 222')
      expect(text).not.toContain('radius_m: 111')
    })

    it('asks nothing while the server is changing, and says to save it first', async () => {
      serve(() => json(200, mapPreviewFor(PLACE)))
      const wrapper = mountMap({ server: { location: 'approximate', size: 4 }, serverChanging: true })
      await openPanel(wrapper)
      expect(asked).toEqual([])
      expect(wrapper.get('.v-expansion-panel-text').text()).toBe(SAVE_FIRST)
      // Once it is saved, the panel asks
      await wrapper.setProps({ serverChanging: false })
      await flushPromises()
      expect(asked).toHaveLength(1)
    })

    it('has no panel for a place with no location', () => {
      const wrapper = mountMap({ areas: [] })
      expect(wrapper.find('.v-expansion-panel-title').exists()).toBe(false)
    })
  })
})
