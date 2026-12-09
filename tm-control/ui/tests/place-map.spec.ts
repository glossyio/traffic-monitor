// The public map's rule for a place, as the form holds it before the API answers, and its words.
import { describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import type { Choice } from '../src/components/areas'
import { held, kindWords, limitFor, lineWords, startWords, toChoice, toMap } from '../src/modules/location/placeMap'

type MapChoice = components['schemas']['MapChoice']
type MapLimit = components['schemas']['MapLimit']

const AREAS: components['schemas']['AreaSize'][] = [
  { size: 1, across_m: 170 },
  { size: 2, across_m: 340 },
  { size: 4, across_m: 680 },
  { size: 8, across_m: 1360 },
  { size: 32, across_m: 5438 },
]

// The server's choice as the backend's Level: "none" is no location, "exact" the exact one, and a level in force with no
// choice (None in the backend) is the database's own approximate level at size 8
const NONE: Choice = { location: 'none', size: 8 }
const EXACT: Choice = { location: 'exact', size: 8 }
const approximate = (size: Choice['size']): Choice => ({ location: 'approximate', size })
const DATABASE: Choice = approximate(8)

describe('the limit for a server choice', () => {
  // The same table as test_the_limit_for_each_level in tm-control/backend/tests/test_public_map.py, a case for a case
  it.each<[string, Choice, 'maintainer' | 'own' | 'file' | null, MapLimit]>([
    ['no location', NONE, 'maintainer', { display: 'off', size: null }],
    ['approximate at 4', approximate(4), 'maintainer', { display: 'area', size: 4 }],
    ['no choice in force', DATABASE, 'maintainer', { display: 'area', size: 8 }],
    ['exact, Traffic Monitor server', EXACT, 'maintainer', { display: 'exact', size: 1 }],
    ['exact, own server', EXACT, 'own', { display: 'area', size: 1 }],
    ['exact, by file', EXACT, 'file', { display: 'exact', size: 1 }],
    ['approximate at 4, by file', approximate(4), 'file', { display: 'area', size: 4 }],
    ['no location, by file', NONE, 'file', { display: 'off', size: null }],
    ['no location, no target', NONE, null, { display: 'off', size: null }],
    ['approximate, no target', approximate(4), null, { display: 'off', size: null }],
    ['exact, no target', EXACT, null, { display: 'off', size: null }],
    ['no choice in force, no target', DATABASE, null, { display: 'off', size: null }],
  ])('%s', (_name, server, target, expected) => {
    expect(limitFor(server, target)).toEqual(expected)
  })
})

describe('what is held to the limit', () => {
  // The same table as test_held_makes_a_choice_no_finer_than_the_level in tm-control/backend/tests/test_public_map.py,
  // a case for a case, the level written as the limit it gives
  const at = (server: Choice, target: 'maintainer' | 'own' | 'file' | null = 'maintainer') => limitFor(server, target)
  it.each<[string, MapChoice, MapLimit, MapChoice]>([
    ['area 2 at approximate 4', { display: 'area', size: 2 }, at(approximate(4)), { display: 'area', size: 4 }],
    ['area 8 at approximate 4', { display: 'area', size: 8 }, at(approximate(4)), { display: 'area', size: 8 }],
    ['exact 2 at approximate 4', { display: 'exact', size: 2 }, at(approximate(4)), { display: 'off', size: 4 }],
    ['off 1 at approximate 4', { display: 'off', size: 1 }, at(approximate(4)), { display: 'off', size: 4 }],
    ['area 8 at no location', { display: 'area', size: 8 }, at(NONE), { display: 'off', size: 8 }],
    ['exact 1 at no location', { display: 'exact', size: 1 }, at(NONE), { display: 'off', size: 1 }],
    ['area 8 at exact, no target', { display: 'area', size: 8 }, at(EXACT, null), { display: 'off', size: 8 }],
    ['exact 1 at exact', { display: 'exact', size: 1 }, at(EXACT), { display: 'exact', size: 1 }],
    ['area 1 at exact', { display: 'area', size: 1 }, at(EXACT), { display: 'area', size: 1 }],
    ['off 2 at exact', { display: 'off', size: 2 }, at(EXACT), { display: 'off', size: 2 }],
    ['exact 2 at exact, own server', { display: 'exact', size: 2 }, at(EXACT, 'own'), { display: 'off', size: 2 }],
    ['area 1 at exact, own server', { display: 'area', size: 1 }, at(EXACT, 'own'), { display: 'area', size: 1 }],
    ['exact 1 at exact, by file', { display: 'exact', size: 1 }, at(EXACT, 'file'), { display: 'exact', size: 1 }],
    ['exact 1 at approximate 4, by file', { display: 'exact', size: 1 }, at(approximate(4), 'file'), { display: 'off', size: 4 }],
    ['area 2 at no choice in force', { display: 'area', size: 2 }, at(DATABASE), { display: 'area', size: 8 }],
    ['area 32 at approximate 8', { display: 'area', size: 32 }, at(approximate(8)), { display: 'area', size: 32 }],
    ['off 1 at approximate 32', { display: 'off', size: 1 }, at(approximate(32)), { display: 'off', size: 32 }],
  ])('%s', (_name, chosen, limit, expected) => {
    expect(held(chosen, limit)).toEqual(expected)
  })
})

describe('the control and the API name a choice differently', () => {
  it('toChoice and toMap are each other\'s inverse', () => {
    for (const map of [
      { display: 'off', size: 4 },
      { display: 'area', size: 32 },
      { display: 'exact', size: 2 },
    ] as MapChoice[]) {
      expect(toMap(toChoice(map))).toEqual(map)
    }
    expect(toChoice({ display: 'off', size: 4 })).toEqual({ location: 'none', size: 4 })
    expect(toChoice({ display: 'area', size: 1 })).toEqual({ location: 'approximate', size: 1 })
    expect(toChoice({ display: 'exact', size: 8 })).toEqual({ location: 'exact', size: 8 })
  })
})

describe('the words', () => {
  it('kindWords names each kind in full', () => {
    expect(kindWords({ display: 'exact', size: 4 }, AREAS, 'ft')).toBe('its street block')
    expect(kindWords({ display: 'area', size: 8 }, AREAS, 'ft')).toBe('an approximate location, 0.8 mi (1.4 km) across')
    expect(kindWords({ display: 'area', size: 8 }, AREAS, 'm')).toBe('an approximate location, 1.4 km (0.8 mi) across')
    expect(kindWords({ display: 'off', size: 8 }, AREAS, 'ft')).toBe('not shown')
    // With no width for the size, the kind alone
    expect(kindWords({ display: 'area', size: 8 }, [], 'ft')).toBe('an approximate location')
  })

  it('lineWords is the deploy review\'s sentence for the choice', () => {
    expect(lineWords({ display: 'exact', size: 4 }, AREAS, 'ft')).toBe(
      'This place will show as its street block, from the exact location.',
    )
    expect(lineWords({ display: 'area', size: 8 }, AREAS, 'ft')).toBe(
      'This place will show as an approximate location, 0.8 mi (1.4 km) across.',
    )
    expect(lineWords({ display: 'area', size: 8 }, [], 'ft')).toBe('This place will show as an approximate location.')
    expect(lineWords({ display: 'off', size: 8 }, AREAS, 'ft')).toBe("This place won't be on the public map.")
  })

  it('startWords says where the choice came from', () => {
    expect(startWords('last_place')).toBe('The same as your last place.')
    expect(startWords('own')).toBe('As you chose for this place before.')
    expect(startWords('default')).toBe('The same as the default.')
  })
})
