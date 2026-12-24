// The Mounting page: how the unit is mounted at the place in use, one section per sensor, checked with the API's dry
// run after each change and saved with PUT /surveys/{id}/mounting.
import { flushPromises, type DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { OFFLINE_MESSAGE } from '../src/api/client'
import { ADMIN, apiError, json, signedIn, type Sent } from './fake-api'
import { mountApp } from './mount'
import {
  type SurveyOut,
  type SensorMounting,
  type MountingOut,
  type MountingState,
  type MountingIn,
  type SensorMountingIn,
  type Aim,
  type Lane,
  type Direction,
  type Correction,
  type RadarInForce,
  IN_USE,
  PLACES,
  SURVEYS,
  MOUNTING,
  SAVE,
  sensor,
  CAMERA,
  RADAR,
  OWN_RADAR,
  AIR,
  BARE,
  NO_AIM,
  mounting,
  out,
  puts,
  refused,
  open,
  pause,
  dryRuns,
  saves,
  section,
  fieldOf,
  hasField,
  buttonOf,
  type,
  pick,
  press,
  HEIGHT,
  TILT,
  DISTANCE,
  HEADING,
  MEASURED_TILT,
  MEASURED_DISTANCE,
  SAME,
  STAYED,
  MOVED,
  writing,
  STREETS,
} from './mounting-fixtures'

// What a save of the camera's new height writes
const CAMERA_HEIGHT = writing({ 'cameras/picam_h265': ['height_m', 'view_distance_m'] })

// The lines of the list above Save (each one's text), or none while there is no list
function saveBullets(wrapper: VueWrapper): string[] {
  return wrapper.findAll('[data-save-list] li').map((li) => li.text())
}

// A field's description for a screen reader: the line of messages under the field (its hint or its error) first, then
// the help paragraph its button opens. Vuetify names the messages line `<field id>-messages`.
async function checkDescribed(root: DOMWrapper<Element>, label: string, bad: () => Promise<void>) {
  const field = fieldOf(root, label)
  const helpId = root
    .findAll('button')
    .find((b) => b.attributes('aria-label') === `Help: ${label}`)!
    .attributes('aria-controls')
  const fieldId = field.attributes('id')!
  expect(field.attributes('aria-describedby'), label).toBe(`${fieldId}-messages ${helpId}`)
  await bad()
  const messages = root.find(`[id="${fieldId}-messages"]`)
  expect(messages.exists(), `${label}: the messages line exists while the field is in error`).toBe(true)
  expect(messages.text(), label).toContain('Enter a number, such as 12 or 12.5.')
}

describe('the Mounting page', () => {
  beforeEach(() => {
    document.body.replaceChildren()
    localStorage.clear()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  })
  afterEach(() => vi.useRealTimers())

  it('it lists a section for each sensor, the radar after its camera', async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR, AIR]))
    expect(wrapper.find('h1').text()).toBe('Mounting')
    expect(wrapper.text()).toContain('Front of the school')
    expect(wrapper.text()).toContain('a1b2c3d4-si')
    expect(wrapper.text()).toContain('How the unit is mounted at this place.')
    const back = wrapper.find('main').findAll('a').filter((a) => a.text().trim() === 'Location')
    expect(back.map((a) => a.attributes('href'))).toEqual(['/location'])
    expect(wrapper.findAll('[data-sensor]').map((s) => s.attributes('data-sensor'))).toEqual([
      'picam_h265',
      'TM_RADAR_SERIAL_PORT_00',
      'sensorname01',
    ])
    expect(section(wrapper, 'picam_h265').find('h2').text()).toBe('picam_h265')
    expect(section(wrapper, 'TM_RADAR_SERIAL_PORT_00').find('h2').text()).toBe('TM_RADAR_SERIAL_PORT_00')
    expect(section(wrapper, 'picam_h265').text()).toContain('Which way it faces')
    expect(section(wrapper, 'picam_h265').find('svg[aria-label^="Side view"]').exists()).toBe(true)
  })

  it('the introduction is one sentence', async () => {
    const { wrapper } = await open(mounting([CAMERA]))
    expect(wrapper.text()).toContain('How the unit is mounted at this place.')
    expect(wrapper.text()).not.toContain('help place the recorded paths')
  })

  it('each of the height, the tilt, and the distance has a help button, closed, that opens its sentence', async () => {
    const { wrapper } = await open(mounting([CAMERA]))
    const camera = section(wrapper, 'picam_h265')
    const helps: [string, string][] = [
      [HEIGHT, 'From the road surface straight below the camera up to the lens. Use a tape measure.'],
      [TILT, "How far the camera points down. 0 is level, 90 is straight down. Hold a phone's level app against the camera."],
      [
        DISTANCE,
        'Along the ground, from the spot right below the camera to the spot on the road at the very centre of the picture.',
      ],
    ]
    for (const [label, sentence] of helps) {
      const buttons = camera.findAll('button').filter((b) => b.attributes('aria-label') === `Help: ${label}`)
      expect(buttons.length, `one help button for ${label}`).toBe(1)
      const button = buttons[0]
      expect(button.attributes('aria-expanded')).toBe('false')
      const id = button.attributes('aria-controls')!
      const paragraph = camera.find(`[id="${id}"]`)
      expect(paragraph.text()).toBe(sentence)
      expect(paragraph.isVisible()).toBe(false)
      expect(fieldOf(camera, label).attributes('aria-describedby')).toContain(id)
      await button.trigger('click')
      expect(paragraph.isVisible()).toBe(true)
    }
  })

  it("the height, tilt, and distance are described by their messages line, then their help", async () => {
    const { wrapper } = await open(mounting([CAMERA]))
    const camera = section(wrapper, 'picam_h265')
    await checkDescribed(camera, HEIGHT, () => type(camera, HEIGHT, 'abc'))
    await checkDescribed(camera, TILT, () => type(camera, TILT, 'abc'))
    await pick(camera, MEASURED_DISTANCE)
    await checkDescribed(camera, DISTANCE, () => type(camera, DISTANCE, 'abc'))
  })

  it("each dial is labelled with the heading's name, and its button is Clear", async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]))
    for (const name of ['picam_h265', 'TM_RADAR_SERIAL_PORT_00']) {
      const dial = section(wrapper, name).find('[role="group"]')
      expect(dial.text()).toContain('Which way it faces (heading)')
      expect(buttonOf(dial, 'Clear').attributes('aria-label')).toBe('Clear the heading')
    }
  })

  describe('the rows that fold', () => {
    const MOUNT_ROW = '[data-row="mount"]'
    const rowButton = (row: DOMWrapper<Element>) => row.find('button')
    const valueOf = (row: DOMWrapper<Element>) => row.find('[data-row-value]')

    it('the usual mount is a row that shows the mount, folded once a sensor has a height', async () => {
      const { wrapper } = await open(mounting([CAMERA]))
      const row = wrapper.find(MOUNT_ROW)
      expect(rowButton(row).attributes('aria-expanded')).toBe('false')
      expect(valueOf(row).text()).toBe('Pole or sign post')
      expect(row.find('h2 button').exists()).toBe(true)
      expect(row.text()).toContain('Start from a usual mount')

      wrapper.unmount()
      const bare = await open(mounting([BARE]))
      expect(rowButton(bare.wrapper.find(MOUNT_ROW)).attributes('aria-expanded')).toBe('true')

      bare.wrapper.unmount()
      const own = await open(mounting([sensor({ mount: null })]))
      expect(valueOf(own.wrapper.find(MOUNT_ROW)).text()).toBe('My own measurements')
    })

    it('a heading that is set is a folded row that shows it, and one that is not set is open', async () => {
      const { wrapper } = await open(mounting([sensor({ heading_deg: 155 })]))
      const row = section(wrapper, 'picam_h265').find('[data-row="heading"]')
      expect(rowButton(row).attributes('aria-expanded')).toBe('false')
      expect(valueOf(row).text()).toBe('155°, south-east.')
      expect(row.find('h3 button').text()).toContain('Which way it faces (heading)')
      expect(fieldOf(row, HEADING).isVisible()).toBe(false)

      wrapper.unmount()
      const unset = await open(mounting([sensor({ heading_deg: null })]))
      const open_ = section(unset.wrapper, 'picam_h265').find('[data-row="heading"]')
      expect(rowButton(open_).attributes('aria-expanded')).toBe('true')
      expect(valueOf(open_).text()).toBe('Not set.')
    })

    it('a press opens the heading row, and the dial inside works as before', async () => {
      const { wrapper, api } = await open(mounting([CAMERA]), { [SAVE]: puts(() => out([CAMERA])) })
      const camera = section(wrapper, 'picam_h265')
      const row = camera.find('[data-row="heading"]')
      await rowButton(row).trigger('click')
      expect(rowButton(row).attributes('aria-expanded')).toBe('true')
      expect(fieldOf(row, HEADING).isVisible()).toBe(true)
      expect(row.find('[role="group"]').text()).toContain('Which way it faces (heading)')
      await type(camera, HEADING, '62')
      await pause()
      expect((dryRuns(api.sent)[0].body as MountingIn).sensors[0].heading_deg).toBe(62)
    })

    it('a camera with no radar has an Intersection row, open while its box is ticked', async () => {
      const { wrapper } = await open(mounting([CAMERA]))
      const camera = section(wrapper, 'picam_h265')
      const row = camera.find('[data-row="intersection"]')
      expect(row.find('h3 button').text()).toContain('Intersection')
      expect(rowButton(row).attributes('aria-expanded')).toBe('false')
      expect(valueOf(row).text()).toBe('No')

      wrapper.unmount()
      const ticked = await open(mounting([sensor({ intersection: true })]))
      const tickedRow = section(ticked.wrapper, 'picam_h265').find('[data-row="intersection"]')
      expect(rowButton(tickedRow).attributes('aria-expanded')).toBe('true')
      expect(valueOf(tickedRow).text()).toBe('Yes')
      expect(tickedRow.text()).toContain('Ticking this records it, so anyone using the data knows.')
      expect(tickedRow.find('[data-part]').isVisible()).toBe(true)
    })

    it('a camera a radar serves has no Intersection row of its own', async () => {
      const { wrapper } = await open(mounting([sensor({ radar: 'TM_RADAR_SERIAL_PORT_00' }), RADAR]))
      expect(section(wrapper, 'picam_h265').find('[data-row="intersection"]').exists()).toBe(false)
    })

    it('two sensors with a dial have rows that point at their own parts', async () => {
      const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]))
      const controls = ['picam_h265', 'TM_RADAR_SERIAL_PORT_00'].map((name) =>
        rowButton(section(wrapper, name).find('[data-row="heading"]')).attributes('aria-controls'),
      )
      expect(controls[0]).toBeTruthy()
      expect(controls[1]).toBeTruthy()
      expect(controls[0]).not.toBe(controls[1])
    })
  })

  it('a place that is not in use shows the reason and no form', async () => {
    const reason = 'Only the place in use has a mounting to read or save. Deploy it first.'
    const { wrapper } = await open(apiError(409, 'not_in_use', reason))
    expect(wrapper.text()).toContain(reason)
    expect(wrapper.findAll('[data-sensor]')).toHaveLength(0)
    expect(wrapper.findAll('button').some((b) => b.text().trim() === 'Save')).toBe(false)

    wrapper.unmount()
    signedIn(ADMIN, { [SURVEYS]: { ...PLACES, in_use: null } })
    const none = await mountApp('/location/mounting')
    const alert = none.wrapper.findAll('.v-alert').find((a) => a.text().startsWith('No place is in use.'))!
    expect(alert.text()).toBe('No place is in use. Deploy a place on the Location page first.')
    expect(alert.findAll('a').map((a) => [a.text(), a.attributes('href')])).toEqual([['Location page', '/location']])
    expect(none.wrapper.findAll('[data-sensor]')).toHaveLength(0)
  })

  it('feet are shown by default, and metres after the switch, which is remembered', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]))
    const camera = section(wrapper, 'picam_h265')
    expect(fieldOf(camera, HEIGHT).element.value).toBe('12.0')
    expect(camera.text()).toContain('12.0 ft (3.66 m)')
    await pick(wrapper, 'Metres')
    expect(fieldOf(section(wrapper, 'picam_h265'), HEIGHT).element.value).toBe('3.66')
    expect(section(wrapper, 'picam_h265').text()).toContain('3.66 m (12.0 ft)')
    expect(localStorage.getItem('tm.mounting.unit')).toBe('m')
    await pause()
    expect(dryRuns(api.sent)).toHaveLength(0) // the values didn't change, only how they're shown

    wrapper.unmount()
    const again = await open(mounting([CAMERA, OWN_RADAR]))
    expect(fieldOf(section(again.wrapper, 'picam_h265'), HEIGHT).element.value).toBe('3.66')
  })

  it('picking a usual mount fills the height and the tilt and sends its key', async () => {
    const { wrapper, api } = await open(mounting([BARE, { ...OWN_RADAR, mount: null }]), {
      [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
    })
    await pick(wrapper, 'Tripod beside the road')
    const camera = section(wrapper, 'picam_h265')
    expect(fieldOf(camera, HEIGHT).element.value).toBe('7.0')
    expect(fieldOf(camera, TILT).element.value).toBe('15')
    expect(fieldOf(camera, MEASURED_TILT).element.checked).toBe(true)
    await pause()
    const [{ body }] = dryRuns(api.sent)
    const sent = (body as MountingIn).sensors
    expect(sent[0]).toMatchObject({ height_m: 2.13, pitch_deg: 15, measured: 'pitch', mount: 'tripod' })
    expect(sent[1]).toMatchObject({ height_m: 2.13, pitch_deg: 15, measured: 'pitch', mount: 'tripod' })
  })

  it('my own measurements clears the key and keeps the numbers', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, AIR]), { [SAVE]: puts(() => out([CAMERA, AIR])) })
    expect(fieldOf(wrapper, 'Pole or sign post').element.checked).toBe(true)
    await pick(wrapper, 'My own measurements')
    await pause()
    const sent = (dryRuns(api.sent)[0].body as MountingIn).sensors
    expect(sent[0]).toMatchObject({ height_m: 3.66, pitch_deg: 15, measured: 'pitch', mount: null })
  })

  it('a field typed back to what it showed keeps the value it had', async () => {
    const { wrapper, api } = await open(mounting([{ ...CAMERA, height_m: 3.0, view_distance_m: 11.2 }]), {
      [SAVE]: puts(() => out([{ ...CAMERA, height_m: 2.99, view_distance_m: 11.16 }])),
    })
    const camera = () => section(wrapper, 'picam_h265')
    expect(fieldOf(camera(), HEIGHT).element.value).toBe('9.8') // 3.00 m
    await type(camera(), HEIGHT, '9.81')
    await type(camera(), HEIGHT, '9.8')
    await pause()
    expect(dryRuns(api.sent)).toHaveLength(0) // 3.00 m, as loaded, not 9.8 ft's 2.99 m
    expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
  })

  it('a length typed after the unit changes under unreadable text is read in the new unit', async () => {
    const { wrapper, api } = await open(mounting([{ ...CAMERA, height_m: 3.0, view_distance_m: 11.2 }]), {
      [SAVE]: puts(() => out([{ ...CAMERA, height_m: 9.8, view_distance_m: 36.57 }])),
    })
    const camera = () => section(wrapper, 'picam_h265')
    expect(fieldOf(camera(), HEIGHT).element.value).toBe('9.8') // 3.00 m
    await type(camera(), HEIGHT, 'abc')
    await pick(wrapper, 'Metres')
    await type(camera(), HEIGHT, '9.8')
    await pause()
    expect(dryRuns(api.sent).map((r) => (r.body as MountingIn).sensors[0].height_m)).toEqual([9.8]) // not 3.00 m
  })

  it('a change sends one dry run after the pause, in metres', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '12')
    await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
    await vi.advanceTimersByTimeAsync(399)
    expect(dryRuns(api.sent)).toHaveLength(0)
    await pause()
    const runs = dryRuns(api.sent)
    expect(runs).toHaveLength(1)
    expect(runs[0].path).toBe('/api/v1/surveys/a1b2c3d4-si/mounting')
    expect(runs[0].body).toEqual({
      dry_run: true,
      sensors: [
        {
          sensor_type: 'cameras',
          sensor_name: 'picam_h265',
          heading_deg: 40,
          height_m: 3.96,
          pitch_deg: 15,
          view_distance_m: null,
          measured: 'pitch',
          mount: 'pole',
          same_as_camera: false,
          intersection: null, // no radar serves this camera, so its own tick is sent as loaded
        },
        {
          sensor_type: 'radars',
          sensor_name: 'TM_RADAR_SERIAL_PORT_00',
          heading_deg: 90,
          height_m: 2.13,
          pitch_deg: 15,
          view_distance_m: null,
          measured: 'pitch',
          mount: 'pole',
          same_as_camera: false,
          ...NO_AIM, // a radar's eleven, as loaded
        },
      ],
    })
  })

  it('an older answer that arrives late is ignored', async () => {
    let first: (response: Response) => void = () => {}
    let calls = 0
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: () => {
        calls += 1
        if (calls === 1) return new Promise<Response>((resolve) => (first = resolve))
        return json(200, out([{ ...CAMERA, height_m: 4.88, view_distance_m: 18.21 }, OWN_RADAR]))
      },
    })
    const camera = () => section(wrapper, 'picam_h265')
    await type(camera(), HEIGHT, '13')
    await pause()
    await type(camera(), HEIGHT, '16')
    await pause()
    expect(fieldOf(camera(), DISTANCE).element.value).toBe('59.7')
    first(json(200, out([{ ...CAMERA, height_m: 3.96, view_distance_m: 14.78 }, OWN_RADAR])))
    await flushPromises()
    expect(fieldOf(camera(), DISTANCE).element.value).toBe('59.7')
  })

  it("the value not measured is greyed and shows the dry run's", async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([{ ...CAMERA, height_m: 4.08, view_distance_m: 15.24 }, OWN_RADAR])),
    })
    const camera = () => section(wrapper, 'picam_h265')
    expect(fieldOf(camera(), DISTANCE).attributes('disabled')).toBeDefined()
    expect(fieldOf(camera(), TILT).attributes('disabled')).toBeUndefined()
    await type(camera(), HEIGHT, '13.4')
    await pause()
    expect(fieldOf(camera(), DISTANCE).element.value).toBe('50.0')
    expect(camera().text()).toContain('50.0 ft (15.24 m)')

    await pick(camera(), MEASURED_DISTANCE)
    expect(fieldOf(camera(), TILT).attributes('disabled')).toBeDefined()
    expect(fieldOf(camera(), DISTANCE).attributes('disabled')).toBeUndefined()
    expect(fieldOf(camera(), DISTANCE).element.value).toBe('50.0') // starts from the value it showed
  })

  describe('switching which one is measured', () => {
    // The API keeps the measured one and works the other out only with a height: 12 ft or 16 ft at 15°, both ways
    function worked(body: MountingIn) {
      const [sent] = body.sensors
      const height = sent.height_m ?? null
      const known: Record<string, [number, number]> = { '3.66': [15, 13.66], '4.88': [15, 18.21], '6.1': [15, 22.77] }
      const [tilt, distance] = (height !== null && known[String(height)]) || [null, null]
      const fromDistance = height === null ? null : sent.view_distance_m === distance ? tilt : 19.7
      const fromTilt = height === null ? null : sent.pitch_deg === tilt ? distance : null
      const values =
        sent.measured === 'distance'
          ? { pitch_deg: fromDistance, view_distance_m: sent.view_distance_m }
          : { pitch_deg: sent.pitch_deg, view_distance_m: fromTilt }
      return out([{ ...CAMERA, height_m: height, measured: sent.measured ?? null, ...values }])
    }

    it('a tilt typed with no height is still there after switching to the distance and back', async () => {
      const { wrapper, api } = await open(mounting([BARE]), { [SAVE]: puts(worked) })
      const camera = () => section(wrapper, 'picam_h265')
      await type(camera(), TILT, '15')
      await pause()
      await pick(camera(), MEASURED_DISTANCE)
      await pause()
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('')
      await pick(camera(), MEASURED_TILT)
      await pause()
      expect(fieldOf(camera(), TILT).element.value).toBe('15')
      const [sent] = (dryRuns(api.sent).at(-1)!.body as MountingIn).sensors
      expect(sent).toMatchObject({ pitch_deg: 15, measured: 'pitch' })
    })

    it('a switch made during the pause starts from the answer for the form as typed', async () => {
      const { wrapper, api } = await open(mounting([CAMERA]), { [SAVE]: puts(worked) })
      const camera = () => section(wrapper, 'picam_h265')
      await type(camera(), HEIGHT, '16')
      await pick(camera(), MEASURED_DISTANCE) // inside the 400 ms
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('59.7') // 18.21 m, the new height's distance
      await pause()
      expect((dryRuns(api.sent).at(-1)!.body as MountingIn).sensors[0]).toMatchObject({
        height_m: 4.88,
        view_distance_m: 18.21,
        measured: 'distance',
      })
      expect(fieldOf(camera(), TILT).element.value).toBe('15')
    })

    it('a field typed while the switch waits for an answer starts it from the newest answer', async () => {
      let held: (response: Response) => void = () => {}
      let runs = 0
      const { wrapper, api } = await open(mounting([CAMERA]), {
        [SAVE]: puts((body) => {
          runs += 1
          return runs === 1 ? new Promise<Response>((resolve) => (held = resolve)) : worked(body)
        }),
      })
      const camera = () => section(wrapper, 'picam_h265')
      await type(camera(), HEIGHT, '16')
      await pause() // the dry run for 16 ft is on its way
      await pick(camera(), MEASURED_DISTANCE)
      await type(camera(), HEIGHT, '20')
      held(json(200, worked(dryRuns(api.sent)[0].body as MountingIn)))
      await pause()
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('74.7') // 22.77 m for 20 ft, not 44.8 ft for 12 ft
      await pause()
      expect(fieldOf(camera(), TILT).element.value).toBe('15')
    })

    it('a switch after a dry run that got no answer asks again first', async () => {
      let runs = 0
      const { wrapper } = await open(mounting([CAMERA]), {
        [SAVE]: puts((body) => {
          runs += 1
          if (runs === 1) throw new TypeError('Failed to fetch')
          return worked(body)
        }),
      })
      const camera = () => section(wrapper, 'picam_h265')
      await type(camera(), HEIGHT, '16')
      await pause()
      expect(wrapper.text()).toContain(OFFLINE_MESSAGE)
      await pick(camera(), MEASURED_DISTANCE)
      await pause()
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('59.7') // 18.21 m for 16 ft, not 44.8 ft for 12 ft
      await pause()
      expect(fieldOf(camera(), TILT).element.value).toBe('15')
    })

    it('a usual mount forgets a distance measured before it', async () => {
      const measured = { ...CAMERA, pitch_deg: 14.9, view_distance_m: 13.72, measured: 'distance' as const }
      const { wrapper } = await open(mounting([measured]), {
        [SAVE]: puts(() => out([{ ...CAMERA, height_m: 2.13, pitch_deg: 0, view_distance_m: null, mount: 'tripod' }])),
      })
      const camera = () => section(wrapper, 'picam_h265')
      await pick(wrapper, 'Tripod beside the road')
      await type(camera(), TILT, '0')
      await pause()
      await pick(camera(), MEASURED_DISTANCE)
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('') // not the 45.0 ft from before the mount
    })

    it('a value the API could not work out stays empty when switched to', async () => {
      const { wrapper } = await open(mounting([CAMERA]), {
        [SAVE]: puts(() => out([{ ...CAMERA, pitch_deg: 0, view_distance_m: null }])),
      })
      const camera = () => section(wrapper, 'picam_h265')
      await type(camera(), TILT, '0')
      await pause()
      await pick(camera(), MEASURED_DISTANCE)
      expect(fieldOf(camera(), DISTANCE).element.value).toBe('') // not the 44.8 ft loaded with the old tilt
    })
  })

  it('a tilt of zero shows no distance', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([{ ...CAMERA, pitch_deg: 0, view_distance_m: null }, OWN_RADAR])),
    })
    await type(section(wrapper, 'picam_h265'), TILT, '0')
    await pause()
    expect((dryRuns(api.sent)[0].body as MountingIn).sensors[0]).toMatchObject({ pitch_deg: 0, measured: 'pitch' })
    expect(fieldOf(section(wrapper, 'picam_h265'), DISTANCE).element.value).toBe('')
  })

  it("a refused field shows the API's sentence under it, and Save is off", async () => {
    const sentence = "height_m isn't a number above 0 and at most 100."
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => refused('height_m', 1, sentence)),
    })
    await type(section(wrapper, 'TM_RADAR_SERIAL_PORT_00'), HEIGHT, '-3')
    await pause()
    const radar = section(wrapper, 'TM_RADAR_SERIAL_PORT_00')
    const messages = fieldOf(radar, HEIGHT).element.closest('.v-input')?.textContent ?? ''
    expect(messages).toContain(sentence)
    expect(section(wrapper, 'picam_h265').text()).not.toContain(sentence)
    expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
  })

  it('a comma is read as the decimal mark in a length and in the tilt', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '7,5')
    await type(section(wrapper, 'picam_h265'), TILT, '12,5')
    await pause()
    expect(section(wrapper, 'picam_h265').text()).not.toContain('Enter a number')
    expect((dryRuns(api.sent)[0].body as MountingIn).sensors[0]).toMatchObject({ height_m: 2.29, pitch_deg: 12.5 })
  })

  it('text that is not a number says so, is not sent, and keeps Save off', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '1,000')
    await pause()
    expect(section(wrapper, 'picam_h265').text()).toContain('Enter a number, such as 12 or 12.5.')
    expect(dryRuns(api.sent)).toHaveLength(0)
    expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()

    await type(section(wrapper, 'picam_h265'), HEIGHT, '')
    await pause()
    expect(section(wrapper, 'picam_h265').text()).not.toContain('Enter a number')
    expect((dryRuns(api.sent)[0].body as MountingIn).sensors[0]).toMatchObject({ height_m: null })
  })

  describe('the question', () => {
    const TURNED = { ...CAMERA, heading_deg: 62 }
    const ASKS = out([{ ...TURNED, mount: 'tripod' }, OWN_RADAR], {
      changes: [
        { sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'heading_deg', counts: true },
        { sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'mount', counts: false },
      ],
      ask: true,
      suggested: 'moved',
      ...writing({ 'cameras/picam_h265': ['heading_deg', 'mount'] }),
    })

    async function turned(save: (body: MountingIn) => Response | object = () => ASKS) {
      const opened = await open(mounting([CAMERA, OWN_RADAR]), { [SAVE]: puts(() => ASKS, save) })
      await type(section(opened.wrapper, 'picam_h265'), HEADING, '62')
      await pause()
      return opened
    }

    it('the question shows when the dry run asks, with its answer already chosen', async () => {
      const { wrapper } = await turned()
      expect(wrapper.text()).toContain('Did the unit move or turn?')
      expect(fieldOf(wrapper, MOVED).element.checked).toBe(true)
      expect(fieldOf(wrapper, STAYED).element.checked).toBe(false)
      expect(saveBullets(wrapper)[0]).toBe(
        'start a new deployment for picam_h265: heading 40° to 62°, usual mount Pole or sign post to Tripod beside ' +
          'the road. Traffic already recorded keeps the old values.',
      )
    })

    it('it lists what changed', async () => {
      const { wrapper } = await turned()
      expect(saveBullets(wrapper)[0]).toContain('picam_h265: heading 40° to 62°')
      // in the list above Save, not under the question's heading
      expect(wrapper.find('[aria-labelledby="mounting-question"]').text()).not.toContain('heading 40° to 62°')
    })

    it('a different turn chooses the suggested answer again', async () => {
      let heading = 62
      const opened = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts((body) => {
          const sent = body.sensors[0]
          heading = sent.heading_deg ?? heading
          const changes = [{ sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'heading_deg', counts: true }]
          if (sent.mount === null) changes.push({ ...changes[0], field: 'mount', counts: false })
          return out([{ ...CAMERA, heading_deg: heading, mount: sent.mount ?? null }, OWN_RADAR], {
            changes,
            ask: true,
            suggested: heading === 62 ? 'measured' : 'moved',
          })
        }),
      })
      const { wrapper } = opened
      await type(section(wrapper, 'picam_h265'), HEADING, '62')
      await pause()
      expect(fieldOf(wrapper, STAYED).element.checked).toBe(true)
      await pick(wrapper, MOVED)
      await pick(wrapper, 'My own measurements') // a change that doesn't count keeps the person's answer
      await pause()
      expect(fieldOf(wrapper, MOVED).element.checked).toBe(true)

      await pick(wrapper, STAYED)
      await type(section(wrapper, 'picam_h265'), HEADING, '130')
      await pause()
      expect(fieldOf(wrapper, MOVED).element.checked).toBe(true) // a new turn: the API's answer again
    })

    it('the other answer can be chosen, and Save sends it', async () => {
      const { wrapper, api } = await turned(() => out([TURNED, OWN_RADAR], { saved: true }))
      await pick(wrapper, STAYED)
      expect(saveBullets(wrapper)[0]).toMatch(/^correct the running deployment's record for picam_h265: /)
      expect(saveBullets(wrapper).some((line) => line.startsWith('start a new deployment'))).toBe(false)
      await press(wrapper, 'Save')
      const [save] = saves(api.sent)
      expect(save.body).toMatchObject({ dry_run: false, moved: false })
    })

    it('no question is shown when the dry run does not ask', async () => {
      const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(() =>
          out([{ ...CAMERA, heading_deg: 62 }, OWN_RADAR], {
            changes: [{ sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'heading_deg', counts: true }],
            ...writing({ 'cameras/picam_h265': ['heading_deg'] }),
          }),
        ),
      })
      await type(section(wrapper, 'picam_h265'), HEADING, '62')
      await pause()
      expect(wrapper.text()).not.toContain('Did the unit move or turn?')
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    })
  })

  it('unreadable text in the field that stops being measured no longer holds the form back', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() =>
        out([{ ...CAMERA, measured: 'distance' }, OWN_RADAR], writing({ 'cameras/picam_h265': ['measured'] })),
      ),
    })
    await type(section(wrapper, 'picam_h265'), TILT, 'abc')
    expect(section(wrapper, 'picam_h265').text()).toContain('Enter a number, such as 12 or 12.5.')
    await pick(section(wrapper, 'picam_h265'), MEASURED_DISTANCE)
    await pause()
    expect(section(wrapper, 'picam_h265').text()).not.toContain('Enter a number')
    const [run] = dryRuns(api.sent)
    expect((run.body as MountingIn).sensors[0]).toMatchObject({ measured: 'distance', pitch_deg: null })
    expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
  })

  describe('saving', () => {
    const HIGHER = { ...CAMERA, height_m: 3.96, view_distance_m: 14.78 }
    // What a save of last time's four writes on the camera
    const FOUR_WRITTEN = writing({ 'cameras/picam_h265': ['pitch_deg', 'height_m', 'view_distance_m', 'mount'] })

    it('Save sends nothing while a dry run is waiting or on its way', async () => {
      let answer: (response: Response) => void = () => {}
      const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(
          () => new Promise<Response>((resolve) => (answer = resolve)),
          () => out([HIGHER, OWN_RADAR], { saved: true }),
        ),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await press(wrapper, 'Save') // waiting for the pause
      await pause()
      expect(dryRuns(api.sent)).toHaveLength(1)
      await press(wrapper, 'Save') // the dry run is on its way
      expect(saves(api.sent)).toHaveLength(0)
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      answer(json(200, out([HIGHER, OWN_RADAR], CAMERA_HEIGHT)))
      await flushPromises()
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    })

    it('the controls are off while a save is on its way', async () => {
      const previous = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole', ...NO_AIM }
      let answer: (response: Response) => void = () => {}
      const { wrapper } = await open(mounting([{ ...BARE, previous }, { ...RADAR, same_as_camera: false }]), {
        [SAVE]: puts(
          () => out([CAMERA, RADAR], CAMERA_HEIGHT),
          () => new Promise<Response>((resolve) => (answer = resolve)),
        ),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      await press(wrapper, 'Save')
      for (const label of ['Metres', 'Tripod beside the road', 'My own measurements']) {
        expect(fieldOf(wrapper, label).attributes('disabled'), label).toBeDefined()
      }
      expect(fieldOf(section(wrapper, 'TM_RADAR_SERIAL_PORT_00'), SAME).attributes('disabled')).toBeDefined()
      expect(buttonOf(section(wrapper, 'picam_h265'), 'Use these values').attributes('disabled')).toBeDefined()
      const radar = section(wrapper, 'TM_RADAR_SERIAL_PORT_00')
      for (const label of ['Angle into the road', "I'll type the angles"]) {
        expect(fieldOf(radar, label).attributes('disabled'), label).toBeDefined()
      }
      answer(json(200, out([CAMERA, RADAR], { saved: true })))
      await flushPromises()
    })

    it('a dry run that gets no answer can be sent again, and Save waits for it', async () => {
      let runs = 0
      const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(() => {
          runs += 1
          if (runs === 1) throw new TypeError('Failed to fetch') // the phone dropped off the hotspot
          return out([HIGHER, OWN_RADAR], CAMERA_HEIGHT)
        }),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      expect(wrapper.text()).toContain(OFFLINE_MESSAGE)
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      await vi.advanceTimersByTimeAsync(5000)
      expect(dryRuns(api.sent)).toHaveLength(1) // nothing is sent again on its own
      await press(wrapper, 'Try again')
      expect(dryRuns(api.sent)).toHaveLength(2)
      expect(dryRuns(api.sent)[1].body).toEqual(dryRuns(api.sent)[0].body)
      expect(wrapper.text()).not.toContain(OFFLINE_MESSAGE)
      expect(wrapper.findAll('button').some((b) => b.text().trim() === 'Try again')).toBe(false)
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    })

    it('a change after a save clears what the save said', async () => {
      const { wrapper } = await changed(() => out([HIGHER, OWN_RADAR], { saved: true }))
      await press(wrapper, 'Save')
      expect(wrapper.text()).toContain('Saved.')
      await type(section(wrapper, 'picam_h265'), HEIGHT, '14')
      expect(wrapper.text()).not.toContain('Saved.')
    })

    it("a refused save shows the API's sentence once, under its field when it has one", async () => {
      const sentence = "height_m isn't a number above 0 and at most 100."
      const count = (text: string) => text.split(sentence).length - 1
      const first = await changed(() => refused('height_m', 0, sentence))
      await press(first.wrapper, 'Save')
      expect(count(first.wrapper.text())).toBe(1)
      const field = fieldOf(section(first.wrapper, 'picam_h265'), HEIGHT).element.closest('.v-input')
      expect(field?.textContent).toContain(sentence)
      first.wrapper.unmount()

      const other = "mount isn't one of the usual mounts."
      const second = await changed(() => refused('mount', 0, other))
      await press(second.wrapper, 'Save')
      expect(second.wrapper.text().split(other).length - 1).toBe(1)
    })

    async function changed(save: (body: MountingIn) => Response | object) {
      const opened = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(() => out([HIGHER, OWN_RADAR], CAMERA_HEIGHT), save),
      })
      expect(buttonOf(opened.wrapper, 'Save').attributes('disabled')).toBeDefined() // nothing differs yet
      await type(section(opened.wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      return opened
    }

    it('Save sends the form with dry_run false', async () => {
      const { wrapper, api } = await changed(() => out([HIGHER, OWN_RADAR], { saved: true }))
      await press(wrapper, 'Save')
      const dry = dryRuns(api.sent)[0].body as MountingIn
      const [save] = saves(api.sent)
      expect(save.body).toEqual({ ...dry, dry_run: false })
      expect(wrapper.text()).toContain('Saved.')
      expect(api.sent.filter((r) => r.method === 'GET' && r.path.endsWith('/mounting'))).toHaveLength(2)
    })

    it('the result says which sensors started a new deployment', async () => {
      const { wrapper } = await changed(() =>
        out([HIGHER, OWN_RADAR], {
          saved: true,
          reloaded: true,
          new_deployments: [
            { sensor_type: 'cameras', sensor_name: 'picam_h265' },
            { sensor_type: 'radars', sensor_name: 'TM_RADAR_SERIAL_PORT_00' },
          ],
        }),
      )
      await press(wrapper, 'Save')
      expect(wrapper.text()).toContain(
        'Saved. A new deployment started for picam_h265 and TM_RADAR_SERIAL_PORT_00.',
      )
    })

    it('a slow Node-RED says not to save again', async () => {
      const { wrapper } = await changed(() =>
        out([HIGHER, OWN_RADAR], {
          saved: true,
          reloaded: false,
          new_deployments: [{ sensor_type: 'cameras', sensor_name: 'picam_h265' }],
        }),
      )
      await press(wrapper, 'Save')
      expect(wrapper.text()).toContain(
        "Saved. Node-RED hasn't loaded the settings yet; the new deployment appears once it does. Don't save again.",
      )
    })

    it('answer_needed from a save shows the question', async () => {
      const message = 'Say whether the unit moved or turned, or was measured better, and save again.'
      let runs = 0
      const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(
          () => {
            runs += 1
            return runs === 1
              ? out([HIGHER, OWN_RADAR], CAMERA_HEIGHT)
              : out([HIGHER, OWN_RADAR], {
                  changes: [{ sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'height_m', counts: true }],
                  ask: true,
                  suggested: 'measured',
                  ...CAMERA_HEIGHT,
                })
          },
          () => apiError(409, 'answer_needed', message),
        ),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      expect(wrapper.text()).not.toContain('Did the unit move or turn?')
      await press(wrapper, 'Save')
      expect(wrapper.text()).toContain(message)
      await flushPromises()
      expect(wrapper.text()).toContain('Did the unit move or turn?')
      expect(fieldOf(wrapper, STAYED).element.checked).toBe(true)
      expect(saveBullets(wrapper)[0]).toBe(
        "correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft.",
      )
      expect(dryRuns(api.sent)).toHaveLength(2)
    })

    it('Use these values fills the section and Save sends them', async () => {
      const previous = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole', ...NO_AIM }
      const waiting = { ...BARE, previous }
      const { wrapper, api } = await open(mounting([waiting, AIR]), {
        [SAVE]: puts(
          () => out([{ ...CAMERA, previous }, AIR], FOUR_WRITTEN),
          () => out([CAMERA, AIR], { saved: true }),
        ),
      })
      const camera = () => section(wrapper, 'picam_h265')
      expect(camera().text()).toContain('From last time: 12.0 ft up, tilted 15°, pole or sign post')
      await press(camera(), 'Use these values')
      expect(fieldOf(camera(), HEIGHT).element.value).toBe('12.0')
      expect(fieldOf(camera(), TILT).element.value).toBe('15')
      expect(fieldOf(camera(), MEASURED_TILT).element.checked).toBe(true)
      expect(saves(api.sent)).toHaveLength(0) // nothing is recorded until Save
      await pause()
      expect(wrapper.text()).not.toContain('Did the unit move or turn?')
      await press(wrapper, 'Save')
      expect((saves(api.sent)[0].body as MountingIn).sensors[0]).toMatchObject({
        height_m: 3.66,
        pitch_deg: 15,
        measured: 'pitch',
        mount: 'pole',
      })
    })

    it('last time with only a measured distance offers the distance', async () => {
      const previous = {
        pitch_deg: null,
        height_m: null,
        view_distance_m: 13.66,
        measured: 'distance' as const,
        mount: null,
        ...NO_AIM,
      }
      const { wrapper } = await open(mounting([{ ...BARE, previous }]))
      expect(section(wrapper, 'picam_h265').text()).toContain('From last time: 44.8 ft to the centre of the view')
    })

    it('the usual mount follows Use these values and the tick', async () => {
      const previous = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const }
      const pole = { ...previous, mount: 'pole', ...NO_AIM }
      const { wrapper } = await open(mounting([{ ...BARE, previous: pole }]), {
        [SAVE]: puts(() => out([CAMERA])),
      })
      await pick(wrapper, 'Tripod beside the road')
      await press(section(wrapper, 'picam_h265'), 'Use these values')
      expect(fieldOf(wrapper, 'Pole or sign post').element.checked).toBe(true)
      expect(fieldOf(wrapper, 'Tripod beside the road').element.checked).toBe(false)
      wrapper.unmount()

      const other = await open(mounting([CAMERA, { ...OWN_RADAR, mount: 'tripod' }]))
      expect(fieldOf(other.wrapper, 'Pole or sign post').element.checked).toBe(false) // the two differ
      await pick(section(other.wrapper, 'TM_RADAR_SERIAL_PORT_00'), SAME)
      expect(fieldOf(other.wrapper, 'Pole or sign post').element.checked).toBe(true) // only the camera's is left
    })

    it('a save that Node-RED does not answer shows the sentence and leaves Save on', async () => {
      const sentence = "Node-RED didn't answer, so nothing was saved. Try again in a minute."
      const { wrapper, api } = await changed(() => apiError(502, 'nodered', sentence))
      await press(wrapper, 'Save')
      expect(wrapper.text()).toContain(sentence)
      expect(api.sent.filter((r) => r.method === 'GET' && r.path.endsWith('/mounting'))).toHaveLength(1)
      expect(fieldOf(section(wrapper, 'picam_h265'), HEIGHT).element.value).toBe('13')
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
    })

    it('a save or a dry run refused because config.yml changed loads the page again', async () => {
      const sentence = 'config.yml changed since it was read. Reload the page and try again.'
      const mountingLoads = (sent: Sent[]) => sent.filter((r) => r.method === 'GET' && r.path.endsWith('/mounting'))
      const saved = await changed(() => apiError(409, 'config_changed', sentence))
      await press(saved.wrapper, 'Save')
      expect(mountingLoads(saved.api.sent)).toHaveLength(2)
      expect(saved.wrapper.text()).toContain(sentence)
      expect(fieldOf(section(saved.wrapper, 'picam_h265'), HEIGHT).element.value).toBe('12.0') // the edit is gone
      saved.wrapper.unmount()

      const checked = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(() => apiError(409, 'config_changed', sentence)),
      })
      await type(section(checked.wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      expect(mountingLoads(checked.api.sent)).toHaveLength(2)
      expect(checked.wrapper.text()).toContain(sentence)
      expect(fieldOf(section(checked.wrapper, 'picam_h265'), HEIGHT).element.value).toBe('12.0')
    })

    it('the notice goes once the sensor is saved', async () => {
      const previous = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole', ...NO_AIM }
      let gets = 0
      const { wrapper } = await open(mounting([BARE]), {
        [MOUNTING]: () => {
          gets += 1
          return json(200, mounting([gets === 1 ? { ...BARE, previous } : CAMERA]))
        },
        [SAVE]: puts(
          () => out([{ ...CAMERA, previous }], FOUR_WRITTEN),
          () => out([CAMERA], { saved: true }),
        ),
      })
      expect(wrapper.text()).toContain('From last time')
      await press(section(wrapper, 'picam_h265'), 'Use these values')
      await pause()
      await press(wrapper, 'Save')
      expect(wrapper.text()).not.toContain('From last time')
      expect(wrapper.text()).toContain('Saved.')
    })
  })

  describe('a radar and its camera', () => {
    it('a radar that follows its camera sends same_as_camera and hides its fields', async () => {
      const { wrapper, api } = await open(mounting([CAMERA, RADAR]), {
        [SAVE]: puts(() => out([CAMERA, RADAR])),
      })
      const radar = section(wrapper, 'TM_RADAR_SERIAL_PORT_00')
      expect(radar.text()).toContain("Takes picam_h265's heading, height, and tilt.")
      expect(hasField(radar, HEIGHT)).toBe(false)
      expect(hasField(radar, HEADING)).toBe(false)
      expect(radar.text()).not.toContain('Which way it faces')
      expect(radar.find('svg[aria-label^="Side view"]').exists()).toBe(false)
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      expect((dryRuns(api.sent)[0].body as MountingIn).sensors[1]).toEqual({
        sensor_type: 'radars',
        sensor_name: 'TM_RADAR_SERIAL_PORT_00',
        same_as_camera: true,
        ...NO_AIM, // its aim is its own, so it is sent with the tick too
      })
    })

    it("unticking shows them with the camera's values", async () => {
      const { wrapper } = await open(mounting([CAMERA, RADAR]), { [SAVE]: puts(() => out([CAMERA, RADAR])) })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await fieldOf(section(wrapper, 'TM_RADAR_SERIAL_PORT_00'), SAME).setValue(false)
      await flushPromises()
      const radar = section(wrapper, 'TM_RADAR_SERIAL_PORT_00')
      expect(radar.text()).not.toContain("Takes picam_h265's heading")
      expect(fieldOf(radar, HEIGHT).element.value).toBe('13.0')
      expect(fieldOf(radar, TILT).element.value).toBe('15')
      expect(fieldOf(radar, HEADING).element.value).toBe('40')
    })

    it("a following radar offers its own values from last time when they aren't its camera's", async () => {
      const own = { pitch_deg: 20, height_m: 2.13, view_distance_m: 5.85, measured: 'pitch' as const, mount: null, ...NO_AIM }
      const { wrapper, api } = await open(mounting([CAMERA, { ...RADAR, previous: own }]), {
        [SAVE]: puts(() => out([CAMERA, { ...RADAR, same_as_camera: false, previous: own }])),
      })
      const radar = () => section(wrapper, 'TM_RADAR_SERIAL_PORT_00')
      expect(fieldOf(radar(), SAME).element.checked).toBe(true)
      expect(radar().text()).toContain('From last time: 7.0 ft up, tilted 20°')
      await press(radar(), 'Use these values')
      expect(fieldOf(radar(), SAME).element.checked).toBe(false)
      expect(fieldOf(radar(), HEIGHT).element.value).toBe('7.0')
      expect(fieldOf(radar(), TILT).element.value).toBe('20')
      expect(fieldOf(radar(), HEADING).element.value).toBe('40') // the heading stays its camera's
      await pause()
      expect((dryRuns(api.sent)[0].body as MountingIn).sensors[1]).toMatchObject({
        same_as_camera: false,
        heading_deg: 40,
        height_m: 2.13,
        pitch_deg: 20,
        measured: 'pitch',
        mount: null,
      })
      wrapper.unmount()

      const alike = await open(mounting([{ ...CAMERA, previous: own }, { ...RADAR, previous: own }]))
      expect(section(alike.wrapper, 'picam_h265').text()).toContain('From last time')
      expect(section(alike.wrapper, 'TM_RADAR_SERIAL_PORT_00').text()).not.toContain('From last time')
    })

    it('the tick starts as the API reports same_as_camera', async () => {
      const { wrapper } = await open(mounting([CAMERA, RADAR]))
      expect(fieldOf(section(wrapper, 'TM_RADAR_SERIAL_PORT_00'), SAME).element.checked).toBe(true)
      wrapper.unmount()
      const other = await open(mounting([CAMERA, OWN_RADAR]))
      expect(fieldOf(section(other.wrapper, 'TM_RADAR_SERIAL_PORT_00'), SAME).element.checked).toBe(false)
    })

    it("a radar whose values differ from its camera's starts unticked and is sent as loaded", async () => {
      const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), {
        [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      expect((dryRuns(api.sent)[0].body as MountingIn).sensors[1]).toEqual({
        sensor_type: 'radars',
        sensor_name: 'TM_RADAR_SERIAL_PORT_00',
        heading_deg: 90,
        height_m: 2.13,
        pitch_deg: 15,
        view_distance_m: null,
        measured: 'pitch',
        mount: 'pole',
        same_as_camera: false,
        ...NO_AIM,
      })
    })
  })

  it('an air-quality monitor has the dial only', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, AIR]), { [SAVE]: puts(() => out([CAMERA, AIR])) })
    const air = section(wrapper, 'sensorname01')
    expect(air.text()).toContain('Which way it faces')
    expect(hasField(air, HEIGHT)).toBe(false)
    expect(hasField(air, TILT)).toBe(false)
    expect(air.text()).not.toContain('I measured')
    await type(air, HEADING, '180')
    await pause()
    expect((dryRuns(api.sent)[0].body as MountingIn).sensors[1]).toEqual({
      sensor_type: 'airquality_monitors',
      sensor_name: 'sensorname01',
      heading_deg: 180,
      same_as_camera: false,
    })
  })

  it('without Node-RED the page warns and Save is off', async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR], { nodered: false }), {
      [SAVE]: puts(() => out([{ ...CAMERA, height_m: 3.96 }, OWN_RADAR])),
    })
    expect(wrapper.text()).toContain("Node-RED didn't answer, so changes can't be saved now.")
    await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
    await pause()
    expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
  })

  describe('on the Location page', () => {
    const WAITING_WORDS =
      "This place has mounting values from the last time the unit was here. They aren't recorded until you confirm " +
      'them.'
    const PREVIOUS = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole', ...NO_AIM }
    const USED: SurveyOut = { ...IN_USE, id: 'c0ffee01-si', description: 'Corner by the park', status: 'used' }

    it('the deploy result says the last values wait to be confirmed', async () => {
      const { wrapper, router } = await open(mounting([BARE]), {
        [SURVEYS]: { ...PLACES, surveys: [IN_USE, USED] },
        'GET /api/v1/surveys/c0ffee01-si/events': { event_count: 0, first_event: null, last_event: null },
        'GET /api/v1/surveys/c0ffee01-si/deployments': { deployments: [] },
        'POST /api/v1/surveys/c0ffee01-si/deploy': {
          deployed_at: 1762000000000,
          reloaded: true,
          deployments: [],
          previous: [{ sensor_type: 'cameras', sensor_name: 'picam_h265' }],
        },
      })
      await router.push('/location')
      await flushPromises()
      const title = wrapper.findAll('.v-expansion-panel-title').find((t) => t.text().startsWith('Corner by the park'))
      await title!.trigger('click')
      await flushPromises()
      await press(wrapper, 'Re-deploy here')
      const dialog = () => document.querySelector('.v-overlay-container .v-dialog')
      ;[...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent?.trim() === 'Re-deploy')!.click()
      await flushPromises()
      expect(dialog()?.textContent).toContain(WAITING_WORDS)
      const link = [...(dialog()?.querySelectorAll('a') ?? [])].find((a) => a.textContent?.trim() === 'Mounting')
      expect(link?.getAttribute('href')).toBe('/location/mounting')
    })

    it('the Location page warns while values wait', async () => {
      const { wrapper, router } = await open(mounting([{ ...BARE, previous: PREVIOUS }]))
      await router.push('/location')
      await flushPromises()
      const card = wrapper.find('.v-card')
      expect(card.text()).toContain(WAITING_WORDS)
      const link = card.findAll('a').filter((a) => a.text().trim() === 'Mounting')
      expect(link.map((a) => a.attributes('href'))).toEqual(['/location/mounting'])

      wrapper.unmount()
      const saved = await open(mounting([CAMERA]))
      await saved.router.push('/location')
      await flushPromises()
      expect(saved.wrapper.text()).not.toContain(WAITING_WORDS)
    })
  })

  describe("a radar's aim", () => {
    const RADAR_NAME = 'TM_RADAR_SERIAL_PORT_00'
    const ANGLE = 'Angle into the road'
    const LANE_DISTANCE = 'Distance to the nearest traffic lane'
    const LANE_WIDTH = 'Width of one lane'
    const WORKED = 'Worked out from the angle'
    const TYPED = "I'll type the angles"
    const INBOUND_ANGLE = 'Inbound angle'
    const OUTBOUND_ANGLE = 'Outbound angle'
    const LEAVE_EMPTY =
      'Leave it empty for no correction: speeds stay as the radar reads them. 0 is an angle too: with the street ' +
      'filled in, it still corrects for lanes off to the side.'
    const ANGLE_HELP =
      'How far the radar points across the road. 0 is straight along the road, 90 is straight across. Stand behind ' +
      'the unit, sight along it, and compare with the kerb. The radar calls traffic coming toward the unit inbound, ' +
      'and traffic going away outbound. The numbers below are worked out again after each change.'
    // The radar's directions table as rows of cells: the label, then the inbound and the outbound number
    function tableRows(root: DOMWrapper<Element> | VueWrapper): string[][] {
      return root.findAll('table tbody tr').map((tr) => tr.findAll('th, td').map((cell) => cell.text()))
    }
    const EVERY_LANE = 'Every lane in a direction gets the same correction.'
    const NOT_CONFIRMED =
      "Saved. The radar hasn't confirmed the new angles yet. That takes about 10 seconds, and longer with more than " +
      'one radar. Press Check again in a few seconds.'
    const CONFIRMED = 'Saved. The radar has confirmed the new angles.'

    const IN_FORCE: RadarInForce = {
      part_number: 'OPS243-A',
      firmware_version: '1.2.1',
      cosine_inbound_deg: 18.9,
      cosine_outbound_deg: 18.6,
      speed_unit: 'mph',
      sampling_rate: 10000,
      speed_min: 5,
      magnitude_min: 20,
      answered_at: '2026-11-30T12:00:00Z',
    }

    // The pair a save would write is the pair the file holds, and the radar reports it
    function correction(changes: Partial<Correction> = {}): Correction {
      return {
        cosine_inbound_deg: 18.9,
        cosine_outbound_deg: 18.6,
        file_inbound_deg: 18.9,
        file_outbound_deg: 18.6,
        inbound_change_percent: 0,
        outbound_change_percent: 0,
        would_change: false,
        in_force: IN_FORCE,
        differs: false,
        range_assumed: false,
        ...changes,
      }
    }

    function direction(changes: Partial<Direction> = {}): Direction {
      return { angle_deg: 18.9, reads_low_percent: 5.4, raises_percent: 5.7, stretch_m: 14.4, seconds_at_30_mph: 1.1, ...changes }
    }

    function lane(changes: Partial<Lane> = {}): Lane {
      return {
        kind: 'inbound',
        centre_m: 2.67,
        from_m: 10,
        to_m: 24.4,
        stretch_m: 14.4,
        angle_deg: 18.9,
        outside: false,
        left_over_percent: 0,
        ...changes,
      }
    }

    // One lane each way, 20° into the road, nothing to warn about
    function aim(changes: Partial<Aim> = {}): Aim {
      return {
        inbound: direction(),
        outbound: direction({ angle_deg: 18.6, reads_low_percent: 5.2, raises_percent: 5.5, stretch_m: 18.72, seconds_at_30_mph: 1.4 }),
        lanes: [lane(), lane({ kind: 'outbound', centre_m: 6.18, from_m: 12, to_m: 30.72, stretch_m: 18.72, angle_deg: 18.6 })],
        range_m: 60,
        beam_across_deg: 20,
        outside: false,
        advice_angle_deg: null,
        advice_distance_m: null,
        steep: false,
        spread_percent: 12,
        error_percent: 3,
        cross_percent: 36,
        street_missing: [],
        ...changes,
      }
    }

    const STREET = {
      lane_distance_m: 0.91,
      lane_width_m: 3.51,
      lanes_inbound: 1,
      lanes_outbound: 1,
      turn_lane: false,
      inbound_side: 'near' as const,
    }
    // The radar on its own, aimed 20° into the road, with the street, the correction worked out, and nothing to save
    const AIMED: SensorMounting = {
      ...OWN_RADAR,
      road_angle_deg: 20,
      ...STREET,
      intersection: false,
      cosine_typed: false,
      cosine_inbound_deg: 18.9,
      cosine_outbound_deg: 18.6,
      aim: aim(),
      correction: correction(),
    }
    // The same radar with nothing of its aim set
    const UNAIMED: SensorMounting = { ...OWN_RADAR, ...NO_AIM, correction: correction({ in_force: null, differs: null }) }

    function radar(wrapper: VueWrapper, name = RADAR_NAME) {
      return section(wrapper, name)
    }

    function sentRadar(sent: Sent[], at = -1, index = 1): SensorMountingIn {
      return (dryRuns(sent).at(at)!.body as MountingIn).sensors[index]
    }

    function group(root: DOMWrapper<Element>, name: string): DOMWrapper<Element> {
      return root.find(`[data-field="${name}"]`)
    }

    // The street starts folded: its row's button opens it
    async function openStreet(root: DOMWrapper<Element>) {
      const row = root.findAll('[data-row="street"]')
      expect(row.length, 'one street row').toBe(1)
      await row[0].find('button').trigger('click')
      await flushPromises()
    }

    // What a save of the radar's new angle writes: the angle and the two angles it gives
    const RADAR_ANGLE = writing({ [`radars/${RADAR_NAME}`]: ['road_angle_deg', 'cosine_inbound_deg', 'cosine_outbound_deg'] })

    // The radar's line in the list above Save, or '' when it has none
    function radarLine(wrapper: VueWrapper): string {
      return saveBullets(wrapper).find((line) => line.startsWith(`send ${RADAR_NAME} `)) ?? ''
    }

    it("a radar's section has the angle, and a camera's does not", async () => {
      const { wrapper } = await open(mounting([CAMERA, OWN_RADAR]))
      expect(hasField(radar(wrapper), ANGLE)).toBe(true)
      expect(radar(wrapper).text()).toContain(ANGLE_HELP)
      expect(radar(wrapper).text()).toContain(LEAVE_EMPTY)
      expect(hasField(section(wrapper, 'picam_h265'), ANGLE)).toBe(false)
      expect(section(wrapper, 'picam_h265').find('[data-row="street"]').exists()).toBe(false)
      expect(section(wrapper, 'picam_h265').text()).not.toContain('Speed correction')
    })

    it('a radar that follows its camera still shows and sends its aim', async () => {
      const following = { ...RADAR, ...NO_AIM, road_angle_deg: 20, aim: aim(), correction: correction() }
      const { wrapper, api } = await open(mounting([CAMERA, following]), {
        [SAVE]: puts(() => out([CAMERA, { ...following, road_angle_deg: 25 }])),
      })
      const shown = radar(wrapper)
      expect(shown.text()).toContain("Takes picam_h265's heading, height, and tilt.")
      expect(fieldOf(shown, ANGLE).element.value).toBe('20')
      expect(shown.find('[data-row="street"]').exists()).toBe(true)
      expect(shown.text()).toContain('Speed correction')
      expect(shown.find('svg[aria-label^="The road from above"]').exists()).toBe(true)
      expect(shown.text()).toContain('In force on the radar')
      await type(radar(wrapper), ANGLE, '25')
      await pause()
      expect(sentRadar(api.sent)).toEqual({
        sensor_type: 'radars',
        sensor_name: RADAR_NAME,
        same_as_camera: true,
        ...NO_AIM,
        road_angle_deg: 25,
      })
    })

    describe('Clear beside the angle', () => {
      function clear(wrapper: VueWrapper) {
        return buttonOf(group(radar(wrapper), 'road_angle_deg'), 'Clear')
      }

      it('empties the angle, which is then sent empty', async () => {
        const { wrapper, api } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, UNAIMED])) })
        expect(clear(wrapper).attributes('aria-label')).toBe('Clear the angle into the road')
        expect(clear(wrapper).attributes('disabled')).toBeUndefined()
        await clear(wrapper).trigger('click')
        await flushPromises()
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('')
        await pause()
        expect(sentRadar(api.sent).road_angle_deg).toBeNull()
      })

      it('is off while the angle is empty', async () => {
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]))
        expect(clear(wrapper).attributes('disabled')).toBeDefined()
      })

      it('takes away text that is not a number, which no longer holds the form back', async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, UNAIMED], RADAR_ANGLE)) })
        await type(radar(wrapper), ANGLE, 'abc')
        expect(radar(wrapper).text()).toContain('Enter a number, such as 12 or 12.5.')
        await clear(wrapper).trigger('click')
        await flushPromises()
        expect(radar(wrapper).text()).not.toContain('Enter a number, such as 12 or 12.5.')
        await pause()
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
      })
    })

    it('the street starts folded, and a press opens it', async () => {
      const { wrapper } = await open(mounting([CAMERA, UNAIMED]))
      const row = radar(wrapper).find('[data-row="street"]')
      expect(row.find('h3 button').text()).toContain('The street')
      expect(row.find('button').attributes('aria-expanded')).toBe('false')
      expect(fieldOf(radar(wrapper), LANE_WIDTH).isVisible()).toBe(false)
      await openStreet(radar(wrapper))
      expect(row.find('button').attributes('aria-expanded')).toBe('true')
      expect(fieldOf(radar(wrapper), LANE_WIDTH).isVisible()).toBe(true)
      expect(hasField(radar(wrapper), LANE_DISTANCE)).toBe(true)
      const text = radar(wrapper).text()
      expect(text).toContain('You can leave these out. They make the correction a little more exact and add the drawing.')
      expect(text).toContain('Straight across, from the unit to the near edge of the first lane that carries traffic.')
      expect(text).toContain('Inbound lanes (coming toward the unit)')
      expect(text).toContain('Outbound lanes (going away from it)')
      expect(text).toContain('A turning lane in the middle')
      expect(text).toContain('Inbound traffic is on')
      expect(text).not.toContain('The street (optional)')
      expect(group(radar(wrapper), 'lanes_inbound').findAll('input[type="radio"]')).toHaveLength(4)
    })

    it('a street that is filled in starts folded', async () => {
      const { wrapper } = await open(mounting([CAMERA, { ...UNAIMED, lanes_outbound: 2 }]))
      const row = radar(wrapper).find('[data-row="street"]')
      expect(row.find('button').attributes('aria-expanded')).toBe('false')
      expect(fieldOf(group(radar(wrapper), 'lanes_outbound'), '2').element.checked).toBe(true)
      expect(fieldOf(radar(wrapper), LANE_WIDTH).isVisible()).toBe(false)
    })

    it("the bench's sentences are on the page word for word", async () => {
      const ticked: SensorMounting = {
        ...AIMED,
        intersection: true,
        cosine_typed: true,
        cosine_inbound_deg: 20.4,
        cosine_outbound_deg: 20.7,
        aim: aim({ steep: true, outside: true, advice_angle_deg: 55 }),
      }
      const { wrapper } = await open(mounting([CAMERA, ticked]))
      const text = radar(wrapper).text()
      const sentences = [
        'Leave it empty for no correction: speeds stay as the radar reads them. 0 is an angle too: with the street filled in, it still corrects for lanes off to the side.',
        'This angle is steep: see the note below.',
        'A lane is outside the beam: see the note below.',
        "Don't know, or one shared lane (both directions use one angle, the angle into the road)",
        "Point the unit along one street, the one your zones count, and enter that street's angle and lanes. Traffic on the cross street and turning vehicles are still picked up, at the wrong speed, and a reading can land on the wrong vehicle. Ticking this records it, so anyone using the data knows.",
        'At this angle a vehicle crossing at a right angle reads as 36% of its speed.',
        'Once saved, the Cameras page shows how to draw the zones at an intersection.',
        'This view takes in an intersection',
        'Speed correction',
        'Worked out from the angle',
        "I'll type the angles",
        'Inbound angle',
        'Outbound angle',
        'What the typed angles do to speeds is shown just above Save.',
      ]
      for (const sentence of sentences) expect(text, sentence).toContain(sentence)
      const leave = radar(wrapper)
        .findAll('p')
        .find((p) => p.text().startsWith('Leave it empty'))
      expect(leave?.isVisible()).toBe(true)
    })

    it('the angle has a help button whose sentences are closed until pressed', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      const buttons = radar(wrapper)
        .findAll('button')
        .filter((b) => b.attributes('aria-label') === 'Help: Angle into the road')
      expect(buttons.length).toBe(1)
      expect(buttons[0].attributes('aria-expanded')).toBe('false')
      const id = buttons[0].attributes('aria-controls')!
      const paragraph = radar(wrapper).find(`[id="${id}"]`)
      expect(paragraph.text()).toBe(ANGLE_HELP)
      expect(paragraph.isVisible()).toBe(false)
      expect(fieldOf(radar(wrapper), ANGLE).attributes('aria-describedby')).toContain(id)
      await buttons[0].trigger('click')
      expect(paragraph.isVisible()).toBe(true)
    })

    it('the distance to the lane has a help button with its sentence', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      const button = radar(wrapper)
        .findAll('button')
        .find((b) => b.attributes('aria-label') === `Help: ${LANE_DISTANCE}`)!
      const id = button.attributes('aria-controls')!
      expect(radar(wrapper).find(`[id="${id}"]`).text()).toBe(
        'Straight across, from the unit to the near edge of the first lane that carries traffic. ' +
          'A sidewalk, a strip of grass, and a parking lane in between are part of it.',
      )
      expect(fieldOf(radar(wrapper), LANE_DISTANCE).attributes('aria-describedby')).toContain(id)
    })

    it("the angle and the distance to the lane are described by their messages line, then their help", async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      await checkDescribed(radar(wrapper), ANGLE, () => type(radar(wrapper), ANGLE, 'abc'))
      await checkDescribed(radar(wrapper), LANE_DISTANCE, () => type(radar(wrapper), LANE_DISTANCE, 'abc'))
    })

    it('the four rows show their values, folded', async () => {
      const agreeing = correction({
        cosine_inbound_deg: 20.4,
        cosine_outbound_deg: 20.7,
        in_force: { ...IN_FORCE, cosine_inbound_deg: 20.4, cosine_outbound_deg: 20.7 },
      })
      const { wrapper } = await open(mounting([CAMERA, { ...AIMED, correction: agreeing }]))
      const rows = radar(wrapper).findAll('[data-row]').filter((r) => r.attributes('data-row') !== 'heading')
      const seen = rows.map((r) => [
        r.attributes('data-row'),
        r.find('[data-row-value]').text(),
        r.find('button').attributes('aria-expanded'),
      ])
      expect(seen).toEqual([
        ['street', '1 lane each way', 'false'],
        ['intersection', 'No', 'false'],
        ['cosine', 'Worked out from the angle', 'false'],
        ['report', '20.4° inbound, 20.7° outbound', 'false'],
      ])
      expect(rows.map((r) => r.find('h3 button').text())).toEqual([
        expect.stringContaining('The street'),
        expect.stringContaining('Intersection'),
        expect.stringContaining('Speed correction'),
        expect.stringContaining('The radar reports'),
      ])
    })

    it('the Intersection row is open while the box is ticked, Speed correction while the angles are typed, and the report while the radar gives other angles', async () => {
      const rowOf = (w: VueWrapper, name: string) => radar(w).find(`[data-row="${name}"]`)
      const states: [SensorMounting, string, string][] = [
        [{ ...AIMED, intersection: true }, 'intersection', 'Yes'],
        [
          { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20.4, cosine_outbound_deg: 20.7 },
          'cosine',
          'Typed: 20.4° inbound, 20.7° outbound',
        ],
        [
          { ...AIMED, correction: correction({ in_force: { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 }, differs: true }) },
          'report',
          'Other angles than saved',
        ],
      ]
      for (const [state, name, value] of states) {
        const { wrapper } = await open(mounting([CAMERA, state]))
        const row = rowOf(wrapper, name)
        expect(row.find('button').attributes('aria-expanded'), name).toBe('true')
        expect(row.find('[data-row-value]').text(), name).toBe(value)
        for (const other of ['street', 'intersection', 'cosine', 'report'].filter((n) => n !== name)) {
          expect(rowOf(wrapper, other).find('button').attributes('aria-expanded'), `${name}: ${other}`).toBe('false')
        }
        wrapper.unmount()
      }
    })

    it('the street row is marked while the street lacks a distance, a width, or a lane, and not for the side alone', async () => {
      const marked = (w: VueWrapper) => radar(w).find('[data-row="street"] [aria-label="Needs attention"]').exists()
      const lacking = await open(mounting([CAMERA, { ...AIMED, aim: aim({ lanes: [], street_missing: ['lane_width_m'] }) }]))
      expect(marked(lacking.wrapper)).toBe(true)
      lacking.wrapper.unmount()
      const side = await open(mounting([CAMERA, { ...AIMED, aim: aim({ lanes: [], street_missing: ['inbound_side'] }) }]))
      expect(marked(side.wrapper)).toBe(false)
      side.wrapper.unmount()
      const complete = await open(mounting([CAMERA, AIMED]))
      expect(marked(complete.wrapper)).toBe(false)
    })

    it('the rows come after the drawing, in order', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      const own = radar(wrapper)
      const rows = own.findAll('[data-row]').filter((r) => r.attributes('data-row') !== 'heading')
      expect(rows.map((r) => r.attributes('data-row'))).toEqual(['street', 'intersection', 'cosine', 'report'])
      const drawing = own.find('svg[aria-label^="The road from above"]').element
      expect(drawing.compareDocumentPosition(rows[0].element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    })

    it("an angle sends one dry run, in degrees, and the drawing gets the answer's aim", async () => {
      const { wrapper, api } = await open(mounting([CAMERA, UNAIMED]), {
        [SAVE]: puts(() => out([CAMERA, { ...UNAIMED, road_angle_deg: 20, aim: aim({ lanes: [] }) }])),
      })
      expect(radar(wrapper).text()).toContain('Enter the angle into the road to see the road from above.')
      await type(radar(wrapper), ANGLE, '19,5')
      await type(radar(wrapper), ANGLE, '20')
      await pause()
      expect(dryRuns(api.sent)).toHaveLength(1)
      expect(sentRadar(api.sent)).toMatchObject({ road_angle_deg: 20 })
      const drawing = radar(wrapper).find('svg[aria-label^="The road from above"]')
      expect(drawing.attributes('aria-label')).toContain('The unit points 20° into the road.')
      expect(drawing.attributes('aria-label')).toContain('inbound traffic is seen at 18.9° and outbound at 18.6°')
      expect(radar(wrapper).text()).toContain('If the aim is 5° off, speeds are about 3% off.')
    })

    it('the two lengths of the street are sent in metres and shown in both units', async () => {
      const { wrapper, api } = await open(mounting([CAMERA, UNAIMED]), { [SAVE]: puts(() => out([CAMERA, UNAIMED])) })
      await openStreet(radar(wrapper))
      await type(radar(wrapper), LANE_DISTANCE, '3')
      await type(radar(wrapper), LANE_WIDTH, '11.5')
      await pick(group(radar(wrapper), 'lanes_inbound'), '2')
      await pick(group(radar(wrapper), 'lanes_outbound'), '1')
      await pick(radar(wrapper), 'A turning lane in the middle')
      await pick(radar(wrapper), 'the far side')
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({
        lane_distance_m: 0.91,
        lane_width_m: 3.51,
        lanes_inbound: 2,
        lanes_outbound: 1,
        turn_lane: true,
        inbound_side: 'far',
      })
      expect(radar(wrapper).text()).toContain('3.0 ft (0.91 m)')
      expect(radar(wrapper).text()).toContain('11.5 ft (3.51 m)')
      await pick(wrapper, 'Metres')
      expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('3.51')
      expect(radar(wrapper).text()).toContain('3.51 m (11.5 ft)')
      await type(radar(wrapper), LANE_WIDTH, 'abc')
      expect(radar(wrapper).text()).toContain('Enter a number, such as 12 or 12.5.')
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
    })

    it('unticking a turning-lane box that loaded empty sends what it loaded, and Save stays off', async () => {
      const TURN = 'A turning lane in the middle'
      const { wrapper, api } = await open(mounting([CAMERA, UNAIMED]), { [SAVE]: puts(() => out([CAMERA, UNAIMED])) })
      await openStreet(radar(wrapper))
      await pick(radar(wrapper), TURN)
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({ turn_lane: true })
      await fieldOf(radar(wrapper), TURN).setValue(false)
      await flushPromises()
      await pause()
      expect(sentRadar(api.sent).turn_lane).toBeNull()
      expect(fieldOf(radar(wrapper), TURN).element.checked).toBe(false)
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
    })

    describe('the side of the street', () => {
      const NOT_SET = "Don't know, or one shared lane (both directions use one angle, the angle into the road)"

      it("the side starts at Don't know when none was loaded", async () => {
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]))
        await openStreet(radar(wrapper))
        const side = group(radar(wrapper), 'inbound_side')
        expect(side.findAll('label').map((l) => l.text().trim())).toEqual([
          'Inbound traffic is on',
          'the near side',
          'the far side',
          NOT_SET,
        ])
        expect(fieldOf(side, NOT_SET).element.checked).toBe(true)
        expect(fieldOf(side, 'the near side').element.checked).toBe(false)
        expect(fieldOf(side, 'the far side').element.checked).toBe(false)
      })

      it("choosing Don't know after a side sends it empty", async () => {
        const { wrapper, api } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
        const side = () => group(radar(wrapper), 'inbound_side')
        expect(fieldOf(side(), 'the near side').element.checked).toBe(true)
        await pick(side(), NOT_SET)
        await pause()
        expect(sentRadar(api.sent).inbound_side).toBeNull()
        expect(fieldOf(side(), NOT_SET).element.checked).toBe(true)
        expect(fieldOf(side(), 'the near side').element.checked).toBe(false)
      })

      it("a side chosen and set back to Don't know leaves the form as loaded, and Save off", async () => {
        const sideWritten = writing({ [`radars/${RADAR_NAME}`]: ['inbound_side'] })
        const { wrapper, api } = await open(mounting([CAMERA, UNAIMED]), {
          [SAVE]: puts((body) => out([CAMERA, UNAIMED], body.sensors[1].inbound_side === 'far' ? sideWritten : {})),
        })
        await openStreet(radar(wrapper))
        const side = () => group(radar(wrapper), 'inbound_side')
        await pick(side(), 'the far side')
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({ inbound_side: 'far' })
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
        await pick(side(), NOT_SET)
        await pause()
        expect(sentRadar(api.sent).inbound_side).toBeNull()
        // the form as loaded is sent, and the API says a save of it writes nothing
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      })
    })

    describe('the example streets', () => {
      const NOT_SET = "Don't know, or one shared lane (both directions use one angle, the angle into the road)"
      const TURN = 'A turning lane in the middle'
      const EXAMPLE_BUTTON = 'Start from an example street'

      // The radar with no street, the page told the three example streets
      function withStreets(sensors = [CAMERA, UNAIMED]) {
        return open(mounting(sensors, { streets: STREETS }), { [SAVE]: puts(() => out(sensors)) })
      }

      // Open the street's row and choose one example from the menu
      async function chooseStreet(wrapper: VueWrapper, title: string) {
        await openStreet(radar(wrapper))
        await press(radar(wrapper), EXAMPLE_BUTTON)
        const item = [...document.querySelectorAll<HTMLElement>('.v-overlay-container .v-list-item')].find(
          (node) => node.querySelector('.v-list-item-title')?.textContent?.trim() === title,
        )
        expect(item, `a menu entry for ${title}`).toBeDefined()
        item!.click()
        await flushPromises()
      }

      const side = (wrapper: VueWrapper) => group(radar(wrapper), 'inbound_side')

      it('the button is the first thing in the street row after its first line, with the line under it', async () => {
        const { wrapper } = await withStreets()
        await openStreet(radar(wrapper))
        const part = radar(wrapper).find('[data-row="street"] [data-part]')
        const children = part.element.children
        expect(children[0].textContent).toContain('You can leave these out.')
        expect(children[1].textContent).toContain(EXAMPLE_BUTTON)
        expect(children[1].textContent).toContain(
          'Example numbers for this kind of street. Change any you measured.',
        )
      })

      it('an example street fills the fields in feet, and the side is left alone', async () => {
        const { wrapper, api } = await withStreets([CAMERA, { ...UNAIMED, inbound_side: 'near' }])
        await chooseStreet(wrapper, 'Business street')
        expect((fieldOf(radar(wrapper), LANE_DISTANCE).element as HTMLInputElement).value).toBe('20.0')
        expect((fieldOf(radar(wrapper), LANE_WIDTH).element as HTMLInputElement).value).toBe('11.0')
        expect(fieldOf(group(radar(wrapper), 'lanes_inbound'), '1').element.checked).toBe(true)
        expect(fieldOf(group(radar(wrapper), 'lanes_outbound'), '1').element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), TURN).element.checked).toBe(false)
        expect(fieldOf(side(wrapper), 'the near side').element.checked).toBe(true)
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({
          lane_distance_m: 6.1,
          lane_width_m: 3.35,
          lanes_inbound: 1,
          lanes_outbound: 1,
          inbound_side: 'near',
        })
      })

      it('in metres the same street reads 6.10 and 3.35', async () => {
        const { wrapper, api } = await withStreets()
        await pick(wrapper, 'Metres')
        await chooseStreet(wrapper, 'Business street')
        expect(fieldOf(radar(wrapper), LANE_DISTANCE).element.value).toBe('6.10')
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('3.35')
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({ lane_distance_m: 6.1, lane_width_m: 3.35 })
      })

      it("the shared-lane street sets the side to Don't know", async () => {
        const { wrapper, api } = await withStreets([CAMERA, { ...UNAIMED, inbound_side: 'far' }])
        expect(fieldOf(side(wrapper), 'the far side').element.checked).toBe(true)
        await chooseStreet(wrapper, 'Neighbourhood street')
        expect(fieldOf(side(wrapper), NOT_SET).element.checked).toBe(true)
        await pause()
        expect(sentRadar(api.sent).inbound_side).toBeNull()
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('10.0')
      })

      it('the arterial ticks the turning lane and sets two lanes each way', async () => {
        const { wrapper, api } = await withStreets()
        await chooseStreet(wrapper, 'Arterial')
        expect(fieldOf(radar(wrapper), LANE_DISTANCE).element.value).toBe('12.0')
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('12.0')
        expect(fieldOf(group(radar(wrapper), 'lanes_inbound'), '2').element.checked).toBe(true)
        expect(fieldOf(group(radar(wrapper), 'lanes_outbound'), '2').element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), TURN).element.checked).toBe(true)
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({ lane_distance_m: 3.66, lane_width_m: 3.66, turn_lane: true })
      })

      it('a number filled by an example can be corrected', async () => {
        const { wrapper, api } = await withStreets()
        await chooseStreet(wrapper, 'Business street')
        await type(radar(wrapper), LANE_DISTANCE, '18')
        await pause()
        expect(sentRadar(api.sent).lane_distance_m).toBe(5.49)
        expect(sentRadar(api.sent).lane_width_m).toBe(3.35)
      })

      it('Cancel puts back what was loaded', async () => {
        const { wrapper, api, router } = await withStreets()
        await chooseStreet(wrapper, 'Arterial')
        await pause()
        await press(wrapper, 'Cancel')
        await vi.advanceTimersByTimeAsync(1000)
        expect(router.currentRoute.value.path).toBe('/location')
        expect(saves(api.sent)).toHaveLength(0)
        const back = router.push('/location/mounting')
        await vi.advanceTimersByTimeAsync(1000)
        await back
        await flushPromises()
        await openStreet(radar(wrapper))
        expect(fieldOf(radar(wrapper), LANE_DISTANCE).element.value).toBe('')
        expect(fieldOf(radar(wrapper), TURN).element.checked).toBe(false)
      })

      it('with only the side missing, the line reads as a settled state', async () => {
        const SETTLED =
          "With one shared lane, or the side not known, the street isn't drawn and both directions are corrected by " +
          'the angle into the road.'
        const sideOnly = { ...UNAIMED, road_angle_deg: 20, aim: aim({ lanes: [], street_missing: ['inbound_side'] }) }
        const { wrapper } = await open(mounting([CAMERA, sideOnly]))
        expect(radar(wrapper).text()).toContain(SETTLED)
        expect(radar(wrapper).text()).not.toContain("The street isn't drawn yet")
        wrapper.unmount()

        const width = { ...sideOnly, aim: aim({ lanes: [], street_missing: ['lane_width_m'] }) }
        const other = await open(mounting([CAMERA, width]))
        expect(radar(other.wrapper).text()).toContain("The street isn't drawn yet: it needs the width of one lane.")
        expect(radar(other.wrapper).text()).not.toContain(SETTLED)
      })

      it('an API with no streets shows no button', async () => {
        const state = mounting([CAMERA, UNAIMED]) as Partial<MountingState>
        delete state.streets
        const { wrapper } = await open(state as MountingState)
        await openStreet(radar(wrapper))
        expect(radar(wrapper).findAll('button').some((b) => b.text().includes(EXAMPLE_BUTTON))).toBe(false)
        expect(radar(wrapper).text()).not.toContain('Example numbers')
      })

      it("the lane distance's help has both sentences", async () => {
        const { wrapper } = await withStreets([CAMERA, AIMED])
        const help = radar(wrapper)
          .findAll('button')
          .find((b) => b.attributes('aria-label') === `Help: ${LANE_DISTANCE}`)!
        expect(radar(wrapper).find(`[id="${help.attributes('aria-controls')}"]`).text()).toBe(
          'Straight across, from the unit to the near edge of the first lane that carries traffic. ' +
            'A sidewalk, a strip of grass, and a parking lane in between are part of it.',
        )
      })
    })

    it('a half-entered street draws no lanes and says what the answer says is missing', async () => {
      const half = { ...UNAIMED, road_angle_deg: 20, lanes_inbound: 1, aim: aim({ lanes: [], street_missing: ['lane_width_m'] }) }
      const { wrapper } = await open(mounting([CAMERA, half]))
      const text = radar(wrapper).text()
      expect(text).toContain(
        "The street isn't drawn yet: it needs the width of one lane. Until it is, both directions are corrected by " +
          'the angle into the road.',
      )
      expect(text).not.toContain("Add the street's lanes to see them here.")
      expect(radar(wrapper).findAll('[data-band]')).toHaveLength(0)
      wrapper.unmount()

      const all = { ...half, aim: aim({ lanes: [], street_missing: ['lane_distance_m', 'lane_width_m', 'lanes', 'inbound_side'] }) }
      const every = await open(mounting([CAMERA, all]))
      expect(radar(every.wrapper).text()).toContain(
        "The street isn't drawn yet: it needs the distance to the nearest traffic lane, the width of one lane, at " +
          'least one lane, and which side inbound traffic is on.',
      )
    })

    it('the table and the lane lines say what the dry run says', async () => {
      const two = aim({
        inbound: direction({ stretch_m: null, seconds_at_30_mph: null }),
        lanes: [
          lane({ left_over_percent: 0.4 }),
          lane({ centre_m: 6.18, left_over_percent: -0.3 }),
          lane({ kind: 'outbound', centre_m: 9.69, left_over_percent: 0 }),
        ],
      })
      const { wrapper } = await open(mounting([CAMERA, UNAIMED]), {
        [SAVE]: puts(() => out([CAMERA, { ...AIMED, aim: two }])),
      })
      expect(radar(wrapper).text()).not.toContain('Inbound, toward the unit')
      await type(radar(wrapper), ANGLE, '20')
      await pause()
      const text = radar(wrapper).text()
      expect(tableRows(radar(wrapper))).toEqual([
        ['Angle', '18.9°', '18.6°'],
        ['Raises speeds', '5.7%', '5.5%'],
        ['In the beam', '\u2014', '61.4 ft'], // no stretch inbound
        ['At 30 mph', '\u2014', '1.4 s'],
      ])
      expect(text).toContain('In the inbound lanes, nearest first, corrected speeds come out 0.4% high and 0.3% low.')
      expect(text).not.toContain('In the outbound lanes') // one lane
      expect(text).toContain(EVERY_LANE)
    })

    it('a lane left over at 0.0 reads exact', async () => {
      const two = aim({ lanes: [lane({ left_over_percent: 0 }), lane({ centre_m: 6.18, left_over_percent: -0.3 })] })
      const { wrapper } = await open(mounting([CAMERA, { ...AIMED, aim: two }]))
      expect(radar(wrapper).text()).toContain('In the inbound lanes, nearest first, corrected speeds come out exact and 0.3% low.')
    })

    it('the steep note shows only when the answer says steep', async () => {
      const steep =
        "At this angle the radar's readings of one vehicle differ by up to 43%, and it sees each vehicle only briefly. " +
        'Use the shallowest aim the site allows.'
      const { wrapper } = await open(mounting([CAMERA, UNAIMED]), {
        [SAVE]: puts((body) =>
          out([
            CAMERA,
            {
              ...AIMED,
              road_angle_deg: body.sensors[1].road_angle_deg,
              // the answer's own word on steep, whatever the angle
              aim: aim({ steep: body.sensors[1].road_angle_deg === 30, spread_percent: 43 }),
            },
          ]),
        ),
      })
      await type(radar(wrapper), ANGLE, '45')
      await pause()
      expect(radar(wrapper).text()).not.toContain('differ by up to')
      await type(radar(wrapper), ANGLE, '30')
      await pause()
      expect(radar(wrapper).text()).toContain(steep)
    })

    it('a steep aim and a lane outside the beam each get a line by the field that leads to its note', async () => {
      const warned = { ...AIMED, aim: aim({ steep: true, spread_percent: 43, outside: true, advice_angle_deg: 55 }) }
      const { wrapper } = await open(mounting([CAMERA, warned]))
      const own = radar(wrapper)
      const links = own.findAll('a').filter((a) => a.text().includes('see the note below'))
      expect(links.map((a) => a.text().trim())).toEqual([
        'This angle is steep: see the note below.',
        'A lane is outside the beam: see the note below.',
      ])
      const text = own.text()
      expect(text.indexOf('If the aim is 5° off')).toBeLessThan(text.indexOf('This angle is steep'))
      expect(text.indexOf('A lane is outside the beam')).toBeLessThan(text.indexOf('You can leave these out'))
      for (const [link, words] of [
        [links[0], 'differ by up to 43%'],
        [links[1], 'A lane passes outside the strongest part of the beam.'],
      ] as const) {
        const note = own.find(`[id="${link.attributes('href')!.slice(1)}"]`)
        expect(note.classes()).toContain('v-alert')
        expect(note.text()).toContain(words)
        await link.trigger('click')
        expect(document.activeElement).toBe(note.element)
      }
    })

    it('with nothing to warn about there is no such line', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      expect(radar(wrapper).text()).not.toContain('see the note below')
    })

    it("a lane outside the beam shows the note with the answer's advice", async () => {
      const lead =
        'A lane passes outside the strongest part of the beam. Expect missed vehicles, small ones first, and fewer ' +
        'readings for each. Speeds that are read are still right.'
      const both = { outside: true, advice_angle_deg: 55, advice_distance_m: 2.95 }
      const { wrapper } = await open(mounting([CAMERA, { ...AIMED, aim: aim(both) }]))
      expect(radar(wrapper).text()).toContain(
        `${lead} To bring every lane in, aim the unit 55° into the road, or set it 9.7 ft (2.95 m) from the nearest lane.`,
      )
      wrapper.unmount()
      const angle = await open(mounting([CAMERA, { ...AIMED, aim: aim({ ...both, advice_distance_m: null }) }]))
      expect(radar(angle.wrapper).text()).toContain(`${lead} To bring every lane in, aim the unit 55° into the road.`)
      angle.wrapper.unmount()
      const distance = await open(mounting([CAMERA, { ...AIMED, aim: aim({ ...both, advice_angle_deg: null }) }]))
      expect(radar(distance.wrapper).text()).toContain(
        `${lead} To bring every lane in, set the unit 9.7 ft (2.95 m) from the nearest lane.`,
      )
      distance.wrapper.unmount()
      const inside = await open(mounting([CAMERA, AIMED]))
      expect(radar(inside.wrapper).text()).not.toContain('A lane passes outside')
    })

    it('the note says so when no angle or distance brings the lanes in', async () => {
      const none = aim({ outside: true, advice_angle_deg: null, advice_distance_m: null })
      const { wrapper } = await open(mounting([CAMERA, { ...AIMED, aim: none }]))
      expect(radar(wrapper).text()).toContain('No angle and no distance up to 30 m brings every lane in from here.')
      expect(radar(wrapper).text()).not.toContain('To bring every lane in')
    })

    it('the 60 m note shows when the answer says the range is assumed', async () => {
      const note = (metres: number) =>
        `The radar hasn't reported its model, so the drawing and the lines above use the shorter range (${metres} m). ` +
        'The angles already saved stay as they are.'
      const assumed = { ...AIMED, correction: correction({ range_assumed: true }) }
      const { wrapper } = await open(mounting([CAMERA, assumed]))
      expect(radar(wrapper).text()).toContain(note(60))
      wrapper.unmount()
      const other = await open(mounting([CAMERA, { ...assumed, aim: aim({ range_m: 45 }) }])) // read, not written in
      expect(radar(other.wrapper).text()).toContain(note(45))
      other.wrapper.unmount()
      const known = await open(mounting([CAMERA, AIMED]))
      expect(radar(known.wrapper).text()).not.toContain("hasn't reported its model")
    })

    it('typing the angles sends cosine_typed and the two values', async () => {
      const { wrapper, api } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
      expect(fieldOf(radar(wrapper), WORKED).element.checked).toBe(true)
      expect(hasField(radar(wrapper), INBOUND_ANGLE)).toBe(false)
      await pick(radar(wrapper), TYPED)
      expect(radar(wrapper).text()).toContain('Coming toward the unit')
      expect(radar(wrapper).text()).toContain('Going away from the unit')
      await type(radar(wrapper), INBOUND_ANGLE, '20')
      await type(radar(wrapper), OUTBOUND_ANGLE, '19,5')
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({ cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5 })
    })

    it('choosing to type starts from the pair a save would write', async () => {
      const pair = { ...AIMED, cosine_inbound_deg: 0, cosine_outbound_deg: 0, correction: correction({ file_inbound_deg: 0, file_outbound_deg: 0 }) }
      const { wrapper, api } = await open(mounting([CAMERA, pair]), { [SAVE]: puts(() => out([CAMERA, pair])) })
      await pick(radar(wrapper), TYPED)
      expect(fieldOf(radar(wrapper), INBOUND_ANGLE).element.value).toBe('18.9')
      expect(fieldOf(radar(wrapper), OUTBOUND_ANGLE).element.value).toBe('18.6')
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({ cosine_typed: true, cosine_inbound_deg: 18.9, cosine_outbound_deg: 18.6 })
    })

    it('going back to worked out sends the two as null', async () => {
      const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5 }
      const { wrapper, api } = await open(mounting([CAMERA, typed]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
      expect(fieldOf(radar(wrapper), TYPED).element.checked).toBe(true)
      expect(fieldOf(radar(wrapper), INBOUND_ANGLE).element.value).toBe('20')
      await pick(radar(wrapper), WORKED)
      expect(hasField(radar(wrapper), INBOUND_ANGLE)).toBe(false)
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({ cosine_typed: false, cosine_inbound_deg: null, cosine_outbound_deg: null })
    })

    it('while the angles are typed the table says so and leaves the raise out', async () => {
      const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5 }
      const { wrapper } = await open(mounting([CAMERA, typed]))
      expect(tableRows(radar(wrapper))).toEqual([
        ['Angle, if worked out', '18.9°', '18.6°'],
        ['In the beam', '47.2 ft', '61.4 ft'],
        ['At 30 mph', '1.1 s', '1.4 s'],
      ])
      const text = radar(wrapper).text()
      expect(text).not.toContain('Raises speeds')
      expect(text).not.toContain('Worked out from the angle, they would be')
      expect(text).not.toMatch(/reads \d/)
      expect(text).not.toContain(EVERY_LANE) // the lanes' line isn't shown while typed
    })

    it('a direction with no stretch shows a dash while the angles are typed, and with neither the beam rows are left out', async () => {
      const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5 }
      const none = { stretch_m: null, seconds_at_30_mph: null }
      const states: [string, SensorMounting, string[][]][] = [
        [
          'typed, one direction without a stretch',
          { ...typed, aim: aim({ inbound: direction(none) }) },
          [
            ['Angle, if worked out', '18.9°', '18.6°'],
            ['In the beam', '\u2014', '61.4 ft'],
            ['At 30 mph', '\u2014', '1.4 s'],
          ],
        ],
        [
          'typed, neither direction with a stretch',
          { ...typed, aim: aim({ inbound: direction(none), outbound: direction(none) }) },
          [['Angle, if worked out', '18.9°', '18.9°']],
        ],
        [
          'worked out, neither direction with a stretch',
          { ...AIMED, aim: aim({ inbound: direction(none), outbound: direction(none) }) },
          [
            ['Angle', '18.9°', '18.9°'],
            ['Raises speeds', '5.7%', '5.7%'],
          ],
        ],
      ]
      for (const [name, state, rows] of states) {
        const { wrapper } = await open(mounting([CAMERA, state]))
        expect(tableRows(radar(wrapper)), name).toEqual(rows)
        wrapper.unmount()
      }
    })

    it('directionRows gives the four rows in the page\'s unit', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]))
      expect(radar(wrapper).findAll('thead th').map((th) => th.text())).toEqual(['Inbound, toward the unit', 'Outbound, going away'])
      expect(tableRows(radar(wrapper))).toEqual([
        ['Angle', '18.9°', '18.6°'],
        ['Raises speeds', '5.7%', '5.5%'],
        ['In the beam', '47.2 ft', '61.4 ft'],
        ['At 30 mph', '1.1 s', '1.4 s'],
      ])
      expect(wrapper.text()).not.toMatch(/reads \d+\.\d% low/)
      await pick(wrapper, 'Metres')
      expect(tableRows(radar(wrapper))[2]).toEqual(['In the beam', '14.40 m', '18.72 m'])
    })

    it('the table is above the lanes line, and the lanes sentence shows only with it', async () => {
      const two = aim({ lanes: [lane({ left_over_percent: 0.4 }), lane({ centre_m: 6.18, left_over_percent: -0.3 })] })
      const withLine = await open(mounting([CAMERA, { ...AIMED, aim: two }]))
      const text = radar(withLine.wrapper).text()
      const lanes = text.indexOf('In the inbound lanes, nearest first')
      expect(text.indexOf('At 30 mph')).toBeLessThan(lanes)
      expect(lanes).toBeLessThan(text.indexOf(EVERY_LANE))
      withLine.wrapper.unmount()

      const without = await open(mounting([CAMERA, AIMED])) // one lane each way: no lanes line
      expect(radar(without.wrapper).text()).not.toContain('In the inbound lanes')
      expect(radar(without.wrapper).text()).not.toContain(EVERY_LANE)
    })

    describe('what changed, and when', () => {
      function marked(root: DOMWrapper<Element> | VueWrapper) {
        return root.findAll('.tm-mark--on').map((mark) => mark.text())
      }

      it("the numbers in the directions table, and in the 5° line, are bold", async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]))
        const bold = radar(wrapper).findAll('.font-weight-bold').map((b) => b.text())
        for (const number of ['3%', '18.9°', '5.7%', '47.2 ft', '1.1 s', '18.6°', '5.5%', '61.4 ft', '1.4 s']) {
          expect(bold, number).toContain(number)
        }
      })

      it('after an answer, a number that changed is marked for a moment', async () => {
        const turned = aim({ inbound: direction({ angle_deg: 20.1 }) })
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(() => out([CAMERA, { ...AIMED, road_angle_deg: 21, aim: turned }])),
        })
        expect(marked(radar(wrapper))).toEqual([]) // the load marks nothing
        await type(radar(wrapper), ANGLE, '21')
        await pause()
        expect(marked(radar(wrapper))).toEqual(['20.1°'])
        await vi.advanceTimersByTimeAsync(2999) // long enough to scroll to it on a phone
        expect(marked(radar(wrapper))).toEqual(['20.1°'])
        await vi.advanceTimersByTimeAsync(1)
        expect(marked(radar(wrapper))).toEqual([])
      })

      it('a number that changes is highlighted in its cell', async () => {
        const turned = aim({ inbound: direction({ angle_deg: 20.1 }) })
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(() => out([CAMERA, { ...AIMED, road_angle_deg: 21, aim: turned }])),
        })
        await type(radar(wrapper), ANGLE, '21')
        await pause()
        const cells = radar(wrapper).findAll('table tbody tr')[0].findAll('td')
        expect(cells[0].find('.tm-mark--on').exists()).toBe(true)
        expect(cells[1].find('.tm-mark--on').exists()).toBe(false)
        expect(radar(wrapper).findAll('table .tm-mark--on')).toHaveLength(1)
      })

      it('a line that is new is marked whole, above Save too', async () => {
        const changing = { ...AIMED, road_angle_deg: 25, correction: correction({ would_change: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }) }
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, changing], RADAR_ANGLE)) })
        await type(radar(wrapper), ANGLE, '25')
        await pause()
        const markedLines = wrapper
          .findAll('[data-save-list] li')
          .map((li) => li.findAll('.tm-mark--on').map((mark) => mark.element.textContent).join(''))
        expect(markedLines).toEqual(saveBullets(wrapper))
        expect(radarLine(wrapper)).not.toBe('')
        await vi.advanceTimersByTimeAsync(3000)
        expect(marked(wrapper)).toEqual([])
      })

      it('the load after a save marks nothing, though its numbers differ', async () => {
        const changing = { ...AIMED, road_angle_deg: 25, correction: correction({ would_change: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }) }
        const reloaded = { ...AIMED, road_angle_deg: 25, aim: aim({ inbound: direction({ angle_deg: 20.1 }) }) }
        let gets = 0
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [MOUNTING]: () => {
            gets += 1
            return json(200, mounting([CAMERA, gets === 1 ? AIMED : reloaded]))
          },
          [SAVE]: puts(() => out([CAMERA, changing], RADAR_ANGLE), () => out([CAMERA, changing], { saved: true, radar_answered: true })),
        })
        await type(radar(wrapper), ANGLE, '25')
        await pause()
        await vi.advanceTimersByTimeAsync(3000)
        await press(wrapper, 'Save')
        expect(tableRows(radar(wrapper))[0]).toEqual(['Angle', '20.1°', '18.6°'])
        expect(marked(wrapper)).toEqual([])
      })

      it("the angle's help says the numbers are worked out after each change, and a line says when it is working", async () => {
        const STANDING = 'The numbers below are worked out again after each change.'
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
        const help = (w: VueWrapper) => {
          const button = radar(w)
            .findAll('button')
            .find((b) => b.attributes('aria-label') === 'Help: Angle into the road')!
          return radar(w).find(`[id="${button.attributes('aria-controls')}"]`)
        }
        expect(help(wrapper).text().endsWith(STANDING)).toBe(true)
        expect(radar(wrapper).text()).not.toContain('Working it out…')
        await fieldOf(radar(wrapper), ANGLE).setValue('21')
        await flushPromises()
        expect(radar(wrapper).text()).toContain('Working it out…')
        await pause()
        expect(radar(wrapper).text()).not.toContain('Working it out…')
        expect(help(wrapper).text().endsWith(STANDING)).toBe(true)
      })

      it('while the angles are typed, a line says that what they do to speeds is shown above Save', async () => {
        const TYPED_LINE = 'What the typed angles do to speeds is shown just above Save.'
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
        expect(radar(wrapper).text()).not.toContain(TYPED_LINE)
        await pick(radar(wrapper), TYPED)
        expect(radar(wrapper).text()).toContain(TYPED_LINE)
      })
    })

    describe('above Save', () => {
      async function changedTo(change: Partial<Correction>, written = RADAR_ANGLE) {
        const opened = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(() => out([CAMERA, { ...AIMED, road_angle_deg: 25, correction: correction({ would_change: true, ...change }) }], written)),
        })
        await type(radar(opened.wrapper), ANGLE, '25')
        await pause()
        return opened
      }

      it('the list says what saving does, for each radar whose angles a save writes', async () => {
        const { wrapper } = await changedTo({ inbound_change_percent: 5.7, outbound_change_percent: 5.5 })
        expect(radarLine(wrapper)).toBe(
          `send ${RADAR_NAME} 18.9° inbound and 18.6° outbound. Inbound speeds rise 5.7% and outbound speeds 5.5%, ` +
            'from now on.',
        )
        expect(radar(wrapper).text()).not.toContain('speeds rise') // above Save, not in the section
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
        wrapper.unmount()
        const mixed = await changedTo({ inbound_change_percent: 5.7, outbound_change_percent: -2 })
        expect(radarLine(mixed.wrapper)).toBe(
          `send ${RADAR_NAME} 18.9° inbound and 18.6° outbound. Inbound speeds rise 5.7% and outbound speeds fall ` +
            '2.0%, from now on.',
        )
      })

      it('no line when a save writes no angle', async () => {
        const { wrapper } = await changedTo(
          { would_change: false, inbound_change_percent: 5.7 },
          writing({ [`radars/${RADAR_NAME}`]: ['road_angle_deg'] }),
        )
        expect(radarLine(wrapper)).toBe('')
        expect(wrapper.text()).not.toContain('speeds rise')
      })
    })

    describe('what the radar reports', () => {
      const SENTENCE = "This radar's other settings are under Radar settings on the Device page."
      const reportRow = (wrapper: VueWrapper) => radar(wrapper).find('[data-row="report"]')
      const settingsLink = (wrapper: VueWrapper) =>
        radar(wrapper).findAll('a').find((a) => a.text() === 'Radar settings on the Device page')

      it('the read-back shows what the radar reports', async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]))
        const text = radar(wrapper).text()
        expect(text).toContain('In force on the radar: 18.9° inbound, 18.6° outbound.')
        expect(reportRow(wrapper).text()).toContain('OPS243-A, firmware 1.2.1.')
        expect(reportRow(wrapper).text()).not.toContain('Its other settings')
        expect(radar(wrapper).findAll('button').some((b) => b.text().trim() === 'Check again')).toBe(false)
        wrapper.unmount()

        const one = { ...IN_FORCE, cosine_outbound_deg: null, firmware_version: null, magnitude_min: null }
        const half = await open(mounting([CAMERA, { ...AIMED, correction: correction({ in_force: one, differs: null }) }]))
        const said = radar(half.wrapper).text()
        expect(said).toContain("In force on the radar: 18.9° inbound. It didn't report the outbound angle.")
        expect(reportRow(half.wrapper).text()).toContain('OPS243-A.')
        expect(said).not.toContain('Slowest speed reported')
        expect(said).not.toContain('Signal threshold')
      })

      it('the link to the Device page\'s radar settings shows with every row closed, outside the report row', async () => {
        const { wrapper, router } = await open(mounting([CAMERA, AIMED]))
        expect(wrapper.text()).not.toContain('Slowest speed reported')
        expect(wrapper.text()).not.toContain('Signal threshold')
        // the report row opens only when the radar differs; here it is closed, as is every other row
        expect(reportRow(wrapper).find('[aria-expanded="true"]').exists()).toBe(false)
        expect(radar(wrapper).text().endsWith(SENTENCE)).toBe(true)
        const link = settingsLink(wrapper)
        expect(link).toBeDefined()
        expect(reportRow(wrapper).find('a').exists()).toBe(false)
        expect(link!.attributes('href')).toBe('/device#radar-settings')
        await link!.trigger('click')
        await flushPromises()
        expect(router.currentRoute.value.path).toBe('/device')
        expect(router.currentRoute.value.hash).toBe('#radar-settings')
      })

      it('with no model and no firmware the row has no empty line and no "null"', async () => {
        const bare = { ...IN_FORCE, part_number: null, firmware_version: null }
        const { wrapper } = await open(mounting([CAMERA, { ...AIMED, correction: correction({ in_force: bare, differs: null }) }]))
        const row = reportRow(wrapper)
        expect(row.text()).toContain('In force on the radar: 18.9° inbound, 18.6° outbound.')
        expect(row.text()).not.toContain('null')
        expect(row.findAll('p').every((p) => p.text().trim() !== '')).toBe(true)
        expect(radar(wrapper).text()).not.toContain('null')
        expect(radar(wrapper).text().endsWith(SENTENCE)).toBe(true)
        expect(settingsLink(wrapper)!.attributes('href')).toBe('/device#radar-settings')
      })

      it('a radar with nothing reported still shows the sentence and the link', async () => {
        const none = await open(mounting([CAMERA, { ...AIMED, correction: null }]))
        expect(reportRow(none.wrapper).exists()).toBe(false)
        expect(radar(none.wrapper).text().endsWith(SENTENCE)).toBe(true)
        expect(settingsLink(none.wrapper)!.attributes('href')).toBe('/device#radar-settings')
        none.wrapper.unmount()

        const unanswered = await open(
          mounting([CAMERA, { ...AIMED, correction: correction({ in_force: null, differs: null }) }]),
        )
        expect(radar(unanswered.wrapper).text().endsWith(SENTENCE)).toBe(true)
        expect(settingsLink(unanswered.wrapper)!.attributes('href')).toBe('/device#radar-settings')
      })

      it('a radar whose angles differ shows the note', async () => {
        const zero = { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 }
        const { wrapper } = await open(mounting([CAMERA, { ...AIMED, correction: correction({ in_force: zero, differs: true }) }]))
        const text = radar(wrapper).text()
        expect(text).toContain(
          'The radar reports 0.0° inbound and 0.0° outbound, not the angles saved. It takes them about 10 seconds ' +
            'after a change. If this still shows after a minute, reboot the device on the Device page: the radar ' +
            'is set up again when it starts.',
        )
        expect(text).not.toContain('In force on the radar')
        expect(text).toContain('OPS243-A, firmware 1.2.1.')
        buttonOf(radar(wrapper), 'Check again')
        wrapper.unmount()

        const one = { ...zero, cosine_outbound_deg: null }
        const half = await open(mounting([CAMERA, { ...AIMED, correction: correction({ in_force: one, differs: true }) }]))
        expect(radar(half.wrapper).text()).toContain(
          'The radar reports 0.0° inbound and no outbound angle, not the angles saved.',
        )
      })

      // Why the note doesn't say to save again: the file already holds the pair, so a form nobody touched has nothing
      // to save, and Check again only reads what the radar last reported
      it('Save stays off while the radar differs from a form nobody touched', async () => {
        const zero = { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 }
        const behind = { ...AIMED, correction: correction({ in_force: zero, differs: true }) }
        const { wrapper, api } = await open(mounting([CAMERA, behind]), { [SAVE]: puts(() => out([CAMERA, behind])) })
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
        await press(radar(wrapper), 'Check again')
        expect(dryRuns(api.sent)).toHaveLength(1)
        expect(radar(wrapper).text()).toContain('not the angles saved')
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      })

      it('a radar that reported no angles says so', async () => {
        const silent = { ...IN_FORCE, cosine_inbound_deg: null, cosine_outbound_deg: null }
        const { wrapper } = await open(mounting([CAMERA, { ...AIMED, correction: correction({ in_force: silent, differs: null }) }]))
        const text = radar(wrapper).text()
        expect(text).toContain("The radar didn't report its angles. Its firmware may be older than the speed correction.")
        expect(text).not.toContain('In force on the radar')
        expect(text).toContain('OPS243-A, firmware 1.2.1.')
      })

      it('a radar that has not answered says so', async () => {
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]))
        expect(radar(wrapper).text()).toContain("The radar hasn't answered yet.")
        buttonOf(radar(wrapper), 'Check again')
      })

      it('Check again is off while a save is on its way', async () => {
        let answer: (response: Response) => void = () => {}
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]), {
          [SAVE]: puts(
            () => out([CAMERA, UNAIMED], RADAR_ANGLE),
            () => new Promise<Response>((resolve) => (answer = resolve)),
          ),
        })
        expect(buttonOf(radar(wrapper), 'Check again').attributes('disabled')).toBeUndefined()
        await type(radar(wrapper), ANGLE, '20')
        await pause()
        await press(wrapper, 'Save')
        expect(buttonOf(radar(wrapper), 'Check again').attributes('disabled')).toBeDefined()
        answer(json(200, out([CAMERA, UNAIMED], { saved: true })))
        await flushPromises()
      })

      it('Check again sends a dry run and keeps what was typed', async () => {
        const { wrapper, api } = await open(mounting([CAMERA, UNAIMED]), {
          [SAVE]: puts((body) => out([CAMERA, { ...AIMED, road_angle_deg: body.sensors[1].road_angle_deg }])),
        })
        await type(radar(wrapper), ANGLE, '25')
        await press(radar(wrapper), 'Check again') // inside the pause: it goes now
        expect(dryRuns(api.sent)).toHaveLength(1)
        expect(sentRadar(api.sent)).toMatchObject({ road_angle_deg: 25 })
        expect(radar(wrapper).text()).toContain('In force on the radar: 18.9° inbound, 18.6° outbound.')
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('25')
        await pause()
        expect(dryRuns(api.sent)).toHaveLength(1) // nothing more after the pause
        expect(api.sent.filter((r) => r.method === 'GET' && r.path.endsWith('/mounting'))).toHaveLength(1) // not loaded again
      })
    })

    describe('after a save', () => {
      // The angle is changed, the save waits for the radar and gives up, and the page loads the mounting again with
      // the radar still on its old angles
      async function savedUnconfirmed(checked: Partial<Correction>, saved: Partial<MountingOut> = {}) {
        const changing = { ...AIMED, road_angle_deg: 25, correction: correction({ would_change: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }) }
        const behind = { ...AIMED, road_angle_deg: 25, correction: correction({ differs: true, in_force: { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 } }) }
        let gets = 0
        let runs = 0
        const opened = await open(mounting([CAMERA, AIMED]), {
          [MOUNTING]: () => {
            gets += 1
            return json(200, mounting([CAMERA, gets === 1 ? AIMED : behind]))
          },
          [SAVE]: puts(
            () => {
              runs += 1
              return runs === 1 ? out([CAMERA, changing], RADAR_ANGLE) : out([CAMERA, { ...behind, correction: correction(checked) }])
            },
            () => out([CAMERA, changing], { saved: true, radar_answered: false, ...saved }),
          ),
        })
        await type(radar(opened.wrapper), ANGLE, '25')
        await pause()
        await press(opened.wrapper, 'Save')
        return opened
      }

      function resultText(wrapper: VueWrapper) {
        return wrapper.find('[role="status"]').text()
      }

      it('while a save waits for the radar, a line beside Save says so', async () => {
        let answer!: () => void
        const held = new Promise<Response>((done) => {
          answer = () => done(json(200, out([CAMERA, AIMED], { saved: true, radar_answered: true })))
        })
        const changing = { ...AIMED, road_angle_deg: 25, correction: correction({ would_change: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }) }
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(() => out([CAMERA, changing], RADAR_ANGLE), () => held),
        })
        await type(radar(wrapper), ANGLE, '25')
        await pause()
        await buttonOf(wrapper, 'Save').trigger('click')
        await flushPromises()
        const waiting = wrapper.find('[data-waiting]')
        expect(waiting.text()).toBe('Waiting for the radar to confirm the new angles…')
        expect(waiting.attributes('role')).toBe('status')
        answer()
        await flushPromises()
        expect(wrapper.find('[data-waiting]').exists()).toBe(false)
      })

      it('with two radars changing it says radars, and a save that changes none says nothing', async () => {
        const second = { ...AIMED, sensor_name: 'TM_RADAR_SERIAL_PORT_01' }
        const changing = (radarSensor: SensorMounting) => ({
          ...radarSensor,
          road_angle_deg: 25,
          correction: correction({ would_change: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }),
        })
        let answer!: () => void
        const held = () =>
          new Promise<Response>((done) => {
            answer = () => done(json(200, out([CAMERA, AIMED, second], { saved: true })))
          })
        const both = await open(mounting([CAMERA, AIMED, second]), {
          [SAVE]: puts(
            () =>
              out(
                [CAMERA, changing(AIMED), changing(second)],
                writing({
                  [`radars/${RADAR_NAME}`]: ['road_angle_deg', 'cosine_inbound_deg', 'cosine_outbound_deg'],
                  'radars/TM_RADAR_SERIAL_PORT_01': ['cosine_inbound_deg', 'cosine_outbound_deg'],
                }),
              ),
            held,
          ),
        })
        await type(radar(both.wrapper), ANGLE, '25')
        await pause()
        await buttonOf(both.wrapper, 'Save').trigger('click')
        await flushPromises()
        expect(both.wrapper.find('[data-waiting]').text()).toBe('Waiting for the radars to confirm the new angles…')
        answer()
        await flushPromises()
        both.wrapper.unmount()

        const none = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED], CAMERA_HEIGHT), held) })
        await type(section(none.wrapper, 'picam_h265'), HEIGHT, '13')
        await pause()
        await buttonOf(none.wrapper, 'Save').trigger('click')
        await flushPromises()
        expect(none.wrapper.find('[data-waiting]').exists()).toBe(false)
        answer()
        await flushPromises()
      })

      it('a save the radar has not confirmed says so and still counts as saved', async () => {
        const { wrapper, api } = await savedUnconfirmed({})
        expect(resultText(wrapper)).toBe(NOT_CONFIRMED)
        expect(api.sent.filter((r) => r.method === 'GET' && r.path.endsWith('/mounting'))).toHaveLength(2)
        expect(radar(wrapper).text()).toContain('The radar reports 0.0° inbound and 0.0° outbound')
        expect(buttonOf(wrapper.find('[data-result]'), 'Check again').exists()).toBe(true)
        await press(wrapper.find('[data-result]'), 'Check again')
        expect(dryRuns(api.sent)).toHaveLength(2)
        expect(resultText(wrapper)).toBe(CONFIRMED)
        expect(wrapper.find('[data-result]').findAll('button')).toHaveLength(0)
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('25')
      })

      it("a Check again answer that still differs keeps the sentence", async () => {
        const { wrapper } = await savedUnconfirmed({
          differs: true,
          in_force: { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 },
        })
        await press(radar(wrapper), 'Check again')
        expect(resultText(wrapper)).toBe(NOT_CONFIRMED)
      })

      it('a radar that reports no angles ends the wait with Saved. alone', async () => {
        const { wrapper } = await savedUnconfirmed({
          differs: null,
          in_force: { ...IN_FORCE, cosine_inbound_deg: null, cosine_outbound_deg: null },
        })
        await press(wrapper.find('[data-result]'), 'Check again')
        expect(resultText(wrapper)).toBe('Saved.')
        expect(radar(wrapper).text()).toContain("The radar didn't report its angles.")
      })

      it('only a Check again answer can confirm: a change clears the result', async () => {
        const { wrapper } = await savedUnconfirmed({})
        await type(radar(wrapper), ANGLE, '26')
        await pause()
        expect(wrapper.find('[role="status"]').exists()).toBe(false)
        expect(wrapper.text()).not.toContain(CONFIRMED)
      })

      // The dry run before the save named no radar whose angles would change, yet the save waited for one and gave up
      // (the radar reported its model in between, say): Check again then reads every radar on the page
      it('a save that named no radar is confirmed only by an answer from every radar', async () => {
        const behind = { ...AIMED, correction: correction({ differs: true, in_force: { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 } }) }
        let runs = 0
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(
            () => {
              runs += 1
              return runs === 1 ? out([CAMERA, AIMED], CAMERA_HEIGHT) : out([CAMERA, runs === 2 ? behind : AIMED])
            },
            () => out([CAMERA, AIMED], { saved: true, radar_answered: false }),
          ),
        })
        await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
        await pause()
        expect(radarLine(wrapper)).toBe('') // no radar's angles would change
        await press(wrapper, 'Save')
        expect(resultText(wrapper)).toBe(NOT_CONFIRMED)
        await press(wrapper.find('[data-result]'), 'Check again')
        expect(resultText(wrapper)).toBe(NOT_CONFIRMED) // the radar still differs
        await press(wrapper.find('[data-result]'), 'Check again')
        expect(resultText(wrapper)).toBe(CONFIRMED)
      })

      it('a save made with an assumed range says the angles may change', async () => {
        const assumed = {
          ...AIMED,
          road_angle_deg: 25,
          correction: correction({ would_change: true, range_assumed: true, inbound_change_percent: 5.7, outbound_change_percent: 5.5 }),
        }
        const { wrapper } = await savedUnconfirmed({}, {
          sensors: [CAMERA, assumed],
          new_deployments: [{ sensor_type: 'radars', sensor_name: RADAR_NAME }],
          reloaded: true,
        })
        expect(resultText(wrapper)).toBe(
          `Saved. A new deployment started for ${RADAR_NAME}. The radar hasn't confirmed the new angles yet. That ` +
            'takes about 10 seconds, and longer with more than one radar. Press Check again in a few seconds. The ' +
            'angles were worked out for the shorter range (60 m). If they change once the radar reports its model, ' +
            'this page shows a change to save.',
        )
      })

      it('typed angles get no range sentence', async () => {
        const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5 }
        const answer = { ...typed, correction: correction({ would_change: true, range_assumed: true, inbound_change_percent: 1, outbound_change_percent: 1 }) }
        const { wrapper } = await open(mounting([CAMERA, typed]), {
          [SAVE]: puts(
            () => out([CAMERA, answer], writing({ [`radars/${RADAR_NAME}`]: ['cosine_inbound_deg'] })),
            () => out([CAMERA, answer], { saved: true, radar_answered: true }),
          ),
        })
        await type(radar(wrapper), INBOUND_ANGLE, '21')
        await pause()
        await press(wrapper, 'Save')
        expect(wrapper.find('[role="status"]').text()).toBe('Saved.')
      })
    })

    it("picking a usual mount fills every radar's angle", async () => {
      const second = { ...UNAIMED, sensor_name: 'TM_RADAR_SERIAL_PORT_01', camera: null, deployment_id: null }
      const following = { ...RADAR, ...NO_AIM }
      const { wrapper, api } = await open(mounting([BARE, following, second]), {
        [SAVE]: puts(() => out([CAMERA, following, second])),
      })
      await pick(wrapper, 'Tripod beside the road')
      expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('45')
      expect(fieldOf(radar(wrapper, 'TM_RADAR_SERIAL_PORT_01'), ANGLE).element.value).toBe('45')
      await pick(wrapper, 'Pole or sign post')
      await pause()
      expect(sentRadar(api.sent, -1, 1)).toMatchObject({ same_as_camera: true, road_angle_deg: 30 })
      expect(sentRadar(api.sent, -1, 2)).toMatchObject({ road_angle_deg: 30 })
      await pick(wrapper, 'My own measurements')
      expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('30')
    })

    it('the window mount fills none', async () => {
      const { wrapper, api } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
      await pick(wrapper, 'Upstairs window over an intersection')
      expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('20')
      await pause()
      expect(sentRadar(api.sent)).toMatchObject({ road_angle_deg: 20 })
    })

    describe('from last time', () => {
      const FOUR = { pitch_deg: 20, height_m: 2.13, view_distance_m: 5.85, measured: 'pitch' as const, mount: null }
      const LAST_AIM = {
        road_angle_deg: 30,
        ...STREET,
        intersection: true,
        cosine_typed: false,
        cosine_inbound_deg: 27.5,
        cosine_outbound_deg: 27.1,
      }

      it('Use these values fills the angle and the street', async () => {
        const previous = { ...FOUR, ...LAST_AIM }
        const { wrapper, api } = await open(mounting([CAMERA, { ...UNAIMED, previous }]), {
          [SAVE]: puts(() => out([CAMERA, AIMED])),
        })
        expect(radar(wrapper).text()).toContain(
          "From last time: 7.0 ft up, tilted 20°, 30° into the road, the street's facts, at an intersection",
        )
        const streetRow = radar(wrapper).find('[data-row="street"]')
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('')
        expect(streetRow.find('button').attributes('aria-expanded')).toBe('false')
        await press(radar(wrapper), 'Use these values')
        // Use these values opens the street it fills
        expect(streetRow.find('button').attributes('aria-expanded')).toBe('true')
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('30')
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.value).toBe('11.5')
        expect(fieldOf(group(radar(wrapper), 'lanes_inbound'), '1').element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), 'the near side').element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), WORKED).element.checked).toBe(true)
        await pause()
        expect(sentRadar(api.sent)).toEqual({
          sensor_type: 'radars',
          sensor_name: RADAR_NAME,
          heading_deg: 90,
          height_m: 2.13,
          pitch_deg: 20,
          view_distance_m: null,
          measured: 'pitch',
          mount: null,
          same_as_camera: false,
          road_angle_deg: 30,
          ...STREET,
          intersection: true,
          cosine_typed: false,
          cosine_inbound_deg: null, // worked out again, for the range the radar reports now
          cosine_outbound_deg: null,
        })
      })

      it("it chooses typed angles only when last time's were typed", async () => {
        const previous = { ...FOUR, ...LAST_AIM, cosine_typed: true, cosine_inbound_deg: 18.9, cosine_outbound_deg: 18.6 }
        const { wrapper, api } = await open(mounting([CAMERA, { ...UNAIMED, previous }]), {
          [SAVE]: puts(() => out([CAMERA, AIMED])),
        })
        expect(radar(wrapper).text()).toContain(
          "at an intersection, its typed angles: 18.9° inbound (coming toward the unit) and 18.6° outbound (going away)",
        )
        await press(radar(wrapper), 'Use these values')
        expect(fieldOf(radar(wrapper), TYPED).element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), INBOUND_ANGLE).element.value).toBe('18.9')
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({ cosine_typed: true, cosine_inbound_deg: 18.9, cosine_outbound_deg: 18.6 })
        wrapper.unmount()

        const typedNow = { ...UNAIMED, cosine_typed: true, cosine_inbound_deg: 20, cosine_outbound_deg: 19.5, previous: { ...FOUR, ...LAST_AIM } }
        const other = await open(mounting([CAMERA, typedNow]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
        await press(radar(other.wrapper), 'Use these values')
        expect(fieldOf(radar(other.wrapper), WORKED).element.checked).toBe(true)
        await pause()
        expect(sentRadar(other.api.sent)).toMatchObject({ cosine_typed: false, cosine_inbound_deg: null, cosine_outbound_deg: null })
      })

      it("on a camera it fills its following radar's aim too", async () => {
        const cameraFour = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole' }
        const camera = { ...BARE, previous: { ...cameraFour, ...NO_AIM } }
        const following = { ...RADAR, ...NO_AIM, previous: { ...cameraFour, ...LAST_AIM } }
        const { wrapper, api } = await open(mounting([camera, following]), {
          [SAVE]: puts(() => out([CAMERA, following])),
        })
        const cameraSection = section(wrapper, 'picam_h265')
        expect(cameraSection.text()).toContain('From last time: 12.0 ft up, tilted 15°, pole or sign post')
        expect(cameraSection.text()).toContain(
          `Also ${RADAR_NAME}'s aim: 30° into the road, the street's facts, at an intersection.`,
        )
        // the radar's own notice offers its aim alone, since its four are its camera's
        expect(radar(wrapper).text()).toContain("From last time: 30° into the road, the street's facts, at an intersection")
        await press(cameraSection, 'Use these values')
        expect(fieldOf(radar(wrapper), SAME).element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('30')
        await pause()
        expect(sentRadar(api.sent)).toEqual({
          sensor_type: 'radars',
          sensor_name: RADAR_NAME,
          same_as_camera: true,
          road_angle_deg: 30,
          ...STREET,
          intersection: true,
          cosine_typed: false,
          cosine_inbound_deg: null,
          cosine_outbound_deg: null,
        })
        wrapper.unmount()

        const again = await open(mounting([camera, following]), { [SAVE]: puts(() => out([CAMERA, following])) })
        await press(radar(again.wrapper), 'Use these values')
        expect(fieldOf(radar(again.wrapper), SAME).element.checked).toBe(true) // its four are its camera's
        expect(fieldOf(radar(again.wrapper), ANGLE).element.value).toBe('30')
      })

      const TICK = 'This view takes in an intersection'
      // A served camera's row after a move, when its height and tilt were never entered: its radar's save stored the
      // tick on it, and nothing else
      const TICK_ONLY = { pitch_deg: null, height_m: null, view_distance_m: null, measured: null, mount: null, ...NO_AIM, intersection: true }

      it("a camera no radar serves names last time's tick, and Use these values ticks its box", async () => {
        const cameraFour = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole' }
        const camera = { ...BARE, previous: { ...cameraFour, ...NO_AIM, intersection: true } }
        const { wrapper, api } = await open(mounting([camera]), { [SAVE]: puts(() => out([CAMERA])) })
        const own = () => section(wrapper, 'picam_h265')
        expect(own().text()).toContain('From last time: 12.0 ft up, tilted 15°, pole or sign post, at an intersection')
        expect(fieldOf(own(), TICK).element.checked).toBe(false)
        await press(own(), 'Use these values')
        expect(fieldOf(own(), TICK).element.checked).toBe(true)
        await pause()
        expect((dryRuns(api.sent).at(-1)!.body as MountingIn).sensors[0]).toMatchObject({ height_m: 3.66, intersection: true })
      })

      it("a camera whose last values hold only its radar's tick shows no notice", async () => {
        const served = { ...BARE, radar: RADAR_NAME, previous: TICK_ONLY }
        const { wrapper } = await open(mounting([served, AIMED]))
        const camera = section(wrapper, 'picam_h265')
        expect(camera.text()).not.toContain('From last time')
        expect(camera.findAll('button').some((b) => b.text().trim() === 'Use these values')).toBe(false)
      })

      it('after a move back, a camera its ticked radar serves never shows an empty notice', async () => {
        const cameraFour = { pitch_deg: 15, height_m: 3.66, view_distance_m: 13.66, measured: 'pitch' as const, mount: 'pole' }
        // as the unit had them: nothing but the tick, or its height and tilt with the tick
        for (const previous of [TICK_ONLY, { ...cameraFour, ...NO_AIM, intersection: true }]) {
          const served = { ...BARE, radar: RADAR_NAME, previous }
          const following = { ...RADAR, ...NO_AIM, intersection: true, previous: { ...TICK_ONLY, ...LAST_AIM } }
          const { wrapper } = await open(mounting([served, following]))
          // each notice's own line, before any line about the radar that follows the camera
          const notices = section(wrapper, 'picam_h265')
            .findAll('.v-alert')
            .map((alert) => alert.findAll('p')[0].text())
          for (const notice of notices) expect(notice).not.toMatch(/^From last time:\s*$/)
          if (previous === TICK_ONLY) expect(notices).toEqual([])
          else expect(notices[0]).toContain('From last time: 12.0 ft up, tilted 15°, pole or sign post')
          for (const notice of notices) expect(notice).not.toContain('at an intersection')
          wrapper.unmount()
        }
      })

      it("its following radar's own notice still offers the aim", async () => {
        const served = { ...BARE, radar: RADAR_NAME, previous: TICK_ONLY }
        const following = { ...RADAR, ...NO_AIM, previous: { ...TICK_ONLY, ...LAST_AIM } }
        const { wrapper, api } = await open(mounting([served, following]), {
          [SAVE]: puts(() => out([served, following])),
        })
        expect(section(wrapper, 'picam_h265').text()).not.toContain('From last time')
        expect(radar(wrapper).text()).toContain("From last time: 30° into the road, the street's facts, at an intersection")
        await press(radar(wrapper), 'Use these values')
        expect(fieldOf(radar(wrapper), SAME).element.checked).toBe(true)
        expect(fieldOf(radar(wrapper), ANGLE).element.value).toBe('30')
        await pause()
        expect(sentRadar(api.sent)).toMatchObject({ same_as_camera: true, road_angle_deg: 30, intersection: true })
      })
    })

    describe('the intersection tick', () => {
      const TICK = 'This view takes in an intersection'
      const TICK_NOTE =
        "Point the unit along one street, the one your zones count, and enter that street's angle and lanes. " +
        'Traffic on the cross street and turning vehicles are still picked up, at the wrong speed, and a reading ' +
        'can land on the wrong vehicle. Ticking this records it, so anyone using the data knows.'
      const RECORDS_IT = 'Ticking this records it, so anyone using the data knows.'
      const CROSS = 'At this angle a vehicle crossing at a right angle reads as 36% of its speed.'
      const SERVED = "Its radar's section says whether this view takes in an intersection."
      // The camera this radar serves, and a camera no radar serves, as the API reads them
      const SERVED_CAMERA = sensor({ radar: RADAR_NAME, intersection: null })
      const BYSTANDER = sensor({ sensor_name: 'picam_wide', radar: null, intersection: null })

      function item(sent: Sent[], index: number): SensorMountingIn {
        return (dryRuns(sent).at(-1)!.body as MountingIn).sensors[index]
      }

      it("the tick is in the radar's section and is sent on the radar", async () => {
        const { wrapper, api } = await open(mounting([SERVED_CAMERA, AIMED]), {
          [SAVE]: puts(() => out([SERVED_CAMERA, AIMED])),
        })
        const own = radar(wrapper)
        expect(fieldOf(own, TICK).element.checked).toBe(false)
        expect(own.text()).toContain(TICK_NOTE)
        // in the Intersection row, after the drawing and the lines
        const text = own.text()
        expect(text.indexOf('Inbound, toward the unit')).toBeLessThan(text.indexOf(TICK))
        expect(text.indexOf('You can leave these out')).toBeLessThan(text.indexOf(TICK))
        await pick(own, TICK)
        await pause()
        expect(item(api.sent, 1)).toMatchObject({ intersection: true })
        expect(hasField(section(wrapper, 'picam_h265'), TICK)).toBe(false)
      })

      it('the note shows with or without an angle, and every radar has the tick', async () => {
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]))
        expect(hasField(radar(wrapper), TICK)).toBe(true)
        expect(radar(wrapper).text()).toContain(TICK_NOTE)
      })

      it('once ticked, a line leads to the Cameras page for the zones', async () => {
        const ZONES = 'Once saved, the Cameras page shows how to draw the zones at an intersection.'
        const { wrapper } = await open(mounting([SERVED_CAMERA, AIMED, BYSTANDER]), {
          [SAVE]: puts(() => out([SERVED_CAMERA, AIMED, BYSTANDER])),
        })
        for (const own of [() => radar(wrapper), () => section(wrapper, 'picam_wide')]) {
          expect(own().text()).not.toContain(ZONES)
          await pick(own(), TICK)
          expect(own().text()).toContain(ZONES)
          const link = own()
            .findAll('a')
            .filter((a) => a.text().trim() === 'Cameras page')
          expect(link.map((a) => a.attributes('href'))).toEqual(['/cameras'])
        }
      })

      it('the line to the Cameras page is highlighted when a tick brings it, and not at a load', async () => {
        const ZONES = 'Once saved, the Cameras page shows how to draw the zones at an intersection.'
        const marked = (root: DOMWrapper<Element>) => root.findAll('.tm-mark--on').map((mark) => mark.text())
        const { wrapper } = await open(mounting([SERVED_CAMERA, AIMED, BYSTANDER]), {
          [SAVE]: puts(() => out([SERVED_CAMERA, AIMED, BYSTANDER])),
        })
        for (const own of [() => radar(wrapper), () => section(wrapper, 'picam_wide')]) {
          await pick(own(), TICK)
          expect(marked(own())).toContain(ZONES)
          await vi.advanceTimersByTimeAsync(3000)
          expect(marked(own())).not.toContain(ZONES)
          expect(own().text()).toContain(ZONES) // the line stays; only the highlight goes
        }
        wrapper.unmount()

        const ticked = await open(mounting([{ ...SERVED_CAMERA, intersection: true }, { ...AIMED, intersection: true }]))
        expect(radar(ticked.wrapper).text()).toContain(ZONES)
        expect(marked(radar(ticked.wrapper))).toEqual([])
        ticked.wrapper.unmount()

        // A load that brings the tick, here the one after config.yml changed under a dry run, marks nothing either
        let gets = 0
        const reloaded = await open(mounting([SERVED_CAMERA, AIMED, BYSTANDER]), {
          [MOUNTING]: () => {
            gets += 1
            const on = gets > 1
            return json(200, mounting([SERVED_CAMERA, { ...AIMED, intersection: on }, { ...BYSTANDER, intersection: on }]))
          },
          [SAVE]: puts(() => apiError(409, 'config_changed', 'config.yml changed since it was read.')),
        })
        await type(radar(reloaded.wrapper), ANGLE, '21')
        await pause()
        expect(gets).toBe(2)
        for (const own of [radar(reloaded.wrapper), section(reloaded.wrapper, 'picam_wide')]) {
          expect(own.text()).toContain(ZONES)
          expect(marked(own)).toEqual([])
        }
      })

      it('a camera with no radar has its own', async () => {
        const { wrapper, api } = await open(mounting([BYSTANDER]), { [SAVE]: puts(() => out([BYSTANDER])) })
        const own = section(wrapper, 'picam_wide')
        expect(fieldOf(own, TICK).element.checked).toBe(false)
        expect(own.text()).toContain(RECORDS_IT)
        expect(own.text()).not.toContain('Point the unit along one street')
        expect(own.text()).not.toContain(CROSS)
        expect(own.text()).not.toContain(SERVED)
        await pick(own, TICK)
        await pause()
        expect(item(api.sent, 0)).toMatchObject({ intersection: true })
      })

      it('unticking a box that loaded empty sends what it loaded, and Save stays off', async () => {
        const { wrapper, api } = await open(mounting([BYSTANDER, AIMED]), {
          [SAVE]: puts(() => out([BYSTANDER, AIMED])),
        })
        const camera = () => section(wrapper, 'picam_wide')
        await pick(camera(), TICK)
        await pause()
        expect(item(api.sent, 0)).toMatchObject({ intersection: true })
        await fieldOf(camera(), TICK).setValue(false)
        await flushPromises()
        await pause()
        expect(item(api.sent, 0).intersection).toBeNull()
        expect(fieldOf(camera(), TICK).element.checked).toBe(false)
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      })

      it('a camera a radar serves has the line, no tick, and sends none', async () => {
        const served = { ...SERVED_CAMERA, intersection: true }
        const { wrapper, api } = await open(mounting([served, AIMED]), { [SAVE]: puts(() => out([served, AIMED])) })
        const camera = section(wrapper, 'picam_h265')
        expect(camera.text()).toContain(SERVED)
        expect(hasField(camera, TICK)).toBe(false)
        expect(camera.text()).not.toContain(RECORDS_IT)
        await type(camera, HEIGHT, '13')
        await pause()
        const sentCamera = item(api.sent, 0)
        expect(sentCamera).toMatchObject({ height_m: 3.96 })
        expect('intersection' in sentCamera).toBe(false)
      })

      it('a second camera on the same radar has the line too', async () => {
        const second = { ...SERVED_CAMERA, sensor_name: 'picam_wide' }
        const { wrapper, api } = await open(mounting([SERVED_CAMERA, second, AIMED]), {
          [SAVE]: puts(() => out([SERVED_CAMERA, second, AIMED])),
        })
        for (const name of ['picam_h265', 'picam_wide']) {
          expect(section(wrapper, name).text()).toContain(SERVED)
          expect(hasField(section(wrapper, name), TICK)).toBe(false)
        }
        await type(section(wrapper, 'picam_wide'), HEIGHT, '13')
        await pause()
        expect('intersection' in item(api.sent, 0)).toBe(false)
        expect('intersection' in item(api.sent, 1)).toBe(false)
      })

      it("a radar ticked through its camera starts ticked, and unticking it sends the radar's no", async () => {
        const ticked = { ...AIMED, intersection: true }
        const served = { ...SERVED_CAMERA, intersection: true }
        const { wrapper, api } = await open(mounting([served, ticked]), {
          [SAVE]: puts(() =>
            out([served, ticked], writing({ [`radars/${RADAR_NAME}`]: ['intersection'], 'cameras/picam_h265': ['intersection'] })),
          ),
        })
        expect(fieldOf(radar(wrapper), TICK).element.checked).toBe(true)
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
        await fieldOf(radar(wrapper), TICK).setValue(false)
        await flushPromises()
        await pause()
        expect(item(api.sent, 1)).toMatchObject({ intersection: false })
        expect('intersection' in item(api.sent, 0)).toBe(false)
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined()
      })

      it('the cross-traffic line shows with an angle', async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]))
        expect(radar(wrapper).text()).toContain(CROSS)
        const text = radar(wrapper).text()
        expect(text.indexOf(TICK_NOTE)).toBeLessThan(text.indexOf(CROSS))
        const without = await open(mounting([CAMERA, UNAIMED]))
        expect(radar(without.wrapper).text()).not.toContain('a vehicle crossing at a right angle')
      })

      it('the window mount ticks it, and a tripod leaves it', async () => {
        const camera = { ...BYSTANDER, mount: null }
        const served = { ...SERVED_CAMERA, mount: null }
        const { wrapper, api } = await open(mounting([camera, served, AIMED]), {
          [SAVE]: puts(() => out([camera, served, AIMED])),
        })
        await pick(wrapper, 'Pole or sign post')
        expect(fieldOf(radar(wrapper), TICK).element.checked).toBe(false)
        expect(fieldOf(section(wrapper, 'picam_wide'), TICK).element.checked).toBe(false)
        await pick(wrapper, 'Upstairs window over an intersection')
        expect(fieldOf(radar(wrapper), TICK).element.checked).toBe(true)
        expect(fieldOf(section(wrapper, 'picam_wide'), TICK).element.checked).toBe(true)
        expect(hasField(section(wrapper, 'picam_h265'), TICK)).toBe(false)
        await pause()
        expect(item(api.sent, 2)).toMatchObject({ intersection: true })
        expect(item(api.sent, 0)).toMatchObject({ intersection: true })
        expect('intersection' in item(api.sent, 1)).toBe(false) // the served camera gets it through its radar
        await pick(wrapper, 'Tripod beside the road')
        expect(fieldOf(radar(wrapper), TICK).element.checked).toBe(true)
        expect(fieldOf(section(wrapper, 'picam_wide'), TICK).element.checked).toBe(true)
      })
    })

    it("an item always carries the radar's eleven fields", async () => {
      const ELEVEN = Object.keys(NO_AIM).sort()
      const second = { ...AIMED, sensor_name: 'TM_RADAR_SERIAL_PORT_01', camera: null }
      const served = { ...CAMERA, radar: RADAR_NAME } // a camera a radar serves sends no tick of its own
      const { wrapper, api } = await open(mounting([served, { ...RADAR, ...NO_AIM }, second, AIR]), {
        [SAVE]: puts(() => out([served, RADAR, second, AIR])),
      })
      await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
      await pause()
      const [camera, following, own, air] = (dryRuns(api.sent)[0].body as MountingIn).sensors
      const aimKeys = (item: SensorMountingIn) => Object.keys(item).filter((k) => ELEVEN.includes(k)).sort()
      expect(aimKeys(camera)).toEqual([])
      expect(aimKeys(air)).toEqual([])
      expect(aimKeys(following)).toEqual(ELEVEN)
      expect(aimKeys(own)).toEqual(ELEVEN)
      expect(own).toMatchObject({
        road_angle_deg: 20,
        ...STREET, // untouched, so as loaded: no metres that went through feet and back
        intersection: false,
        cosine_typed: false,
        cosine_inbound_deg: null,
        cosine_outbound_deg: null,
      })
    })

    it('the list names a changed angle into the road', async () => {
      const { wrapper } = await open(mounting([CAMERA, AIMED]), {
        [SAVE]: puts(() =>
          out([CAMERA, { ...AIMED, road_angle_deg: 35 }], {
            changes: [{ sensor_type: 'radars', sensor_name: RADAR_NAME, field: 'road_angle_deg', counts: true }],
            ask: true,
            suggested: 'moved',
            ...writing({ [`radars/${RADAR_NAME}`]: ['road_angle_deg'] }),
          }),
        ),
      })
      await type(radar(wrapper), ANGLE, '35')
      await pause()
      expect(saveBullets(wrapper)[0]).toBe(
        `start a new deployment for ${RADAR_NAME}: angle into the road 20° to 35°. Traffic already recorded keeps the ` +
          'old values.',
      )
    })

    it("a refused radar field shows the API's sentence under it", async () => {
      const width = "lane_width_m isn't a number above 0 and at most 10."
      const { wrapper } = await open(mounting([CAMERA, UNAIMED]), {
        [SAVE]: puts((body) => {
          if (body.sensors[1].road_angle_deg === 95) return refused('road_angle_deg', 1, "road_angle_deg isn't a number from 0 to 89.")
          if (body.sensors[1].lanes_inbound === 3) return refused('lanes_inbound', 1, "lanes_inbound isn't a whole number from 0 to 3.")
          return refused('lane_width_m', 1, width)
        }),
      })
      await type(radar(wrapper), ANGLE, '95')
      await pause()
      expect(fieldOf(radar(wrapper), ANGLE).element.closest('.v-input')?.textContent).toContain(
        "road_angle_deg isn't a number from 0 to 89.",
      )
      expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()

      await type(radar(wrapper), ANGLE, '20')
      await openStreet(radar(wrapper))
      await pick(group(radar(wrapper), 'lanes_inbound'), '3')
      await pause()
      expect(group(radar(wrapper), 'lanes_inbound').text()).toContain("lanes_inbound isn't a whole number from 0 to 3.")
      wrapper.unmount()

      // a refused street fact opens the street, so its sentence is seen under its field
      const closed = await open(mounting([CAMERA, UNAIMED]), { [SAVE]: puts(() => refused('lane_width_m', 1, width)) })
      await type(radar(closed.wrapper), ANGLE, '20')
      await pause()
      expect(fieldOf(radar(closed.wrapper), LANE_WIDTH).element.closest('.v-input')?.textContent).toContain(width)
      expect(closed.wrapper.text().split(width).length - 1).toBe(1)
    })

    describe('rows that open themselves', () => {
      const TICK = 'This view takes in an intersection'
      const expanded = (root: DOMWrapper<Element>, name: string) =>
        root.find(`[data-row="${name}"] button`).attributes('aria-expanded')
      const marked = (root: DOMWrapper<Element>, name: string) =>
        root.find(`[data-row="${name}"] button [aria-label="Needs attention"]`).exists()
      // A press on a row's button: it opens a folded row and folds an open one
      async function toggle(root: DOMWrapper<Element>, name: string) {
        await root.find(`[data-row="${name}"] button`).trigger('click')
        await flushPromises()
      }

      it('ticking the box by a usual mount opens the Intersection row', async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED])) })
        const camera = section(wrapper, 'picam_h265') // no radar serves it, so it has a box of its own
        expect(expanded(radar(wrapper), 'intersection')).toBe('false')
        expect(expanded(camera, 'intersection')).toBe('false')
        await pick(wrapper, 'Upstairs window over an intersection')
        expect(fieldOf(radar(wrapper), TICK).element.checked).toBe(true)
        expect(expanded(radar(wrapper), 'intersection')).toBe('true')
        expect(expanded(camera, 'intersection')).toBe('true')
      })

      it('a row the person folded stays folded', async () => {
        const ticked = { ...AIMED, intersection: true }
        const { wrapper } = await open(mounting([CAMERA, ticked]), { [SAVE]: puts(() => out([CAMERA, ticked])) })
        expect(expanded(radar(wrapper), 'intersection')).toBe('true')
        await toggle(radar(wrapper), 'intersection')
        await type(radar(wrapper), HEIGHT, '8')
        await pause()
        expect(expanded(radar(wrapper), 'intersection')).toBe('false')
        expect(radar(wrapper).find('[data-row="intersection"] [data-row-value]').text()).toBe('Yes')
      })

      it('a refused field opens its row', async () => {
        const width = "lane_width_m isn't a number above 0 and at most 10."
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => refused('lane_width_m', 1, width)) })
        const angle = fieldOf(radar(wrapper), ANGLE).element
        angle.focus()
        expect(expanded(radar(wrapper), 'street')).toBe('false')
        await type(radar(wrapper), ANGLE, '21')
        await pause()
        expect(expanded(radar(wrapper), 'street')).toBe('true')
        expect(fieldOf(radar(wrapper), LANE_WIDTH).element.closest('.v-input')?.textContent).toContain(width)
        expect(document.activeElement).toBe(angle) // the row opens where it is, and the focus stays
        await toggle(radar(wrapper), 'street')
        expect(marked(radar(wrapper), 'street')).toBe(true) // folded again, it still says so
        wrapper.unmount()

        const inbound = "cosine_inbound_deg isn't a number from 0 to 89."
        const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20.4, cosine_outbound_deg: 20.7 }
        const other = await open(mounting([CAMERA, typed]), {
          [SAVE]: puts(() => refused('cosine_inbound_deg', 1, inbound)),
        })
        await toggle(radar(other.wrapper), 'cosine')
        expect(expanded(radar(other.wrapper), 'cosine')).toBe('false')
        await type(radar(other.wrapper), INBOUND_ANGLE, '95')
        await pause()
        expect(expanded(radar(other.wrapper), 'cosine')).toBe('true')
        expect(fieldOf(radar(other.wrapper), INBOUND_ANGLE).element.closest('.v-input')?.textContent).toContain(inbound)
        await toggle(radar(other.wrapper), 'cosine')
        expect(marked(radar(other.wrapper), 'cosine')).toBe(true)
      })

      it('a folded row with a bad number shows the mark', async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]), { [SAVE]: puts(() => out([CAMERA, AIMED], CAMERA_HEIGHT)) })
        const camera = section(wrapper, 'picam_h265')
        await type(camera, HEIGHT, '13')
        await pause()
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeUndefined() // a change to save
        await toggle(camera, 'heading')
        expect(expanded(camera, 'heading')).toBe('true')
        await type(camera, HEADING, '400')
        expect(marked(camera, 'heading')).toBe(false) // open, the field's own message says it
        await toggle(camera, 'heading')
        expect(expanded(camera, 'heading')).toBe('false')
        expect(marked(camera, 'heading')).toBe(true)
        expect(buttonOf(wrapper, 'Save').attributes('disabled')).toBeDefined()
      })

      it('the street and Speed correction rows are marked while a field inside holds text that is not a number', async () => {
        const typed = { ...AIMED, cosine_typed: true, cosine_inbound_deg: 20.4, cosine_outbound_deg: 20.7 }
        const { wrapper } = await open(mounting([CAMERA, typed]), { [SAVE]: puts(() => out([CAMERA, typed])) })
        await type(radar(wrapper), LANE_WIDTH, 'abc')
        await type(radar(wrapper), OUTBOUND_ANGLE, 'abc')
        await toggle(radar(wrapper), 'cosine')
        expect(marked(radar(wrapper), 'street')).toBe(true)
        expect(marked(radar(wrapper), 'cosine')).toBe(true)
        await type(radar(wrapper), LANE_WIDTH, '12')
        await type(radar(wrapper), OUTBOUND_ANGLE, '20')
        expect(marked(radar(wrapper), 'street')).toBe(false)
        expect(marked(radar(wrapper), 'cosine')).toBe(false)
      })

      it('Use these values opens the rows it fills', async () => {
        const four = { pitch_deg: 20, height_m: 2.13, view_distance_m: 5.85, measured: 'pitch' as const, mount: null }
        const last = { ...four, road_angle_deg: 30, ...STREET, intersection: true, cosine_typed: false, cosine_inbound_deg: 27.5, cosine_outbound_deg: 27.1 }
        const { wrapper } = await open(mounting([CAMERA, { ...UNAIMED, previous: last }]), {
          [SAVE]: puts(() => out([CAMERA, AIMED])),
        })
        for (const name of ['street', 'intersection', 'cosine']) expect(expanded(radar(wrapper), name), name).toBe('false')
        await press(radar(wrapper), 'Use these values')
        expect(expanded(radar(wrapper), 'street')).toBe('true')
        expect(expanded(radar(wrapper), 'intersection')).toBe('true')
        expect(expanded(radar(wrapper), 'cosine')).toBe('false') // last time's angles were worked out
        // not the page's Usual mount row, whose title already shows the mount
        expect(wrapper.find('[data-row="mount"] button').attributes('aria-expanded')).toBe('false')
        wrapper.unmount()

        // a box already ticked and folded opens too, and typed angles open Speed correction
        const typedLast = { ...last, cosine_typed: true, cosine_inbound_deg: 18.9, cosine_outbound_deg: 18.6 }
        const again = await open(mounting([CAMERA, { ...UNAIMED, intersection: true, previous: typedLast }]), {
          [SAVE]: puts(() => out([CAMERA, AIMED])),
        })
        await toggle(radar(again.wrapper), 'intersection')
        expect(expanded(radar(again.wrapper), 'intersection')).toBe('false')
        await press(radar(again.wrapper), 'Use these values')
        expect(expanded(radar(again.wrapper), 'intersection')).toBe('true')
        expect(expanded(radar(again.wrapper), 'cosine')).toBe('true')
      })

      it('the report opens itself when a later answer gives other angles', async () => {
        const zero = { ...IN_FORCE, cosine_inbound_deg: 0, cosine_outbound_deg: 0 }
        const behind = { ...UNAIMED, correction: correction({ in_force: zero, differs: true }) }
        const { wrapper } = await open(mounting([CAMERA, UNAIMED]), { [SAVE]: puts(() => out([CAMERA, behind])) })
        expect(expanded(radar(wrapper), 'report')).toBe('false')
        await press(radar(wrapper), 'Check again')
        expect(expanded(radar(wrapper), 'report')).toBe('true')
        expect(radar(wrapper).find('[data-row="report"] [data-row-value]').text()).toBe('Other angles than saved')
      })

      it("a save's reload leaves the rows as the person left them", async () => {
        const { wrapper } = await open(mounting([CAMERA, AIMED]), {
          [SAVE]: puts(
            () => out([CAMERA, AIMED], CAMERA_HEIGHT),
            () => out([CAMERA, AIMED], { saved: true }),
          ),
        })
        await toggle(radar(wrapper), 'street')
        await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
        await pause()
        await press(wrapper, 'Save')
        expect(wrapper.find('[data-result]').text()).toContain('Saved.')
        expect(expanded(radar(wrapper), 'street')).toBe('true')
      })

      it('Cancel puts the rows back as loaded', async () => {
        const ticked = { ...AIMED, intersection: true }
        const { wrapper, router } = await open(mounting([CAMERA, ticked]), { [SAVE]: puts(() => out([CAMERA, ticked])) })
        await toggle(radar(wrapper), 'intersection')
        await toggle(radar(wrapper), 'street')
        await toggle(section(wrapper, 'picam_h265'), 'heading')
        await press(wrapper, 'Cancel')
        expect(router.currentRoute.value.path).toBe('/location')
        const back = router.push('/location/mounting')
        await vi.advanceTimersByTimeAsync(1000)
        await back
        await flushPromises()
        expect(expanded(radar(wrapper), 'intersection')).toBe('true')
        expect(expanded(radar(wrapper), 'street')).toBe('false')
        expect(expanded(section(wrapper, 'picam_h265'), 'heading')).toBe('false')
      })
    })
  })

  it('Cancel goes back to Location without saving', async () => {
    const { wrapper, api, router } = await open(mounting([CAMERA, OWN_RADAR]), {
      [SAVE]: puts(() => out([CAMERA, OWN_RADAR])),
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
    await pause()
    await press(wrapper, 'Cancel')
    expect(router.currentRoute.value.path).toBe('/location')
    expect(saves(api.sent)).toHaveLength(0)
  })
})
