// A section's heading, and the help button beside it that shows a short paragraph under the heading.
import { describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import SectionHeading from '../src/components/SectionHeading.vue'
import { mountAlone } from './mount'

const HELP = 'The hotspot is the unit\'s own Wi-Fi network.'

describe('SectionHeading', () => {
  it('is an h2 by default and an h3 when asked, with no help button unless there is help', async () => {
    const heading = mountAlone(SectionHeading, { title: 'Hotspot' })
    expect(heading.get('h2').text()).toBe('Hotspot')
    expect(heading.find('button').exists()).toBe(false)
    expect(heading.find('[data-section-help]').exists()).toBe(false)
    await heading.setProps({ level: 3 })
    expect(heading.get('h3').text()).toBe('Hotspot')
    expect(heading.find('h2').exists()).toBe(false)
  })

  it('with help, a button beside the heading shows the paragraph, which stays in the page while hidden', async () => {
    const heading = mountAlone(SectionHeading, { title: 'Hotspot' }, { help: HELP })
    const button = heading.get('button')
    const help = heading.get('[data-section-help]')
    expect(button.attributes('aria-label')).toBe('Help: Hotspot')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(button.attributes('aria-controls')).toBe(help.attributes('id'))
    expect(help.text()).toBe(HELP)
    expect(help.isVisible()).toBe(false)
    await button.trigger('click')
    expect(button.attributes('aria-expanded')).toBe('true')
    expect(help.isVisible()).toBe(true)
    await button.trigger('click')
    expect(help.isVisible()).toBe(false)
  })

  it('keeps the button out of the heading, so a screen reader reads the heading alone', () => {
    const heading = mountAlone(SectionHeading, { title: 'Hotspot' }, { help: HELP })
    expect(heading.get('h2').find('button').exists()).toBe(false)
    expect(heading.get('h2').text()).toBe('Hotspot')
  })

  it('two on one page have different ids', () => {
    const both = { render: () => h('div', [1, 2].map(() => h(SectionHeading, { title: 'A' }, { help: () => HELP }))) }
    const ids = mountAlone(both, {}).findAll('[data-section-help]').map((p) => p.attributes('id'))
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBeTruthy()
    expect(ids[0]).not.toBe(ids[1])
  })

  it("puts a page's own class and id on its root, with help or without", () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    for (const slots of [{ help: HELP }, undefined]) {
      const heading = mountAlone(SectionHeading, { title: 'Power', id: 'power', class: 'mt-8' }, slots)
      expect(heading.element.id).toBe('power')
      expect(heading.classes()).toContain('mt-8')
      expect(heading.get('#power').find('h2').exists()).toBe(true)
    }
    expect(warn).not.toHaveBeenCalled()
    warn.mockRestore()
  })
})
