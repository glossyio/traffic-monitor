<!--
  The Mounting page (/location/mounting), for admins only: how the unit is mounted at the place in use, one section per
  sensor (GET /surveys/{id}/mounting). After each change it waits, then sends the whole form as a dry run
  (PUT /surveys/{id}/mounting) and shows what the API worked out: the one of tilt and distance that wasn't measured,
  what changed, and whether "Did the unit move or turn?" must be answered. Save sends the same form for real. A radar's
  section also has its aim (RadarAim.vue), whose effect on speeds is said above Save. The page works out no mounting
  value itself; the README's "The Mounting page" and "The radar's aim on the Mounting page" have the layout and the
  reasons.
-->
<script setup lang="ts">
import { mdiArrowLeft } from '@mdi/js'
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import FieldHelp from './FieldHelp.vue'
import FoldRow from './FoldRow.vue'
import HeadingDial from './HeadingDial.vue'
import { facingWords } from './heading'
import { both, decimal, savedUnit, saveUnit, shown, typed, type Unit } from './lengths'
import Marked from './Marked.vue'
import MarkedLine from './MarkedLine.vue'
import { useMarks, words } from './marks'
import MountSideView from './MountSideView.vue'
import RadarAim from './RadarAim.vue'
import {
  AIM_FIELDS_SHOWN,
  aimWaiting,
  previousAfter,
  previousAngle,
  readBack,
  saveLine,
  streetSet,
  TICK_LABEL,
  TICK_RECORDS,
  TICK_SERVED,
  TICK_ZONES,
  tickValue,
  type AimChoice,
  type AimForm,
  type AimText,
  type NumberField,
} from './radarAim'
import { mountWanted, opened, ROW_OF_FIELD, wanted, type RowName, type RowsOpen } from './rows'

type PlacesState = components['schemas']['PlacesState']
type SurveyOut = components['schemas']['SurveyOut']
type MountingState = components['schemas']['MountingState']
type SensorMounting = components['schemas']['SensorMounting']
type SensorMountingIn = components['schemas']['SensorMountingIn']
type MountingIn = components['schemas']['MountingIn']
type MountingOut = components['schemas']['MountingOut']
type PreviousMounting = components['schemas']['PreviousMounting']
type Measured = 'pitch' | 'distance'

// How long the page waits after a change before it asks the API, in ms
const PAUSE = 400

const NOT_A_NUMBER = 'Enter a number, such as 12 or 12.5.'
const OWN = ':own' // "My own measurements"; no mount's key can start with a colon
const STAYED = 'No, it is where it was. I measured it better.'
const MOVED = 'Yes, it was moved or turned.'

const KINDS: Record<string, string> = { cameras: 'Camera', radars: 'Radar', airquality_monitors: 'Air-quality monitor' }

const FIELD_WORDS: Record<string, string> = {
  heading_deg: 'heading',
  pitch_deg: 'tilt',
  height_m: 'height',
  view_distance_m: 'distance',
  mount: 'usual mount',
  road_angle_deg: 'angle into the road',
}

// A number field (NumberField, in radarAim.ts): the value the API gets (metres or degrees), the text shown, and whether
// the text can't be read.

interface Section {
  sensor_type: string
  sensor_name: string
  camera: string | null // a radar's camera, which "Same as" follows
  previous: PreviousMounting | null
  same: boolean
  heading: number | null
  height: NumberField
  pitch: NumberField
  distance: NumberField
  measured: Measured
  mount: string | null
  radar: string | null // on a camera, the enabled radar that serves it
  intersection: boolean | null // a camera's own tick, which only a camera no radar serves has a box for
  aim: AimForm | null // a radar's aim; null for any other sensor
  rows: RowsOpen // which of its rows that fold are open
  wantedBefore: RowsOpen // which rows had a reason to be open when the page last looked (rows.ts `wanted`)
}

const router = useRouter()

const unit = ref<Unit>(savedUnit())
const place = ref<SurveyOut | null>(null)
const state = ref<MountingState | null>(null) // as loaded
const sections = ref<Section[]>([])
const loadError = ref('')
const noPlace = ref(false)

// A camera or a radar has the height and the tilt; anything else (an air-quality monitor) has the heading only
function mounted(section: { sensor_type: string }) {
  return section.sensor_type === 'cameras' || section.sensor_type === 'radars'
}

function key(sensor: { sensor_type: string; sensor_name: string }) {
  return `${sensor.sensor_type}/${sensor.sensor_name}`
}

// The id of the help paragraph of one field of one section: one page-wide id, the section's place in the list, and
// the field, so no two sections share one
const helpBase = useId()
function helpId(index: number, field: 'height' | 'tilt' | 'distance'): string {
  return `${helpBase}-${index}-${field}`
}
// The id of the field itself, so a screen reader can be pointed at the line of messages under it (`<id>-messages`)
function fieldId(index: number, field: 'height' | 'tilt' | 'distance'): string {
  return `${helpId(index, field)}-field`
}
// What describes a field: its messages line (the hint or the error) first, then its help
function describedBy(index: number, field: 'height' | 'tilt' | 'distance'): string {
  return `${fieldId(index, field)}-messages ${helpId(index, field)}`
}

function length(value: number | null): NumberField {
  const text = shown(value, unit.value)
  return { value, text, bad: false, put: { text, value } }
}

function degrees(value: number | null): NumberField {
  const text = value === null ? '' : String(value)
  return { value, text, bad: false, put: { text, value } }
}

// A radar's eleven as loaded. The two typed angles are the pair config.yml holds, and are kept only while typed.
function aimOf(sensor: SensorMounting): AimForm {
  const typed = sensor.cosine_typed === true
  return {
    road: degrees(sensor.road_angle_deg ?? null),
    laneDistance: length(sensor.lane_distance_m ?? null),
    laneWidth: length(sensor.lane_width_m ?? null),
    lanesInbound: sensor.lanes_inbound ?? null,
    lanesOutbound: sensor.lanes_outbound ?? null,
    turnLane: sensor.turn_lane ?? null,
    inboundSide: sensor.inbound_side ?? null,
    intersection: sensor.intersection ?? null,
    typed,
    inbound: degrees(typed ? (sensor.cosine_inbound_deg ?? null) : null),
    outbound: degrees(typed ? (sensor.cosine_outbound_deg ?? null) : null),
  }
}

// Every row folded: where a section's rows start before the page first looks (openRows)
const FOLDED: RowsOpen = { heading: false, street: false, intersection: false, cosine: false, report: false }

