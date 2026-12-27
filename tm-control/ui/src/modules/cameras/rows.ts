// What the Cameras page says about a row, kept out of the components so each rule can be tested on its own and the
// page's later actions can ask the same questions.
import type { components } from '../../api/schema'

export type CameraRow = components['schemas']['CameraRow']
export type CameraIssue = components['schemas']['CameraIssue']
export type CameraRadar = components['schemas']['CameraRadar']

// 'unknown' is a row while Frigate can't be compared (down or in safe mode): the page shows its settings and
// nothing about Frigate's side.
export type RowState = 'in-step' | 'off' | 'new' | 'gone' | 'duplicate' | 'unknown'

export function rowState(row: CameraRow): RowState {
  if (row.name === null) return 'new'
  if (row.duplicate_of !== null) return 'duplicate'
  if (row.in_frigate === 'unknown') return 'unknown'
  if (row.in_frigate === 'absent') return 'gone'
  if (row.in_frigate === 'off') return 'off'
  return 'in-step'
}

// The four zones the flows read, in the backend's order
const RECOMMENDED_ZONES = ['zone_capture', 'zone_near', 'zone_far', 'zone_radar']

// Which of the four zones the flows read Frigate lacks or has turned off for this camera (an event never enters a zone
// that is off), or all four by name when none is; nothing for a camera Frigate doesn't have
export function zonesText(row: CameraRow): string {
  if (row.zones_missing === null) return ''
  const off = row.zones_off ?? []
  if (row.zones_missing.length === 0 && off.length === 0) {
    return `Recommended zones present: ${RECOMMENDED_ZONES.join(', ')}`
  }
  const parts = []
  if (row.zones_missing.length) parts.push(`missing in Frigate: ${row.zones_missing.join(', ')}`)
  if (off.length) parts.push(`turned off in Frigate: ${off.join(', ')}`)
  return `Recommended zones ${parts.join('; ')}`
}

// For a new row: the entries whose Frigate camera is gone, which it could be a rename of. The API allows pointing any
// entry whose camera is absent, so an entry that repeats another is included.
export function pointChoices(row: CameraRow, rows: CameraRow[]): CameraRow[] {
  if (rowState(row) !== 'new') return []
  return rows.filter((other) => other.name !== null && other.in_frigate === 'absent')
}

export interface RadarChoice {
  title: string
  value: string | null
  subtitle?: string
  disabled?: boolean
}

// The Radar drop-down: No radar, then each of the unit's radars with its state. A radar with no entry under
// sensors.radars can't be chosen, because pairing with it would record no speed. The camera's current radar, if it is
// none of the unit's radars, is listed as missing so the field shows what the file says.
export function radarChoices(row: CameraRow, radars: CameraRadar[]): RadarChoice[] {
  const choices: RadarChoice[] = [{ title: 'No radar', value: null }]
  for (const radar of radars) {
    const choice: RadarChoice = { title: radar.name, value: radar.name }
    if (!radar.in_config) {
      choice.subtitle = 'not set up in config.yml'
      choice.disabled = true
    } else {
      const marks = []
      if (!radar.enabled) marks.push('off in config.yml')
      if (radar.port_open === false) marks.push('port closed')
      if (marks.length) choice.subtitle = marks.join(', ')
    }
    choices.push(choice)
  }
  const current = row.camera_radar
  if (current !== null && !radars.some((radar) => radar.name === current)) {
    choices.push({ title: `${current} (missing)`, value: current })
  }
  return choices
}

// Frigate's masks and zones settings, opened at this camera, as Frigate's own UI links there
export function frigateZonesHref(row: CameraRow): string {
  return `/frigate/settings?page=masksAndZones&camera=${encodeURIComponent(row.frigate_camera)}`
}

// What the API says about whether a recorded camera's zones fit this place: one line, and for zones nobody has
// touched or confirmed, the button that says they fit. The page decides nothing else.
export function zonesNoteLine(row: CameraRow): { text: string; action: boolean } | null {
  switch (row.zones_note) {
    case 'untouched':
      return {
        text:
          'Zones: as they were when this place was set up. Adjust them in Frigate to fit the street, or say that ' +
          'they fit.',
        action: true,
      }
    case 'changed':
      return { text: 'Zones: adjusted since this place was set up.', action: false }
    case 'fits':
      return { text: 'Zones: confirmed as fitting this place.', action: false }
    default:
      return null
  }
}

// The camera's zones other than the four the flows read, which are on; Frigate saves their keys with every event
// that enters one. A key Frigate made up from a name it couldn't use (zone_a9bacc03) says nothing to the operator,
// so Frigate's name for it follows in brackets.
export function otherZonesText(row: CameraRow): string {
  const names = (row.zone_names ?? []).map((zone) =>
    zone.friendly_name ? `${zone.name} ("${zone.friendly_name}" in Frigate)` : zone.name,
  )
  return names.length ? `Other zones enabled: ${names.join(', ')}` : ''
}

// The zone advice for a row recorded at an intersection: a lead and three lines, and the words for the example's picture
// (the setup guide's text for the same file). Nothing here depends on Frigate or on a radar, because the tick is the
// entry's own fact.
export interface IntersectionAdvice {
  lead: string
  lines: string[]
}

