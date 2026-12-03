// The words for an area's width and for how many homes fit in it, as the location choice shows them.
import { describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import { areaWords, choiceWords, exactness, homesInside, homesWords, type Choice } from '../src/components/areas'

// The five widths at the docs' example latitude, in whole metres
const WIDTHS = [170, 340, 680, 1360, 5438]

describe('areaWords', () => {
  it('gives miles first for feet, to two decimals under half a mile and one above', () => {
    expect(WIDTHS.map((across) => areaWords(across, 'ft'))).toEqual([
      '0.11 mi (170 m)',
      '0.21 mi (340 m)',
      '0.42 mi (680 m)',
      '0.8 mi (1.4 km)',
      '3.4 mi (5.4 km)',
    ])
  })

  it('gives metric first for metres', () => {
    expect(areaWords(170, 'm')).toBe('170 m (0.11 mi)')
    expect(areaWords(1360, 'm')).toBe('1.4 km (0.8 mi)')
  })

  it('rounds metres to the nearest 10 under a kilometre, and never prints 1000 m', () => {
    expect(areaWords(683, 'm')).toBe('680 m (0.42 mi)')
    expect(areaWords(997, 'm')).toBe('1.0 km (0.6 mi)')
  })
})

describe('homesInside', () => {
  it('counts the lots whose centre is in the circle, on the sample grid', () => {
    expect(WIDTHS.map(homesInside)).toEqual([16, 68, 276, 1092, 17596])
  })
})

describe('homesWords', () => {
  it('keeps two significant figures and a thousands comma', () => {
    expect([16, 68, 276, 1092, 17596].map(homesWords)).toEqual(['16', '68', '280', '1,100', '18,000'])
  })
})

describe('exactness', () => {
  const at = (location: Choice['location'], size: Choice['size'] = 8): Choice => ({ location, size })

  it('orders none, 32, 8, 4, 2, 1, exact from least to most exact', () => {
    const order = [at('none'), at('approximate', 32), at('approximate', 8), at('approximate', 4), at('approximate', 2), at('approximate', 1), at('exact')]
    const ranks = order.map(exactness)
    expect(ranks).toEqual([...ranks].sort((a, b) => a - b))
    expect(new Set(ranks).size).toBe(order.length)
  })

  it('ignores the size kept beside a choice that has none', () => {
    expect(exactness(at('none', 1))).toBe(exactness(at('none', 32)))
    expect(exactness(at('exact', 1))).toBe(exactness(at('exact', 32)))
  })
})

describe('choiceWords', () => {
  const areas: components['schemas']['AreaSize'][] = [
    { size: 4, across_m: 680 },
    { size: 8, across_m: 1360 },
  ]

  it('says no location, whatever size is kept beside it', () => {
    expect(choiceWords({ location: 'none', size: 4 }, areas, 'ft')).toBe('No location')
  })

  it('says an approximate location with its width, in the remembered unit first', () => {
    expect(choiceWords({ location: 'approximate', size: 4 }, areas, 'ft')).toBe('An approximate location, 0.42 mi (680 m)')
    expect(choiceWords({ location: 'approximate', size: 4 }, areas, 'm')).toBe('An approximate location, 680 m (0.42 mi)')
  })

  it('leaves the width out when there is none for the size', () => {
    expect(choiceWords({ location: 'approximate', size: 4 }, [], 'ft')).toBe('An approximate location')
    expect(choiceWords({ location: 'approximate', size: 1 }, areas, 'ft')).toBe('An approximate location')
  })

  it('says the exact location', () => {
    expect(choiceWords({ location: 'exact', size: 8 }, areas, 'ft')).toBe('The exact location')
  })
})
