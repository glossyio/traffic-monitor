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

function mountChoice(props: Record<string, unknown> = {}) {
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
  })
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
})
