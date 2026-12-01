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

  // The circle sits on the centre of a block, where the four middle lots meet, so a drawn lot edge or divider would
  // cross exactly at the circle's centre as a faint plus. Lots are drawn as house-sized rectangles inside their lots,
  // and none may reach the view's centre.
  it.each([170, 340, 680, 1360])('draws no line, edge, or junction of the grid at the centre, at %i m', (across) => {
    const svg = sample(across).get('svg').element
    const pattern = svg.querySelector('pattern')!
    const origin = { x: Number(pattern.getAttribute('x')), y: Number(pattern.getAttribute('y')) }
    const step = { x: Number(pattern.getAttribute('width')), y: Number(pattern.getAttribute('height')) }
    // The view's centre, in the pattern tile's own coordinates
    const centre = { x: (((0 - origin.x) % step.x) + step.x) % step.x, y: (((0 - origin.y) % step.y) + step.y) % step.y }
    const lots = [...pattern.querySelectorAll('[data-part="lot"]')]
    expect(lots).toHaveLength(20)
    // A divider or lot line is a path or a line, and would cross the centre however the rectangles sit
    expect(pattern.querySelectorAll('path, line, polyline, polygon')).toHaveLength(0)
    const CLEAR = 3 // metres between a drawn edge and the centre
    for (const lot of lots) {
      const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((name) => Number(lot.getAttribute(name)))
      const nearX = centre.x > x - CLEAR && centre.x < x + w + CLEAR
      const nearY = centre.y > y - CLEAR && centre.y < y + h + CLEAR
      expect(nearX && nearY, `a lot at ${x},${y} reaches the centre`).toBe(false)
    }
    // Nothing else in the tile but the block's own rectangle, which holds the centre inside, edge far off
    const others = [...pattern.children].filter((el) => !lots.includes(el) && el.getAttribute('data-part') !== 'lots')
    expect(others.map((el) => el.tagName)).toEqual(['rect'])
    const block = others[0]
    const [bx, by, bw, bh] = ['x', 'y', 'width', 'height'].map((name) => Number(block.getAttribute(name)))
    expect(centre.x - bx).toBeGreaterThan(CLEAR)
    expect(bx + bw - centre.x).toBeGreaterThan(CLEAR)
    expect(centre.y - by).toBeGreaterThan(CLEAR)
    expect(by + bh - centre.y).toBeGreaterThan(CLEAR)
  })

  it('says how wide the circle is and how many homes fit', () => {
    const wrapper = sample(680)
    const caption =
      'A made-up street grid, to show the size. About 280 homes fit in a circle 0.42 mi (680 m) across.'
    expect(wrapper.text()).toContain(caption)
    expect(wrapper.get('svg').attributes('role')).toBe('img')
    // The figure's one caption is the label, so a screen reader reads it once
    const svg = wrapper.get('svg')
    expect(svg.attributes('aria-label')).toBeUndefined()
    const labelledBy = svg.attributes('aria-labelledby')!
    expect(wrapper.get('figcaption').attributes('id')).toBe(labelledBy)
    expect(wrapper.get('figcaption').text()).toBe(caption)
    expect(sample(1360, 'm').text()).toContain('About 1,100 homes fit in a circle 1.4 km (0.8 mi) across.')
  })

  it('colours the sample from the theme, not from fixed colours', () => {
    const html = sample(680).html()
    expect(html).toContain('var(--v-theme-')
    expect(html).not.toMatch(/#[0-9a-f]{3,6}\b/i)
  })
})
