// The list above Save: the lines built from the API's answer, and the names under "Show the names".
import { describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import { textOf } from '../src/modules/location/marks'
import { NOTHING, names, saveItems, type SaveInput } from '../src/modules/location/saveList'
import { CAMERA, MOUNTS, OWN_RADAR, type Correction, type SensorMounting } from './mounting-fixtures'

type Change = components['schemas']['Change']
type Write = components['schemas']['Write']

const RADAR_NAME = 'TM_RADAR_SERIAL_PORT_00'
const ANGLE_KEYS = ['road_angle_deg', 'lane_width_m', 'cosine_inbound_deg', 'cosine_outbound_deg']

function change(type: string, name: string, field: string, counts: boolean): Change {
  return { sensor_type: type, sensor_name: name, field, counts }
}

function write(type: string, name: string, fields: string[]): Write {
  return { sensor_type: type, sensor_name: name, fields }
}

function input(changes: Partial<SaveInput> = {}): SaveInput {
  return {
    loaded: [CAMERA, OWN_RADAR],
    sensors: [CAMERA, OWN_RADAR],
    changes: [],
    writes: [],
    wouldWrite: true,
    ask: false,
    moved: null,
    untouched: false,
    unit: 'ft',
    mounts: MOUNTS,
    ...changes,
  }
}

function correction(inbound: number, outbound: number, inboundPercent: number, outboundPercent: number): Correction {
  return {
    cosine_inbound_deg: inbound,
    cosine_outbound_deg: outbound,
    file_inbound_deg: 0,
    file_outbound_deg: 0,
    inbound_change_percent: inboundPercent,
    outbound_change_percent: outboundPercent,
    would_change: true,
    in_force: null,
    differs: null,
    range_assumed: false,
  }
}

const text = (items: ReturnType<typeof saveItems>) => items.map((item) => textOf(item.line))

// The radar as saved, and with its angle into the road and a lane width changed, its two angles worked out
function radarChanged(inbound = 35.2, outbound = 35.2, inboundPercent = 14.7, outboundPercent = 14.5): SaveInput {
  const after: SensorMounting = {
    ...OWN_RADAR,
    road_angle_deg: 35,
    lane_width_m: 3.5,
    correction: correction(inbound, outbound, inboundPercent, outboundPercent),
  }
  return input({
    loaded: [CAMERA, { ...OWN_RADAR, road_angle_deg: 20 }],
    sensors: [CAMERA, after],
    changes: [change('radars', RADAR_NAME, 'road_angle_deg', true)],
    writes: [write('radars', RADAR_NAME, ANGLE_KEYS)],
  })
}

describe('saveItems', () => {
  it('a corrected height reads in the page unit only, and the settings line comes last', () => {
    expect(
      text(
        saveItems(
          input({
            changes: [change('cameras', 'picam_h265', 'height_m', true)],
            writes: [write('cameras', 'picam_h265', ['height_m', 'view_distance_m'])],
            sensors: [{ ...CAMERA, height_m: 3.96 }, OWN_RADAR],
          }),
        ),
      ),
    ).toEqual(["correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft.", "update this unit's settings."])
  })

  it('with "Yes", a sensor whose change counts starts a new deployment', () => {
    expect(text(saveItems({ ...radarChanged(), ask: true, moved: true }))[0]).toBe(
      "start a new deployment for TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°, the street's facts. " +
        'Traffic already recorded keeps the old values.',
    )
  })

  it('with "No", the same change corrects the record', () => {
    expect(text(saveItems({ ...radarChanged(), ask: true, moved: false }))[0]).toBe(
      "correct the running deployment's record for TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°, " +
        "the street's facts.",
    )
  })

  it('a sensor with no running deployment gets the line that says one starts', () => {
    expect(
      text(
        saveItems(
          input({
            loaded: [{ ...CAMERA, deployment_id: null }, OWN_RADAR],
            sensors: [{ ...CAMERA, height_m: 3.96 }, OWN_RADAR],
            changes: [change('cameras', 'picam_h265', 'height_m', true)],
            writes: [write('cameras', 'picam_h265', ['height_m'])],
          }),
        ),
      )[0],
    ).toBe(
      'save for picam_h265: height 12.0 ft to 13.0 ft. It has no running deployment; one starts with the saved ' +
        'values when Node-RED loads the settings.',
    )
  })

  it("a radar's changed angles are a line of their own", () => {
    expect(text(saveItems(radarChanged()))).toContain(
      'send TM_RADAR_SERIAL_PORT_00 35.2° inbound and 35.2° outbound. Inbound speeds rise 14.7% and outbound ' +
        'speeds 14.5%, from now on.',
    )
  })

  it("the radar's line has today's cases", () => {
    const send = (inboundPercent: number, outboundPercent: number, untouched = false) =>
      text(saveItems({ ...radarChanged(20.4, 20.7, inboundPercent, outboundPercent), untouched })).find((line) =>
        line.startsWith('send '),
      )
    const first = 'send TM_RADAR_SERIAL_PORT_00 20.4° inbound and 20.7° outbound.'
    expect(send(0.04, -0.03)).toBe(`${first} Speeds change by less than 0.1%.`)
    expect(send(6.7, 0.0)).toBe(`${first} Inbound speeds rise 6.7%, from now on. Outbound speeds don't change.`)
    expect(send(0.0, -2.0)).toBe(`${first} Outbound speeds fall 2.0%, from now on. Inbound speeds don't change.`)
    expect(send(6.7, -2.0)).toBe(`${first} Inbound speeds rise 6.7% and outbound speeds fall 2.0%, from now on.`)
    expect(send(-6.7, -6.9)).toBe(`${first} Inbound speeds fall 6.7% and outbound speeds 6.9%, from now on.`)
    expect(send(6.7, 6.9, true)).toBe(
      `${first} The radar isn't set to the correction these values give. Inbound speeds rise 6.7% and outbound ` +
        'speeds 6.9%, from now on.',
    )
  })

  it('the numbers of a line are number parts, so the page can mark them', () => {
    const numbers = saveItems(radarChanged())
      .flatMap((item) => item.line)
      .filter((part) => part.number)
      .map((part) => part.text)
    expect(numbers).toEqual(['20°', '35°', '35.2°', '35.2°', '14.7%', '14.5%'])
  })

  it('a ticked box is named for the radar and set on its camera', () => {
    const served = { ...CAMERA, radar: RADAR_NAME }
    expect(
      text(
        saveItems(
          input({
            loaded: [served, OWN_RADAR],
            sensors: [served, { ...OWN_RADAR, intersection: true }],
            changes: [change('radars', RADAR_NAME, 'intersection', true)],
            writes: [write('cameras', 'picam_h265', ['intersection']), write('radars', RADAR_NAME, ['intersection'])],
          }),
        ),
      ),
    ).toEqual([
      "correct the running deployment's record for TM_RADAR_SERIAL_PORT_00: the intersection box.",
      'set the same tick on picam_h265, which this radar serves.',
      "update this unit's settings.",
    ])
  })

  it('a camera with a box of its own names it in its own line', () => {
    expect(
      text(
        saveItems(
          input({
            sensors: [{ ...CAMERA, intersection: true }, OWN_RADAR],
            changes: [change('cameras', 'picam_h265', 'intersection', true)],
            writes: [write('cameras', 'picam_h265', ['intersection'])],
          }),
        ),
      ),
    ).toEqual(["correct the running deployment's record for picam_h265: the intersection box.", "update this unit's settings."])
  })

  it('the usual mount is corrected even with "Yes"', () => {
    expect(
      text(
        saveItems(
          input({
            ask: true,
            moved: true,
            sensors: [{ ...CAMERA, mount: 'tripod' }, OWN_RADAR],
            loaded: [{ ...CAMERA, mount: 'pole' }, OWN_RADAR],
            changes: [change('cameras', 'picam_h265', 'mount', false)],
            writes: [write('cameras', 'picam_h265', ['mount'])],
          }),
        ),
      )[0],
    ).toBe("correct the running deployment's record for picam_h265: usual mount Pole or sign post to Tripod beside the road.")
  })

  it('a first heading reads from "not set"', () => {
    expect(
      text(
        saveItems(
          input({
            loaded: [{ ...CAMERA, heading_deg: null }, OWN_RADAR],
            sensors: [{ ...CAMERA, heading_deg: 155 }, OWN_RADAR],
            changes: [change('cameras', 'picam_h265', 'heading_deg', false)],
            writes: [write('cameras', 'picam_h265', ['heading_deg'])],
          }),
        ),
      )[0],
    ).toBe("correct the running deployment's record for picam_h265: heading not set to 155°.")
  })

  it('metres read in metres', () => {
    expect(
      text(
        saveItems(
          input({
            unit: 'm',
            sensors: [{ ...CAMERA, height_m: 3.96 }, OWN_RADAR],
            changes: [change('cameras', 'picam_h265', 'height_m', true)],
            writes: [write('cameras', 'picam_h265', ['height_m'])],
          }),
        ),
      )[0],
    ).toContain('height 3.66 m to 3.96 m')
  })

  it('what was measured alone gives only the settings line', () => {
    expect(text(saveItems(input({ writes: [write('cameras', 'picam_h265', ['measured'])] })))).toEqual(["update this unit's settings."])
  })

  it("a write of the control app's copy alone gives only the settings line", () => {
    expect(text(saveItems(input({ writes: [write('cameras', 'picam_h265', [])] })))).toEqual(["update this unit's settings."])
  })

  it('nothing to write gives no items', () => {
    expect(saveItems(input({ wouldWrite: false }))).toEqual([])
    expect(NOTHING).toBe('Nothing to save: these are the saved values.')
  })

  it("sensors come in the page's order, each one's lines together", () => {
    const state = radarChanged()
    const camera = { ...CAMERA, height_m: 3.96 }
    const lines = text(
      saveItems({
        ...state,
        loaded: [CAMERA, ...state.loaded.slice(1)],
        sensors: [camera, ...state.sensors.slice(1)],
        changes: [change('cameras', 'picam_h265', 'height_m', true), ...state.changes],
        writes: [write('cameras', 'picam_h265', ['height_m']), ...state.writes],
      }),
    )
    expect(lines).toEqual([
      "correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft.",
      "correct the running deployment's record for TM_RADAR_SERIAL_PORT_00: angle into the road 20° to 35°, the street's facts.",
      'send TM_RADAR_SERIAL_PORT_00 35.2° inbound and 35.2° outbound. Inbound speeds rise 14.7% and outbound speeds 14.5%, from now on.',
      "update this unit's settings.",
    ])
  })
})

describe('names', () => {
  it('lists the files and tables of the radar example with "Yes"', () => {
    expect(names({ ...radarChanged(), ask: true, moved: true })).toEqual([
      'Settings file: config.yml, under each sensor: road_angle_deg, lane_width_m, cosine_inbound_deg, cosine_outbound_deg',
      'Database: tmdb.sqlite, the deployment table; setup_radar once the radar answers',
      "The control app's own copy: state.sqlite, survey_sensors",
      "With the upload on (the Sharing page), the deployment's record goes to the server with these values.",
      'What the radar then reports, its two angles among it, goes to the server too.',
    ])
  })

  it('names the radar alone for the angles alone', () => {
    const state = radarChanged()
    expect(
      names({ ...state, changes: [], writes: [write('radars', RADAR_NAME, ['cosine_inbound_deg', 'cosine_outbound_deg'])] }),
    ).toEqual([
      'Settings file: config.yml, under each sensor: cosine_inbound_deg, cosine_outbound_deg',
      'Database: tmdb.sqlite, setup_radar once the radar answers',
      "The control app's own copy: state.sqlite, survey_sensors",
      'With the upload on (the Sharing page), what the radar then reports, its two angles among it, goes to the server.',
    ])
  })

  it('names only the control app\'s copy for what was measured alone', () => {
    expect(names(input({ writes: [write('cameras', 'picam_h265', ['measured'])] }))).toEqual([
      "The control app's own copy: state.sqlite, survey_sensors",
    ])
  })

  it('keeps the keys in the list\'s order, none twice', () => {
    const lines = names(
      input({
        changes: [change('cameras', 'picam_h265', 'height_m', true)],
        writes: [
          write('radars', RADAR_NAME, ['intersection', 'heading_deg', 'height_m']),
          write('cameras', 'picam_h265', ['height_m', 'heading_deg']),
        ],
      }),
    )
    expect(lines[0]).toBe('Settings file: config.yml, under each sensor: heading_deg, height_m, intersection')
  })
})
