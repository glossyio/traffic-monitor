// The help button of one field, on the Mounting page and in the Device page's radar settings: a button at the end of
// the field's row that shows the field's help in a paragraph under the row, and hides it again. It holds only whether
// it is open and sends nothing.
import type { VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { h } from 'vue'
import FieldHelp from '../src/components/FieldHelp.vue'
import { mountAlone } from './mount'

// A small page around the component: a plain input in the default slot, one sentence in the help slot
const Host = {
  render: () =>
    h(
      FieldHelp,
      { label: 'Height above the road', helpId: 'h1' },
      { default: () => h('input', { 'aria-describedby': 'h1' }), help: () => 'Use a tape measure.' },
    ),
}

describe('FieldHelp', () => {
  let wrapper: VueWrapper
  beforeEach(() => {
    wrapper = mountAlone(Host, {})
  })

  it('the button is named for its field and starts closed', () => {
    const button = wrapper.find('button')
    expect(button.attributes('aria-label')).toBe('Help: Height above the road')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(button.attributes('aria-controls')).toBe('h1')
    expect(wrapper.find('#h1').isVisible()).toBe(false)
  })

  it('a press shows the help under the field, and another hides it', async () => {
    await wrapper.find('button').trigger('click')
    expect(wrapper.find('#h1').isVisible()).toBe(true)
    expect(wrapper.find('#h1').text()).toBe('Use a tape measure.')
    expect(wrapper.find('button').attributes('aria-expanded')).toBe('true')
    await wrapper.find('button').trigger('click')
    expect(wrapper.find('#h1').isVisible()).toBe(false)
  })

  it('the help stays in the page while it is hidden, so the field can still be described by it', () => {
    expect(wrapper.find('#h1').exists()).toBe(true)
  })

  it('the button is a 44 px target and is not a submit button', () => {
    expect(wrapper.find('button').attributes('type')).toBe('button')
    expect(wrapper.find('button').attributes('style')).toContain('44px')
  })
})
