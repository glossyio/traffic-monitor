// A radar's aim on the Mounting page: the form's fields, and the sentences the page builds from the API's answer. Every
// number comes from the answer and is only formatted here: a sign read for "raises" or "lowers", one decimal shown, a
// length in both units. Nothing is worked out. Two answered numbers are compared in two places only, and neither makes
// a number: `saveLine` reads the two changes' signs to choose "and lowers", and the page's `fourAlike` compares a
// following radar's last four with its camera's to choose which notice offers them. (The page also compares the lines
// it shows with the answer before's, as text, to highlight what changed: `marks.ts`.) The README's "The radar's aim on
// the Mounting page" has the layout and the reasons.
import type { components } from '../../api/schema'
import { both, type Unit } from './lengths'
import { number, type Line, type Part } from './marks'

type Aim = components['schemas']['Aim']
type Direction = components['schemas']['Direction']
type Correction = components['schemas']['Correction']
type RadarInForce = components['schemas']['RadarInForce']
type PreviousMounting = components['schemas']['PreviousMounting']
type StreetFact = Aim['street_missing'][number]

// A number field: the value the API gets (metres or degrees), the text shown, and whether the text can't be read. The
// value changes only when someone types a number, so a value nobody touched is sent exactly as it was loaded, and text
// typed back to what the page last put in the field (`put`) gives that value back: a length saved as 3.00 m reads
// 9.8 ft, which typed would be 2.99 m.
export interface NumberField {
  value: number | null
  text: string
  bad: boolean
  put: { text: string; value: number | null }
}

// A radar's eleven, as the form holds them, and whether its street is open
export interface AimForm {
  road: NumberField // degrees
  laneDistance: NumberField // metres
  laneWidth: NumberField // metres
  lanesInbound: number | null
  lanesOutbound: number | null
  turnLane: boolean | null
  inboundSide: 'near' | 'far' | null
  intersection: boolean | null
  typed: boolean
  inbound: NumberField // degrees, sent only while typed
  outbound: NumberField
  street: boolean // the street's panel is open
}

export type AimText = 'road' | 'laneDistance' | 'laneWidth' | 'inbound' | 'outbound'
export type AimChoice = 'lanesInbound' | 'lanesOutbound' | 'turnLane' | 'inboundSide'

// The street's six, as the API names them, and the form's names for them
export const STREET_FIELDS = [
  'lane_distance_m',
  'lane_width_m',
  'lanes_inbound',
  'lanes_outbound',
  'turn_lane',
  'inbound_side',
] as const

// Fields of a radar's item that the radar's part shows (the two typed angles only while typed)
export const AIM_FIELDS_SHOWN: string[] = ['road_angle_deg', ...STREET_FIELDS, 'intersection', 'cosine_typed']

export function streetSet(values: Partial<Record<(typeof STREET_FIELDS)[number], unknown>>): boolean {
  return STREET_FIELDS.some((field) => values[field] !== null && values[field] !== undefined)
}

const list = new Intl.ListFormat('en', { style: 'long', type: 'conjunction' })

// One decimal, as the API rounds: "18.9°", "0.0°"
export function angle(value: number): string {
  return `${value.toFixed(1)}°`
}

// A percentage shown without its sign, at one decimal
function percent(value: number): string {
  return value.toFixed(1).replace(/^-/, '')
}

// Whether a percentage shows as 0.0 at one decimal (formatting, not a rule)
function showsZero(value: number): boolean {
  return Number(value.toFixed(1)) === 0
}

function word(text: string): Part {
  return { text }
}

function beam(direction: Direction, unit: Unit): Line | null {
  if (direction.stretch_m === null || direction.seconds_at_30_mph === null) return null
  return [
    word('vehicle is in the beam for '),
    number(both(direction.stretch_m, unit)),
    word(', about '),
    number(direction.seconds_at_30_mph.toFixed(1)),
    word(' seconds at 30 mph.'),
  ]
}

// Under the angle: what a misjudged aim costs
export function errorLine(aim: Aim): Line {
  return [word('If the aim is 5° off, speeds are about '), number(`${aim.error_percent}%`), word(' off.')]
}