// The one of tilt and distance that isn't measured holds nothing of its own: the field shows the API's value
function sectionOf(sensor: SensorMounting): Section {
  const measured = sensor.measured ?? 'pitch'
  const aim = sensor.sensor_type === 'radars' ? aimOf(sensor) : null
  return {
    sensor_type: sensor.sensor_type,
    sensor_name: sensor.sensor_name,
    camera: sensor.camera,
    previous: sensor.previous,
    same: sensor.same_as_camera,
    heading: sensor.heading_deg ?? null,
    height: length(sensor.height_m ?? null),
    pitch: degrees(measured === 'pitch' ? (sensor.pitch_deg ?? null) : null),
    distance: length(measured === 'distance' ? (sensor.view_distance_m ?? null) : null),
    measured,
    mount: sensor.mount ?? null,
    radar: sensor.radar ?? null,
    intersection: sensor.intersection ?? null,
    aim,
    rows: { ...FOLDED },
    wantedBefore: { ...FOLDED },
  }
}

// A radar's eleven, every time: a field nobody touched as loaded, and the two typed angles only while typed
function aimSent(aim: AimForm | null) {
  if (!aim) return {}
  return {
    road_angle_deg: aim.road.value,
    lane_distance_m: aim.laneDistance.value,
    lane_width_m: aim.laneWidth.value,
    lanes_inbound: aim.lanesInbound,
    lanes_outbound: aim.lanesOutbound,
    turn_lane: aim.turnLane,
    inbound_side: aim.inboundSide,
    intersection: aim.intersection,
    cosine_typed: aim.typed,
    cosine_inbound_deg: aim.typed ? aim.inbound.value : null,
    cosine_outbound_deg: aim.typed ? aim.outbound.value : null,
  }
}

// A camera's own tick is sent only while no radar serves it: the API ignores a served camera's, which takes its
// radar's at the save
function ownTick(section: Section) {
  return section.sensor_type === 'cameras' && section.radar === null ? { intersection: section.intersection } : {}
}

// What the API gets for a section: a following radar by name and its aim, a monitor its heading, the rest all of it.
// The one of tilt and distance that isn't measured is sent empty: the API works it out.
function sent(section: Section): SensorMountingIn {
  const named = { sensor_type: section.sensor_type, sensor_name: section.sensor_name }
  if (section.same) return { ...named, same_as_camera: true, ...aimSent(section.aim) }
  if (!mounted(section)) return { ...named, heading_deg: section.heading, same_as_camera: false }
  return {
    ...named,
    heading_deg: section.heading,
    height_m: section.height.value,
    pitch_deg: section.measured === 'pitch' ? section.pitch.value : null,
    view_distance_m: section.measured === 'distance' ? section.distance.value : null,
    measured: section.measured,
    mount: section.mount,
    same_as_camera: false,
    ...ownTick(section),
    ...aimSent(section.aim),
  }
}

const body = computed(() => sections.value.map(sent))
const bodyText = computed(() => JSON.stringify(body.value))
// Unreadable text holds the form back only in a field that is sent: the height and the measured one, and a radar's
// angle, the street's two lengths, and the typed angles while they are typed
function sentFields(section: Section): NumberField[] {
  const aim = section.aim
  const own = aim ? [aim.road, aim.laneDistance, aim.laneWidth, ...(aim.typed ? [aim.inbound, aim.outbound] : [])] : []
  if (section.same || !mounted(section)) return own
  return [section.height, section.measured === 'pitch' ? section.pitch : section.distance, ...own]
}

const anyBad = computed(() => sections.value.some((section) => sentFields(section).some((field) => field.bad)))
// The heading dials whose number field holds a number that isn't sent (its message shows), by sensor: Save waits for
// them, and a folded heading row is marked. The dial says when this starts and ends.
const dialErrors = ref<Record<string, boolean>>({})
const dialHoldsText = computed(() => Object.values(dialErrors.value).some(Boolean))

// The form as loaded, and the form the newest answer is for
const loadedText = ref('')
const answeredText = ref('')
const answer = ref<MountingOut | null>(null)
const pending = ref(false)
const refusal = ref<{ index: number; field: string; message: string } | null>(null)
const formError = ref('')
// The newest dry run got no answer, or an error the same form may not get again: Try again sends it
const retry = ref(false)

// The values a section shows where the page doesn't hold them: the worked-out one of tilt and distance, and the side
// view. The newest answer's, else as loaded.
function shownValues(section: Section): SensorMounting | undefined {
  const sensors = answer.value?.sensors ?? state.value?.sensors ?? []
  return sensors.find((sensor) => key(sensor) === key(section))
}

function loadedValues(sensor: { sensor_type: string; sensor_name: string }): SensorMounting | undefined {
  return state.value?.sensors.find((each) => key(each) === key(sensor))
}

function workedOut(section: Section, field: 'pitch' | 'distance'): number | null {
  const values = shownValues(section)
  return (field === 'pitch' ? values?.pitch_deg : values?.view_distance_m) ?? null
}

function fieldText(section: Section, field: 'pitch' | 'distance'): string {
  if (section.measured === field) return section[field].text
  const value = workedOut(section, field)
  return field === 'pitch' ? (value === null ? '' : String(value)) : shown(value, unit.value)
}

// Which of a section's rows have a reason to be open now, from the form and the newest answer (else as loaded). The box
// a section shows is a radar's own, or a camera's own while no radar serves it.
function rowsWanted(section: Section): RowsOpen {
  const aim = section.aim
  const correction = aim ? shownValues(section)?.correction : null
  const ownBox = section.sensor_type === 'cameras' && section.radar === null
  return wanted({
    heading: section.heading,
    intersection: aim ? aim.intersection === true : ownBox && section.intersection === true,
    cosineTyped: aim?.typed ?? false,
    report: correction ? readBack(correction).kind : null,
  })
}

// Opens each row whose reason has become true since the page last looked; a row the person folded stays folded. Called
// after each change of the form, each dry run's answer, and each load (a save's answer loads the page again).
function openRows() {
  for (const section of sections.value) {
    const now = rowsWanted(section)
    section.rows = opened(section.rows, section.wantedBefore, now)
    section.wantedBefore = now
  }
}

