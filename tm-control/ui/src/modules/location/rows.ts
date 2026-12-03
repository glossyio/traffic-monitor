// The Mounting page's folding rows: which are open, which row a refused field belongs to, and what each row's title
// shows while it is folded. Nothing is worked out here: the titles are the form's own values, put into words.
import { angle, type AimForm, type ReadBack } from './radarAim'

export type RowName = 'heading' | 'street' | 'intersection' | 'cosine' | 'report'
export type RowsOpen = Record<RowName, boolean>

// What a sensor's rows are asked to show
export interface RowFacts {
  heading: number | null
  intersection: boolean
  cosineTyped: boolean
  report: ReadBack['kind'] | null // null for a sensor that isn't a radar
}

// The rows that have a reason to be open: heading not set, box ticked, angles typed, the radar reports other angles.
// The street never has one: it starts folded even when it is filled in.
export function wanted(facts: RowFacts): RowsOpen {
  return {
    heading: facts.heading === null,
    street: false,
    intersection: facts.intersection,
    cosine: facts.cosineTyped,
    report: facts.report === 'differs',
  }
}

const ROWS: RowName[] = ['heading', 'street', 'intersection', 'cosine', 'report']

// Opens each row whose reason has just become true (false before, true now); a row the person folded stays folded
// while its reason stays true, and no row closes when its reason goes away
export function opened(open: RowsOpen, before: RowsOpen, now: RowsOpen): RowsOpen {
  const next = { ...open }
  for (const row of ROWS) {
    if (now[row] && !before[row]) next[row] = true
  }
  return next
}

// The page's Usual mount row is open while no sensor has a height (and while there are no sensors)
export function mountWanted(sensors: { height_m: number | null }[]): boolean {
  return sensors.every((sensor) => sensor.height_m === null)
}

// The row that holds each field the API can refuse, by the API's name for the field
export const ROW_OF_FIELD: Record<string, RowName> = {
  heading_deg: 'heading',
  lane_distance_m: 'street',
  lane_width_m: 'street',
  lanes_inbound: 'street',
  lanes_outbound: 'street',
  turn_lane: 'street',
  inbound_side: 'street',
  intersection: 'intersection',
  cosine_typed: 'cosine',
  cosine_inbound_deg: 'cosine',
  cosine_outbound_deg: 'cosine',
}

function lanes(count: number): string {
  return count === 1 ? '1 lane' : `${count} lanes`
}

// The street row's title: the lanes in words, or "Not filled in" while none of the street's six has a value
export function streetTitle(aim: AimForm): string {
  const entered = [
    aim.laneDistance.value,
    aim.laneWidth.value,
    aim.lanesInbound,
    aim.lanesOutbound,
    aim.turnLane,
    aim.inboundSide,
  ].some((value) => value !== null)
  if (!entered) return 'Not filled in'
  const inbound = aim.lanesInbound ?? 0
  const outbound = aim.lanesOutbound ?? 0
  if (inbound === 0 && outbound === 0) return 'No lanes yet'
  let words: string
  if (inbound === outbound) words = `${lanes(inbound)} each way`
  else if (inbound > 0 && outbound > 0) words = `${lanes(inbound)} inbound, ${outbound} outbound`
  else if (inbound > 0) words = `${lanes(inbound)} inbound`
  else words = `${lanes(outbound)} outbound`
  return aim.turnLane === true ? `${words} and a turning lane` : words
}

// The speed correction row's title: "Worked out from the angle", or the two typed angles as typed
export function cosineTitle(typed: boolean, inbound: string, outbound: string): string {
  if (!typed) return 'Worked out from the angle'
  if (inbound.trim() === '' || outbound.trim() === '') return 'Typed'
  return `Typed: ${inbound.trim()}° inbound, ${outbound.trim()}° outbound`
}

// The radar's report row's title: the angles the radar gave, or why there are none
export function reportTitle(readBack: ReadBack, inbound: number | null, outbound: number | null): string {
  if (readBack.kind === 'none') return 'No answer yet'
  if (readBack.kind === 'differs') return 'Other angles than saved'
  if (readBack.kind === 'no_angles') return 'No angles'
  const given: string[] = []
  if (inbound !== null) given.push(`${angle(inbound)} inbound`)
  if (outbound !== null) given.push(`${angle(outbound)} outbound`)
  return given.join(', ')
}
