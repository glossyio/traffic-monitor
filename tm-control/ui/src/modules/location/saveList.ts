// The list above Save: what this save writes, in plain words. Each line is built from the API's answer to the dry run
// (what changed, what would be written, the radar's correction); nothing is worked out here, only formatted and put in
// order. `saveFields.json` says, for each field the API can name, its words and where it is written. `names` is the
// longer list under "Show the names": the files and tables a save reaches.
import type { components } from '../../api/schema'
import { one, type Unit } from './lengths'
import { number, words, type Line, type Part } from './marks'
import { angle, percent, showsZero } from './radarAim'
import fieldsFile from './saveFields.json'

type Change = components['schemas']['Change']
type Mount = components['schemas']['Mount']
type SensorMounting = components['schemas']['SensorMounting']
type Write = components['schemas']['Write']
type Correction = components['schemas']['Correction']

interface FieldFacts {
  words: string | null // how a change of it reads, or null for no words
  values: boolean // shown with its old and new value
  record: boolean // reaches a deployment's record
  file: boolean // a key of config.yml
}

// In the API's order
const FIELDS: Record<string, FieldFacts> = fieldsFile
const FIELD_NAMES = Object.keys(FIELDS)
const STREET = FIELDS.lane_distance_m.words ?? ''
const BOX = FIELDS.intersection.words ?? ''
const ANGLE_KEYS = ['cosine_inbound_deg', 'cosine_outbound_deg']

export interface SaveInput {
  loaded: SensorMounting[] // the page's state: where the old values and the running deployments are read
  sensors: SensorMounting[] // the answer's, or the state's for a form as loaded
  changes: Change[]
  writes: Write[]
  wouldWrite: boolean
  ask: boolean
  moved: boolean | null // the answer chosen to "Did the unit move or turn?"
  untouched: boolean // the form is as loaded
  unit: Unit
  mounts: Mount[]
}
export type SaveKind = 'new' | 'correct' | 'plain' | 'radar' | 'tick' | 'settings'
export interface SaveItem {
  kind: SaveKind
  line: Line
}

export const NOTHING = 'Nothing to save: these are the saved values.'

type Mounted = Pick<SensorMounting, 'sensor_type' | 'sensor_name'>

function keyOf(sensor: Mounted): string {
  return `${sensor.sensor_type}/${sensor.sensor_name}`
}

// The fields a save writes on one sensor, as a set
function writtenOn(input: SaveInput, sensor: Mounted): Set<string> {
  const entry = input.writes.find((write) => keyOf(write) === keyOf(sensor))
  return new Set(entry?.fields ?? [])
}

function loadedOf(input: SaveInput, sensor: Mounted): SensorMounting | undefined {
  return input.loaded.find((found) => keyOf(found) === keyOf(sensor))
}

// A value as the list shows it: "not set", degrees, a length in the page's unit, a mount's title
function valueOf(field: string, value: unknown, input: SaveInput): Part {
  if (value === null || value === undefined) return { text: 'not set' }
  if (field === 'heading_deg' || field === 'pitch_deg' || field === 'road_angle_deg') return number(`${value}°`)
  if (field === 'height_m' || field === 'view_distance_m') return number(one(value as number, input.unit))
  if (field === 'mount') return { text: input.mounts.find((mount) => mount.key === value)?.title ?? String(value) }
  return { text: String(value) }
}

// "height 12.0 ft to 13.0 ft"
function changedValue(field: string, sensor: SensorMounting, input: SaveInput): Line {
  const before = loadedOf(input, sensor)?.[field as keyof SensorMounting]
  const after = sensor[field as keyof SensorMounting]
  return [...words(`${FIELDS[field].words} `), valueOf(field, before, input), ...words(' to '), valueOf(field, after, input)]
}

// The camera's radar, when the radar is one of the sensors: the camera's box is then set from the radar's
function radarOf(input: SaveInput, sensor: SensorMounting): SensorMounting | undefined {
  if (sensor.sensor_type !== 'cameras') return undefined
  const name = loadedOf(input, sensor)?.radar
  return input.sensors.find((found) => found.sensor_type === 'radars' && found.sensor_name === name)
}

// What changed on one sensor, in the API's order: the values that changed, then the street's facts, then the box
function whatChanged(sensor: SensorMounting, input: SaveInput): Line[] {
  const written = writtenOn(input, sensor)
  const changed = new Set(input.changes.filter((change) => keyOf(change) === keyOf(sensor)).map((change) => change.field))
  const pieces: Line[] = FIELD_NAMES.filter((field) => FIELDS[field].values && changed.has(field)).map((field) =>
    changedValue(field, sensor, input),
  )
  if ([...written].some((field) => FIELDS[field]?.words === STREET)) pieces.push(words(STREET))
  if (written.has('intersection') && radarOf(input, sensor) === undefined) pieces.push(words(BOX))
  return pieces
}

function joined(pieces: Line[]): Line {
  return pieces.flatMap((piece, at) => (at === 0 ? piece : [...words(', '), ...piece]))
}

const NO_DEPLOYMENT = 'It has no running deployment; one starts with the saved values when Node-RED loads the settings.'