// The unit changes only how the lengths read
watch(unit, (chosen) => {
  saveUnit(chosen)
  for (const section of sections.value) {
    const lengths = section.aim ? [section.aim.laneDistance, section.aim.laneWidth] : []
    for (const field of [section.height, section.distance, ...lengths]) {
      if (!field.bad) field.text = shown(field.value, chosen)
      field.put = { text: shown(field.value, chosen), value: field.value }
    }
  }
})

// A number as typed: empty clears the value; text that isn't a number keeps the value and says so
function typeLength(field: NumberField, text: string) {
  field.text = text
  if (text.trim() === '') Object.assign(field, { value: null, bad: false })
  else if (text.trim() === field.put.text) Object.assign(field, { value: field.put.value, bad: false })
  else {
    const metres = typed(text, unit.value)
    if (metres === null) field.bad = true
    else Object.assign(field, { value: metres, bad: false })
  }
}

function typeDegrees(field: NumberField, text: string) {
  field.text = text
  const value = decimal(text)
  if (text.trim() === '') Object.assign(field, { value: null, bad: false })
  else if (value !== null) Object.assign(field, { value, bad: false })
  else field.bad = true
}

// A radar's aim as typed or chosen
function typeAim(aim: AimForm, field: AimText, text: string) {
  if (field === 'laneDistance' || field === 'laneWidth') typeLength(aim[field], text)
  else typeDegrees(aim[field], text)
}

// A tick on a radar or on a camera no radar serves: an unticked box that loaded empty goes back to empty
function tick(section: Section, on: boolean) {
  const loaded = loadedValues(section)?.intersection
  if (section.aim) section.aim.intersection = tickValue(on, loaded)
  else section.intersection = tickValue(on, loaded)
}

// A choice in the street; the turning lane is a box, which unticked goes back to what it loaded, as the tick does
function chooseAim(section: Section, field: AimChoice, value: number | boolean | string | null) {
  const aim = section.aim
  if (!aim) return
  if (field === 'turnLane') aim.turnLane = tickValue(value === true, loadedValues(section)?.turn_lane)
  else Object.assign(aim, { [field]: value })
}

// Typed angles start from the pair a save would write for the form as typed (a dry run that is waiting or on its way
// is let finish first), so the switch alone changes no number. Worked out again, the two are sent as null.
async function setTyped(section: Section, typed: boolean) {
  const aim = section.aim
  if (!aim) return
  if (typed) {
    while (pending.value) await checked()
    if (retry.value && !anyBad.value) await dryRun()
    const pair = shownValues(section)?.correction
    aim.inbound = degrees(pair?.cosine_inbound_deg ?? null)
    aim.outbound = degrees(pair?.cosine_outbound_deg ?? null)
  } else {
    aim.inbound = degrees(null)
    aim.outbound = degrees(null)
  }
  aim.typed = typed
}

// The other of tilt and distance is now measured. It starts from the value the API works out for the form as typed (a
// dry run that is waiting or on its way is let finish first, and one that got no answer is sent again), or, when the
// API works none out, from the value it held when it was last measured, so switching changes no number.
async function measuredChanged(section: Section, measured: Measured) {
  while (pending.value) await checked()
  if (retry.value && !anyBad.value) await dryRun()
  if (measured === 'distance') {
    section.distance = length(workedOut(section, 'distance') ?? section.distance.value)
    section.pitch = degrees(section.pitch.value) // no longer sent, so text it couldn't read is forgotten
  } else {
    section.pitch = degrees(workedOut(section, 'pitch') ?? section.pitch.value)
    section.distance = length(section.distance.value)
  }
  section.measured = measured
}

// The usual mounts, and "My own measurements"
const mountChoice = ref<string | null>(null)
// Whether the page's Usual mount row is open: while no sensor has a height yet
const mountOpen = ref(false)

function choosable() {
  return sections.value.filter((section) => mounted(section) && !section.same)
}

function startingMount(): string | null {
  const kept = choosable()
  const keys = new Set(kept.map((section) => section.mount))
  if (keys.size === 1 && !keys.has(null)) return [...keys][0]
  const anyValue = kept.some((section) =>
    [section.height, section.pitch, section.distance].some((field) => field.value !== null),
  )
  return keys.size === 1 && anyValue ? OWN : null
}

function pickMount(choice: string | null) {
  mountChoice.value = choice
  const mount = state.value?.mounts.find((each) => each.key === choice)
  // every radar's angle into the road, following its camera or not, when the mount has one
  const road = mount?.road_angle_deg ?? null
  if (road !== null) for (const section of sections.value) if (section.aim) section.aim.road = degrees(road)
  // a mount with the tick (the window) ticks each radar's box and each box of a camera no radar serves; a camera a
  // radar serves gets it through its radar at the save, and a mount without it leaves every box as it is
  if (mount?.intersection === true) {
    for (const section of sections.value) {
      if (section.aim) section.aim.intersection = true
      else if (section.sensor_type === 'cameras' && section.radar === null) section.intersection = true
    }
  }
  for (const section of choosable()) {
    if (choice === OWN) section.mount = null
    else if (mount) {
      section.height = length(mount.height_m)
      section.pitch = degrees(mount.pitch_deg)
      section.distance = length(null) // a distance from before the mount isn't this mount's
      section.measured = 'pitch'
      section.mount = mount.key
    }
  }
}

function mountTitle(mountKey: string) {
  return state.value?.mounts.find((mount) => mount.key === mountKey)?.title ?? mountKey
}

// The Usual mount row's value: the chosen mount's title, or "My own measurements"; none while nothing is chosen
const mountValue = computed(() => {
  if (mountChoice.value === null) return undefined
  return mountChoice.value === OWN ? 'My own measurements' : mountTitle(mountChoice.value)
})

// "Same as <camera>": unticked, the radar starts from its camera's values as the form has them. Either way the usual
// mounts' group shows what the sections that are left now share.
function cameraOf(section: Section): Section | undefined {
  return sections.value.find((each) => each.sensor_type === 'cameras' && each.sensor_name === section.camera)
}

function setSame(section: Section, same: boolean | null) {
  section.same = same === true
  const camera = cameraOf(section)
  if (!section.same && camera) {
    const copy = (field: NumberField, make: (value: number | null) => NumberField) =>
      field.bad ? { ...field } : make(field.value)
    Object.assign(section, {
      heading: camera.heading,
      height: copy(camera.height, length),
      pitch: copy(camera.pitch, degrees),
      distance: copy(camera.distance, length),
      measured: camera.measured,
      mount: camera.mount,
    })
  }
  mountChoice.value = startingMount()
}

