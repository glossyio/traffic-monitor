// The words for an area's width and for how many homes fit in it, as the location choice shows them.
import { describe, expect, it } from 'vitest'
import { areaWords, homesInside, homesWords } from '../src/components/areas'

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