export const INTERSECTION_PICTURE_ALT =
  'Two views of one intersection. From above, the unit stands on one street, set back from the crossing and aimed ' +
  'about 20 degrees into that street; zone_near, zone_radar, and zone_far follow one another up the street inside ' +
  'zone_capture, all short of the crossing, and a dashed zone sits on each leg of the crossing. Below, the same zones ' +
  'as the camera sees them, with the crossing as a thin band near the horizon.'

export function intersectionAdvice(row: CameraRow): IntersectionAdvice | null {
  if (row.intersection !== true) return null
  return {
    lead: "This view is recorded as an intersection. For the radar's speeds to belong to one street:",
    lines: [
      'Draw zone_near, zone_far, and zone_radar on the street the unit points along, one after the other and short of the crossing.',
      "Give zone_radar the lengths of its sides in Frigate, so Frigate's own speed is recorded beside the radar's.",
      "Zones on the crossing's legs, for turning counts, get no radar speed.",
    ],
  }
}

function zoneNamesWith(row: CameraRow, check: 'unknown_word' | 'pattern'): string[] {
  return (row.zone_names ?? []).filter((zone) => zone.check === check).map((zone) => zone.name)
}

// Why the page asks about zone names, after it names them
const SAVED_WITH_EVENTS = 'Like camera names, zone names are saved with every event, so'

// A note, not an issue, for the zones whose names have a word the name check doesn't know: it can't tell whether such
// a word is a street's or a person's name, so it asks the operator to look
export function zoneNote(row: CameraRow): { text: string; link: { href: string; text: string } } | null {
  const names = zoneNamesWith(row, 'unknown_word')
  if (!names.length) return null
  const one = names.length === 1
  return {
    text:
      `Review the zone ${one ? 'name with a word' : 'names with words'} the Traffic Monitor doesn't recognize: ` +
      `${names.join(', ')}. ${SAVED_WITH_EVENTS} a name that points to a street, an address, or a person adds ` +
      'personal information to your de-identified data.',
    link: { href: frigateZonesHref(row), text: 'Edit its zones in Frigate' },
  }
}

export interface IssueBox {
  level: 'error' | 'warning' // Vuetify's alert types, for the check's error and warn
  text: string
  link?: { href: string; text: string } // a page outside this app, such as Frigate's zones
  settings?: true // the fix is one of this row's settings
}

const DIRECTION_ZONES = ['zone_near', 'zone_far']

// What the Status page's camera checks report about a row (the API's issues), worded for this page: what is wrong,
// and what to do here. One box per issue, none for a row in step or for a new Frigate camera whose detection is off
// (it drops nothing, so the API reports no issue for it).
export function issueBoxes(row: CameraRow): IssueBox[] {
  const words: Record<CameraIssue['code'], () => Omit<IssueBox, 'level'>> = {
    not_paired: () => ({
      text: `${row.frigate_camera} is new in Frigate and isn't recorded. Point an entry at it, or choose Add as new.`,
    }),
    duplicate: () => ({
      text: `${row.duplicate_of} already records this Frigate camera. This entry is unused: Remove it.`,
    }),
    gone: () => ({
      text:
        `Frigate no longer has ${row.frigate_camera}. If you renamed it there, choose Point on its new row; ` +
        'if not, Remove this entry.',
    }),
    camera_off: () => ({
      text:
        `Not recorded: ${row.frigate_camera} is turned off in Frigate. Turn it on in Frigate, or turn Database ` +
        'capture off in Settings.',
      settings: true,
    }),
    capture_off: () => ({
      text: 'Not recorded: Database capture is off. Turn it on in Settings if you want these events.',
      settings: true,
    }),
    detect_off: () => ({
      text: "Not recorded: Frigate's detection is off. Turn it on in Settings.",
      settings: true,
    }),
    zones: () => {
      const involved = [...(row.zones_missing ?? []), ...(row.zones_off ?? [])]
      const direction = involved.some((zone) => DIRECTION_ZONES.includes(zone))
        ? ' Without zone_near and zone_far, the direction comes only from the radar.'
        : ''
      return {
        text: `${zonesText(row)}.${direction}`,
        link: { href: frigateZonesHref(row), text: 'Edit its zones in Frigate' },
      }
    },
    radar: () => ({
      text:
        `Radar ${row.camera_radar} isn't turned on in config.yml, so this camera gets no speed from a radar; ` +
        'its direction comes from the zones. Choose another radar in Settings.',
      settings: true,
    }),
    zone_names: () => {
      const names = zoneNamesWith(row, 'pattern')
      const one = names.length === 1
      return {
        text:
          `Review the zone ${one ? 'name that looks' : 'names that look'} like an address or a person's name: ` +
          `${names.join(', ')}. ${SAVED_WITH_EVENTS} ${one ? 'this one adds' : 'these add'} personal information ` +
          `to your de-identified data. Rename ${one ? 'it' : 'them'} in Frigate, for example by compass direction ` +
          '(zone_north).',
        link: { href: frigateZonesHref(row), text: 'Edit its zones in Frigate' },
      }
    },
  }
  return row.issues.map((issue) => ({
    level: issue.level === 'error' ? 'error' : 'warning',
    ...words[issue.code](),
  }))
}
