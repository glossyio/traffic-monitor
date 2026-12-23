// A stand-in for the tm-control API: replaces fetch, answers from a table of canned responses, and records every
// request, so tests run the real API client and check what it sent.
import { vi } from 'vitest'
import type { components } from '../src/api/schema'

type Answer = Response | object | ((request: Request) => Response | Promise<Response>)

export interface Sent {
  method: string
  path: string
  body: unknown // the parsed JSON, an upload's length in bytes, or null
}

// What a request sent: JSON parsed, an upload (application/octet-stream) as its length, anything else as null
async function bodyOf(request: Request): Promise<unknown> {
  const type = request.headers.get('Content-Type')?.split(';')[0].trim()
  if (type === 'application/json') {
    const text = await request.clone().text()
    return text ? JSON.parse(text) : null
  }
  if (type === 'application/octet-stream') return (await request.clone().arrayBuffer()).byteLength
  return null
}

export function json(status: number, body: unknown): Response {
  if (body === null) return new Response(null, { status })
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

export function apiError(status: number, code: string, message: string): Response {
  return json(status, { error: { code, message, detail: null } })
}

// `answers` maps "METHOD /path" to a body (sent as 200), a Response, or a function of the request.
export function fakeApi(answers: Record<string, Answer>) {
  const sent: Sent[] = []
  // The API client sends a Request; the home button's script sends a path and its options
  const fetch = vi.fn(async (input: Request | string, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(new URL(input, window.location.href), init)
    const path = new URL(request.url).pathname
    sent.push({ method: request.method, path, body: await bodyOf(request) })
    const answer = answers[`${request.method} ${path}`]
    if (answer === undefined) return apiError(404, 'not_found', `No fake answer for ${request.method} ${path}`)
    if (typeof answer === 'function') return answer(request)
    return answer instanceof Response ? answer.clone() : json(200, answer)
  })
  vi.stubGlobal('fetch', fetch)
  return { sent, fetch }
}

export const THEME = {
  font: 'Helvetica',
  colors: { background: '#0C1120', header_text: '#3a82ff', body_text: '#f8fafc', link_hover_text: '#8895a7' },
}

export function status(
  claimed: boolean,
  accepted = claimed,
  hotspot: { local_name: string } | null = null,
  hostname: unknown = 'tm-01',
) {
  return { claimed, eula: { version: '1', accepted }, theme: THEME, hotspot, hostname }
}

export const ADMIN = { id: 1, username: 'owner', role: 'admin', created_at: '2026-10-27T12:00:00+00:00' }
export const VIEWER = { id: 2, username: 'alice', role: 'viewer', created_at: '2026-10-27T12:00:00+00:00' }

export function session(claimed: boolean, user: object | null, accepted = claimed) {
  return { claimed, eula_accepted: accepted, user }
}

// A claimed device with the license accepted, `user` logged in, and these answers besides
export function signedIn(user: object, answers: Record<string, unknown> = {}) {
  return fakeApi({
    'GET /api/v1/setup/status': status(true),
    'GET /api/v1/auth/session': session(true, user),
    ...(answers as Record<string, Answer>),
  })
}

// GET /status: a report of these groups, with the summary counted from them. The types are the API's own (schema.d.ts),
// so these fakes can't drift from what the API sends.
export type Group = components['schemas']['Group']
export type Check = components['schemas']['Check']
type Fix = components['schemas']['Fix']

export type Step = components['schemas']['Step']

export function report(
  groups: Group[],
  extra: { generated_at?: string; steps?: Step[]; steps_hidden?: boolean; steps_open?: boolean } = {},
) {
  const summary = { ok: 0, todo: 0, warn: 0, error: 0, unknown: 0 }
  for (const check of groups.flatMap((group) => group.checks)) summary[check.status] += 1
  return {
    generated_at: extra.generated_at ?? '2026-10-28T14:32:00-07:00',
    summary,
    groups,
    steps: extra.steps ?? [],
    steps_hidden: extra.steps_hidden ?? false,
    steps_open: extra.steps_open ?? false,
  }
}

// The setup steps as the backend's STEPS table has them (check, title, optional), and what each step's check says
// when it isn't ok: its page and its fix link, as the backend words them.
export const STEPS: Step[] = [
  { check: 'time.plausible', title: 'Clock', optional: false },
  { check: 'config.deployment', title: 'Location', optional: false },
  { check: 'config.mounting', title: 'Mounting', optional: false },
  { check: 'config.detection', title: 'Detection', optional: false },
  { check: 'config.zones', title: 'Zones', optional: false },
  { check: 'apps.first_count', title: 'First count', optional: false },
  { check: 'network.wifi', title: 'Wi-Fi', optional: true },
  { check: 'config.sharing', title: 'Sharing', optional: true },
]

type Page = components['schemas']['Page']

const STEP_PAGES: Record<string, Page> = {
  'time.plausible': { text: 'Date and time', href: '/time', external: false },
  'config.deployment': { text: 'Location', href: '/location', external: false },
  'config.mounting': { text: 'Mounting', href: '/location/mounting', external: false },
  'config.detection': { text: 'Cameras', href: '/cameras', external: false },
  'config.zones': { text: 'Cameras', href: '/cameras', external: false },
  'apps.first_count': { text: 'Dashboard', href: '/dashboard/', external: true },
  'network.wifi': { text: 'Network', href: '/network', external: false },
  'config.sharing': { text: 'Sharing', href: '/sharing', external: false },
}

const STEP_FIXES: Record<string, Fix | undefined> = {
  'time.plausible': { kind: 'link', text: 'Set the date and time', href: '/time', external: false },
  'config.deployment': { kind: 'link', text: 'Open the Location page', href: '/location', external: false },
  'config.mounting': { kind: 'link', text: 'Open the Mounting page', href: '/location/mounting', external: false },
  'config.detection': { kind: 'link', text: 'Open the Cameras page', href: '/cameras', external: false },
  'config.zones': { kind: 'link', text: 'Open the Cameras page', href: '/cameras', external: false },
  'apps.first_count': undefined, // "Waiting for detection." has no link
  'network.wifi': undefined,
  'config.sharing': { kind: 'link', text: 'Review sharing', href: '/sharing', external: false },
}

// A whole report with the eight steps and one check for each. `statuses` maps a check id to its status (a missing id is
// ok); `overrides[id]` replaces fields of that check. To test a check the report doesn't have, filter it out of the
// group. `steps_open`, when it isn't given, is what a device says for a place whose steps were never all done: true while
// a step that isn't optional isn't ok.
export function stepsReport(
  statuses: Record<string, Check['status']> = {},
  overrides: Record<string, Partial<Check>> = {},
  extra: { generated_at?: string; steps_hidden?: boolean; steps_open?: boolean } = {},
) {
  const checks: Check[] = STEPS.map((step) => {
    const status = statuses[step.check] ?? 'ok'
    const waiting = step.check === 'apps.first_count' && status !== 'ok'
    const check: Check = {
      id: step.check,
      title: step.title,
      status,
      detail: waiting ? 'Waiting for detection.' : status === 'ok' ? `${step.title} is set.` : `${step.title} isn't set.`,
      page: STEP_PAGES[step.check],
    }
    const fix = status === 'ok' ? undefined : STEP_FIXES[step.check]
    if (fix) check.fix = fix
    return { ...check, ...overrides[step.check] }
  })
  const steps_open = extra.steps_open ?? STEPS.some((step, i) => !step.optional && checks[i].status !== 'ok')
  return report([{ id: 'setup', title: 'Setup', checks }], { ...extra, steps: STEPS, steps_open })
}

// A group of n checks with each status, for the verdict
export function counts(ok: number, warn: number, error: number, unknown: number, todo = 0): Group {
  const make = (status: Check['status'], n: number): Check[] =>
    Array.from({ length: n }, (_, i) => ({ id: `${status}${i}`, title: `${status} ${i}`, status, detail: '' }))
  return {
    id: 'services',
    title: 'Services',
    checks: [...make('ok', ok), ...make('todo', todo), ...make('warn', warn), ...make('error', error), ...make('unknown', unknown)],
  }
}

export const RESTART_FRIGATE: Fix = {
  kind: 'restart',
  text: 'Restart Frigate',
  unit: 'frigate.service',
  external: false,
}
export const RESCAN: Fix = { kind: 'rescan', text: 'Re-scan hardware', external: false }

export const SERVICES: Group = {
  id: 'services',
  title: 'Services',
  checks: [
    { id: 'services.pod', title: 'Traffic Monitor pod', status: 'ok', detail: 'Running since 07:12.' },
    { id: 'services.frigate', title: 'Frigate', status: 'error', detail: 'Stopped after a failure.', fix: RESTART_FRIGATE },
  ],
}

export const HARDWARE_RESCAN: Group = {
  id: 'hardware',
  title: 'Hardware',
  checks: [
    {
      id: 'hardware.radar.ttyACM1',
      title: 'Radar on /dev/ttyACM1',
      status: 'warn',
      detail: "A radar is plugged in, but it isn't enabled.",
      fix: RESCAN,
    },
  ],
}

// GET /system/info
const GB = 2 ** 30
export const SYSTEM_INFO: components['schemas']['SystemInfo'] = {
  hostname: 'tm-fake',
  serial: '0000000012345678',
  device_id: 'tm-63a7708f7d308c94',
  model: 'Raspberry Pi 5 Model B Rev 1.0',
  os: 'Debian GNU/Linux 13 (trixie)',
  kernel: '6.12.47+rpt-rpi-2712',
  uptime_seconds: 2 * 86400 + 3 * 3600,
  memory: { total: 8 * GB, available: 5.5 * GB },
  disks: [{ path: '/', total: 58 * GB, used: 50.5 * GB, free: 7.5 * GB }],
  tm: { version: '0.8.0', commit: '2da617a1234567890abcdef1234567890abcdef1', branch: 'dev', modified: false, installing_user: 'pi' },
  components: { frigate: '0.18.1', node_red: '5.0.8', go2rtc: 'v1.9.14', nginx: '1.31.0' },
  soc_temperature_c: 52.7,
  throttled: { raw: '0x0', now: [], since_boot: [] },
}

// GET /radars/settings: the Device page's radar settings. TM_RADAR_SERIAL_PORT_00 is on, set as installed, and has
// answered with those values; TM_RADAR_SERIAL_PORT_01 is off and has never answered.
type RadarSettings = components['schemas']['RadarSettings']
export const RADAR_ON: RadarSettings = {
  name: 'TM_RADAR_SERIAL_PORT_00',
  version: 'v-00-1',
  enabled: true,
  speed_unit: 'mph',
  speed_min: null,
  magnitude_min: null,
  extra_commands: [],
  commands_readable: true,
  expected: { speed_unit: 'mph', speed_min: 5, magnitude_min: 20 },
  reported: {
    part_number: 'OPS243-A',
    firmware_version: '1.2.1',
    cosine_inbound_deg: 0,
    cosine_outbound_deg: 0,
    speed_unit: 'mph',
    sampling_rate: 10000,
    speed_min: 5,
    magnitude_min: 20,
    answered_at: '2026-12-06T12:00:00+00:00',
  },
  differs: false,
}
export const RADAR_OFF: RadarSettings = {
  ...RADAR_ON,
  name: 'TM_RADAR_SERIAL_PORT_01',
  version: 'v-01-1',
  enabled: false,
  reported: null,
  differs: null,
}
export const RADAR_SETTINGS: components['schemas']['RadarSettingsState'] = {
  units: [
    { value: 'mph', label: 'mph', speed_min_default: 5 },
    { value: 'kmph', label: 'km/h', speed_min_default: 8 },
    { value: 'mps', label: 'm/s', speed_min_default: 2.2 },
    { value: 'fps', label: 'ft/s', speed_min_default: 7.3 },
    { value: 'cmps', label: 'cm/s', speed_min_default: 224 },
  ],
  limits: {
    speed_min_max: 10000,
    magnitude_min_max: 65535,
    magnitude_min_default: 20,
    command_max: 80,
    commands_max: 20,
  },
  reported: true,
  radars: [RADAR_ON, RADAR_OFF],
}

// GET /time: the device's clock, 3 minutes behind a phone at 2026-10-28T21:35:12Z
export const PHONE_NOW = new Date('2026-10-28T21:35:12Z')
type TimeResult = components['schemas']['TimeResult']
export const TIME_STATE: components['schemas']['TimeState'] = {
  device_time: '2026-10-28T14:32:12-07:00',
  timezone: 'America/Los_Angeles',
  ntp: { enabled: true, synchronized: false, available: true },
  rtc_time: null,
}
export const TIMEZONES = ['America/Los_Angeles', 'Etc/UTC', 'Europe/Berlin']

// POST /time's answer: the clock as it is afterwards, and what happened
export function timeResult(changes: Partial<TimeResult>): TimeResult {
  const outcome = {
    time_kept_from_ntp: false,
    restarting: [],
    timezone_unknown: false,
    ntp_left_off: false,
    ntp_took_over: false,
  }
  return { ...TIME_STATE, ...outcome, ...changes }
}

// GET /cameras: the Cameras page's state. The rows and radars use the API's own types (schema.d.ts).
export type CameraRow = components['schemas']['CameraRow']
export type CamerasState = components['schemas']['CamerasState']
export type CameraRadar = components['schemas']['CameraRadar']

// An entry that is in step with Frigate: neutral key, all four zones, recording, no radar
export function cameraRow(changes: Partial<CameraRow> = {}): CameraRow {
  return {
    name: 'camera_1_3fa9c2',
    frigate_camera: 'oak_ave_wide',
    in_frigate: 'on',
    detect: true,
    neutral: true,
    duplicate_of: null,
    enabled: true,
    camera_radar: null,
    plate_recognizer: null,
    intersection: false,
    zones_missing: [],
    zones_off: [],
    zone_names: [],
    issues: [],
    zones_note: null,
    ...changes,
  }
}

// A camera's other zones, one of each kind: known words, unknown words, and a name like an address
export const ZONE_NAMES = [
  { name: 'zone_lane_bus', check: null, friendly_name: null },
  { name: 'zone_maple', check: 'unknown_word' as const, friendly_name: null },
  { name: 'zone_nord', check: 'unknown_word' as const, friendly_name: null },
  { name: 'zone_1420_oak_st', check: 'pattern' as const, friendly_name: null },
]

// A zone key Frigate's zone editor made up from a name it couldn't use as a key: not checked, Frigate's name beside it
export const MADE_UP_ZONE = { name: 'zone_a9bacc03', check: null, friendly_name: 'Bus lane (north)' }

// A Frigate camera that no entry points at
export function newRow(frigate_camera = 'oak_ave_tele', changes: Partial<CameraRow> = {}): CameraRow {
  return cameraRow({
    name: null,
    frigate_camera,
    neutral: null,
    enabled: null,
    intersection: null,
    zones_missing: [],
    issues: [{ level: 'error', code: 'not_paired' }],
    ...changes,
  })
}

export const RADARS: CameraRadar[] = [
  { name: 'TM_RADAR_SERIAL_PORT_00', in_config: true, enabled: true, port_open: true },
  { name: 'TM_RADAR_SERIAL_PORT_01', in_config: true, enabled: false, port_open: false },
]

export function camerasState(changes: Partial<CamerasState> = {}): CamerasState {
  return { frigate: 'ok', plates: false, rows: [cameraRow()], radars: RADARS, ...changes }
}

// POST /cameras/{name}/reference: a take of the first camera's pictures, at a place with a point. Its zones are one
// with side lengths, one with none, one that is off in Frigate, and one with no outline.
export type ReferenceOut = components['schemas']['ReferenceOut']
type PictureOut = components['schemas']['PictureOut']
type PicturesState = components['schemas']['PicturesState']
export type ZoneFacts = components['schemas']['ZoneFacts']

export function zoneFacts(changes: Partial<ZoneFacts> = {}): ZoneFacts {
  return {
    key: 'zone_radar',
    color: '#40a05c',
    enabled: true,
    drawn: true,
    corners: [
      { letter: 'A', x: 0.169, y: 0.489 },
      { letter: 'B', x: 0.451, y: 0.358 },
      { letter: 'C', x: 0.821, y: 0.528 },
      { letter: 'D', x: 0.472, y: 0.796 },
    ],
    distances: [12, 7.3, 12, 7.3],
    sides: [
      { start: 'A', end: 'B', length: 12 },
      { start: 'B', end: 'C', length: 7.3 },
      { start: 'C', end: 'D', length: 12 },
      { start: 'D', end: 'A', length: 7.3 },
    ],
    inertia: 3,
    loitering_time: 0,
    speed_threshold: null,
    objects: ['car'],
    filters: {},
    ...changes,
  }
}

export function referenceOut(changes: Partial<ReferenceOut> = {}): ReferenceOut {
  return {
    ticket: 'made-up-ticket',
    expires_in: 600,
    stem: 'tm-reference_3f9a1c2e-si_camera_1_3fa9c2_20261118T183005Z',
    camera: 'camera_1_3fa9c2',
    survey_id: '3f9a1c2e-si',
    taken_at: '2026-11-18T18:30:05Z',
    width: 1536,
    height: 864,
    unit: 'm',
    zones: [
      zoneFacts(),
      zoneFacts({ key: 'zone_capture', color: '#7035b0', distances: [], sides: [] }),
      zoneFacts({ key: 'zone_far', color: '#be8f28', enabled: false, drawn: false, distances: [], sides: [] }),
      zoneFacts({ key: 'zone_lane_bus', color: null, drawn: false, corners: [], distances: [], sides: [] }),
    ],
    has_location: true,
    people: 'none',
    ...changes,
  }
}

// A reference picture kept on the device, as POST .../keep and GET /pictures answer it
export function pictureOut(changes: Partial<PictureOut> = {}): PictureOut {
  return {
    id: '0123456789abcdef',
    survey_id: '3f9a1c2e-si',
    camera: 'camera_1_3fa9c2',
    taken_at: '2026-11-18T18:30:05Z',
    reason: 'manual',
    mark: 'clear',
    after_restart: false,
    bytes: 412000,
    ...changes,
  }
}

// One take the device is waiting to try, as GET /pictures lists it
type WaitingOut = components['schemas']['WaitingOut']
export function waitingOut(changes: Partial<WaitingOut> = {}): WaitingOut {
  return { survey_id: '3f9a1c2e-si', camera: 'camera_1_3fa9c2', reason: 'deployed', state: 'waiting', due_in: 540, ...changes }
}

// GET /pictures: this many pictures, newest first, and the device's totals
export function picturesState(pictures: number): PicturesState {
  const list = Array.from({ length: pictures }, (_, at) => pictureOut({ id: (at + 1).toString(16).padStart(16, '0') }))
  return {
    pictures: list,
    stored: pictures,
    stored_bytes: list.reduce((sum, one) => sum + one.bytes, 0),
    limit: 200,
    waiting: [],
  }
}

// GET /network: Ethernet connected, and the Wi-Fi radio on the unit's own hotspot
type NetworkState = components['schemas']['NetworkState']
export const NETWORK_STATE: NetworkState = {
  hostname: 'tm-ab12',
  local_name: 'tm-ab12.local',
  readable: true,
  ethernet: {
    connected: true,
    mac: '2C:CF:67:00:AB:11',
    addresses: ['192.168.1.57'],
    gateway: '192.168.1.1',
    dns: ['192.168.1.1', '1.1.1.1'],
  },
  wifi: {
    connected: true,
    mac: '2C:CF:67:00:AB:12',
    addresses: ['10.42.0.1'],
    gateway: null,
    dns: [],
    mode: 'hotspot',
    network: null,
    signal: null,
  },
  internet: 'reachable',
  hotspot: { enabled: true, active: true, name: 'TM-AB12', hidden: false, security: 'wpa2', address: '10.42.0.1' },
}

export function networkState(changes: Partial<NetworkState>): NetworkState {
  return { ...NETWORK_STATE, ...changes }
}

// GET /network/wifi: two saved networks (Home in range, Depot not) and five nearby, strongest first, scanned a minute
// ago. The password-only rule of Join is the Join dialog's; this table only has what the section lists.
type WifiNetworks = components['schemas']['WifiNetworks']
export const WIFI_NETWORKS: WifiNetworks = {
  readable: true,
  radio: 'on',
  saved: [
    { uuid: 'u-home', name: 'HomeNet', in_use: false, automatic: true, hidden: false, in_range: true, could_not_join: false },
    { uuid: 'u-depot', name: 'Depot', in_use: false, automatic: true, hidden: false, in_range: false, could_not_join: false },
  ],
  nearby: [
    { name: 'HomeNet', signal: 82, security: 'password', saved: true, in_use: false },
    { name: 'CafeGuest', signal: 64, security: 'open', saved: false, in_use: false },
    { name: 'OfficeCorp', signal: 55, security: 'enterprise', saved: false, in_use: false },
    { name: 'Neighbour', signal: 41, security: 'password', saved: false, in_use: false },
    { name: 'NewerRouter', signal: 30, security: 'wpa3', saved: false, in_use: false },
  ],
  scanned_seconds_ago: 90,
  join: null,
}

export function wifiNetworks(changes: Partial<WifiNetworks>): WifiNetworks {
  return { ...WIFI_NETWORKS, ...changes }
}

// GET /network/join: a join whose test passed, 3 minutes 12 seconds before the unit switches. The unit was on its
// hotspot (profile tm-hotspot) when it started.
type JoinState = components['schemas']['JoinState']
export const JOIN_COUNTDOWN: JoinState = {
  stage: 'countdown',
  network: 'Neighbour',
  saved: false,
  before: 'tm-hotspot',
  joined: true,
  reason: null,
  address: '192.168.1.80',
  internet: 'reachable',
  seconds_left: 192,
  finished_at: null,
}

export function joinState(changes: Partial<JoinState>): JoinState {
  return { ...JOIN_COUNTDOWN, ...changes }
}

// GET /sharing: a new device that has never been asked, with a place in use that has a location and a maintainer's
// server it could upload to. An admin sees the token's state; a viewer's `token` is null (see viewerSharing).
export type SharingState = components['schemas']['SharingState']

// GET /surveys with the public map off: no place has a display or a start, and nothing is shown
export const PLACE_MAP_NONE: components['schemas']['PlaceMap'] = { display: null, size: null, listed: false }
export const PUBLIC_MAP_OFF: components['schemas']['MapState'] = {
  live: false,
  on: false,
  target: null,
  limit: { display: 'off', size: null },
  shown: 0,
  left_out: 0,
}
export const SHARING_NONE = { granted: false, at: null, notice_version: null }
// The location the server receives with no choice in force: an approximate location at the database's own size
export const LOCATION_DEFAULT: SharingState['location'] = {
  location: 'approximate',
  size: 8,
  recorded: false,
  at: null,
  notice_version: null,
}
export const SHARING_STATE: SharingState = {
  enabled: false,
  target: null,
  host: null,
  protocol: 'https',
  port: null,
  maintainer_host: 'tb.example.invalid',
  token: {
    name: 'thingsboard_access_token',
    title: 'ThingsBoard access token',
    set: false,
    restarts: ['node-red-tm.service'],
  },
  share_data: SHARING_NONE,
  location: LOCATION_DEFAULT,
  public_map: SHARING_NONE,
  public_map_live: false,
  notice_version: '1',
  notice_current: false,
  review_needed: false,
  has_location: true,
  writable: true,
  server: { state: 'off', at: null },
  download: null,
  default: { location: 'approximate', size: 8 },
  map_places: { shown: 0, left_out: 0, stored: 0 },
  map_place: null,
}

export function sharingState(changes: Partial<SharingState> = {}): SharingState {
  return { ...SHARING_STATE, ...changes }
}

// What an admin's Sharing state says about the download card: the database's size in bytes (700 MB), the places with
// a location, the five area sizes' widths in metres at 45.0 degrees, and that a copy carries no public map choices
export const DOWNLOAD_FACTS: NonNullable<SharingState['download']> = {
  database_bytes: 734003200,
  exact_places: 2,
  pictures: 0,
  areas: [
    { size: 1, across_m: 172 },
    { size: 2, across_m: 342 },
    { size: 4, across_m: 682 },
    { size: 8, across_m: 1364 },
    { size: 32, across_m: 5454 },
  ],
  map_choices: false,
}

// What GET /sharing/download/preview answers for an approximate copy at size 4 of one place at 45.52252, -122.6912
export const COPY_PREVIEW: components['schemas']['CopyPreview'] = {
  tables: [
    {
      name: 'deployment',
      columns: ['survey_id', 'lat', 'lon', 'location_precision'],
      rows: [['0a1b2c3d-si', 45.52, -122.69, 2]],
    },
    {
      name: 'survey_approximate_location',
      columns: ['survey_id', 'lat', 'lon', 'radius_m'],
      rows: [['0a1b2c3d-si', 45.5225, -122.6925, 340]],
    },
  ],
  more_places: 0,
}

// What GET /sharing/preview answers for each choice, for the place at 45.5225, -122.6925 with one radar's open row,
// at the widths DOWNLOAD_FACTS lists (a radius is half the width)
export type SentPreview = components['schemas']['SentPreview']
export const SENT_PLACE = '3f9a1c2e-si'
export function sentFor(location: 'none' | 'approximate' | 'exact', size: 1 | 2 | 4 | 8 | 32 = 8): SentPreview {
  const emptied = location === 'none' || (location === 'approximate' && size === 32)
  const row = emptied ? { lat: null, lon: null } : { lat: 45.52, lon: -122.69 }
  const payload: SentPreview['payload'] = {
    deployments: { radar_1: row, deploymentTopLevel: { survey_id: SENT_PLACE } },
  }
  if (location === 'approximate') {
    const area = DOWNLOAD_FACTS.areas.find((a) => a.size === size)!
    payload.approximate_location = { survey_id: SENT_PLACE, lat: 45.5225, lon: -122.6925, radius_m: area.across_m / 2 }
  }
  if (location === 'exact') payload.exact_location = { survey_id: SENT_PLACE, lat: 45.52252, lon: -122.6912 }
  return { has_location: true, payload }
}

// GET /surveys with the public map on and live for the maintainer's server, which receives an approximate location at
// size 4: a place in use shown as an area (listed), a planned place whose deploy would start where the last place was,
// a used place set to off, and a used place nobody chose anything for. All four have a location and the widths of
// DOWNLOAD_FACTS.
export type PlacesState = components['schemas']['PlacesState']
export type SurveyOut = components['schemas']['SurveyOut']
export function placeOut(changes: Partial<SurveyOut> = {}): SurveyOut {
  return {
    id: 'a1b2c3d4-si',
    description: null,
    lat: 45.0,
    lon: -122.0,
    status: 'used',
    source: 'ui',
    created_at: '2026-10-01T12:00:00+00:00',
    updated_at: '2026-10-01T12:00:00+00:00',
    headings: [],
    timezone: null,
    keep_pictures: false,
    stored_lat: 45.0,
    stored_lon: -122.0,
    first_used: null,
    last_used: null,
    open_count: 0,
    deployment_count: 0,
    imported: false,
    pictures: 0,
    areas: DOWNLOAD_FACTS.areas,
    map: PLACE_MAP_NONE,
    map_start: null,
    ...changes,
  }
}
export const MAP_IN_USE_ID = 'a1b2c3d4-si'
export const MAP_PLANNED_ID = '0f0e0d0c-si'
export const MAP_USED_OFF_ID = 'c0ffee01-si'
export const MAP_USED_NONE_ID = 'd00dfeed-si'
export const MAP_ON: PlacesState = {
  in_use: MAP_IN_USE_ID,
  sensors: [],
  sharing: { kind: 'approximate', target: 'maintainer', size: 4 },
  surveys: [
    placeOut({
      id: MAP_IN_USE_ID,
      description: 'Front of the school',
      status: 'in_use',
      map: { display: 'area', size: 4, listed: true },
      map_start: { display: 'area', size: 4, source: 'own' },
    }),
    placeOut({
      id: MAP_PLANNED_ID,
      description: 'Corner by the park',
      status: 'planned',
      map_start: { display: 'area', size: 4, source: 'last_place' },
    }),
    placeOut({
      id: MAP_USED_OFF_ID,
      status: 'used',
      map: { display: 'off', size: 4, listed: false },
      map_start: { display: 'off', size: 4, source: 'own' },
    }),
    placeOut({
      id: MAP_USED_NONE_ID,
      status: 'used',
      map_start: { display: 'off', size: 4, source: 'default' },
    }),
  ],
  unassigned: null,
  reconcile: 'done',
  nodered: true,
  map: { style_url: 'https://tiles.example.invalid/style' },
  public_map: {
    live: true,
    on: true,
    target: 'maintainer',
    limit: { display: 'area', size: 4 },
    shown: 1,
    left_out: 0,
  },
  clock_timezone: null,
}

// GET /surveys while sharing by file is in force and the map is on (SHARING_BY_FILE's): MAP_ON's places, the place in
// use shown as its street block, which by file a place may take, and no server's level to hold the list to.
export const MAP_BY_FILE: PlacesState = {
  ...MAP_ON,
  sharing: { kind: 'file', target: 'file', size: null },
  surveys: MAP_ON.surveys.map((place) =>
    place.id === MAP_IN_USE_ID
      ? { ...place, map: { display: 'exact', size: 4, listed: true }, map_start: { display: 'exact', size: 4, source: 'own' } }
      : place,
  ),
  public_map: { ...MAP_ON.public_map, target: 'file', limit: { display: 'exact', size: 1 } },
}

// What GET /surveys/{id}/map/preview answers: the place's entry on the list (an area, or a street block's shape), or an
// empty list when the place isn't listed. The point is the fixtures' 45.0, -122.0; a radius is half a width of
// DOWNLOAD_FACTS.
export type MapPreview = components['schemas']['MapPreview']
export function mapPreviewFor(placeId: string, mode: 'area' | 'block' | null = 'area', radius_m = 341): MapPreview {
  const places = mode === null ? {} : { [placeId]: { mode, lat: 45.0, lon: -122.0, radius_m } }
  return { listed: mode !== null, payload: { public_map: { places } } }
}

// A device sharing data with the maintainer's server under the current notice, with the token set
export const SHARING_ON: SharingState = sharingState({
  enabled: true,
  target: 'maintainer',
  host: 'tb.example.invalid',
  token: { ...SHARING_STATE.token!, set: true },
  share_data: { granted: true, at: '2026-11-01T12:00:00+00:00', notice_version: '1' },
  notice_current: true,
  server: { state: 'waiting', at: null },
  map_place: {
    survey_id: SENT_PLACE,
    display: 'area',
    size: 8,
    source: 'default',
    has_location: true,
  },
})

// GET /sharing with the public map live, a maintainer's server receiving an approximate location at size 4, and the
// place in use (MAP_ON's, with a location) shown as an area of that size, as it chose. The map's box is unticked and
// no place is shown yet; a test ticks it, or grants it, as it needs. The widths are DOWNLOAD_FACTS'.
export const SHARING_LIVE: SharingState = sharingState({
  ...SHARING_ON,
  public_map_live: true,
  location: { location: 'approximate', size: 4, recorded: true, at: '2026-11-02T12:00:00+00:00', notice_version: '1' },
  download: DOWNLOAD_FACTS,
  map_places: { shown: 0, left_out: 0, stored: 1 },
  map_place: { survey_id: MAP_IN_USE_ID, display: 'area', size: 4, source: 'own', has_location: true },
})

// GET /sharing while sharing by file is in force, the public map live: the upload off with the maintainer's host and no
// token, Share data and the map granted for `file` under the current notice, no location recorded (each copy carries
// its own), and the place in use (MAP_ON's) shown as its street block, which by file may be chosen.
export const SHARING_BY_FILE: SharingState = sharingState({
  enabled: false,
  target: 'file',
  host: 'tb.example.invalid',
  share_data: { granted: true, at: '2026-11-01T12:00:00+00:00', notice_version: '1' },
  location: LOCATION_DEFAULT,
  public_map: { granted: true, at: '2026-11-01T12:00:00+00:00', notice_version: '1' },
  public_map_live: true,
  notice_current: true,
  server: { state: 'off', at: null },
  download: DOWNLOAD_FACTS,
  map_places: { shown: 1, left_out: 0, stored: 1 },
  map_place: { survey_id: MAP_IN_USE_ID, display: 'exact', size: 4, source: 'own', has_location: true },
})

// What PUT /sharing answers when the save would change what the public map shows for places that aren't the one in
// use: a 409 whose detail counts them
export function placesChange(shown: number, resized: number, turned_off: number): Response {
  return json(409, {
    error: {
      code: 'places_change',
      message: 'Saving this changes what the public map shows.',
      detail: { shown, resized, turned_off },
    },
  })
}

// GET /update: 0.8.0 installed from a clean copy on Stable, with nothing checked yet and no run. The offers are the two
// a check can find, one per channel, and a run is the stable one in its Prepare stage.
export type UpdateState = components['schemas']['UpdateState']
export type UpdateOffer = components['schemas']['Offer']
export type UpdateRun = components['schemas']['Run']
export const INSTALLED_COMMIT = '2da617a1234567890abcdef1234567890abcdef1'
export const STABLE_OFFER: UpdateOffer = {
  channel: 'stable',
  relation: 'ahead',
  version: '0.8.1',
  commit: '5'.repeat(40),
  tag: 'v0.8.1',
  released_at: '2026-11-20T10:00:00Z',
  ahead_by: null,
  checked_at: '2026-11-26T12:00:00Z',
}
export const DEVELOPMENT_OFFER: UpdateOffer = {
  channel: 'development',
  relation: 'ahead',
  version: null,
  commit: '6'.repeat(40),
  tag: null,
  released_at: null,
  ahead_by: 12,
  checked_at: '2026-11-26T12:00:00Z',
}

export type UpdateNotes = components['schemas']['Notes']
export type PastRun = components['schemas']['PastRun']
export const RELEASE_NOTES: UpdateNotes = {
  kind: 'release',
  text: '## Fixes\n\n- The **Wi-Fi** page keeps its order.\n- See [the guide](https://docs.trafficmonitor.ai/).\n\n<img src=x onerror=alert(1)>',
  changes: [],
  more: false,
  url: 'https://github.com/glossyio/traffic-monitor/releases/tag/v0.8.1',
}
export const CHANGES_NOTES: UpdateNotes = {
  kind: 'changes',
  text: '',
  changes: [
    { number: 390, title: 'Show the update job on the page', url: 'https://github.com/glossyio/traffic-monitor/pull/390' },
    { number: 388, title: 'Aim the radar with the compass', url: 'https://github.com/glossyio/traffic-monitor/pull/388' },
  ],
  more: false,
  url: 'https://github.com/glossyio/traffic-monitor/compare/2da617a...6666666',
}
// A past run's row (the history): an update to 0.8.1 that went well, ended at 12:40
export function pastRun(changes: Partial<PastRun> = {}): PastRun {
  return {
    run_id: '20261126T120500Z',
    channel: 'stable',
    from_version: '0.8.0',
    from_commit: INSTALLED_COMMIT,
    to_version: '0.8.1',
    to_commit: STABLE_OFFER.commit,
    to_tag: 'v0.8.1',
    status: 'ok',
    reason: null,
    stage: 'cleanup',
    started_at: '2026-11-26T12:05:00Z',
    ended_at: '2026-11-26T12:40:00Z',
    restore_point: null,
    ...changes,
  }
}

// can_retry follows `retry` unless a test says otherwise: a run to carry on from that no check blocks
export function updateState(changes: Partial<UpdateState> = {}): UpdateState {
  return {
    installed: { version: '0.8.0', channel: 'stable', commit: INSTALLED_COMMIT, modified: false, source_known: true },
    offer: null,
    checks: [],
    can_start: true,
    run: null,
    started: null,
    retry: null,
    can_retry: changes.retry != null,
    history: [],
    ...changes,
  }
}

// GET /update/notice: what the home page's banner says. A run under way, by default.
export type Notice = components['schemas']['Notice']
export function updateNotice(changes: Partial<Notice> = {}): Notice {
  return { status: 'running', version: '0.8.1', commit: '1234567', at: null, ...changes }
}

export function updateRun(changes: Partial<UpdateRun> = {}): UpdateRun {
  return {
    status: 'running',
    readable: true,
    run_id: '20261126T120500Z',
    channel: 'stable',
    from_version: '0.8.0',
    from_commit: INSTALLED_COMMIT,
    to_version: '0.8.1',
    to_commit: STABLE_OFFER.commit,
    to_tag: 'v0.8.1',
    stage: 'prepare',
    stages: [
      { id: 'fetch', started_at: '2026-11-26T12:05:00Z', finished_at: '2026-11-26T12:05:40Z' },
      { id: 'verify', started_at: '2026-11-26T12:05:40Z', finished_at: '2026-11-26T12:05:41Z' },
      { id: 'prepare', started_at: '2026-11-26T12:05:41Z', finished_at: null },
    ],
    reason: null,
    detail: null,
    restore_point: null,
    finished_at: null,
    ...changes,
  }
}
