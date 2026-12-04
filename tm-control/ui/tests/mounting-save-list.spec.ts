// The Mounting page's list between the question and Save: what this save writes, in plain words, from the API's
// `writes` and `would_write`, and Save on only while a save would write something.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { json } from './fake-api'
import {
  type Correction,
  type MountingOut,
  type MountingState,
  CAMERA,
  OWN_RADAR,
  SAVE,
  HEIGHT,
  HEADING,
  STAYED,
  MOVED,
  mounting,
  out,
  puts,
  open,
  pause,
  dryRuns,
  saves,
  section,
  fieldOf,
  buttonOf,
  type,
  pick,
  press,
} from './mounting-fixtures'

const NOTHING = 'Nothing to save: these are the saved values.'
const SETTINGS = "update this unit's settings."
const RADAR_NAME = 'TM_RADAR_SERIAL_PORT_00'

const HIGHER = { ...CAMERA, height_m: 3.96, view_distance_m: 14.78 }
const HIGHEST = { ...CAMERA, height_m: 4.27, view_distance_m: 15.9 }
const HEIGHT_CHANGE = { sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'height_m', counts: true }
const HEIGHT_WRITES = [{ sensor_type: 'cameras', sensor_name: 'picam_h265', fields: ['height_m', 'view_distance_m'] }]
const CORRECTED = "correct the running deployment's record for picam_h265: height 12.0 ft to 13.0 ft."

// The dry run's answer for the camera raised to `camera`'s height
function raised(camera = HIGHER): MountingOut {
  return out([camera, OWN_RADAR], { changes: [HEIGHT_CHANGE], writes: HEIGHT_WRITES, would_write: true })
}

function list(wrapper: VueWrapper) {
  return wrapper.find('[data-save-list]')
}

function bullets(wrapper: VueWrapper): string[] {
  return list(wrapper).findAll('li').map((li) => li.text())
}

function saveOff(wrapper: VueWrapper): boolean {
  return buttonOf(wrapper, 'Save').attributes('disabled') !== undefined
}

// For each line of the list, the text of its parts that are marked
function marked(wrapper: VueWrapper): string[] {
  return list(wrapper)
    .findAll('li')
    .map((li) => li.findAll('.tm-mark--on').map((mark) => mark.element.textContent).join(''))
}

function namesRow(wrapper: VueWrapper) {
  return list(wrapper).find('[data-row="names"]')
}

async function typedHeight(text = '13', answer: (body: unknown) => object | Response = () => raised()) {
  const opened = await open(mounting([CAMERA, OWN_RADAR]), { [SAVE]: puts(answer) })
  await type(section(opened.wrapper, 'picam_h265'), HEIGHT, text)
  await pause()
  return opened
}

