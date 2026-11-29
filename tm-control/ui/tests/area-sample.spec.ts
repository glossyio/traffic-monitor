// The drawn sample under the area sizes: a made-up street grid with the chosen size's circle over it.
import { describe, expect, it } from 'vitest'
import AreaSample from '../src/components/AreaSample.vue'
import { mountAlone } from './mount'

const sample = (acrossM: number, unit: 'ft' | 'm' = 'ft') => mountAlone(AreaSample, { acrossM, unit })

describe('the area sample', () => {
  it('draws lots under a small circle and only blocks under the largest', () => {
    expect(sample(680).find('[data-part="lots"]').exists()).toBe(true)
    expect(sample(1360).find('[data-part="lots"]').exists()).toBe(true)
    const largest = sample(5438)
    expect(largest.find('[data-part="blocks"]').exists()).toBe(true)
    expect(largest.find('[data-part="lots"]').exists()).toBe(false)
  })

  it('is a square view 1.25 times the circle across', () => {
    const svg = sample(680).get('svg')
    const [, , width, height] = svg.attributes('viewBox')!.split(' ').map(Number)
    expect(width).toBe(850)
    expect(height).toBe(850)
  })

  it('marks no centre', () => {
    const svg = sample(680).get('svg').element
    expect(svg.querySelectorAll('circle')).toHaveLength(1)
    // Outside the pattern definitions, the circle and plain rectangles that fill the whole view are all there is
    const drawn = [...svg.children].filter((el) => el.tagName !== 'defs')
    expect(drawn.map((el) => el.tagName).sort()).toEqual(['circle', 'rect', 'rect'])
    for (const rect of drawn.filter((el) => el.tagName === 'rect')) {
      expect(rect.getAttribute('x')).toBe('-425')
      expect(rect.getAttribute('width')).toBe('850')
    }
    const circle = svg.querySelector('circle')!
    expect(circle.getAttribute('r')).toBe('340')
  })

  it('says how wide the circle is and how many homes fit', () => {
    const wrapper = sample(680)
    const caption =
      'A made-up street grid, to show the size. About 280 homes fit in a circle 0.42 mi (680 m) across.'
    expect(wrapper.text()).toContain(caption)
    expect(wrapper.get('svg').attributes('role')).toBe('img')
    expect(wrapper.get('svg').attributes('aria-label')).toBe(caption)
    expect(sample(1360, 'm').text()).toContain('About 1,100 homes fit in a circle 1.4 km (0.8 mi) across.')
  })

  it('colours the sample from the theme, not from fixed colours', () => {
    const html = sample(680).html()
    expect(html).toContain('var(--v-theme-')
    expect(html).not.toMatch(/#[0-9a-f]{3,6}\b/i)
  })
})
