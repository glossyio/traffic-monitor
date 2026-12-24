// The top of a page: its title, the menu's word, and one line on what you can do there.
import { describe, expect, it, vi } from 'vitest'
import PageHead from '../src/components/PageHead.vue'
import { mountAlone } from './mount'

const LINE = "Check this unit's clock, and set its time and time zone."

describe('PageHead', () => {
  it("draws the title as the page's h1 and the line straight after it", () => {
    const head = mountAlone(PageHead, { title: 'Date and time', line: LINE })
    expect(head.get('h1').text()).toBe('Date and time')
    expect(head.get('[data-page-line]').text()).toBe(LINE)
    expect(head.get('h1').element.nextElementSibling).toBe(head.get('[data-page-line]').element)
  })

  it('with no line it is the title alone, spaced as the pages space it today', () => {
    const head = mountAlone(PageHead, { title: 'Users' })
    expect(head.find('[data-page-line]').exists()).toBe(false)
    expect(head.get('h1').classes()).toEqual(expect.arrayContaining(['text-h5', 'text-primary', 'mb-6']))
  })

  it("puts a page's own class and id on its root, with a line or without", () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    for (const line of [LINE, undefined]) {
      const head = mountAlone(PageHead, { title: 'Users', line, id: 'top', class: 'mt-8' })
      expect(head.element.id).toBe('top')
      expect(head.classes()).toContain('mt-8')
      expect(head.get('#top').find('h1').exists()).toBe(true)
    }
    expect(warn).not.toHaveBeenCalled()
    warn.mockRestore()
  })
})
