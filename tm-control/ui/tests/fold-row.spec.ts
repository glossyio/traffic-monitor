// The row that folds: a heading that holds one button (the title and the part's value), and under it
// the part, which stays in the page while folded. The row holds nothing itself: the parent says whether it is open.
import type { VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { h } from 'vue'
import FoldRow from '../src/components/FoldRow.vue'
import { mountAlone } from './mount'

// A small page around the row, with one field in the default slot, so a spec can set the row's props from outside
const Host = {
  props: ['modelValue', 'name', 'title', 'value', 'level', 'attention', 'boxed'],
  setup(shown: Record<string, unknown>) {
    return () => h(FoldRow, shown as never, { default: () => h('input', { 'data-field': '' }) })
  },
}
const props = { modelValue: false, name: 'street', title: 'The street', value: '1 lane each way', level: 3 }

describe('FoldRow', () => {
  let row: VueWrapper
  beforeEach(() => {
    row = mountAlone(Host, { ...props })
  })

  it('folded, it shows its title and value and hides its part', () => {
    const button = row.find('button')
    expect(button.text()).toContain('The street')
    expect(row.find('[data-row-value]').text()).toBe('1 lane each way')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(row.find(`[id="${button.attributes('aria-controls')}"]`).isVisible()).toBe(false)
  })

  it('a press asks to open, and the part shows when the parent agrees', async () => {
    await row.find('button').trigger('click')
    expect(row.findComponent(FoldRow).emitted('update:modelValue')).toEqual([[true]])
    await row.setProps({ modelValue: true })
    expect(row.find('button').attributes('aria-expanded')).toBe('true')
    expect(row.find('[data-part]').isVisible()).toBe(true)
  })

  it('the title is a heading of the level given', async () => {
    expect(row.find('h3 button').exists()).toBe(true)
    await row.setProps({ level: 2 })
    expect(row.find('h2 button').exists()).toBe(true)
    expect(row.find('h3').exists()).toBe(false)
  })

  it('the mark shows only while folded and attention is asked for', async () => {
    expect(row.find('[aria-label="Needs attention"]').exists()).toBe(false)
    await row.setProps({ attention: true })
    expect(row.find('[aria-label="Needs attention"]').exists()).toBe(true)
    await row.setProps({ modelValue: true })
    expect(row.find('[aria-label="Needs attention"]').exists()).toBe(false)
  })

  it('a screen reader can reach the mark: nothing from it up to the row is aria-hidden', async () => {
    await row.setProps({ attention: true })
    let node: Element | null = row.find('[aria-label="Needs attention"]').element
    expect(node.getAttribute('role')).toBe('img')
    while (node && node !== row.element) {
      expect(node.getAttribute('aria-hidden'), node.outerHTML).not.toBe('true')
      node = node.parentElement
    }
  })

  it('two rows have different ids', () => {
    const both = { render: () => h('div', [h(Host, { ...props }), h(Host, { ...props, name: 'heading' })]) }
    const two = mountAlone(both, {})
    const ids = two.findAll('button').map((b) => b.attributes('aria-controls'))
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBeTruthy()
    expect(ids[0]).not.toBe(ids[1])
  })

  it('the part stays in the page while folded', () => {
    expect(row.find('[data-part]').exists()).toBe(true)
    expect(row.find('[data-field]').exists()).toBe(true)
  })

  it('the row carries its name for the tests that look for it', () => {
    expect(row.find('[data-row="street"]').exists()).toBe(true)
  })

  it('is a plain row with a line above it unless asked for a box', () => {
    const plain = row.get('[data-row="street"]')
    expect(plain.attributes('data-look')).toBe('plain')
    expect(plain.classes()).toContain('border-t')
  })

  it('boxed, it loses the line and keeps everything else', async () => {
    await row.setProps({ boxed: true, attention: true })
    const boxed = row.get('[data-row="street"]')
    expect(boxed.attributes('data-look')).toBe('boxed')
    expect(boxed.classes()).not.toContain('border-t')
    expect(row.find('h3 button').attributes('aria-expanded')).toBe('false')
    expect(row.find('[data-row-value]').text()).toBe('1 lane each way')
    expect(row.find('[aria-label="Needs attention"]').exists()).toBe(true)
    expect(row.find('[data-part]').exists()).toBe(true) // still in the page while folded
  })
})
