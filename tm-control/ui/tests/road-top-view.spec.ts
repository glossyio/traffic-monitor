// The road from above on the Mounting page: the unit, the beam as a plain wedge, each lane as a band with its stretch
// as a heavier line, and a key under the road. It draws what it is given and works nothing out.
import { describe, expect, it } from 'vitest'
import type { VueWrapper } from '@vue/test-utils'
import RoadTopView from '../src/modules/location/RoadTopView.vue'
import type { components } from '../src/api/schema'
import { mountAlone } from './mount'

type Aim = components['schemas']['Aim']
type Lane = components['schemas']['Lane']

function lane(kind: Lane['kind'], centre: number, stretch: { from: number; to: number; length: number } | null): Lane {
  return {
    kind,
    centre_m: centre,
    from_m: stretch?.from ?? null,
    to_m: stretch?.to ?? null,
    stretch_m: stretch?.length ?? null,
    angle_deg: null,
    outside: false,
    left_over_percent: null,
  }
}

// A stretch's length is deliberately not `to - from`: the drawing has to show the answer's own number
const INBOUND = lane('inbound', 4, { from: 10, to: 40, length: 14.4 })
const OUTBOUND = lane('outbound', 7.5, { from: 12, to: 60, length: 18.7 })

function aim(lanes: Lane[], extra: Partial<Aim> = {}): Aim {
  return {
    inbound: { angle_deg: 18.9, reads_low_percent: 5, raises_percent: 5.5, stretch_m: null, seconds_at_30_mph: null },
    outbound: { angle_deg: 18.6, reads_low_percent: 5, raises_percent: 5.4, stretch_m: null, seconds_at_30_mph: null },
    lanes,
    range_m: 60,
    beam_across_deg: 20,
    outside: false,
    advice_angle_deg: null,
    advice_distance_m: null,
    steep: false,
    spread_percent: 0,
    error_percent: 0,
    cross_percent: 0,
    street_missing: [],
    ...extra,
  }
}

type Props = { aim: Aim | null; roadAngleDeg: number | null; laneWidthM: number | null; unit: 'ft' | 'm' }

function view(props: Partial<Props> = {}) {
  return mountAlone(RoadTopView, {
    aim: aim([INBOUND, OUTBOUND]),
    roadAngleDeg: 20,
    laneWidthM: 3.5,
    unit: 'ft',
    ...props,
  })
}

function labels(wrapper: VueWrapper): string[] {
  return wrapper.findAll('svg text').map((t) => t.text())
}

function numbers(element: { attributes: (name: string) => string | undefined }, names: string[]): number[] {
  return names.map((name) => Number(element.attributes(name)))
}

function points(text: string): [number, number][] {
  return text
    .trim()
    .split(/\s+/)
    .map((pair) => pair.split(',').map(Number) as [number, number])
}

// Every number the drawing puts on a shape or a label stays inside the viewBox
function insideTheDrawing(wrapper: VueWrapper) {
  const svg = wrapper.find('svg')
  const [, , width, height] = svg.attributes('viewBox')!.split(' ').map(Number)
  expect(Number(svg.attributes('width'))).toBe(300)
  expect(Number(svg.attributes('height'))).toBe(height)
  for (const element of svg.findAll('line, rect, circle, text, polygon, polyline')) {
    const tag = element.element.tagName
    for (const name of ['x', 'x1', 'x2', 'cx']) {
      const value = element.attributes(name)
      if (value === undefined) continue
      expect(Number(value), `${tag} ${name}`).toBeGreaterThanOrEqual(0)
      expect(Number(value), `${tag} ${name}`).toBeLessThanOrEqual(width)
    }
    for (const name of ['y', 'y1', 'y2', 'cy']) {
      const value = element.attributes(name)
      if (value === undefined) continue
      expect(Number(value), `${tag} ${name}`).toBeGreaterThanOrEqual(0)
      expect(Number(value), `${tag} ${name}`).toBeLessThanOrEqual(height)
    }
    if (tag === 'rect') {
      const [x, y, w, h] = numbers(element, ['x', 'y', 'width', 'height'])
      expect(x + w, 'rect right edge').toBeLessThanOrEqual(width)
      expect(y + h, 'rect bottom edge').toBeLessThanOrEqual(height)
    }
    const list = element.attributes('points')
    if (list !== undefined) {
      for (const [x, y] of points(list)) {
        expect(x, `${tag} point x`).toBeGreaterThanOrEqual(0)
        expect(x, `${tag} point x`).toBeLessThanOrEqual(width)
        expect(y, `${tag} point y`).toBeGreaterThanOrEqual(0)
        expect(y, `${tag} point y`).toBeLessThanOrEqual(height)
      }
    }
  }
}

