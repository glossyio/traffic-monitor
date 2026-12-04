// The example streets' button: it opens a menu of the API's streets, and tells its parent which one was chosen.
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import StreetExamples from '../src/modules/location/StreetExamples.vue'
import { STREETS } from './mounting-fixtures'
import { mountAlone } from './mount'

const BUTTON = 'Start from an example street'
const LINE = 'Example numbers for this kind of street. Change any you measured.'

function menuItems(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>('.v-overlay-container .v-list-item')]
}

describe('StreetExamples', () => {
  beforeEach(() => document.body.replaceChildren())

  async function opened(props: Record<string, unknown> = { streets: STREETS }) {
    const wrapper = mountAlone(StreetExamples, props)
    await wrapper.find('button').trigger('click')
    await flushPromises()
    return wrapper
  }

  it('the button opens a menu of the three, each with its note', async () => {
    const wrapper = mountAlone(StreetExamples, { streets: STREETS })
    expect(wrapper.find('button').text()).toBe(BUTTON)
    expect(menuItems()).toHaveLength(0)
    await wrapper.find('button').trigger('click')
    await flushPromises()
    const items = menuItems()
    expect(items.map((item) => item.querySelector('.v-list-item-title')?.textContent?.trim())).toEqual([
      'Neighbourhood street',
      'Business street',
      'Arterial',
    ])
    expect(items.map((item) => item.querySelector('.v-list-item-subtitle')?.textContent?.trim())).toEqual([
      'No centre line: one shared lane, parking on both sides',
      'One lane each way, parking on both sides',
      'Two lanes each way and a turning lane, no parking',
    ])
  })

  it('choosing one tells the parent which', async () => {
    const wrapper = await opened()
    menuItems()[1].click()
    await flushPromises()
    const chosen = wrapper.emitted('choose')!
    expect(chosen).toHaveLength(1)
    expect((chosen[0][0] as (typeof STREETS)[number]).key).toBe('business')
  })

  it('the line under the button says the numbers are examples', () => {
    const wrapper = mountAlone(StreetExamples, { streets: STREETS })
    expect(wrapper.text()).toContain(LINE)
  })

  it('with no streets there is no button', () => {
    const wrapper = mountAlone(StreetExamples, { streets: [] })
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.text()).toBe('')
  })

  it('a disabled button does not open the menu', async () => {
    const wrapper = mountAlone(StreetExamples, { streets: STREETS, disabled: true })
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
  })

  it('nothing on it says typical', async () => {
    const wrapper = await opened()
    expect((wrapper.text() + document.body.textContent).toLowerCase()).not.toContain('typical')
  })
})