// The line for each direction, its numbers marked. While the angles are typed, each keeps its stretch and drops the
// angle and the percentages, which describe the worked-out correction, not the typed one; then one line gives the
// worked-out angles.
export function directionLines(aim: Aim, typed: boolean, unit: Unit): Line[] {
  if (!typed) {
    const line = (title: string, direction: Direction): Line => {
      const words = [
        word(`${title}: `),
        number(angle(direction.angle_deg)),
        word('. The radar reads '),
        number(`${percent(direction.reads_low_percent)}%`),
        word(' low without the correction, which raises its speeds by '),
        number(`${percent(direction.raises_percent)}%`),
        word('.'),
      ]
      const stretch = beam(direction, unit)
      return stretch === null ? words : [...words, word(' A '), ...stretch]
    }
    return [line('Inbound (coming toward the unit)', aim.inbound), line('Outbound (going away from it)', aim.outbound)]
  }
  const lines: Line[] = []
  const inbound = beam(aim.inbound, unit)
  if (inbound !== null) lines.push([word('Inbound (coming toward the unit): a '), ...inbound])
  const outbound = beam(aim.outbound, unit)
  if (outbound !== null) {
    // "it" only after "the unit"
    const title = inbound === null ? 'Outbound (going away from the unit)' : 'Outbound (going away from it)'
    lines.push([word(`${title}: a `), ...outbound])
  }
  lines.push([
    word('Worked out from the angle, they would be '),
    number(angle(aim.inbound.angle_deg)),
    word(' inbound and '),
    number(angle(aim.outbound.angle_deg)),
    word(' outbound.'),
  ])
  return lines
}

// The intersection tick: its label, the note under a radar's box, the last sentence of it that a camera's own box has,
// and the line a camera a radar serves has in place of a box
export const TICK_LABEL = 'This view takes in an intersection'
export const TICK_RECORDS = 'Ticking this records it, so anyone using the data knows.'
export const TICK_NOTE =
  "Point the unit along one street, the one your zones count, and enter that street's angle and lanes. Traffic on " +
  `the cross street and turning vehicles are still picked up, at the wrong speed, and a reading can land on the ` +
  `wrong vehicle. ${TICK_RECORDS}`
export const TICK_SERVED = "Its radar's section says whether this view takes in an intersection."
// Once a box is ticked: where the zones' advice is, the middle part a link to the Cameras page
export const TICK_ZONES = ['Once saved, the ', 'Cameras page', ' shows how to draw the zones at an intersection.']

export function crossNote(aim: Aim): string {
  return `At this angle a vehicle crossing at a right angle reads as ${aim.cross_percent}% of its speed.`
}

// What an unticked box sends: a box that loaded ticked now says no, and any other loads back as it was, so ticking and
// unticking again changes nothing (an empty value is stored as empty, never as a no)
export function tickValue(on: boolean, loaded: boolean | null | undefined): boolean | null {
  if (on) return true
  return loaded === true ? false : (loaded ?? null)
}

// What the correction leaves in each lane of a direction that has more than one
export function laneLines(aim: Aim): string[] {
  const lines: string[] = []
  for (const kind of ['inbound', 'outbound'] as const) {
    const lanes = aim.lanes.filter((lane) => lane.kind === kind)
    const left = lanes.map((lane) => lane.left_over_percent)
    if (lanes.length < 2 || left.some((value) => value === null)) continue
    const words = (left as number[]).map((value) =>
      showsZero(value) ? 'exact' : `${percent(value)}% ${value > 0 ? 'high' : 'low'}`,
    )
    lines.push(`In the ${kind} lanes, nearest first, corrected speeds come out ${list.format(words)}.`)
  }
  return lines
}

export function steepNote(aim: Aim): string {
  return (
    `At this angle the radar's readings of one vehicle differ by up to ${aim.spread_percent}%, and it sees each ` +
    'vehicle only briefly. Use the shallowest aim the site allows.'
  )
}

export function outsideNote(aim: Aim, unit: Unit): string {
  const lead =
    'A lane passes outside the strongest part of the beam. Expect missed vehicles, small ones first, and fewer ' +
    'readings for each. Speeds that are read are still right.'
  const turn = aim.advice_angle_deg === null ? null : `aim the unit ${aim.advice_angle_deg}° into the road`
  const move = aim.advice_distance_m === null ? null : `${both(aim.advice_distance_m, unit)} from the nearest lane`
  if (turn !== null && move !== null) return `${lead} To bring every lane in, ${turn}, or set it ${move}.`
  if (turn !== null) return `${lead} To bring every lane in, ${turn}.`
  if (move !== null) return `${lead} To bring every lane in, set the unit ${move}.`
  return `${lead} No angle and no distance up to 30 m brings every lane in from here.`
}

export function rangeNote(aim: Aim): string {
  return (
    `The radar hasn't reported its model, so the drawing and the lines above use the shorter range ` +
    `(${aim.range_m} m). The angles already saved stay as they are.`
  )
}

const MISSING: Record<StreetFact, string> = {
  lane_distance_m: 'the distance to the nearest traffic lane',
  lane_width_m: 'the width of one lane',
  lanes: 'at least one lane',
  inbound_side: 'which side inbound traffic is on',
}

export function missingNote(aim: Aim): string {
  return (
    `The street isn't drawn yet: it needs ${list.format(aim.street_missing.map((fact) => MISSING[fact]))}. Until ` +
    'it is, both directions are corrected by the angle into the road.'
  )
}

