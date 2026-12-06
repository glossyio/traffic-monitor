// The control that asks which location leaves the device: none, an approximate one of five sizes, or the exact one.
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import type { Choice } from '../src/components/areas'
import LocationChoice from '../src/components/LocationChoice.vue'
import { createAppVuetify } from '../src/theme'
import { mountAlone } from './mount'

const AREAS: components['schemas']['AreaSize'][] = [
  { size: 1, across_m: 170 },
  { size: 2, across_m: 340 },
  { size: 4, across_m: 680 },
  { size: 8, across_m: 1360 },
  { size: 32, across_m: 5438 },
]

const NONE_NOTE = "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi."
const NONE = 'No location'
const APPROXIMATE = 'An approximate location'
const EXACT = 'The exact location'
const EXACT_NOTE = "Whoever receives it has the device's exact spot."
const AREA_NOTE =
  "The copy holds an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_SIZES = 'No place this device has been at has a location yet, so the copy holds the database as it is.'
const NO_EXACT = 'No place this device has been at has an exact location yet.'

function mountChoice(props: Record<string, unknown> = {}, slots: Record<string, string> = {}) {
  const wrapper: VueWrapper = mountAlone(LocationChoice, {
    modelValue: { location: 'approximate', size: 8 } satisfies Choice,
    'onUpdate:modelValue': (value: Choice) => wrapper.setProps({ modelValue: value }),
    detailsOpen: false,
    'onUpdate:detailsOpen': (value: boolean) => wrapper.setProps({ detailsOpen: value }),
    areas: [...AREAS],
    unit: 'ft',
    noneNote: NONE_NOTE,
    areaNote: AREA_NOTE,
    noSizesNote: NO_SIZES,
    detailsTitle: 'What this copy holds',
    label: 'Location in this copy',
    ...props,
  }, slots)
  return wrapper
}

const radios = (wrapper: VueWrapper) => wrapper.findAll<HTMLInputElement>('input[type="radio"]')
const radioFor = (wrapper: VueWrapper, label: string) => {
  const found = wrapper.findAll('label').filter((l) => l.text() === label)
  expect(found.length, `one radio labelled "${label}"`).toBe(1)
  return wrapper.get<HTMLInputElement>(`#${found[0].attributes('for')}`)
}
const sizeButtons = (wrapper: VueWrapper) => wrapper.findAll('[data-size]')
const sizeButton = (wrapper: VueWrapper, size: number) => wrapper.get(`[data-size="${size}"]`)
async function pick(wrapper: VueWrapper, label: string) {
  await radioFor(wrapper, label).setValue(true)
  await flushPromises()
}
const value = (wrapper: VueWrapper) => (wrapper.props() as { modelValue: Choice }).modelValue
const detailsOpen = (wrapper: VueWrapper) => (wrapper.props() as { detailsOpen: boolean }).detailsOpen