// Whether a following radar's last four are its camera's, so the camera's notice offers them
const FOUR = ['pitch_deg', 'height_m', 'view_distance_m', 'measured', 'mount'] as const

function fourAlike(section: Section): boolean {
  const camera = cameraOf(section)?.previous
  const own = section.previous
  return !!camera && !!own && FOUR.every((field) => camera[field] === own[field])
}

// The radars that follow this camera and have an aim from last time waiting
function waitingFollowers(section: Section): Section[] {
  if (section.sensor_type !== 'cameras') return []
  return sections.value.filter(
    (each) =>
      each.aim && each.same && each.camera === section.sensor_name && each.previous && aimWaiting(each.previous),
  )
}

function aimWords(previous: PreviousMounting): string[] {
  const angle = previousAngle(previous)
  return [...(angle === null ? [] : [angle]), ...previousAfter(previous)]
}

// A camera no radar serves has a tick of its own, which a move removes with the rest; a served camera's is its radar's
function ownTickWaits(section: Section): boolean {
  return section.sensor_type === 'cameras' && section.radar === null && section.previous?.intersection === true
}

// Last time's values at this place, offered after a move here: on a radar its aim too, on a camera no radar serves its
// tick, and on a following radar whose four are its camera's, its aim alone
function previousParts(section: Section): string[] {
  const previous = section.previous
  if (!previous) return []
  const parts: string[] = []
  const aimOnly = section.same && fourAlike(section)
  if (!aimOnly) {
    if (previous.height_m !== null) parts.push(`${shown(previous.height_m, unit.value)} ${unit.value} up`)
    if (previous.pitch_deg !== null) parts.push(`tilted ${previous.pitch_deg}°`)
    else if (previous.view_distance_m !== null) {
      parts.push(`${shown(previous.view_distance_m, unit.value)} ${unit.value} to the centre of the view`)
    }
  }
  const angle = section.aim ? previousAngle(previous) : null
  if (angle !== null) parts.push(angle)
  if (!aimOnly && previous.mount !== null) {
    const title = mountTitle(previous.mount)
    parts.push(title.charAt(0).toLowerCase() + title.slice(1))
  }
  if (section.aim) parts.push(...previousAfter(previous))
  else if (ownTickWaits(section)) parts.push('at an intersection')
  return parts
}

function previousWords(section: Section) {
  return `From last time: ${previousParts(section).join(', ')}`
}

// On a camera's notice, the aim of each radar that follows it, which its Use these values fills too
function followerWords(section: Section): string[] {
  return waitingFollowers(section).map(
    (radar) => `Also ${radar.sensor_name}'s aim: ${aimWords(radar.previous!).join(', ')}.`,
  )
}

// A notice is offered only when it has something of its own to name: a served camera's row that holds only its radar's
// tick has none, and its following radar's own notice offers the radar's aim. A radar that follows its camera offers
// its own last values when its four aren't its camera's, or when it has an aim waiting: otherwise the camera's are
// offered in the camera's section, and one save confirms both.
function offersPrevious(section: Section): boolean {
  if (!section.previous || !mounted(section) || previousParts(section).length === 0) return false
  if (!section.same) return true
  return !fourAlike(section) || (!!section.aim && aimWaiting(section.previous))
}

// A radar's aim from last time: the angle, the street, the tick, and the typed angles only if they were typed (a typed
// pair of 0 and 0 is kept as none); otherwise worked out again, for the range the radar reports now
function fillAim(section: Section, previous: PreviousMounting) {
  const aim = section.aim
  if (!aim) return
  Object.assign(aim, {
    road: degrees(previous.road_angle_deg),
    laneDistance: length(previous.lane_distance_m),
    laneWidth: length(previous.lane_width_m),
    lanesInbound: previous.lanes_inbound,
    lanesOutbound: previous.lanes_outbound,
    turnLane: previous.turn_lane,
    inboundSide: previous.inbound_side,
    intersection: previous.intersection,
    typed: previous.cosine_typed,
    inbound: degrees(previous.cosine_typed ? (previous.cosine_inbound_deg ?? 0) : null),
    outbound: degrees(previous.cosine_typed ? (previous.cosine_outbound_deg ?? 0) : null),
  })
  openFilled(section, previous)
}

// Use these values opens the rows it fills: the street when last time had any of its six, Intersection when it had the
// tick, and Speed correction when its angles were typed. Not the page's Usual mount row, whose title shows the mount.
function openFilled(section: Section, previous: PreviousMounting) {
  if (section.aim && streetSet(previous)) section.rows.street = true
  if (previous.intersection === true) section.rows.intersection = true
  if (section.aim && previous.cosine_typed) section.rows.cosine = true
}

// Fills the section with last time's values; a following radar is unticked first, so it keeps its camera's heading,
// unless its four are its camera's, when it stays ticked and takes its aim alone. A camera's fills the aim of each
// radar that follows it, which would otherwise be saved with an empty aim beside the camera's values, and a camera no
// radar serves gets its own tick back.
function usePrevious(section: Section) {
  const previous = section.previous
  if (!previous) return
  if (section.same && fourAlike(section)) {
    fillAim(section, previous)
    return
  }
  for (const radar of waitingFollowers(section)) fillAim(radar, radar.previous!)
  fillAim(section, previous)
  if (section.sensor_type === 'cameras' && section.radar === null) {
    section.intersection = previous.intersection
    openFilled(section, previous)
  }
  if (section.same) setSame(section, false)
  const measured = previous.measured ?? 'pitch'
  Object.assign(section, {
    height: length(previous.height_m),
    pitch: degrees(measured === 'pitch' ? previous.pitch_deg : null),
    distance: length(measured === 'distance' ? previous.view_distance_m : null),
    measured,
    mount: previous.mount,
  })
  mountChoice.value = startingMount()
}

// The API's sentence for a refused value, under its field
function refusedHere(index: number, field: string): string[] {
  const refused = refusal.value
  return refused && refused.index === index && refused.field === field ? [refused.message] : []
}

const FIELDS_SHOWN = ['heading_deg', 'height_m', 'pitch_deg', 'view_distance_m', 'intersection']

// A radar's aim shows whether or not it follows its camera; its typed angles only while typed
function hasField(index: number, field: string): boolean {
  const section = sections.value[index]
  if (!section) return false
  const aim = section.aim
  if (aim && (AIM_FIELDS_SHOWN.includes(field) || (aim.typed && field.startsWith('cosine_')))) return true
  return !section.same && (mounted(section) ? FIELDS_SHOWN : ['heading_deg']).includes(field)
}

