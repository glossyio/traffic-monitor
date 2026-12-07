// What the Mounting page's specs share: the API's answers for a camera, its radar, and an air-quality sensor at a
// place in use, the builders that vary them, and the helpers that find and drive the page's fields and buttons.
import { flushPromises, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { expect, vi } from 'vitest'
import type { components } from '../src/api/schema'
import { ADMIN, json, signedIn, type Sent, PLACE_MAP_NONE, PUBLIC_MAP_OFF } from './fake-api'
import { mountApp } from './mount'

export type PlacesState = components['schemas']['PlacesState']
export type SurveyOut = components['schemas']['SurveyOut']
export type MountingState = components['schemas']['MountingState']
export type SensorMounting = components['schemas']['SensorMounting']
export type MountingOut = components['schemas']['MountingOut']
export type MountingIn = components['schemas']['MountingIn']
export type SensorMountingIn = components['schemas']['SensorMountingIn']
export type Aim = components['schemas']['Aim']
export type Lane = components['schemas']['Lane']
export type Direction = components['schemas']['Direction']
export type Correction = components['schemas']['Correction']
export type RadarInForce = components['schemas']['RadarInForce']
export type Street = components['schemas']['Street']

export const IN_USE: SurveyOut = {
  id: 'a1b2c3d4-si',
  description: 'Front of the school',
  lat: 45.0,
  lon: -122.0,
  status: 'in_use',
  source: 'ui',
  created_at: '2026-10-01T12:00:00+00:00',
  updated_at: '2026-10-01T12:00:00+00:00',
  headings: [],
  stored_lat: 45.0,
  stored_lon: -122.0,
  first_used: null,
  last_used: null,
  open_count: 2,
  deployment_count: 2,
  imported: false,
  pictures: 0,
  areas: [],
  map: PLACE_MAP_NONE,
  map_start: null,
  timezone: null,
  keep_pictures: false,
}

export const PLACES: PlacesState = {
  in_use: IN_USE.id,
  sensors: [
    { sensor_type: 'cameras', sensor_name: 'picam_h265', heading_deg: 40 },
    { sensor_type: 'radars', sensor_name: 'TM_RADAR_SERIAL_PORT_00', heading_deg: 40 },
  ],
  sharing: { kind: 'none', target: null, size: null },
  surveys: [IN_USE],
  unassigned: null,
  reconcile: 'done',
  nodered: true,
  map: { style_url: null },
  public_map: PUBLIC_MAP_OFF,
  clock_timezone: null,
}

export const SURVEYS = 'GET /api/v1/surveys'
export const MOUNTING = 'GET /api/v1/surveys/a1b2c3d4-si/mounting'
export const SAVE = 'PUT /api/v1/surveys/a1b2c3d4-si/mounting'

export const MOUNTS = [
  { key: 'tripod', title: 'Tripod beside the road', height_m: 2.13, pitch_deg: 15, road_angle_deg: 45, intersection: false },
  { key: 'pole', title: 'Pole or sign post', height_m: 3.66, pitch_deg: 15, road_angle_deg: 30, intersection: false },
  { key: 'window', title: 'Upstairs window over an intersection', height_m: 4.88, pitch_deg: 15, road_angle_deg: null, intersection: true },
]

// The API's three example streets, as the spec's table has them
export const STREETS: Street[] = [
  {
    key: 'neighbourhood',
    title: 'Neighbourhood street',
    note: 'No centre line: one shared lane, parking on both sides',
    lane_distance_m: 6.1,
    lane_width_m: 3.05,
    lanes_inbound: 1,
    lanes_outbound: 1,
    turn_lane: false,
    shared_lane: true,
  },
  {
    key: 'business',
    title: 'Business street',
    note: 'One lane each way, parking on both sides',
    lane_distance_m: 6.1,
    lane_width_m: 3.35,
    lanes_inbound: 1,
    lanes_outbound: 1,
    turn_lane: false,
    shared_lane: false,
  },
  {
    key: 'arterial',
    title: 'Arterial',
    note: 'Two lanes each way and a turning lane, no parking',
    lane_distance_m: 3.66,
    lane_width_m: 3.66,
    lanes_inbound: 2,
    lanes_outbound: 2,
    turn_lane: true,
    shared_lane: false,
  },
]

// A camera on a pole, 12 ft up, tilted 15°, facing NE (40°)
export function sensor(changes: Partial<SensorMounting> = {}): SensorMounting {
  return {
    sensor_type: 'cameras',
    sensor_name: 'picam_h265',
    heading_deg: 40,
    pitch_deg: 15,
    height_m: 3.66,
    view_distance_m: 13.66,
    measured: 'pitch',
    mount: 'pole',
    camera: null,
    radar: null,
    same_as_camera: false,
    deployment_id: '1790000000000-0a1b2c3d-d',
    recorded: true,
    previous: null,
    aim: null,
    correction: null,
    ...changes,
  }
}

export const CAMERA = sensor()
// Its radar, mounted as the camera is
export const RADAR = sensor({
  sensor_type: 'radars',
  sensor_name: 'TM_RADAR_SERIAL_PORT_00',
  camera: 'picam_h265',
  same_as_camera: true,
  deployment_id: '1790000000000-4567cdef-d',
})
// The same radar, turned and lower than the camera
export const OWN_RADAR = { ...RADAR, heading_deg: 90, height_m: 2.13, view_distance_m: 7.95, same_as_camera: false }
export const AIR = sensor({
  sensor_type: 'airquality_monitors',
  sensor_name: 'sensorname01',
  heading_deg: null,
  pitch_deg: null,
  height_m: null,
  view_distance_m: null,
  measured: null,
  mount: null,
})
// A camera with nothing recorded but its heading
export const BARE = sensor({ pitch_deg: null, height_m: null, view_distance_m: null, measured: null, mount: null })
// What a sensor's `previous` holds with none of a radar's aim saved
export const NO_AIM = {
  road_angle_deg: null,
  lane_distance_m: null,
  lane_width_m: null,
  lanes_inbound: null,
  lanes_outbound: null,
  turn_lane: null,
  inbound_side: null,
  intersection: null,
  cosine_typed: false,
  cosine_inbound_deg: null,
  cosine_outbound_deg: null,
}

export function mounting(sensors: SensorMounting[], changes: Partial<MountingState> = {}): MountingState {
  return { sensors, mounts: MOUNTS, streets: [], nodered: true, writes: [], would_write: false, ...changes }
}

// A dry run's or a save's answer
export function out(sensors: SensorMounting[], changes: Partial<MountingOut> = {}): MountingOut {
  return {
    saved: false,
    sensors,
    changes: [],
    ask: false,
    suggested: null,
    new_deployments: [],
    reloaded: null,
    radar_answered: null,
    writes: [],
    would_write: false,
    ...changes,
  }
}

// The part of an answer that says a save writes these fields, by sensor as "type/name":
// writing({ 'cameras/picam_h265': ['height_m'] })
export function writing(fields: Record<string, string[]>): Pick<MountingOut, 'writes' | 'would_write'> {
  const writes = Object.entries(fields).map(([sensor, names]) => {
    const [sensor_type, sensor_name] = sensor.split('/')
    return { sensor_type, sensor_name, fields: names }
  })
  return { writes, would_write: writes.length > 0 }
}

// Answers PUT with `dry` for a dry run and `save` for a save
export type Answer = Response | object | Promise<Response>

export function puts(dry: (body: MountingIn) => Answer, save: (body: MountingIn) => Answer = dry) {
  return async (request: Request) => {
    const body = (await request.clone().json()) as MountingIn
    const answer = await (body.dry_run === false ? save(body) : dry(body))
    return answer instanceof Response ? answer : json(200, answer)
  }
}

export function refused(field: string, index: number, message: string) {
  return json(422, { error: { code: 'validation', message, detail: { field, index } } })
}

export async function open(state: MountingState | Response, answers: Record<string, unknown> = {}) {
  const api = signedIn(ADMIN, { [SURVEYS]: PLACES, [MOUNTING]: state, ...answers })
  const app = await mountApp('/location/mounting')
  return { api, ...app }
}

// The wait after a change, and what it sends
export async function pause() {
  await vi.advanceTimersByTimeAsync(400)
  await flushPromises()
}

export function dryRuns(sent: Sent[]) {
  return sent.filter((r) => r.method === 'PUT' && (r.body as MountingIn).dry_run !== false)
}

export function saves(sent: Sent[]) {
  return sent.filter((r) => r.method === 'PUT' && (r.body as MountingIn).dry_run === false)
}

export function section(wrapper: VueWrapper, name: string): DOMWrapper<Element> {
  const found = wrapper.findAll('[data-sensor]').filter((s) => s.attributes('data-sensor') === name)
  expect(found.length, `one section for ${name}`).toBe(1)
  return found[0]
}

// The input inside `root` whose <label for=...> reads `label`
export function fieldOf(root: DOMWrapper<Element> | VueWrapper, label: string): DOMWrapper<HTMLInputElement> {
  const ids = new Set(
    root
      .findAll('label')
      .filter((l) => l.text().trim() === label && l.attributes('for'))
      .map((l) => l.attributes('for')),
  )
  expect([...ids].length, `one field labelled "${label}"`).toBe(1)
  return root.find<HTMLInputElement>(`[id="${[...ids][0]}"]`)
}

export function hasField(root: DOMWrapper<Element>, label: string) {
  return root.findAll('label').some((l) => l.text().trim() === label)
}

export function buttonOf(root: DOMWrapper<Element> | VueWrapper, text: string) {
  const found = root.findAll('button').filter((b) => b.text().trim() === text)
  expect(found.length, `one button reading "${text}"`).toBe(1)
  return found[0]
}

export async function type(root: DOMWrapper<Element>, label: string, text: string) {
  await fieldOf(root, label).setValue(text)
  await flushPromises()
}

export async function pick(root: DOMWrapper<Element> | VueWrapper, label: string) {
  await fieldOf(root, label).setValue(true)
  await flushPromises()
}

export async function press(root: DOMWrapper<Element> | VueWrapper, text: string) {
  await buttonOf(root, text).trigger('click')
  await flushPromises()
}

export const HEIGHT = 'Height above the road'
export const TILT = 'Tilt below level'
export const DISTANCE = 'Distance to the centre of the view'
export const HEADING = 'Degrees from north'
export const MEASURED_TILT = 'I measured the tilt'
export const MEASURED_DISTANCE = 'I measured the distance'
export const SAME = 'Same as picam_h265'
export const STAYED = 'No, it is where it was. I measured it better.'
export const MOVED = 'Yes, it was moved or turned.'