// The sensor's own line: starts a deployment, corrects the running one's record, or just saves
function deploymentItem(sensor: SensorMounting, input: SaveInput): SaveItem | null {
  if (writtenOn(input, sensor).size === 0) return null
  const pieces = whatChanged(sensor, input)
  if (pieces.length === 0) return null
  const counts = input.changes.some((change) => keyOf(change) === keyOf(sensor) && change.counts)
  const name = sensor.sensor_name
  const what = joined(pieces)
  if (input.ask && input.moved === true && counts) {
    const lead = words(`start a new deployment for ${name}: `)
    return { kind: 'new', line: [...lead, ...what, ...words('. Traffic already recorded keeps the old values.')] }
  }
  if (loadedOf(input, sensor)?.deployment_id) {
    const lead = words(`correct the running deployment's record for ${name}: `)
    return { kind: 'correct', line: [...lead, ...what, ...words('.')] }
  }
  return { kind: 'plain', line: [...words(`save for ${name}: `), ...what, ...words(`. ${NO_DEPLOYMENT}`)] }
}

function writesAngles(input: SaveInput, sensor: SensorMounting): boolean {
  const written = writtenOn(input, sensor)
  return sensor.sensor_type === 'radars' && ANGLE_KEYS.some((key) => written.has(key))
}

// What the new angles do to the radar's speeds, by the sign of each answered change
function effectOn(correction: Correction): Line {
  const inbound = correction.inbound_change_percent
  const outbound = correction.outbound_change_percent
  const verb = (value: number) => (value > 0 ? 'rise' : 'fall')
  if (showsZero(inbound) && showsZero(outbound)) return words('Speeds change by less than 0.1%.')
  if (showsZero(outbound)) {
    return [...words(`Inbound speeds ${verb(inbound)} `), number(`${percent(inbound)}%`), ...words(", from now on. Outbound speeds don't change.")]
  }
  if (showsZero(inbound)) {
    return [...words(`Outbound speeds ${verb(outbound)} `), number(`${percent(outbound)}%`), ...words(", from now on. Inbound speeds don't change.")]
  }
  const second = verb(outbound) === verb(inbound) ? '' : `${verb(outbound)} `
  return [
    ...words(`Inbound speeds ${verb(inbound)} `),
    number(`${percent(inbound)}%`),
    ...words(` and outbound speeds ${second}`),
    number(`${percent(outbound)}%`),
    ...words(', from now on.'),
  ]
}

// "send R a° inbound and b° outbound. ..." for a radar whose angles this save writes
function radarItem(sensor: SensorMounting, input: SaveInput): SaveItem | null {
  const correction = sensor.correction
  if (!writesAngles(input, sensor) || !correction) return null
  const aside = input.untouched ? " The radar isn't set to the correction these values give." : ''
  return {
    kind: 'radar',
    line: [
      ...words(`send ${sensor.sensor_name} `),
      number(angle(correction.cosine_inbound_deg)),
      ...words(' inbound and '),
      number(angle(correction.cosine_outbound_deg)),
      ...words(` outbound.${aside} `),
      ...effectOn(correction),
    ],
  }
}

// After a radar's lines: the cameras it serves that this save writes the box on
function tickItems(radar: SensorMounting, input: SaveInput): SaveItem[] {
  return input.sensors
    .filter((sensor) => radarOf(input, sensor)?.sensor_name === radar.sensor_name)
    .filter((camera) => writtenOn(input, camera).has('intersection'))
    .map((camera) => ({
      kind: 'tick' as const,
      line: words(`set the same tick on ${camera.sensor_name}, which this radar serves.`),
    }))
}

// The lines for what this save writes: each sensor's own, in the page's order, then the settings line. Empty when
// nothing would be written.
export function saveItems(input: SaveInput): SaveItem[] {
  if (!input.wouldWrite) return []
  const items: SaveItem[] = []
  for (const sensor of input.sensors) {
    for (const item of [deploymentItem(sensor, input), radarItem(sensor, input)]) {
      if (item) items.push(item)
    }
    if (sensor.sensor_type === 'radars') items.push(...tickItems(sensor, input))
  }
  items.push({ kind: 'settings', line: words("update this unit's settings.") })
  return items
}

// The lines of "Show the names": the file, the tables, and the server a save reaches
export function names(input: SaveInput): string[] {
  if (!input.wouldWrite) return []
  const lines: string[] = []
  const written = new Set(input.writes.flatMap((write) => write.fields))
  const keys = FIELD_NAMES.filter((field) => FIELDS[field].file && written.has(field))
  if (keys.length > 0) lines.push(`Settings file: config.yml, under each sensor: ${keys.join(', ')}`)
  const kinds = saveItems(input).map((item) => item.kind)
  const deployment = kinds.some((kind) => kind === 'new' || kind === 'correct' || kind === 'plain')
  const angles = input.sensors.some((sensor) => writesAngles(input, sensor))
  if (deployment && angles) lines.push('Database: tmdb.sqlite, the deployment table; setup_radar once the radar answers')
  else if (deployment) lines.push('Database: tmdb.sqlite, the deployment table')
  else if (angles) lines.push('Database: tmdb.sqlite, setup_radar once the radar answers')
  lines.push("The control app's own copy: state.sqlite, survey_sensors")
  if (deployment) {
    lines.push("With the upload on (the Sharing page), the deployment's record goes to the server with these values.")
    if (angles) lines.push('What the radar then reports, its two angles among it, goes to the server too.')
  } else if (angles) {
    lines.push('With the upload on (the Sharing page), what the radar then reports, its two angles among it, goes to the server.')
  }
  return lines
}