describe('the road from above', () => {
  it('draws a band for each lane, nearest first', () => {
    const near = lane('inbound', 3, { from: 10, to: 40, length: 14.4 })
    const middle = lane('turn', 6.5, null)
    const far = lane('outbound', 10, { from: 12, to: 60, length: 18.7 })
    const wrapper = view({ aim: aim([near, middle, far]) })
    const bands = wrapper.findAll('[data-band]')
    expect(bands).toHaveLength(3)
    // Across the road is up: the nearest lane is the lowest on the page, the farthest the highest
    const tops = bands.map((band) => Number(band.attributes('y')))
    expect(tops[0]).toBeGreaterThan(tops[1])
    expect(tops[1]).toBeGreaterThan(tops[2])
    // The key reads top down, as the bands are seen: the farthest lane first
    expect(labels(wrapper)).toEqual(['Outbound: 61.4 ft', 'Turning', 'Inbound: 47.2 ft'])
    insideTheDrawing(wrapper)
  })

  it("the stretch's label is the answer's stretch_m, in the unit", async () => {
    const wrapper = view()
    expect(labels(wrapper)).toEqual(['Outbound: 61.4 ft', 'Inbound: 47.2 ft'])
    await wrapper.setProps({ unit: 'm' })
    expect(labels(wrapper)).toEqual(['Outbound: 18.70 m', 'Inbound: 14.40 m'])
    // The heavier line is along the band's centre, from from_m to to_m: there is one for each lane with a stretch
    expect(wrapper.findAll('[data-stretch]')).toHaveLength(2)
  })

  it('the heavier lines are placed at one scale from the answer', () => {
    const wrapper = view()
    const [inbound, outbound] = wrapper.findAll('[data-stretch]').map((line) => numbers(line, ['x1', 'x2', 'y1', 'y2']))
    // Both on the unit's scale: the lengths along the road are in the ratio of the answer's from and to
    expect((inbound[1] - inbound[0]) / (outbound[1] - outbound[0])).toBeCloseTo(30 / 48, 6)
    expect(inbound[2]).toBe(inbound[3])
    // The farther lane is higher up
    expect(outbound[2]).toBeLessThan(inbound[2])
  })

  it('a lane outside the beam has no stretch and says so', () => {
    const outside: Lane = { ...lane('outbound', 7.5, null), outside: true }
    const wrapper = view({ aim: aim([INBOUND, outside], { outside: true }) })
    expect(labels(wrapper)).toEqual(["Outbound: outside the beam's strongest part", 'Inbound: 47.2 ft'])
    expect(wrapper.findAll('[data-stretch]')).toHaveLength(1)
    expect(wrapper.findAll('[data-band]')).toHaveLength(2)
    // The one line about a missing height or tilt is not for a street whose lanes the answer places
    expect(wrapper.text()).not.toContain('Enter the radar')
    insideTheDrawing(wrapper)
  })

  it('a turning lane has no stretch and no warning', () => {
    const turn = lane('turn', 7.5, null)
    const wrapper = view({ aim: aim([INBOUND, turn]) })
    expect(labels(wrapper)).toEqual(['Turning', 'Inbound: 47.2 ft'])
    expect(wrapper.findAll('[data-stretch]')).toHaveLength(1)
    expect(wrapper.text()).not.toContain('outside')
    expect(wrapper.text()).not.toContain('Enter the radar')
    // Its band's edges are dashed, and the band has no arrow
    const bands = wrapper.findAll('[data-band]')
    expect(bands[0].attributes('stroke-dasharray')).toBeUndefined()
    expect(bands[1].attributes('stroke-dasharray')).toBeDefined()
    expect(wrapper.findAll('[data-arrow]')).toHaveLength(2)
  })

  it('each traffic lane has an arrow: inbound points left, outbound right', () => {
    const wrapper = view()
    const arrows = wrapper.findAll('[data-arrow]')
    // One at each lane's left end, and one beside each row of the key
    expect(arrows).toHaveLength(4)
    for (const arrow of arrows) {
      // The line runs from its tail to its tip, and the head follows
      const [tail, tip] = points(arrow.attributes('points')!)
      const direction = arrow.attributes('data-arrow')
      expect(tip[0] < tail[0], `an ${direction} arrow points left`).toBe(direction === 'inbound')
    }
  })

  it('with no lanes it draws the beam and the one line', () => {
    const wrapper = view({ aim: aim([]) })
    expect(wrapper.find('svg').exists()).toBe(true)
    expect(wrapper.find('[data-unit]').exists()).toBe(true)
    expect(wrapper.find('[data-beam]').exists()).toBe(true)
    expect(wrapper.findAll('[data-band]')).toHaveLength(0)
    expect(wrapper.text()).toBe("Add the street's lanes to see them here.")
    insideTheDrawing(wrapper)
  })

  it('a street that lacks a fact leaves that line out', () => {
    const wrapper = view({ aim: aim([], { street_missing: ['lane_width_m'] }) })
    expect(wrapper.find('[data-beam]').exists()).toBe(true)
    expect(wrapper.text()).toBe('')
  })

  it('with no angle it shows the one line', () => {
    const wrapper = view({ aim: null, roadAngleDeg: null })
    expect(wrapper.text()).toBe('Enter the angle into the road to see the road from above.')
    expect(wrapper.find('svg').exists()).toBe(false)
    // An answer with no angle gives no aim, so lanes in the answer are not drawn either
    expect(view({ roadAngleDeg: null }).text()).toBe('Enter the angle into the road to see the road from above.')
  })

  it('without a height or a tilt the lanes have no stretch and the line says why', () => {
    const noStretch = [lane('inbound', 4, null), lane('turn', 7.5, null), lane('outbound', 11, null)]
    const wrapper = view({ aim: aim(noStretch) })
    expect(wrapper.findAll('[data-band]')).toHaveLength(3)
    expect(wrapper.findAll('[data-stretch]')).toHaveLength(0)
    expect(labels(wrapper)).toEqual(['Outbound', 'Turning', 'Inbound'])
    expect(wrapper.text()).toContain("Enter the radar's height and tilt to see where the beam meets each lane.")
    expect(wrapper.find('svg').attributes('aria-label')).toContain('Lanes, nearest first: inbound; turning; outbound.')
    insideTheDrawing(wrapper)
  })

  it('seven lanes and a 100 m range stay inside the drawing', () => {
    const lanes = Array.from({ length: 7 }, (_, i) =>
      lane(i % 2 === 0 ? 'inbound' : 'outbound', 3 + i * 3.5, { from: 8 + i, to: 100 - i, length: 90 - 2 * i }),
    )
    const wrapper = view({ aim: aim(lanes, { range_m: 100 }), unit: 'm' })
    expect(wrapper.findAll('[data-band]')).toHaveLength(7)
    expect(wrapper.findAll('[data-stretch]')).toHaveLength(7)
    expect(labels(wrapper)).toHaveLength(7)
    insideTheDrawing(wrapper)
    // The road's part is never taller than 200 px, and the key's seven rows come below it
    const tops = wrapper.findAll('[data-band]').map((band) => Number(band.attributes('y')))
    const unit = Number(wrapper.find('[data-unit]').attributes('y'))
    expect(unit - Math.min(...tops)).toBeLessThanOrEqual(200 + 8)
    // No stretch reaches past the road's right edge, and a stretch to the range reaches it
    for (const line of wrapper.findAll('[data-stretch]')) {
      expect(Number(line.attributes('x2'))).toBeLessThanOrEqual(288)
    }
    // Far lanes and short ones, and the widest street: also inside
    insideTheDrawing(
      view({ aim: aim([lane('inbound', 80, { from: 1, to: 2, length: 1 })], { range_m: 100 }), laneWidthM: 10 }),
    )
    insideTheDrawing(view({ aim: aim(lanes, { range_m: 100 }), roadAngleDeg: 89, unit: 'ft' }))
    insideTheDrawing(view({ aim: aim(lanes, { range_m: 100 }), roadAngleDeg: 0 }))
  })

  it('the wedge leaves the unit at the angle, half the beam either side', () => {
    const wrapper = view({ aim: aim([INBOUND], { beam_across_deg: 20 }), roadAngleDeg: 40 })
    const unit = wrapper.find('[data-unit]')
    const ux = Number(unit.attributes('x')) + Number(unit.attributes('width')) / 2
    const uy = Number(unit.attributes('y')) + Number(unit.attributes('height')) / 2
    const wedge = points(wrapper.find('[data-beam]').attributes('points')!)
    // The unit is one corner, and every other corner lies within half the beam of the angle, the two edges on it
    expect(wedge.some(([x, y]) => Math.abs(x - ux) < 0.1 && Math.abs(y - uy) < 0.1)).toBe(true)
    const degrees = wedge
      .filter(([x, y]) => Math.abs(x - ux) > 0.1 || Math.abs(y - uy) > 0.1)
      .map((p) => (Math.atan2(uy - p[1], p[0] - ux) * 180) / Math.PI)
    expect(Math.min(...degrees)).toBeCloseTo(30, 0)
    expect(Math.max(...degrees)).toBeCloseTo(50, 0)
    insideTheDrawing(wrapper)
  })

  it('the text alternative names the angles and the stretches', async () => {
    const outside: Lane = { ...lane('outbound', 11, null), outside: true }
    const wrapper = view({ aim: aim([INBOUND, lane('turn', 7.5, null), outside]) })
    const svg = wrapper.find('svg')
    expect(svg.attributes('role')).toBe('img')
    expect(svg.attributes('aria-label')).toBe(
      'The road from above. The unit points 20° into the road. Worked out from the angle, inbound traffic is seen at ' +
        '18.9° and outbound at 18.6°. Lanes, nearest first: inbound, 47.2 ft in the beam; turning; outbound, outside ' +
        "the beam's strongest part.",
    )
    await wrapper.setProps({ unit: 'm', aim: aim([]) })
    expect(wrapper.find('svg').attributes('aria-label')).toContain('No lanes are entered.')
    await wrapper.setProps({ aim: aim([INBOUND]) })
    expect(wrapper.find('svg').attributes('aria-label')).toContain('inbound, 14.40 m in the beam')
  })
})
