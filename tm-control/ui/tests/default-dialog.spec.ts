// The default's dialog: the control without the exact location, saved with PUT /sharing/default.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import DefaultDialog from '../src/modules/sharing/DefaultDialog.vue'
import { ADMIN, DOWNLOAD_FACTS, apiError, json, sharingState, signedIn, type SharingState } from './fake-api'
import { clickInDialog, dialogText, mountAlone } from './mount'

const SAVE = 'PUT /api/v1/sharing/default'
const TEXT = "A download and a newly chosen server start here. Changing it doesn't change what a server receives now."
const NEVER_EXACT = 'The exact location is never a default: you choose it where it applies.'
const NONE_NOTE = "Nothing about where the device is; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "A download or a server starts with an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_SIZES = 'No place this device has been at has a location yet.'

const state = (changes: Partial<SharingState> = {}) => sharingState({ download: DOWNLOAD_FACTS, ...changes })

function mountDialog(current = state()) {
  return mountAlone(DefaultDialog, { modelValue: true, state: current }) as VueWrapper
}

const overlay = () => document.querySelector('.v-overlay-container .v-dialog') as HTMLElement
const radio = (label: string) => {
  const found = [...overlay().querySelectorAll('label')].filter((l) => l.textContent?.trim() === label)
  expect(found.length, `one radio labelled "${label}"`).toBe(1)
  return document.getElementById(found[0].getAttribute('for')!) as HTMLInputElement
}
async function pick(label: string) {
  const input = radio(label)
  input.checked = true
  input.dispatchEvent(new Event('input'))
  input.dispatchEvent(new Event('change'))
  await flushPromises()
}
async function size(n: number) {
  ;(overlay().querySelector(`[data-size="${n}"]`) as HTMLElement).click()
  await flushPromises()
}

describe('the default location dialog', () => {
  beforeEach(() => document.body.replaceChildren())

  it('has its title, its words, and the note that the exact location is never a default', () => {
    mountDialog()
    const text = dialogText()
    expect(text).toContain('Default location')
    expect(text).toContain(TEXT)
    expect(text).toContain(NONE_NOTE)
    expect(text).toContain(AREA_NOTE)
    expect(text).toContain(NEVER_EXACT)
    expect(overlay().querySelector('[role="radiogroup"]')?.getAttribute('aria-label')).toBe('Default location')
  })

  it('starts at the default', () => {
    mountDialog(state({ default: { location: 'approximate', size: 2 } }))
    expect(radio('An approximate location').checked).toBe(true)
    expect(overlay().querySelector('[data-size="2"]')?.getAttribute('aria-pressed')).toBe('true')
    // no line and no box: it is the default
    expect(dialogText()).not.toContain('the same as the default')
    expect(overlay().querySelector('input[type="checkbox"]')).toBeNull()
  })

  it('offers no exact location and has no details panel', () => {
    mountDialog()
    expect([...overlay().querySelectorAll('.v-radio .v-label')].map((l) => l.textContent)).toEqual([
      'No location',
      'An approximate location',
    ])
    expect(overlay().querySelector('.v-expansion-panels')).toBeNull()
  })

  it('says why there are no sizes when no place has a location', () => {
    mountDialog(state({ download: { ...DOWNLOAD_FACTS, areas: [] } }))
    expect(dialogText()).toContain(NO_SIZES)
    expect(overlay().querySelector('[data-size]')).toBeNull()
  })

  it('saves the choice and hands back the state', async () => {
    const saved = state({ default: { location: 'approximate', size: 4 } })
    const api = signedIn(ADMIN, { [SAVE]: json(200, saved) })
    const wrapper = mountDialog()
    await size(4)
    await clickInDialog('Save')
    expect(api.sent.find((r) => r.method === 'PUT' && r.path === '/api/v1/sharing/default')?.body).toEqual({
      location: 'approximate',
      size: 4,
    })
    expect(wrapper.emitted('saved')).toEqual([[saved]])
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([false])
  })

  it('saves No location', async () => {
    const api = signedIn(ADMIN, { [SAVE]: json(200, state({ default: { location: 'none', size: 8 } })) })
    mountDialog()
    await pick('No location')
    await clickInDialog('Save')
    expect(api.sent.find((r) => r.method === 'PUT')?.body).toEqual({ location: 'none', size: 8 })
  })

  it('shows a refused save and stays open', async () => {
    signedIn(ADMIN, { [SAVE]: apiError(422, 'invalid', 'That size is not one of the five.') })
    const wrapper = mountDialog()
    await clickInDialog('Save')
    expect(overlay().querySelector('.v-alert')?.textContent).toContain('That size is not one of the five.')
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })

  it('shows a refused save beside Save, outside the text that scrolls', async () => {
    signedIn(ADMIN, { [SAVE]: apiError(422, 'invalid', 'That size is not one of the five.') })
    mountDialog()
    await clickInDialog('Save')
    const alert = overlay().querySelector('.v-alert') as HTMLElement
    expect(alert.closest('.v-card-text')).toBeNull()
    expect(alert.nextElementSibling?.classList.contains('v-card-actions')).toBe(true)
  })

  it('changes nothing when cancelled', async () => {
    const api = signedIn(ADMIN, {})
    const wrapper = mountDialog()
    await size(2)
    await clickInDialog('Cancel')
    expect(api.sent.filter((r) => r.method === 'PUT')).toHaveLength(0)
    expect(wrapper.emitted('saved')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([false])
  })

  it('starts at the default again each time it opens', async () => {
    const wrapper = mountDialog()
    await size(2)
    expect(overlay().querySelector('[data-size="2"]')?.getAttribute('aria-pressed')).toBe('true')
    await wrapper.setProps({ modelValue: false })
    await flushPromises()
    await wrapper.setProps({ modelValue: true })
    await flushPromises()
    expect(overlay().querySelector('[data-size="8"]')?.getAttribute('aria-pressed')).toBe('true')
  })
})