describe('the location choice', () => {
  beforeEach(() => document.body.replaceChildren())

  it('shows the three choices', () => {
    const wrapper = mountChoice()
    expect(wrapper.findAll('.v-radio .v-label').map((l) => l.text())).toEqual([NONE, APPROXIMATE, EXACT])
    expect(radios(wrapper)).toHaveLength(3)
    expect(radioFor(wrapper, APPROXIMATE).element.checked).toBe(true)
  })

  // The note is smaller text under its choice, the way the approximate choice's note is, and not in brackets
  const noteOf = (wrapper: VueWrapper, text: string) => {
    const found = wrapper.findAll('p').filter((p) => p.text() === text)
    expect(found.length, `one note reading "${text}"`).toBe(1)
    return found[0]
  }
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)

  it("shows each choice's note under it, not in brackets", () => {
    const wrapper = mountChoice()
    for (const label of wrapper.findAll('.v-radio .v-label')) expect(label.text()).not.toMatch(/[()]/)
    const none = noteOf(wrapper, NONE_NOTE)
    const exact = noteOf(wrapper, EXACT_NOTE)
    for (const note of [none, exact]) {
      expect(note.classes()).toContain('text-body-2')
      expect(note.classes()).toContain('ml-8')
    }
    const noneLabel = wrapper.findAll('label').find((l) => l.text() === NONE)!.element
    const approximateLabel = wrapper.findAll('label').find((l) => l.text() === APPROXIMATE)!.element
    const exactLabel = wrapper.findAll('label').find((l) => l.text() === EXACT)!.element
    expect(before(noneLabel, none.element)).toBe(true)
    expect(before(none.element, approximateLabel)).toBe(true)
    expect(before(exactLabel, exact.element)).toBe(true)
  })

  it("shows the exact choice's reason under its note when it is off", () => {
    const wrapper = mountChoice({ exactOff: NO_EXACT })
    const note = noteOf(wrapper, EXACT_NOTE)
    const reason = noteOf(wrapper, NO_EXACT)
    expect(before(note.element, reason.element)).toBe(true)
    expect(reason.classes()).toContain('text-body-2')
    expect(reason.classes()).toContain('ml-8')
  })

  it('shows the sizes and the sample only for an approximate location', async () => {
    const wrapper = mountChoice()
    expect(wrapper.text()).toContain('Area size')
    expect(sizeButtons(wrapper)).toHaveLength(5)
    expect(wrapper.text()).toContain(AREA_NOTE)
    expect(wrapper.find('[data-part="area-sample"]').exists()).toBe(true)
    // The sample is for the chosen size
    expect(wrapper.text()).toContain('About 1,100 homes fit in a circle 0.8 mi (1.4 km) across.')
    await pick(wrapper, NONE)
    expect(wrapper.text()).not.toContain('Area size')
    expect(sizeButtons(wrapper)).toHaveLength(0)
    expect(wrapper.text()).not.toContain(AREA_NOTE)
    expect(wrapper.find('[data-part="area-sample"]').exists()).toBe(false)
    await pick(wrapper, EXACT)
    expect(sizeButtons(wrapper)).toHaveLength(0)
    expect(wrapper.find('[data-part="area-sample"]').exists()).toBe(false)
  })

  it('labels each size in both units, the remembered one first', async () => {
    const wrapper = mountChoice()
    expect(sizeButtons(wrapper).map((b) => b.text())).toEqual([
      '0.11 mi (170 m)',
      '0.21 mi (340 m)',
      '0.42 mi (680 m)',
      '0.8 mi (1.4 km)',
      '3.4 mi (5.4 km)',
    ])
    await wrapper.setProps({ unit: 'm' })
    expect(sizeButtons(wrapper).map((b) => b.text())).toEqual([
      '170 m (0.11 mi)',
      '340 m (0.21 mi)',
      '680 m (0.42 mi)',
      '1.4 km (0.8 mi)',
      '5.4 km (3.4 mi)',
    ])
  })

  it('shows the chosen size as pressed and the others as not', () => {
    const wrapper = mountChoice()
    expect(sizeButtons(wrapper).map((b) => b.attributes('aria-pressed'))).toEqual([
      'false',
      'false',
      'false',
      'true',
      'false',
    ])
  })

  it('choosing a size chooses an approximate location', async () => {
    const wrapper = mountChoice()
    await sizeButton(wrapper, 2).trigger('click')
    expect(value(wrapper)).toEqual({ location: 'approximate', size: 2 })
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([{ location: 'approximate', size: 2 }])
    expect(wrapper.text()).toContain('About 68 homes fit in a circle 0.21 mi (340 m) across.')
  })

  it('keeps the size when another choice is picked and picked back', async () => {
    const wrapper = mountChoice()
    await sizeButton(wrapper, 4).trigger('click')
    await pick(wrapper, NONE)
    expect(value(wrapper)).toEqual({ location: 'none', size: 4 })
    await pick(wrapper, EXACT)
    expect(value(wrapper)).toEqual({ location: 'exact', size: 4 })
    await pick(wrapper, APPROXIMATE)
    expect(value(wrapper)).toEqual({ location: 'approximate', size: 4 })
    expect(sizeButton(wrapper, 4).attributes('aria-pressed')).toBe('true')
  })

  it('shows the reason and no sizes when there are none', async () => {
    const wrapper = mountChoice({ areas: [] })
    expect(wrapper.text()).toContain(NO_SIZES)
    expect(wrapper.text()).not.toContain('Area size')
    expect(wrapper.text()).not.toContain(AREA_NOTE)
    expect(sizeButtons(wrapper)).toHaveLength(0)
    expect(wrapper.find('[data-part="area-sample"]').exists()).toBe(false)
    await pick(wrapper, NONE)
    expect(wrapper.text()).not.toContain(NO_SIZES)
  })

  it('shows nothing in place of the sizes when there are none and no note is given', () => {
    // A page that doesn't know whether any place has a location gives no note: the radio stands alone
    const wrapper = mountChoice({ areas: [], noSizesNote: undefined })
    expect(sizeButtons(wrapper)).toHaveLength(0)
    expect(wrapper.text()).not.toContain(NO_SIZES)
    expect(wrapper.text()).not.toContain('Area size')
    expect(radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')).toBeUndefined()
    expect(value(wrapper)).toEqual({ location: 'approximate', size: 8 })
  })

  it('turns the exact choice off with its reason', () => {
    const wrapper = mountChoice({ exactOff: NO_EXACT })
    expect(wrapper.text()).toContain(NO_EXACT)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(true)
    expect(radioFor(wrapper, NONE).element.disabled).toBe(false)
    expect(radioFor(wrapper, APPROXIMATE).element.disabled).toBe(false)
  })

  it('does not show an exact-off reason when exact is available', () => {
    const wrapper = mountChoice()
    expect(wrapper.text()).not.toContain(NO_EXACT)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
  })

  it('keeps a chosen exact location usable when it is turned off, so it can be left', async () => {
    const wrapper = mountChoice({
      modelValue: { location: 'exact', size: 8 },
      exactOff: NO_EXACT,
    })
    expect(radioFor(wrapper, EXACT).element.checked).toBe(true)
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
    expect(wrapper.text()).toContain(NO_EXACT)
    await pick(wrapper, NONE)
    expect(value(wrapper)).toEqual({ location: 'none', size: 8 })
    expect(radioFor(wrapper, EXACT).element.disabled).toBe(true)
  })

  it('opens and closes the details', async () => {
    const wrapper = mountChoice()
    const title = () => wrapper.get('.v-expansion-panel-title')
    expect(title().text()).toBe('What this copy holds')
    expect(detailsOpen(wrapper)).toBe(false)
    expect(wrapper.text()).not.toContain('Inside the details')
    await title().trigger('click')
    await flushPromises()
    expect(detailsOpen(wrapper)).toBe(true)
    expect(wrapper.emitted('update:detailsOpen')?.at(-1)).toEqual([true])
    await title().trigger('click')
    await flushPromises()
    expect(detailsOpen(wrapper)).toBe(false)
  })

  it('holds the default slot in the details, and shows it when open', async () => {
    const choice: Choice = { location: 'none', size: 8 }
    const props = {
      modelValue: choice,
      areas: AREAS,
      unit: 'ft' as const,
      noneNote: NONE_NOTE,
      areaNote: AREA_NOTE,
      noSizesNote: NO_SIZES,
      detailsTitle: 'What this copy holds',
      label: 'Location in this copy',
    }
    const slots = { default: '<p>Inside the details</p>' }
    const global = { plugins: [createAppVuetify(undefined)] }
    const closed = mount(LocationChoice, { props: { ...props, detailsOpen: false }, slots, global, attachTo: document.body })
    expect(closed.text()).not.toContain('Inside the details')
    const open = mount(LocationChoice, { props: { ...props, detailsOpen: true }, slots, global, attachTo: document.body })
    await flushPromises()
    expect(open.text()).toContain('Inside the details')
    closed.unmount()
    open.unmount()
  })

  it('names the radio group by its label', () => {
    expect(mountChoice().get('[role="radiogroup"]').attributes('aria-label')).toBe('Location in this copy')
    expect(mountChoice({ label: 'Location the server receives' }).get('[role="radiogroup"]').attributes('aria-label')).toBe(
      'Location the server receives',
    )
  })

  it('ties each note to its radio', async () => {
    const wrapper = mountChoice({ exactOff: NO_EXACT })
    const described = (label: string) =>
      (radioFor(wrapper, label).attributes('aria-describedby') ?? '')
        .split(' ')
        .filter(Boolean)
        .map((id) => wrapper.get(`#${id}`).text())
    expect(described(NONE)).toEqual([NONE_NOTE])
    expect(described(APPROXIMATE)).toEqual([AREA_NOTE])
    expect(described(EXACT)).toEqual([EXACT_NOTE, NO_EXACT])
    // The approximate note is described only while it is shown
    await pick(wrapper, NONE)
    expect(radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')).toBeUndefined()
  })

  it('ties the reason there are no sizes to the approximate radio, and leaves the exact note alone without a reason', () => {
    const wrapper = mountChoice({ areas: [] })
    const id = radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')!
    expect(wrapper.get(`#${id}`).text()).toBe(NO_SIZES)
    const exact = radioFor(wrapper, EXACT).attributes('aria-describedby')!
    expect(exact.split(' ')).toHaveLength(1)
    expect(wrapper.get(`#${exact}`).text()).toBe(EXACT_NOTE)
  })

  it('turns everything off when disabled', () => {
    const wrapper = mountChoice({ disabled: true })
    for (const radio of radios(wrapper)) expect(radio.element.disabled).toBe(true)
    for (const button of sizeButtons(wrapper)) expect(button.element.hasAttribute('disabled')).toBe(true)
  })
  describe('for a place', () => {
    const FINER_NOTE = "The server receives a larger area, so the map can't show a smaller one."
    const own = (wrapper: VueWrapper, text: string) => wrapper.findAll('p').filter((p) => p.text() === text)

    it('without the new props the control is as before', () => {
      const wrapper = mountChoice()
      expect(sizeButtons(wrapper).every((b) => !b.element.hasAttribute('disabled'))).toBe(true)
      expect(wrapper.text()).toContain(EXACT_NOTE)
      expect(wrapper.find('a').exists()).toBe(false)
    })

    it('sizes finer than finest are disabled and name the note', () => {
      const wrapper = mountChoice({ finest: 4, finestNote: FINER_NOTE })
      expect(sizeButtons(wrapper).map((b) => b.element.hasAttribute('disabled'))).toEqual([true, true, false, false, false])
      const notes = own(wrapper, FINER_NOTE)
      expect(notes).toHaveLength(1)
      const id = notes[0].attributes('id')!
      for (const size of [1, 2]) expect(sizeButton(wrapper, size).attributes('aria-describedby')).toBe(id)
      for (const size of [4, 8, 32]) expect(sizeButton(wrapper, size).attributes('aria-describedby')).toBeUndefined()
    })

    it('shows the finest note only while a size is disabled', () => {
      expect(own(mountChoice({ finest: 1, finestNote: FINER_NOTE }), FINER_NOTE)).toHaveLength(0)
      expect(own(mountChoice({ finestNote: FINER_NOTE }), FINER_NOTE)).toHaveLength(0)
    })

    it("a disabled size can't be picked by keyboard or click", async () => {
      const wrapper = mountChoice({ finest: 4, finestNote: FINER_NOTE })
      const button = sizeButton(wrapper, 1)
      expect(button.attributes('tabindex')).not.toBe('0')
      ;(button.element as HTMLButtonElement).focus()
      await button.trigger('keydown', { key: 'Enter' })
      await button.trigger('click')
      expect(value(wrapper)).toEqual({ location: 'approximate', size: 8 })
      await sizeButton(wrapper, 4).trigger('click')
      expect(value(wrapper)).toEqual({ location: 'approximate', size: 4 })
    })

    it('exactNote replaces the note', () => {
      const wrapper = mountChoice({ exactNote: 'Its own words.' })
      expect(own(wrapper, 'Its own words.')).toHaveLength(1)
      expect(wrapper.text()).not.toContain(EXACT_NOTE)
      const id = radioFor(wrapper, EXACT).attributes('aria-describedby')!
      expect(wrapper.get(`#${id}`).text()).toBe('Its own words.')
    })

    it('puts the two link slots after the two reasons', () => {
      const wrapper = mountChoice({ exactOff: NO_EXACT, finest: 4, finestNote: FINER_NOTE }, {
        'finest-link': '<a data-part="finest-link" href="#a">Change it</a>',
        'exact-off-link': '<a data-part="exact-off-link" href="#b">Change it too</a>',
      })
      const finestLink = wrapper.get('[data-part="finest-link"]').element
      const finestNote = own(wrapper, FINER_NOTE)[0].element
      expect(before(finestNote, finestLink)).toBe(true)
      const exactLink = wrapper.get('[data-part="exact-off-link"]').element
      expect(before(own(wrapper, NO_EXACT)[0].element, exactLink)).toBe(true)
    })

    it('shows the link slots only while their reasons show', () => {
      const wrapper = mountChoice({ finest: 1 }, {
        'finest-link': '<a data-part="finest-link" href="#a">x</a>',
        'exact-off-link': '<a data-part="exact-off-link" href="#b">y</a>',
      })
      expect(wrapper.find('[data-part="finest-link"]').exists()).toBe(false)
      expect(wrapper.find('[data-part="exact-off-link"]').exists()).toBe(false)
    })

    it('draws no wrapper for the exact slots when none is given', async () => {
      const wrapper = mountChoice({ exactOff: NO_EXACT, modelValue: { location: 'exact', size: 8 } })
      expect(wrapper.findAll('div.ml-8')).toHaveLength(0)
    })

    it('the exact slot shows only while exact is chosen', async () => {
      const wrapper = mountChoice({}, { exact: '<p data-part="under-exact">If no block can be shown</p>' })
      expect(wrapper.find('[data-part="under-exact"]').exists()).toBe(false)
      await pick(wrapper, EXACT)
      const slot = wrapper.get('[data-part="under-exact"]').element
      expect(before(wrapper.get(`#${radioFor(wrapper, EXACT).attributes('aria-describedby')}`).element, slot)).toBe(true)
      await pick(wrapper, NONE)
      expect(wrapper.find('[data-part="under-exact"]').exists()).toBe(false)
    })

    describe('approximateOff', () => {
      const NO_APPROXIMATE = 'No approximate location here.'
      const approximateOff = (props: Record<string, unknown> = {}, slots: Record<string, string> = {}) =>
        mountChoice({ modelValue: { location: 'none', size: 8 }, approximateOff: NO_APPROXIMATE, ...props }, slots)

      it('turns the approximate choice off with its reason, tied to the radio', () => {
        const wrapper = approximateOff()
        expect(radioFor(wrapper, APPROXIMATE).element.disabled).toBe(true)
        expect(radioFor(wrapper, NONE).element.disabled).toBe(false)
        expect(radioFor(wrapper, EXACT).element.disabled).toBe(false)
        const reason = own(wrapper, NO_APPROXIMATE)
        expect(reason).toHaveLength(1)
        expect(radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')).toBe(reason[0].attributes('id'))
      })

      it('keeps a chosen approximate location usable, so it can be left, and names the reason after its note', async () => {
        const wrapper = approximateOff({ modelValue: { location: 'approximate', size: 8 } })
        expect(radioFor(wrapper, APPROXIMATE).element.disabled).toBe(false)
        const ids = radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')!.split(' ')
        expect(ids.map((id) => wrapper.get(`#${id}`).text())).toEqual([AREA_NOTE, NO_APPROXIMATE])
        await pick(wrapper, NONE)
        expect(radioFor(wrapper, APPROXIMATE).element.disabled).toBe(true)
      })

      it('puts its link slot after the reason, and draws nothing for a slot it is not given', () => {
        const linked = approximateOff({}, { 'approximate-off-link': '<a data-part="approx-link" href="#a">Change it</a>' })
        expect(before(own(linked, NO_APPROXIMATE)[0].element, linked.get('[data-part="approx-link"]').element)).toBe(true)
        const bare = approximateOff()
        expect(bare.find('[data-part="approx-link"]').exists()).toBe(false)
        // Without the slots, no wrapper is drawn for them
        expect(bare.findAll('div.ml-8')).toHaveLength(0)
      })

      it('shows nothing without it', () => {
        const wrapper = mountChoice({ modelValue: { location: 'none', size: 8 } })
        expect(radioFor(wrapper, APPROXIMATE).element.disabled).toBe(false)
        expect(radioFor(wrapper, APPROXIMATE).attributes('aria-describedby')).toBeUndefined()
      })
    })

    describe('with a line slot', () => {
      const slots = { line: `<template #line="{ different }"><p data-part="line">Its line{{ different ? ', ticked' : '' }}</p></template>` }
      const withLine = (props: Record<string, unknown> = {}) =>
        mountChoice({ defaultChoice: { location: 'approximate', size: 8 }, differentLabel: 'Show differently', ...props }, slots)

      it('the line slot replaces the line and stays while the box is ticked', async () => {
        const wrapper = withLine()
        expect(wrapper.get('[data-part="line"]').text()).toBe('Its line')
        expect(wrapper.text()).not.toContain('the same as the default')
        await wrapper.get<HTMLInputElement>('input[type="checkbox"]').setValue(true)
        await flushPromises()
        expect(wrapper.get('[data-part="line"]').text()).toBe('Its line, ticked')
        expect(radios(wrapper)).toHaveLength(3)
        expect(wrapper.text()).not.toContain('the same as the default')
      })

      it('sits above the box', () => {
        const wrapper = withLine()
        expect(before(wrapper.get('[data-part="line"]').element, wrapper.get('input[type="checkbox"]').element)).toBe(true)
      })
    })
  })

  describe('with a default', () => {
    const DEFAULT_LINE = 'An approximate location, 0.8 mi (1.4 km), the same as the default'
    const DIFFERENT = 'Different for this server'
    const withDefault = (props: Record<string, unknown> = {}) =>
      mountChoice({ defaultChoice: { location: 'approximate', size: 8 } satisfies Choice, differentLabel: DIFFERENT, ...props })
    const box = (wrapper: VueWrapper) => wrapper.get<HTMLInputElement>('input[type="checkbox"]')
    const line = (wrapper: VueWrapper) => wrapper.findAll('p').filter((p) => p.text() === DEFAULT_LINE)

    it('shows the line and hides the choices when the value is the default', () => {
      const wrapper = withDefault()
      expect(line(wrapper)).toHaveLength(1)
      expect(box(wrapper).element.checked).toBe(false)
      expect(radios(wrapper)).toHaveLength(0)
      expect(sizeButtons(wrapper)).toHaveLength(0)
      expect(wrapper.text()).not.toContain(NONE_NOTE)
      expect(wrapper.find('[role="radiogroup"]').exists()).toBe(false)
    })

    it('shows the choices, ticked, when the value differs from the default', () => {
      const wrapper = withDefault({ modelValue: { location: 'none', size: 8 } })
      expect(box(wrapper).element.checked).toBe(true)
      expect(line(wrapper)).toHaveLength(0)
      expect(wrapper.text()).not.toContain('the same as the default')
      expect(radios(wrapper)).toHaveLength(3)
      expect(radioFor(wrapper, NONE).element.checked).toBe(true)
    })

    it('counts another size as different', () => {
      const wrapper = withDefault({ modelValue: { location: 'approximate', size: 4 } })
      expect(box(wrapper).element.checked).toBe(true)
      expect(sizeButton(wrapper, 4).attributes('aria-pressed')).toBe('true')
    })

    it('ignores the size kept beside none when the default is none', () => {
      const wrapper = withDefault({
        defaultChoice: { location: 'none', size: 8 },
        modelValue: { location: 'none', size: 2 },
      })
      expect(box(wrapper).element.checked).toBe(false)
      expect(wrapper.text()).toContain('No location, the same as the default')
    })

    it('ticking shows the choices, starting at the default', async () => {
      const wrapper = withDefault()
      await box(wrapper).setValue(true)
      await flushPromises()
      expect(radios(wrapper)).toHaveLength(3)
      expect(radioFor(wrapper, APPROXIMATE).element.checked).toBe(true)
      expect(sizeButton(wrapper, 8).attributes('aria-pressed')).toBe('true')
      expect(value(wrapper)).toEqual({ location: 'approximate', size: 8 })
      expect(line(wrapper)).toHaveLength(0)
      // It stays ticked when a choice is made, also when it is the default again
      await pick(wrapper, NONE)
      await pick(wrapper, APPROXIMATE)
      expect(box(wrapper).element.checked).toBe(true)
    })

    it('unticking puts the default back, also from the exact location', async () => {
      const wrapper = withDefault({
        defaultChoice: { location: 'approximate', size: 4 },
        modelValue: { location: 'exact', size: 8 },
      })
      expect(box(wrapper).element.checked).toBe(true)
      await box(wrapper).setValue(false)
      await flushPromises()
      expect(value(wrapper)).toEqual({ location: 'approximate', size: 4 })
      expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([{ location: 'approximate', size: 4 }])
      expect(radios(wrapper)).toHaveLength(0)
      expect(wrapper.text()).toContain('An approximate location, 0.42 mi (680 m), the same as the default')
    })

    it('follows a new default while unticked, and keeps its own choice while ticked', async () => {
      const unticked = withDefault()
      await unticked.setProps({ defaultChoice: { location: 'none', size: 8 } })
      expect(value(unticked)).toEqual({ location: 'none', size: 8 })
      expect(unticked.text()).toContain('No location, the same as the default')
      expect(radios(unticked)).toHaveLength(0)

      const ticked = withDefault({ modelValue: { location: 'approximate', size: 2 } })
      expect(box(ticked).element.checked).toBe(true)
      await ticked.setProps({ defaultChoice: { location: 'none', size: 8 } })
      expect(value(ticked)).toEqual({ location: 'approximate', size: 2 })
      expect(box(ticked).element.checked).toBe(true)
      // Unticking now goes to the new default
      await box(ticked).setValue(false)
      await flushPromises()
      expect(value(ticked)).toEqual({ location: 'none', size: 8 })
    })

    it('names its box by the label it is given', () => {
      const wrapper = withDefault()
      expect(wrapper.findAll('label').map((l) => l.text())).toContain(DIFFERENT)
      const copy = withDefault({ differentLabel: 'Different for this copy' })
      expect(copy.findAll('label').map((l) => l.text())).toContain('Different for this copy')
    })

    it('shows the details panel with the choices hidden', () => {
      const wrapper = withDefault()
      expect(radios(wrapper)).toHaveLength(0)
      expect(wrapper.get('.v-expansion-panel-title').text()).toBe('What this copy holds')
    })

    it('has no line and no box without a default', () => {
      const wrapper = mountChoice()
      expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
      expect(wrapper.text()).not.toContain('the same as the default')
      expect(radios(wrapper)).toHaveLength(3)
    })

    it('leaves the exact choice out when told to', async () => {
      const wrapper = mountChoice({ noExact: true, exactOff: NO_EXACT })
      expect(wrapper.findAll('.v-radio .v-label').map((l) => l.text())).toEqual([NONE, APPROXIMATE])
      expect(wrapper.text()).not.toContain(EXACT_NOTE)
      expect(wrapper.text()).not.toContain(NO_EXACT)
      expect(radios(wrapper)).toHaveLength(2)
      // Also behind a default's box
      const behind = withDefault({ noExact: true, modelValue: { location: 'none', size: 8 } })
      expect(radios(behind)).toHaveLength(2)
    })

    it('turns the box off when disabled', () => {
      const wrapper = withDefault({ disabled: true })
      expect(box(wrapper).element.disabled).toBe(true)
      const ticked = withDefault({ disabled: true, modelValue: { location: 'none', size: 8 } })
      expect(box(ticked).element.disabled).toBe(true)
      for (const radio of radios(ticked)) expect(radio.element.disabled).toBe(true)
    })

    it('says an approximate location with no width when there are no sizes', () => {
      const wrapper = withDefault({ areas: [] })
      expect(wrapper.text()).toContain('An approximate location, the same as the default')
    })
  })

  it('has no details panel without a title', () => {
    const wrapper = mountChoice({ detailsTitle: undefined })
    expect(wrapper.find('.v-expansion-panels').exists()).toBe(false)
    expect(wrapper.find('.v-expansion-panel-title').exists()).toBe(false)
    expect(radios(wrapper)).toHaveLength(3)
  })
})
