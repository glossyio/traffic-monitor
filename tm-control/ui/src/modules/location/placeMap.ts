// How a place shows on the public map, in the words and names the pages use. The API names a choice `display` (`off`,
// `area`, `exact`) and a size; the location control (`LocationChoice`) names the same decision `none`, `approximate`,
// and `exact`, because it is one question: how much of the location leaves the device. Here are the two names' meeting,
// the rule that holds a choice to what the server receives, and the sentences about it.
//
// `limitFor` and `held` are the API's rule (`limit` and `held` in `modules/sharing/public_map.py`) for a server choice
// the form hasn't saved, which the API can't be asked about yet. The API's answer wins everywhere it gives one: a saved
// state's `limit` is used as it comes, and this rule only stands in for a choice that is still on the form. Their spec
// is the backend's own table of cases.
import type { components } from '../../api/schema'
import { areaWords, type Choice } from '../../components/areas'
import type { Unit } from './lengths'

export type MapChoice = components['schemas']['MapChoice']
export type MapLimit = components['schemas']['MapLimit']
export type MapStart = components['schemas']['MapStart']
export type MapState = components['schemas']['MapState']

type AreaSize = components['schemas']['AreaSize']

export function toChoice(map: { display: MapChoice['display']; size: MapChoice['size'] }): Choice {
  const location = map.display === 'off' ? 'none' : map.display === 'area' ? 'approximate' : 'exact'
  return { location, size: map.size }
}

export function toMap(choice: Choice): MapChoice {
  const display = choice.location === 'none' ? 'off' : choice.location === 'approximate' ? 'area' : 'exact'
  return { display, size: choice.size }
}

// The most exact display a server's choice lets the map show. No location, and no server to send to, allow `off` only;
// an approximate location allows an area no finer than its size; the exact location allows the street block on Traffic
// Monitor's server and by file (the same notice applies to both, and each copy holds the list to its own choice), and an
// area at the finest size on an operator's own.
export function limitFor(server: Choice, target: MapState['target'] | null): MapLimit {
  if (target === null || server.location === 'none') return { display: 'off', size: null }
  if (server.location === 'exact') return { display: target === 'own' ? 'area' : 'exact', size: 1 }
  return { display: 'area', size: server.size }
}

// `chosen` made no finer than the limit: off under no limit, a size no smaller than the limit's, and the street block
// only where the limit is the street block. A smaller size is a finer area.
export function held(chosen: MapChoice, limit: MapLimit): MapChoice {
  if (limit.display === 'off' || limit.size === null) return { display: 'off', size: chosen.size }
  const size = Math.max(chosen.size, limit.size) as MapChoice['size']
  if (chosen.display === 'exact' && limit.display !== 'exact') return { display: 'off', size }
  return { display: chosen.display, size }
}

function across(chosen: MapChoice, areas: AreaSize[], unit: Unit): string {
  const area = areas.find((one) => one.size === chosen.size)
  return area ? `, ${areaWords(area.across_m, unit)} across` : ''
}

// What the place shows as, in a phrase: "its street block", "an approximate location, 0.8 mi (1.4 km) across" (without
// the width when `areas` has none for the size), "not shown". A place's line on the Location page.
export function kindWords(chosen: MapChoice, areas: AreaSize[], unit: Unit): string {
  if (chosen.display === 'off') return 'not shown'
  if (chosen.display === 'exact') return 'its street block'
  return `an approximate location${across(chosen, areas, unit)}`
}

// The same in a sentence, for the place's deploy review: the exact location is named as what the block is made from.
export function lineWords(chosen: MapChoice, areas: AreaSize[], unit: Unit): string {
  if (chosen.display === 'off') return "This place won't be on the public map."
  if (chosen.display === 'exact') return 'This place will show as its street block, from the exact location.'
  return `This place will show as an approximate location${across(chosen, areas, unit)}.`
}

// Where a deploy's starting choice came from
export function startWords(source: MapStart['source']): string {
  if (source === 'last_place') return 'The same as your last place.'
  if (source === 'own') return 'As you chose for this place before.'
  return 'The same as the default.'
}
