// The radar settings form's words that are built from the API's answer: the radar's model line, the sentence for a
// radar that reports other values, and where each refusal of a save goes. Nothing here is a rule: the numbers and
// the codes are the API's, and the sentences for the codes are radarSettingsWords.json's.
import type { components } from '../../api/schema'
import { radarFacts as locationFacts } from '../location/radarAim'
import WORDS from './radarSettingsWords.json'

type RadarInForce = components['schemas']['RadarInForce']
type RadarUnitChoice = components['schemas']['RadarUnitChoice']

// The model and firmware line, as the Mounting page's row says it (one formatter, in the location module)
export function radarFacts(reported: RadarInForce | null): string {
  return reported ? locationFacts(reported) : 'No answer from the radar yet.'
}

// A unit by its label ("km/h"), or the radar's own word for a unit the API doesn't list
export function unitLabel(units: RadarUnitChoice[], word: string): string {
  return units.find((unit) => unit.value === word)?.label ?? word
}

// "The radar reports 7 mph and 20, not the values saved.", leaving out what the answer doesn't carry; null when it
// carries neither
export function reportsSentence(reported: RadarInForce, units: RadarUnitChoice[]): string | null {
  const speed = [reported.speed_min, reported.speed_unit === null ? null : unitLabel(units, reported.speed_unit)]
    .filter((part) => part !== null)
    .join(' ')
  const parts = [speed, reported.magnitude_min === null ? '' : String(reported.magnitude_min)].filter(Boolean)
  return parts.length ? `The radar reports ${parts.join(' and ')}, not the values saved.` : null
}

// One refusal in a 422's `detail.errors`: the field, the command's place in the list (else null), and the code
export interface Refusal {
  field: string
  index: number | null
  reason: string
}

// The sentences under each box, under each command's row (by its place in the list), under the list, and, for a
// field this form doesn't have, above Save
export interface Refusals {
  speed_unit: string[]
  speed_min: string[]
  magnitude_min: string[]
  rows: Record<number, string[]>
  list: string[]
  other: string[]
}

export function noRefusals(): Refusals {
  return { speed_unit: [], speed_min: [], magnitude_min: [], rows: {}, list: [], other: [] }
}

// The sentence for a code; a code this page doesn't know (from a newer API) is shown as it is
export function refusalWords(reason: string): string {
  return (WORDS as Record<string, string>)[reason] ?? reason
}

export function placeRefusals(errors: Refusal[]): Refusals {
  const placed = noRefusals()
  for (const { field, index, reason } of errors) {
    const words = refusalWords(reason)
    if (field === 'speed_unit' || field === 'speed_min' || field === 'magnitude_min') placed[field].push(words)
    else if (field === 'extra_commands' && typeof index === 'number') (placed.rows[index] ??= []).push(words)
    else if (field === 'extra_commands') placed.list.push(words)
    else placed.other.push(words)
  }
  return placed
}

// The refusals of a 422 that names each one (`detail.errors`), or null for any other error. An element that isn't a
// refusal (an object with a text `field` and `reason`, and an `index` that is a number or absent) is ignored.
export function refusalsIn(detail: unknown): Refusal[] | null {
  const errors = (detail as { errors?: unknown } | null)?.errors
  if (!Array.isArray(errors)) return null
  const usable = errors.filter(
    (each): each is Refusal =>
      typeof each === 'object' &&
      each !== null &&
      typeof each.field === 'string' &&
      typeof each.reason === 'string' &&
      (each.index === undefined || each.index === null || typeof each.index === 'number'),
  )
  return usable.length > 0 ? usable : null
}