// A refused value goes under its field, and the row that holds the field opens, so the sentence is seen
function refuse(index: number, field: string, message: string) {
  const section = sections.value[index]
  const row: RowName | undefined = ROW_OF_FIELD[field]
  if (section && row) section.rows[row] = true
  refusal.value = { index, field, message }
}

function refusedInSection(index: number): string {
  const refused = refusal.value
  if (!refused || refused.index !== index) return ''
  return hasField(index, refused.field) ? '' : refused.message
}

// The dry run: after each change the page waits, then sends the whole form. A counter drops an answer that isn't the
// newest request's.
let timer: ReturnType<typeof setTimeout> | undefined
let waiting = false
let running: Promise<void> = Promise.resolve()
let requests = 0
onBeforeUnmount(() => clearTimeout(timer))

watch([bodyText, anyBad], ([text], [before]) => {
  openRows() // a change of the form can give a row its reason to be open
  clearTimeout(timer)
  waiting = false
  requests += 1
  if (text !== before) refusal.value = null
  if (text !== before && text !== loadedText.value) result.value = null // the form no longer is what was saved
  if (anyBad.value || text === answeredText.value) {
    pending.value = false
    return
  }
  pending.value = true
  waiting = true
  timer = setTimeout(() => void dryRun(), PAUSE)
})

// The dry run that is waiting is sent now; then the one on its way is answered
async function checked() {
  if (waiting) void dryRun()
  await running
}

// The question's answer: the API's suggestion until the person picks one, and again once the changes that count are
// not the ones the person answered for (another turn, say)
const choice = ref<'moved' | 'measured' | null>(null)
let chosenByPerson = false
let answeredFor = ''

function countingKey(found: MountingOut | null): string {
  return JSON.stringify(
    (found?.changes ?? [])
      .filter((change) => change.counts)
      .map((change) => {
        const after = found?.sensors.find((sensor) => key(sensor) === key(change))
        return [key(change), change.field, after?.[change.field as keyof SensorMounting] ?? null]
      }),
  )
}

function chooseAnswer(value: 'moved' | 'measured' | null) {
  choice.value = value
  chosenByPerson = true
  answeredFor = countingKey(answer.value)
}

// `check`: sent by Check again, whose answer can end a save's wait for the radar
function dryRun(check = false): Promise<void> {
  running = ask(check)
  return running
}

// Check again: the form as it stands, now (a dry run that is waiting goes at once). Its answer replaces the form's
// answer, as any dry run's does; the page isn't loaded again, so nothing typed is lost.
function checkAgain() {
  if (!anyBad.value) void dryRun(true)
}

const canCheck = computed(() => !saving.value && !anyBad.value)

async function ask(check = false) {
  if (!place.value) return
  clearTimeout(timer)
  waiting = false
  const request = (requests += 1)
  const text = bodyText.value
  pending.value = true
  formError.value = ''
  retry.value = false
  try {
    const { data } = await api.PUT('/api/v1/surveys/{survey_id}/mounting', {
      params: { path: { survey_id: place.value.id } },
      body: { sensors: body.value, dry_run: true },
    })
    if (request !== requests) return
    const found = data as MountingOut
    answer.value = found
    answeredText.value = text
    openRows() // the answer can give a row its reason to be open: the radar reports other angles
    if (check) confirmed(found)
    if (!found.ask) {
      choice.value = null
      chosenByPerson = false
    } else if (!chosenByPerson || countingKey(found) !== answeredFor) {
      chosenByPerson = false
      choice.value = found.suggested
    }
  } catch (error) {
    if (request !== requests) return
    retry.value = !(error instanceof ApiError && (error.status === 422 || error.status === 409))
    await refused(error)
  } finally {
    if (request === requests) pending.value = false
  }
}

// A refusal: under its field, or above Save; a 409 loads the page again
async function refused(error: unknown) {
  const detail = error instanceof ApiError ? (error.detail as { field?: string; index?: number } | null) : null
  if (error instanceof ApiError && error.status === 422 && typeof detail?.index === 'number' && detail.field) {
    refuse(detail.index, detail.field, error.message)
    return
  }
  formError.value = messageOf(error)
  if (error instanceof ApiError && error.status === 409 && error.code !== 'answer_needed') await load()
}

const dirty = computed(() => bodyText.value !== loadedText.value)

// Above Save: what saving does to each radar whose newest correction says its angles would change. A form as loaded
// says first that the radar isn't set to these values' correction, since Save is on for it.
const radarsChanging = computed(() =>
  sections.value.filter((section) => section.aim && shownValues(section)?.correction?.would_change === true),
)
const saveLines = computed(() =>
  radarsChanging.value.map((section) =>
    saveLine(section.sensor_name, shownValues(section)!.correction!, !dirty.value),
  ),
)
// Each load is counted, so the lines it brings are marked as nothing changed; a line above Save that is new or
// changed since the answer before is marked whole for a moment
const loads = ref(0)
const saveMarks = useMarks(
  () => saveLines.value.map(words),
  () => loads.value,
)
// A camera's own line to the Cameras page, one line a section (empty while unticked), marked for a moment when a tick brings it
const zoneMarks = useMarks(
  () =>
    sections.value.map((section) =>
      section.sensor_type === 'cameras' && section.radar === null && section.intersection === true
        ? words(TICK_ZONES.join(''))
        : [],
    ),
  () => loads.value,
)

const canSave = computed(
  () =>
    state.value !== null &&
    state.value.nodered &&
    (dirty.value || radarsChanging.value.length > 0) &&
    !anyBad.value &&
    !pending.value &&
    !saving.value &&
    refusal.value === null &&
    !dialHoldsText.value &&
    answeredText.value === bodyText.value,
)

// What changed, as the question lists it: the value as loaded, then as the dry run has it
function valueWords(field: string, value: unknown): string {
  if (value === null || value === undefined) return 'not set'
  if (field === 'heading_deg' || field === 'pitch_deg' || field === 'road_angle_deg') return `${value}°`
  if (field === 'height_m' || field === 'view_distance_m') return both(value as number, unit.value)
  if (field === 'mount') return mountTitle(String(value))
  return String(value)
}