// Above Save: what saving does to one radar's speeds, by the sign of each answered change
export function saveLine(name: string, correction: Correction, untouched: boolean): string {
  const inbound = correction.inbound_change_percent
  const outbound = correction.outbound_change_percent
  const verb = (value: number) => (value > 0 ? 'raises' : 'lowers')
  let words: string
  if (showsZero(inbound) && showsZero(outbound)) {
    words = "Saving changes the radar's angles a little. Speeds change by less than 0.1%."
  } else if (showsZero(outbound)) {
    const by = `${percent(inbound)}%`
    words = `Saving ${verb(inbound)} inbound speeds by ${by}, from now on. Outbound speeds don't change.`
  } else if (showsZero(inbound)) {
    const by = `${percent(outbound)}%`
    words = `Saving ${verb(outbound)} outbound speeds by ${by}, from now on. Inbound speeds don't change.`
  } else {
    const second = verb(outbound) === verb(inbound) ? '' : `${verb(outbound)} `
    words =
      `Saving ${verb(inbound)} inbound speeds by ${percent(inbound)}% and ${second}outbound speeds by ` +
      `${percent(outbound)}%, from now on.`
  }
  const first = untouched ? " The radar isn't set to the correction these values give." : ''
  return `${name}:${first} ${words}`
}

// What the radar reports, in place of the angles: a neutral note (with Check again where the person can wait for
// it), or the angles in force. A radar that keeps differing is set up again only when config.yml changes or Node-RED
// starts: Save is off for a form as loaded, and Check again reads only what the radar last reported, so the differing
// note says to reboot.
export type ReadBack = { kind: 'none' | 'differs' | 'no_angles' | 'agrees'; text: string }

export function readBack(correction: Correction): ReadBack {
  const inForce = correction.in_force
  if (inForce === null) return { kind: 'none', text: "The radar hasn't answered yet." }
  const inbound = inForce.cosine_inbound_deg
  const outbound = inForce.cosine_outbound_deg
  if (inbound === null && outbound === null) {
    return {
      kind: 'no_angles',
      text: "The radar didn't report its angles. Its firmware may be older than the speed correction.",
    }
  }
  if (correction.differs === true) {
    const said = (value: number | null, which: string) =>
      value === null ? `no ${which} angle` : `${angle(value)} ${which}`
    return {
      kind: 'differs',
      text:
        `The radar reports ${said(inbound, 'inbound')} and ${said(outbound, 'outbound')}, not the angles saved. It ` +
        'takes them about 10 seconds after a change. If this still shows after a minute, reboot the device on the ' +
        'Device page: the radar is set up again when it starts.',
    }
  }
  if (inbound === null) {
    const text = `In force on the radar: ${angle(outbound!)} outbound. It didn't report the inbound angle.`
    return { kind: 'agrees', text }
  }
  if (outbound === null) {
    const text = `In force on the radar: ${angle(inbound)} inbound. It didn't report the outbound angle.`
    return { kind: 'agrees', text }
  }
  return { kind: 'agrees', text: `In force on the radar: ${angle(inbound)} inbound, ${angle(outbound)} outbound.` }
}

// The radar's facts after the angles; a fact it didn't give is left out
export function radarFacts(inForce: RadarInForce): string {
  const parts: string[] = []
  const part = inForce.part_number
  const firmware = inForce.firmware_version
  if (part && firmware) parts.push(`${part}, firmware ${firmware}.`)
  else if (part) parts.push(`${part}.`)
  else if (firmware) parts.push(`Firmware ${firmware}.`)
  if (inForce.speed_min !== null) {
    parts.push(`Slowest speed reported: ${inForce.speed_min}${inForce.speed_unit ? ` ${inForce.speed_unit}` : ''}.`)
  }
  if (inForce.magnitude_min !== null) parts.push(`Signal threshold: ${inForce.magnitude_min}.`)
  return parts.join(' ')
}

// Last time's aim, for the notice: the angle (it goes after the tilt), then what follows the mount. A typed angle of
// 0 is kept as no value, so a typed pair with none reads 0.0°.
export function previousAngle(previous: PreviousMounting): string | null {
  return previous.road_angle_deg === null ? null : `${previous.road_angle_deg}° into the road`
}

export function previousAfter(previous: PreviousMounting): string[] {
  const parts: string[] = []
  if (streetSet(previous)) parts.push("the street's facts")
  if (previous.intersection === true) parts.push('at an intersection')
  if (previous.cosine_typed) {
    parts.push(
      `its typed angles: ${angle(previous.cosine_inbound_deg ?? 0)} inbound (coming toward the unit) and ` +
        `${angle(previous.cosine_outbound_deg ?? 0)} outbound (going away)`,
    )
  }
  return parts
}

export function aimWaiting(previous: PreviousMounting): boolean {
  return previousAngle(previous) !== null || previousAfter(previous).length > 0
}