describe('the list of what a save writes', () => {
  beforeEach(() => {
    document.body.replaceChildren()
    localStorage.clear()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  })
  afterEach(() => vi.useRealTimers())

  it('a page as loaded with nothing to write says so, and Save is off', async () => {
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR], { would_write: false }))
    expect(list(wrapper).text()).toBe(NOTHING)
    expect(list(wrapper).text()).not.toContain('Saving will')
    expect(saveOff(wrapper)).toBe(true)
    expect(wrapper.text()).not.toContain('Show the names')
    expect(dryRuns(api.sent)).toHaveLength(0) // the state said so; no dry run was needed
  })

  it('a change that would write lists it, and Save is on', async () => {
    const { wrapper } = await typedHeight()
    expect(list(wrapper).find('p').text()).toBe('Saving will')
    expect(bullets(wrapper)).toEqual([CORRECTED, SETTINGS])
    expect(saveOff(wrapper)).toBe(false)
  })

  it('typing a value back says there is nothing to save', async () => {
    let runs = 0
    const { wrapper } = await typedHeight('13', () => {
      runs += 1
      return runs === 1 ? raised() : out([CAMERA, OWN_RADAR])
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '12.0')
    await pause()
    expect(list(wrapper).text()).toBe(NOTHING)
    expect(saveOff(wrapper)).toBe(true)
  })

  it('the question has only its two choices, and the list follows the answer chosen', async () => {
    const asks = out([{ ...CAMERA, heading_deg: 62 }, OWN_RADAR], {
      changes: [{ sensor_type: 'cameras', sensor_name: 'picam_h265', field: 'heading_deg', counts: true }],
      ask: true,
      suggested: 'moved',
      writes: [{ sensor_type: 'cameras', sensor_name: 'picam_h265', fields: ['heading_deg'] }],
      would_write: true,
    })
    const { wrapper, api } = await open(mounting([CAMERA, OWN_RADAR]), { [SAVE]: puts(() => asks) })
    await type(section(wrapper, 'picam_h265'), HEADING, '62')
    await pause()
    const question = wrapper.find('[aria-labelledby="mounting-question"]')
    expect(question.text()).toBe(`Did the unit move or turn?${STAYED}${MOVED}`)
    expect(fieldOf(wrapper, MOVED).element.checked).toBe(true)
    expect(bullets(wrapper)[0]).toBe(
      'start a new deployment for picam_h265: heading 40° to 62°. Traffic already recorded keeps the old values.',
    )
    const sent = dryRuns(api.sent).length
    await pick(wrapper, STAYED)
    expect(bullets(wrapper)[0]).toBe("correct the running deployment's record for picam_h265: heading 40° to 62°.")
    expect(dryRuns(api.sent)).toHaveLength(sent)
  })

  it('the list sits between the question and Save', async () => {
    const asks = { ...raised(), ask: true, suggested: 'measured' as const }
    const { wrapper } = await typedHeight('13', () => asks)
    const question = wrapper.find('#mounting-question').element
    const shown = list(wrapper).element
    const save = buttonOf(wrapper, 'Save').element
    expect(question.compareDocumentPosition(shown) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(shown.compareDocumentPosition(save) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("a changed line is highlighted, and one that didn't change is not", async () => {
    const { wrapper } = await typedHeight('13', (body) => {
      const height = (body as { sensors: { height_m: number }[] }).sensors[0].height_m
      return raised(height > 4 ? HIGHEST : HIGHER)
    })
    expect(marked(wrapper)).toEqual([CORRECTED, SETTINGS]) // new lines, marked whole
    await vi.advanceTimersByTimeAsync(3000)
    expect(marked(wrapper)).toEqual(['', ''])
    await type(section(wrapper, 'picam_h265'), HEIGHT, '14')
    await pause()
    expect(bullets(wrapper)[0]).toBe("correct the running deployment's record for picam_h265: height 12.0 ft to 14.0 ft.")
    expect(marked(wrapper)).toEqual(['14.0 ft', '']) // only the number that changed; the settings line is as it was
  })

  it('Show the names is closed, and opens to the keys this save writes', async () => {
    const { wrapper } = await typedHeight('13', () => raised())
    const row = () => namesRow(wrapper)
    expect(row().find('button').text()).toContain('Show the names')
    expect(row().find('button').attributes('aria-expanded')).toBe('false')
    await row().find('button').trigger('click')
    await flushPromises()
    expect(row().find('[data-part]').text()).toContain(
      'Settings file: config.yml, under each sensor: height_m, view_distance_m',
    )
    expect(row().findAll('[data-part] p').length).toBeGreaterThan(1)

    await press(wrapper, 'Save') // the page loads again
    await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
    await pause()
    expect(row().find('button').attributes('aria-expanded')).toBe('false')
  })

  it("while Node-RED doesn't answer there is no list", async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR], { nodered: false }))
    expect(list(wrapper).exists()).toBe(false)
    expect(wrapper.text()).toContain("Node-RED didn't answer, so changes can't be saved now.")
    expect(saveOff(wrapper)).toBe(true)
  })

  it('a dry run that fails leaves Save off and states nothing new', async () => {
    let runs = 0
    const { wrapper } = await typedHeight('13', () => {
      runs += 1
      return runs === 1 ? raised() : json(500, { error: { code: 'internal', message: 'Something failed.', detail: null } })
    })
    expect(bullets(wrapper)).toEqual([CORRECTED, SETTINGS])
    await type(section(wrapper, 'picam_h265'), HEIGHT, '14')
    await pause()
    expect(saveOff(wrapper)).toBe(true)
    expect(list(wrapper).exists()).toBe(false) // the last answer is for another form, so no list
    expect(wrapper.text()).not.toContain('to 14.0 ft')
  })

  it('text in a field that can\'t be read hides the list, and Save is off', async () => {
    const { wrapper } = await open(mounting([CAMERA, OWN_RADAR], { would_write: false }))
    expect(list(wrapper).text()).toBe(NOTHING)
    await type(section(wrapper, 'picam_h265'), HEIGHT, '12.0x')
    await pause()
    expect(list(wrapper).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Saving will')
    expect(wrapper.text()).not.toContain(NOTHING)
    expect(saveOff(wrapper)).toBe(true)
  })

  it('the list stays as it was while a dry run waits, and follows the new answer', async () => {
    const { wrapper } = await typedHeight('13', (body) => {
      const height = (body as { sensors: { height_m: number }[] }).sensors[0].height_m
      return raised(height > 4 ? HIGHEST : HIGHER)
    })
    await type(section(wrapper, 'picam_h265'), HEIGHT, '14') // the pause hasn't passed: no new answer yet
    expect(bullets(wrapper)).toEqual([CORRECTED, SETTINGS])
    expect(saveOff(wrapper)).toBe(true)
    await pause()
    expect(bullets(wrapper)[0]).toBe("correct the running deployment's record for picam_h265: height 12.0 ft to 14.0 ft.")
    expect(saveOff(wrapper)).toBe(false)
  })

  it('an answer from an older API, with no writes or would_write, leaves the page working', async () => {
    const state: Partial<MountingState> = mounting([CAMERA, OWN_RADAR])
    delete state.writes
    delete state.would_write
    const answer: Partial<MountingOut> = out([HIGHER, OWN_RADAR], { changes: [HEIGHT_CHANGE] })
    delete answer.writes
    delete answer.would_write
    const { wrapper } = await open(state as MountingState, { [SAVE]: puts(() => answer) })
    expect(saveOff(wrapper)).toBe(true)
    await type(section(wrapper, 'picam_h265'), HEIGHT, '13')
    await pause()
    expect(saveOff(wrapper)).toBe(false)
    expect(bullets(wrapper)).toEqual([SETTINGS])
  })

  it("a form as loaded whose settings differ from the control app's copy can be saved, and says only that", async () => {
    const state = mounting([CAMERA, OWN_RADAR], { writes: HEIGHT_WRITES, would_write: true })
    const { wrapper } = await open(state)
    expect(bullets(wrapper)).toEqual([SETTINGS])
    expect(saveOff(wrapper)).toBe(false)
  })

  it('a form as loaded whose radar is not set to its correction can be saved', async () => {
    const correction: Correction = {
      cosine_inbound_deg: 18.9,
      cosine_outbound_deg: 18.6,
      file_inbound_deg: 0,
      file_outbound_deg: 0,
      inbound_change_percent: 5.7,
      outbound_change_percent: 5.5,
      would_change: true,
      in_force: null,
      differs: null,
      range_assumed: false,
    }
    const radar = { ...OWN_RADAR, road_angle_deg: 20, correction }
    const state = mounting([CAMERA, radar], {
      writes: [{ sensor_type: 'radars', sensor_name: RADAR_NAME, fields: ['cosine_inbound_deg', 'cosine_outbound_deg'] }],
      would_write: true,
    })
    const { wrapper, api } = await open(state, { [SAVE]: puts(() => out([CAMERA, radar], { saved: true })) })
    expect(bullets(wrapper)[0]).toBe(
      `send ${RADAR_NAME} 18.9° inbound and 18.6° outbound. The radar isn't set to the correction these values ` +
        'give. Inbound speeds rise 5.7% and outbound speeds 5.5%, from now on.',
    )
    expect(saveOff(wrapper)).toBe(false)
    await press(wrapper, 'Save')
    expect(saves(api.sent)).toHaveLength(1)
    expect(dryRuns(api.sent)).toHaveLength(0)
  })
})