const changeLines = computed(() =>
  (answer.value?.changes ?? []).filter((change) => change.counts).map((change) => {
    const before = loadedValues(change)?.[change.field as keyof SensorMounting]
    const after = answer.value?.sensors.find((sensor) => key(sensor) === key(change))?.[
      change.field as keyof SensorMounting
    ]
    const what = FIELD_WORDS[change.field] ?? change.field
    return `${change.sensor_name}: ${what} ${valueWords(change.field, before)} to ${valueWords(change.field, after)}`
  }),
)

const list = new Intl.ListFormat('en', { style: 'long', type: 'conjunction' })

function names(sensors: { sensor_name: string }[]) {
  return list.format([...new Set(sensors.map((sensor) => sensor.sensor_name))])
}

const startsNewFor = computed(() => names((answer.value?.changes ?? []).filter((change) => change.counts)))

// Saving: the same form with dry_run false, and the answer to the question when it is shown. A save that changed a
// radar's angles adds the radar's sentences: whether it has confirmed them (`radar`), and the range they were worked
// out for (`range`). `radars` are the radars the wait is for: those whose angles the dry run said the save changes, or
// every radar on the page when it named none.
const saving = ref(false)
// The radars a save on its way changes the angles of: it waits up to 20 s for them to answer, and the page says so
const waitingFor = ref(0)
const waitingWords = computed(() =>
  waitingFor.value > 1
    ? 'Waiting for the radars to confirm the new angles…'
    : 'Waiting for the radar to confirm the new angles…',
)
interface Result {
  text: string
  error: boolean
  radar?: 'waiting' | 'confirmed' | 'answered' | null
  radars?: string[]
  range?: string | null
}
const result = ref<Result | null>(null)

const RADAR_WORDS = {
  waiting:
    "The radar hasn't confirmed the new angles yet. That takes about 10 seconds, and longer with more than one " +
    'radar. Press Check again in a few seconds.',
  confirmed: 'The radar has confirmed the new angles.',
  answered: '',
}

const resultText = computed(() => {
  const shown = result.value
  if (!shown) return ''
  return [shown.text, shown.radar ? RADAR_WORDS[shown.radar] : '', shown.range ?? ''].filter(Boolean).join(' ')
})

// A Check again answer ends the wait when every radar the save changed has answered and doesn't report other angles
// than the file's (`differs`, the API's comparison). With `differs` false for each, it has confirmed them; a radar that
// gave fewer than both angles (`differs` null) has answered without confirming, so the sentence goes and "Saved."
// stays, and its read-back says what it reported.
function confirmed(found: MountingOut) {
  const shown = result.value
  if (shown?.radar !== 'waiting') return
  const corrections = (shown.radars ?? []).map(
    (name) => found.sensors.find((sensor) => key(sensor) === `radars/${name}`)?.correction,
  )
  if (!corrections.every((each) => each?.in_force && each.differs !== true)) return
  shown.radar = corrections.every((each) => each?.differs === false) ? 'confirmed' : 'answered'
}

// The range sentence, for a radar whose angles the save changed, worked out from the angle while the radar hadn't said
// its model; the range is the save's answer's
function rangeWords(saved: MountingOut, changed: Section[]): string | null {
  for (const section of changed) {
    if (section.aim?.typed) continue
    const values = saved.sensors.find((sensor) => key(sensor) === key(section))
    if (values?.correction?.range_assumed && values.aim) {
      return (
        `The angles were worked out for the shorter range (${values.aim.range_m} m). If they change once the radar ` +
        'reports its model, this page shows a change to save.'
      )
    }
  }
  return null
}

function savedWords(saved: MountingOut) {
  if (saved.reloaded === false) {
    return "Saved. Node-RED hasn't loaded the settings yet; the new deployment appears once it does. Don't save again."
  }
  if (saved.new_deployments.length) return `Saved. A new deployment started for ${names(saved.new_deployments)}.`
  return 'Saved.'
}

async function save() {
  if (!place.value) return
  saving.value = true
  result.value = null
  formError.value = ''
  const sending: MountingIn = { sensors: body.value, dry_run: false }
  if (answer.value?.ask) sending.moved = choice.value === 'moved'
  const changed = radarsChanging.value
  waitingFor.value = changed.length
  try {
    const { data } = await api.PUT('/api/v1/surveys/{survey_id}/mounting', {
      params: { path: { survey_id: place.value.id } },
      body: sending,
    })
    const saved = data as MountingOut
    waitingFor.value = 0 // the radar has answered, or the save stopped waiting
    // A save that changed a pair the dry run didn't expect (the radar reported its model in between, or another
    // admin's save landed) names no radar; its wait is then for every radar on the page
    const waitedFor = changed.length ? changed : sections.value.filter((section) => section.aim)
    result.value = {
      text: savedWords(saved),
      error: false,
      radar: saved.radar_answered === false ? 'waiting' : null,
      radars: waitedFor.map((section) => section.sensor_name),
      range: rangeWords(saved, changed),
    }
    await load()
  } catch (error) {
    result.value = { text: messageOf(error), error: true }
    if (error instanceof ApiError && error.code === 'answer_needed') {
      void dryRun() // the save needs the answer, so the question comes up
    } else if (error instanceof ApiError && error.status === 422) {
      // once: under its field when the page shows that field, else beside Save
      const detail = error.detail as { field?: string; index?: number } | null
      if (typeof detail?.index === 'number' && detail.field && hasField(detail.index, detail.field)) {
        refuse(detail.index, detail.field, error.message)
        result.value = null
      }
    } else if (error instanceof ApiError && error.status === 409) {
      await load()
    }
  } finally {
    saving.value = false
    waitingFor.value = 0
  }
}

// The place in use, then its mounting. A save's result stays.
async function load() {
  loadError.value = ''
  noPlace.value = false
  try {
    const { data } = await api.GET('/api/v1/surveys')
    const places = data as PlacesState
    place.value = places.surveys.find((survey) => survey.id === places.in_use) ?? null
    if (!place.value) {
      state.value = null
      noPlace.value = true
      return
    }
    const mounting = await api.GET('/api/v1/surveys/{survey_id}/mounting', {
      params: { path: { survey_id: place.value.id } },
    })
    state.value = mounting.data as MountingState
    // A load after a save or a refusal keeps each row as the person left it: a row folds only at their press
    const before = new Map(sections.value.map((section) => [key(section), section]))
    sections.value = state.value.sensors.map(sectionOf)
    for (const section of sections.value) {
      const kept = before.get(key(section))
      if (kept) Object.assign(section, { rows: kept.rows, wantedBefore: kept.wantedBefore })
    }
    answer.value = null
    openRows()
    loadedText.value = bodyText.value
    answeredText.value = bodyText.value
    refusal.value = null
    choice.value = null
    chosenByPerson = false
    mountChoice.value = startingMount()
    // the first load of the visit; a later one leaves the row as the person left it
    if (loads.value === 0) {
      mountOpen.value = mountWanted(state.value.sensors.map((sensor) => ({ height_m: sensor.height_m ?? null })))
    }
    loads.value += 1
  } catch (error) {
    state.value = null
    loadError.value = messageOf(error)
  }
}

function cancel() {
  void router.push('/location')
}

onMounted(load)
</script>

<template>
  <div>
    <v-btn variant="text" color="primary" to="/location" :prepend-icon="mdiArrowLeft" class="mb-2 ms-n4">
      Location
    </v-btn>
    <h1 class="text-h5 text-primary mb-2">Mounting</h1>
    <template v-if="place">
      <p class="text-subtitle-1 font-weight-medium text-break">{{ place.description ?? 'No description' }}</p>
      <p class="text-body-2 text-secondary mb-4">{{ place.id }}</p>
    </template>
    <p class="text-body-1 mb-6">
      How the unit is mounted at this place.
    </p>

    <v-alert v-if="noPlace" type="warning">
      No place is in use. Deploy a place on the Location page first.
    </v-alert>
    <v-alert v-else-if="loadError" type="warning">
      {{ loadError }}
      <template #append>
        <v-btn variant="text" @click="load">Try again</v-btn>
      </template>
    </v-alert>
    <v-progress-linear v-else-if="!state" indeterminate color="primary" />

    <template v-if="state">
      <v-alert v-if="!state.nodered" type="warning" class="mb-6">
        Node-RED didn't answer, so changes can't be saved now.
      </v-alert>

      <v-radio-group v-model="unit" label="Units" inline hide-details :disabled="saving" class="mb-4">
        <v-radio value="ft" label="Feet" />
        <v-radio value="m" label="Metres" />
      </v-radio-group>

      <FoldRow v-model="mountOpen" name="mount" title="Usual mount" :value="mountValue" :level="2">
        <v-radio-group
          :model-value="mountChoice"
          label="Start from a usual mount"
          hide-details
          :disabled="saving"
          @update:model-value="pickMount"
        >
          <v-radio v-for="mount in state.mounts" :key="mount.key" :value="mount.key" :label="mount.title" />
          <v-radio :value="OWN" label="My own measurements" />
        </v-radio-group>
      </FoldRow>

      <section
        v-for="(section, index) in sections"
        :key="key(section)"
        :data-sensor="section.sensor_name"
        class="border-t pt-6 mt-6"
      >
        <h2 class="text-h6 text-break">{{ section.sensor_name }}</h2>
        <p class="text-body-2 text-secondary mb-4">{{ KINDS[section.sensor_type] ?? section.sensor_type }}</p>

        <v-checkbox
          v-if="section.camera"
          :model-value="section.same"
          :label="`Same as ${section.camera}`"
          hide-details
          :disabled="saving"
          class="mb-2"
          @update:model-value="(same) => setSame(section, same)"
        />
        <v-alert v-if="section.previous && offersPrevious(section)" type="info" variant="tonal" class="mb-6">
          <p class="text-body-1 mb-3">{{ previousWords(section) }}</p>
          <p v-for="line in followerWords(section)" :key="line" class="text-body-1 mb-3">{{ line }}</p>
          <v-btn variant="outlined" color="primary" min-height="44" :disabled="saving" @click="usePrevious(section)">
            Use these values
          </v-btn>
        </v-alert>

        <p v-if="section.same" class="text-body-1">Takes {{ section.camera }}'s heading, height, and tilt.</p>

        <template v-else>
          <FoldRow
            v-model="section.rows.heading"
            name="heading"
            title="Which way it faces (heading)"
            :value="facingWords(section.heading)"
            :level="3"
            :attention="dialErrors[key(section)] === true || refusedHere(index, 'heading_deg').length > 0"
          >
            <HeadingDial
              v-model:heading="section.heading"
              label="Which way it faces (heading)"
              :disabled="saving"
              @invalid="(invalid: boolean) => (dialErrors[key(section)] = invalid)"
            />
            <p v-for="message in refusedHere(index, 'heading_deg')" :key="message" class="text-body-2 text-error mt-2">
              {{ message }}
            </p>
          </FoldRow>

          <template v-if="mounted(section)">
            <div class="mt-6">
              <FieldHelp label="Height above the road" :help-id="helpId(index, 'height')">
                <v-text-field
                  :model-value="section.height.text"
                  label="Height above the road"
                  inputmode="decimal"
                  autocomplete="off"
                  :suffix="unit"
                  min-width="min(13.5rem, 100%)"
                  max-width="20rem"
                  :hint="both(section.height.value, unit)"
                  persistent-hint
                  hide-details="auto"
                  :error-messages="section.height.bad ? [NOT_A_NUMBER] : refusedHere(index, 'height_m')"
                  :id="fieldId(index, 'height')"
                  :aria-describedby="describedBy(index, 'height')"
                  :disabled="saving"
                  @update:model-value="(text: string) => typeLength(section.height, text)"
                />
                <template #help>
                  From the road surface straight below the camera up to the lens. Use a tape measure.
                </template>
              </FieldHelp>
            </div>

            <v-radio-group
              :model-value="section.measured"
              hide-details
              class="mt-4"
              :disabled="saving"
              @update:model-value="(measured) => measuredChanged(section, measured as Measured)"
            >
              <v-radio value="pitch" label="I measured the tilt" />
              <v-radio value="distance" label="I measured the distance" />
            </v-radio-group>

            <div class="mt-4">
              <FieldHelp label="Tilt below level" :help-id="helpId(index, 'tilt')">
                <v-text-field
                  :model-value="fieldText(section, 'pitch')"
                  label="Tilt below level"
                  inputmode="decimal"
                  autocomplete="off"
                  suffix="°"
                  min-width="min(10rem, 100%)"
                  max-width="20rem"
                  :error-messages="
                    section.measured === 'pitch' && section.pitch.bad
                      ? [NOT_A_NUMBER]
                      : refusedHere(index, 'pitch_deg')
                  "
                  hide-details="auto"
                  :id="fieldId(index, 'tilt')"
                  :aria-describedby="describedBy(index, 'tilt')"
                  :disabled="saving || section.measured !== 'pitch'"
                  @update:model-value="(text: string) => typeDegrees(section.pitch, text)"
                />
                <template #help>
                  How far the camera points down. 0 is level, 90 is straight down. Hold a phone's level app against
                  the camera.
                </template>
              </FieldHelp>
            </div>

            <div class="mt-4">
              <FieldHelp label="Distance to the centre of the view" :help-id="helpId(index, 'distance')">
                <v-text-field
                  :model-value="fieldText(section, 'distance')"
                  label="Distance to the centre of the view"
                  inputmode="decimal"
                  autocomplete="off"
                  :suffix="unit"
                  min-width="min(19rem, 100%)"
                  max-width="20rem"
                  :hint="
                    both(
                      section.measured === 'distance' ? section.distance.value : workedOut(section, 'distance'),
                      unit,
                    )
                  "
                  persistent-hint
                  hide-details="auto"
                  :error-messages="
                    section.measured === 'distance' && section.distance.bad
                      ? [NOT_A_NUMBER]
                      : refusedHere(index, 'view_distance_m')
                  "
                  :id="fieldId(index, 'distance')"
                  :aria-describedby="describedBy(index, 'distance')"
                  :disabled="saving || section.measured !== 'distance'"
                  @update:model-value="(text: string) => typeLength(section.distance, text)"
                />
                <template #help>
                  Along the ground, from the spot right below the camera to the spot on the road at the very centre of
                  the picture.
                </template>
              </FieldHelp>
            </div>

            <div class="mt-6">
              <MountSideView
                :height-m="shownValues(section)?.height_m ?? null"
                :pitch-deg="shownValues(section)?.pitch_deg ?? null"
                :distance-m="shownValues(section)?.view_distance_m ?? null"
                :unit="unit"
              />
            </div>
          </template>
        </template>

        <template v-if="section.sensor_type === 'cameras'">
          <FoldRow
            v-if="section.radar === null"
            v-model="section.rows.intersection"
            name="intersection"
            title="Intersection"
            :value="section.intersection === true ? 'Yes' : 'No'"
            :level="3"
            :attention="refusedHere(index, 'intersection').length > 0"
          >
            <v-checkbox
              :model-value="section.intersection === true"
              :label="TICK_LABEL"
              hide-details="auto"
              :error-messages="refusedHere(index, 'intersection')"
              :disabled="saving"
              @update:model-value="(value: boolean | null) => tick(section, value === true)"
            />
            <p class="text-body-2 text-secondary mt-1">{{ TICK_RECORDS }}</p>
            <Marked
              v-if="section.intersection === true"
              tag="p"
              :on="zoneMarks[index]?.[0] === true"
              class="text-body-2 text-secondary mt-1"
            >
              {{ TICK_ZONES[0] }}<router-link to="/cameras" class="text-primary">{{ TICK_ZONES[1] }}</router-link
              >{{ TICK_ZONES[2] }}
            </Marked>
          </FoldRow>
          <p v-else class="text-body-2 text-secondary mt-6">{{ TICK_SERVED }}</p>
        </template>

        <RadarAim
          v-if="section.aim"
          :form="section.aim"
          :values="shownValues(section)"
          :unit="unit"
          :disabled="saving"
          :can-check="canCheck"
          :working="pending"
          :loads="loads"
          :rows="section.rows"
          :messages="(field: string) => refusedHere(index, field)"
          @text="(field, text) => typeAim(section.aim!, field, text)"
          @choose="(field, value) => chooseAim(section, field, value)"
          @typed="(typed) => setTyped(section, typed)"
          @row="(name, isOpen) => (section.rows[name] = isOpen)"
          @tick="(on) => tick(section, on)"
          @check="checkAgain"
        />

        <v-alert v-if="refusedInSection(index)" type="error" class="mt-4">{{ refusedInSection(index) }}</v-alert>
      </section>

      <section v-if="answer?.ask" class="border-t pt-6 mt-6" aria-labelledby="mounting-question">
        <h2 id="mounting-question" class="text-h6 mb-2">Did the unit move or turn?</h2>
        <div class="mb-2">
          <p v-for="line in changeLines" :key="line" class="text-body-1 text-break">{{ line }}</p>
        </div>
        <v-radio-group
          :model-value="choice"
          hide-details
          :disabled="saving"
          @update:model-value="(value) => chooseAnswer(value as 'moved' | 'measured' | null)"
        >
          <v-radio value="measured" :label="STAYED" />
          <v-radio value="moved" :label="MOVED" />
        </v-radio-group>
        <p v-if="choice === 'measured'" class="text-body-1 mt-2">The record of the running deployment is corrected.</p>
        <p v-else-if="choice === 'moved'" class="text-body-1 mt-2">
          A new deployment starts now for {{ startsNewFor }}. Traffic already recorded keeps the old values.
        </p>
      </section>

      <div class="border-t pt-6 mt-6">
        <div v-if="saveLines.length" data-save-lines class="mb-4">
          <p v-for="(line, index) in saveLines" :key="index" class="text-body-1 text-break">
            <MarkedLine :line="words(line)" :marks="saveMarks[index]" />
          </p>
        </div>
        <div class="d-flex flex-wrap align-center ga-3">
          <v-btn color="primary" size="large" :loading="saving" :disabled="!canSave" @click="save">Save</v-btn>
          <v-btn variant="text" color="primary" size="large" :disabled="saving" @click="cancel">Cancel</v-btn>
          <p v-if="saving && waitingFor > 0" data-waiting role="status" class="text-body-1">{{ waitingWords }}</p>
          <div v-if="result && !result.error" data-result class="d-flex flex-wrap align-center ga-3">
            <p role="status" class="text-body-1">{{ resultText }}</p>
            <v-btn
              v-if="result.radar === 'waiting'"
              variant="text"
              color="primary"
              min-height="44"
              :disabled="!canCheck"
              @click="checkAgain"
            >
              Check again
            </v-btn>
          </div>
        </div>
      </div>
      <v-alert v-if="result?.error" type="error" class="mt-4">{{ result.text }}</v-alert>
      <v-alert v-if="formError" type="error" class="mt-4">
        {{ formError }}
        <template v-if="retry && !anyBad" #append>
          <v-btn variant="text" @click="dryRun()">Try again</v-btn>
        </template>
      </v-alert>
    </template>
  </div>
</template>
