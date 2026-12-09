// One radar's form in the Device page's "Radar settings": the speed unit, the slowest speed, the signal threshold,
// the extra commands, and Save (PUT /radars/{name}/settings) with what the radar answered. Commands here are made up.
import { flushPromises, type VueWrapper } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import type { components } from '../src/api/schema'
import RadarSettings_ from '../src/modules/device/RadarSettings.vue'
import RadarSettingsForm from '../src/modules/device/RadarSettingsForm.vue'
import { RADAR_OFF, RADAR_ON, RADAR_SETTINGS, apiError, fakeApi, json } from './fake-api'
import { button, click, field, mountAlone, typeInto } from './mount'

type RadarSettings = components['schemas']['RadarSettings']
type RadarLimits = components['schemas']['RadarLimits']

const PATH = '/api/v1/radars/TM_RADAR_SERIAL_PORT_00/settings'
const SPEED = 'Slowest speed reported'
const THRESHOLD = 'Signal threshold'
const OFF = 'This radar is off. Its settings are saved, and sent when it is turned on.'
const WARNING =
  'A command can change the kind of report the radar sends. The Traffic Monitor may then record no speeds, or ' +
  'wrong ones.'
const REMOVED =
  "Removing a command stops sending it. It doesn't undo it: the radar keeps a setting until another command changes it."
const CHANGED = 'The settings changed since this page loaded. They have been loaded again.'

function mountForm(radar: RadarSettings = RADAR_ON, limits: RadarLimits = RADAR_SETTINGS.limits) {
  return mountAlone(RadarSettingsForm, { radar, units: RADAR_SETTINGS.units, limits })
}

// The messages line under a field: its hint, or the sentences put under it
function messages(wrapper: VueWrapper, label: string): string {
  return field(wrapper, label).element.closest('.v-input')?.querySelector('.v-messages')?.textContent?.trim() ?? ''
}

async function type(wrapper: VueWrapper, label: string, text: string) {
  await typeInto(field(wrapper, label).element, text)
}

// Open the unit's drop-down and choose the unit that reads `label`
async function chooseUnit(wrapper: VueWrapper, label: string) {
  field(wrapper, 'Speed unit').element.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
  await flushPromises()
  const items = [...document.querySelectorAll<HTMLElement>('.v-overlay-container .v-list-item')]
  const item = items.find((node) => node.querySelector('.v-list-item-title')?.textContent?.trim() === label)
  expect(item, `a unit reading "${label}"`).toBeTruthy()
  item!.click()
  await flushPromises()
}

function saveButton(wrapper: VueWrapper) {
  return button(wrapper, 'Save')
}

function removeButton(wrapper: VueWrapper, row: number) {
  return wrapper.find(`button[aria-label="Remove command ${row}"]`)
}

// The answer of a save: the radar as the API gives it back
function saved(confirmed: boolean | null, radar: RadarSettings = { ...RADAR_ON, version: 'v-00-2', speed_min: 12 }) {
  return json(200, { radar, saved: true, confirmed })
}

function refused(errors: { field: string; index: number | null; reason: string }[]) {
  return json(422, { error: { code: 'validation', message: 'The settings were refused.', detail: { errors } } })
}

// The radar on, answering with values other than the file's
function differing(reported: Partial<NonNullable<RadarSettings['reported']>>): RadarSettings {
  return { ...RADAR_ON, reported: { ...RADAR_ON.reported!, ...reported }, differs: true }
}

describe('a radar settings form', () => {
  beforeEach(() => document.body.replaceChildren())

  describe('as loaded', () => {
    it("names the radar and says what it last answered", () => {
      const wrapper = mountForm()
      expect(wrapper.find('h3').text()).toBe('TM_RADAR_SERIAL_PORT_00')
      expect(wrapper.text()).toContain('OPS243-A, firmware 1.2.1.')
      expect(wrapper.text()).not.toContain('No answer from the radar yet.')
    })

    it('names only the part, or only the firmware, when the answer carries one', () => {
      const part = mountForm({ ...RADAR_ON, reported: { ...RADAR_ON.reported!, firmware_version: null } })
      expect(part.text()).toContain('OPS243-A.')
      expect(part.text()).not.toContain('firmware')
      const firmware = mountForm({ ...RADAR_ON, reported: { ...RADAR_ON.reported!, part_number: null } })
      expect(firmware.text()).toContain('Firmware 1.2.1.')
    })

    it('says when the radar has not answered', () => {
      const wrapper = mountForm({ ...RADAR_ON, reported: null, differs: null })
      expect(wrapper.text()).toContain('No answer from the radar yet.')
    })

    it('shows the saved unit, empty boxes with their hints, and the unit after the slowest speed', () => {
      const wrapper = mountForm()
      expect(wrapper.find('.v-select .v-select__selection').text()).toBe('mph')
      expect(field(wrapper, SPEED).element.value).toBe('')
      expect(field(wrapper, THRESHOLD).element.value).toBe('')
      expect(messages(wrapper, SPEED)).toBe('Blank uses 5 mph.')
      expect(messages(wrapper, THRESHOLD)).toBe('Blank uses 20.')
      const suffix = field(wrapper, SPEED).element.closest('.v-input')?.querySelector('.v-text-field__suffix')
      expect(suffix?.textContent?.trim()).toBe('mph')
    })

    it('fills the boxes and the list from the settings file', () => {
      const wrapper = mountForm({ ...RADAR_ON, speed_min: 12.5, magnitude_min: 300, extra_commands: ['R<60', 'BZ'] })
      expect(field(wrapper, SPEED).element.value).toBe('12.5')
      expect(field(wrapper, THRESHOLD).element.value).toBe('300')
      expect(field(wrapper, 'Command 1').element.value).toBe('R<60')
      expect(field(wrapper, 'Command 2').element.value).toBe('BZ')
    })

    it('reads a unit the radar was set to', () => {
      const wrapper = mountForm({ ...RADAR_ON, speed_unit: 'kmph' })
      expect(wrapper.find('.v-select .v-select__selection').text()).toBe('km/h')
      expect(messages(wrapper, SPEED)).toBe('Blank uses 8 km/h.')
    })

    it('says the words above Save and under the list heading', () => {
      const wrapper = mountForm()
      expect(wrapper.text()).toContain(
        'Saving sends these to the radar now and each time it is set up. It starts no new deployment; the setup ' +
          'history notes what changed.',
      )
      expect(wrapper.text()).toContain(
        "Sent after the Traffic Monitor's own, top to bottom, each time the radar is set up.",
      )
    })

    it('has Save off for a form as loaded', () => {
      const wrapper = mountForm({ ...RADAR_ON, speed_min: 12, extra_commands: ['R<60'] })
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()
    })
  })

  describe('the unit', () => {
    it('changes the hint and the suffix to the chosen unit', async () => {
      const wrapper = mountForm()
      await chooseUnit(wrapper, 'km/h')
      expect(messages(wrapper, SPEED)).toBe('Blank uses 8 km/h.')
      const suffix = field(wrapper, SPEED).element.closest('.v-input')?.querySelector('.v-text-field__suffix')
      expect(suffix?.textContent?.trim()).toBe('km/h')
      await chooseUnit(wrapper, 'm/s')
      expect(messages(wrapper, SPEED)).toBe('Blank uses 2.2 m/s.')
    })

    it('says a typed number is now read in the new unit, only while the box holds a number', async () => {
      const wrapper = mountForm()
      await chooseUnit(wrapper, 'km/h')
      expect(wrapper.text()).not.toContain('This number is now read')
      await type(wrapper, SPEED, '10')
      expect(wrapper.text()).toContain('This number is now read in km/h. Check it.')
      await type(wrapper, SPEED, '')
      expect(wrapper.text()).not.toContain('This number is now read')
    })

    it('does not say so while the unit is the saved one', async () => {
      const wrapper = mountForm()
      await type(wrapper, SPEED, '10')
      expect(wrapper.text()).not.toContain('This number is now read')
    })
  })

  describe('the extra commands', () => {
    it('Add a command adds an empty row, and is off at the most rows', async () => {
      fakeApi({})
      const limits = { ...RADAR_SETTINGS.limits, commands_max: 2 }
      const wrapper = mountForm({ ...RADAR_ON, extra_commands: ['R<60'] }, limits)
      await click(wrapper, 'Add a command')
      expect(field(wrapper, 'Command 2').element.value).toBe('')
      expect(button(wrapper, 'Add a command').attributes('disabled')).toBeDefined()
    })

    it('Remove takes its row away and says removing undoes nothing', async () => {
      const wrapper = mountForm({ ...RADAR_ON, extra_commands: ['R<60', 'BZ'] })
      expect(wrapper.text()).not.toContain(REMOVED)
      await removeButton(wrapper, 1).trigger('click')
      expect(field(wrapper, 'Command 1').element.value).toBe('BZ')
      expect(wrapper.findAll('label').some((l) => l.text().trim() === 'Command 2')).toBe(false)
      expect(wrapper.text()).toContain(REMOVED)
    })

    it('says removing undoes nothing when a loaded command is changed, not when a row is added', async () => {
      const wrapper = mountForm({ ...RADAR_ON, extra_commands: ['R<60'] })
      await click(wrapper, 'Add a command')
      expect(wrapper.text()).not.toContain(REMOVED)
      await type(wrapper, 'Command 1', 'R<70')
      expect(wrapper.text()).toContain(REMOVED)
    })

    it('shows the warning only while the list has a row', async () => {
      const wrapper = mountForm()
      expect(wrapper.text()).not.toContain(WARNING)
      await click(wrapper, 'Add a command')
      expect(wrapper.text()).toContain(WARNING)
      await removeButton(wrapper, 1).trigger('click')
      expect(wrapper.text()).not.toContain(WARNING)
    })

    it('says removing undoes nothing when one of two same loaded commands is removed', async () => {
      const wrapper = mountForm({ ...RADAR_ON, extra_commands: ['BZ', 'BZ'] })
      await removeButton(wrapper, 2).trigger('click')
      expect(field(wrapper, 'Command 1').element.value).toBe('BZ')
      expect(wrapper.text()).toContain(REMOVED)
    })

    it('says when the list in the file cannot be read, and starts with no rows', () => {
      const wrapper = mountForm({ ...RADAR_ON, commands_readable: false, extra_commands: [] })
      expect(wrapper.text()).toContain(
        "The extra commands in the settings file can't be read. Saving replaces them with the list here.",
      )
      expect(wrapper.findAll('label').some((l) => l.text().trim() === 'Command 1')).toBe(false)
      // Saving is how the list is put right, so Save is on as loaded
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
    })
  })

  describe('notes', () => {
    // A note is a tonal alert with no type, as the Mounting page's are: no colour of a warning or an error
    function isNote(wrapper: VueWrapper, text: string) {
      const alert = wrapper.findAll('.v-alert').find((a) => a.text().includes(text))
      expect(alert, text).toBeTruthy()
      const classes = [...alert!.element.classList]
      expect(classes, text).toContain('v-alert--variant-tonal')
      expect(classes.filter((c) => /^(text|bg)-(warning|error|info|success)$/.test(c)), text).toEqual([])
    }

    it('shows the unreadable list, the command warning, and what the radar reports as notes', async () => {
      const unreadable = mountForm({ ...RADAR_ON, commands_readable: false, extra_commands: [] })
      isNote(unreadable, "The extra commands in the settings file can't be read.")
      const wrapper = mountForm({ ...differing({ speed_min: 7 }), extra_commands: ['BZ'] })
      isNote(wrapper, 'A command can change the kind of report the radar sends.')
      isNote(wrapper, 'The radar reports 7 mph and 20, not the values saved.')
    })
  })

  describe('Save', () => {
    it('is on after any change, and off again when the change is undone', async () => {
      const wrapper = mountForm({ ...RADAR_ON, extra_commands: ['R<60'] })
      await type(wrapper, SPEED, '5')
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
      await type(wrapper, SPEED, '')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()

      await type(wrapper, THRESHOLD, '30')
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
      await type(wrapper, THRESHOLD, ' ')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()

      await chooseUnit(wrapper, 'ft/s')
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
      await chooseUnit(wrapper, 'mph')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()

      await type(wrapper, 'Command 1', 'R<61')
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
      await type(wrapper, 'Command 1', 'R<60')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()

      await click(wrapper, 'Add a command')
      expect(saveButton(wrapper).attributes('disabled')).toBeUndefined()
    })

    it('sends every key, numbers as numbers and blank boxes as null, and the version it loaded', async () => {
      const api = fakeApi({ [`PUT ${PATH}`]: saved(true) })
      const wrapper = mountForm()
      await chooseUnit(wrapper, 'km/h')
      await type(wrapper, SPEED, '12,5')
      await click(wrapper, 'Add a command')
      await type(wrapper, 'Command 1', ' R<60 ')
      await click(wrapper, 'Save')
      expect(api.sent).toEqual([
        {
          method: 'PUT',
          path: PATH,
          body: {
            speed_unit: 'kmph',
            speed_min: 12.5,
            magnitude_min: null,
            extra_commands: [' R<60 '],
            version: 'v-00-1',
          },
        },
      ])
    })

    it('says it is waiting for the radar while the request is out, then that the radar confirmed', async () => {
      let answer!: (response: Response) => void
      fakeApi({ [`PUT ${PATH}`]: () => new Promise<Response>((resolve) => (answer = resolve)) })
      const wrapper = mountForm()
      await type(wrapper, THRESHOLD, '30')
      await click(wrapper, 'Save')
      expect(wrapper.text()).toContain('Waiting for the radar to confirm…')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()

      const radar = { ...RADAR_ON, version: 'v-00-2', magnitude_min: 30 }
      answer(saved(true, radar))
      await flushPromises()
      expect(wrapper.text()).not.toContain('Waiting for the radar to confirm…')
      expect(wrapper.find('[data-result]').text()).toBe('Saved. The radar confirmed.')
      expect(wrapper.emitted('saved')).toEqual([[radar]])
    })

    it("says the radar hasn't confirmed, with Check again, which asks for a reload", async () => {
      fakeApi({ [`PUT ${PATH}`]: saved(false) })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      expect(wrapper.find('[data-result]').text()).toContain("Saved. The radar hasn't confirmed yet.")
      await click(wrapper, 'Check again')
      expect(wrapper.emitted('reload')).toHaveLength(1)
    })

    it('says only Saved. for a radar that is off', async () => {
      fakeApi({ 'PUT /api/v1/radars/TM_RADAR_SERIAL_PORT_01/settings': saved(null, RADAR_OFF) })
      const wrapper = mountForm(RADAR_OFF)
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      expect(wrapper.find('[data-result]').text()).toBe('Saved.')
      expect(wrapper.findAll('button').some((b) => b.text().trim() === 'Check again')).toBe(false)
    })

    it('reads the new settings from the answer, keeps the result line, and drops it at the next edit', async () => {
      fakeApi({ [`PUT ${PATH}`]: saved(true) })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      await wrapper.setProps({ radar: wrapper.emitted<[RadarSettings]>('saved')![0][0] })
      expect(field(wrapper, SPEED).element.value).toBe('12')
      expect(saveButton(wrapper).attributes('disabled')).toBeDefined()
      expect(wrapper.find('[data-result]').text()).toBe('Saved. The radar confirmed.')
      await type(wrapper, THRESHOLD, '40')
      expect(wrapper.find('[data-result]').exists()).toBe(false)
    })

    it('sends nothing and says the range under a box that does not hold a number', async () => {
      const api = fakeApi({})
      const wrapper = mountForm()
      await type(wrapper, SPEED, 'fast')
      await type(wrapper, THRESHOLD, '2 0')
      await click(wrapper, 'Save')
      expect(api.sent).toEqual([])
      expect(messages(wrapper, SPEED)).toContain('A number from 0 to 10000.')
      expect(messages(wrapper, THRESHOLD)).toContain('A whole number from 0 to 65535.')
    })

    it('sends nothing for a number too large to hold, which would otherwise be sent as blank', async () => {
      const api = fakeApi({})
      const wrapper = mountForm()
      await type(wrapper, SPEED, '9'.repeat(400))
      await click(wrapper, 'Save')
      expect(api.sent).toEqual([])
      expect(messages(wrapper, SPEED)).toContain('A number from 0 to 10000.')
    })

    it("puts each refusal under its own box or row, and keeps what was typed", async () => {
      fakeApi({
        [`PUT ${PATH}`]: refused([
          { field: 'speed_unit', index: null, reason: 'not_a_unit' },
          { field: 'speed_min', index: null, reason: 'speed_min_range' },
          { field: 'magnitude_min', index: null, reason: 'magnitude_min_range' },
          { field: 'extra_commands', index: 1, reason: 'cosine' },
          { field: 'extra_commands', index: 2, reason: 'speed_min' },
          { field: 'extra_commands', index: null, reason: 'too_many' },
        ]),
      })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '20000')
      await type(wrapper, THRESHOLD, '2.5')
      for (const [index, text] of ['BZ', '^/+10', 'R>3'].entries()) {
        await click(wrapper, 'Add a command')
        await type(wrapper, `Command ${index + 1}`, text)
      }
      await click(wrapper, 'Save')

      expect(messages(wrapper, 'Speed unit')).toBe('Choose one of the listed units.')
      expect(messages(wrapper, SPEED)).toContain('A number from 0 to 10000.')
      expect(messages(wrapper, THRESHOLD)).toContain('A whole number from 0 to 65535.')
      expect(messages(wrapper, 'Command 1')).toBe('')
      expect(messages(wrapper, 'Command 2')).toBe(
        'This sets the speed correction. Change the angle on the Mounting page.',
      )
      expect(messages(wrapper, 'Command 3')).toBe('This sets the slowest speed. Use the box above.')
      expect(wrapper.find('[data-list-refusal]').text()).toBe('20 commands at most.')

      expect(field(wrapper, SPEED).element.value).toBe('20000')
      expect(field(wrapper, 'Command 2').element.value).toBe('^/+10')
      expect(wrapper.emitted('saved')).toBeUndefined()
      expect(wrapper.emitted('reload')).toBeUndefined()

      await type(wrapper, 'Command 1', 'BZ ')
      expect(messages(wrapper, 'Command 2')).toBe('')
      expect(wrapper.find('[data-list-refusal]').exists()).toBe(false)
    })

    it('says the settings changed on a 409, and asks for a reload', async () => {
      fakeApi({ [`PUT ${PATH}`]: apiError(409, 'config_changed', 'The settings file changed.') })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      expect(wrapper.text()).toContain(CHANGED)
      expect(wrapper.emitted('reload')).toHaveLength(1)
      expect(wrapper.emitted('saved')).toBeUndefined()
      // The section loads the radar again; the sentence stays until the next edit
      await wrapper.setProps({ radar: { ...RADAR_ON, version: 'v-00-3' } })
      expect(wrapper.text()).toContain(CHANGED)
    })

    it('shows the general failure sentence for a 422 whose errors cannot be read, without throwing', async () => {
      fakeApi({
        [`PUT ${PATH}`]: json(422, {
          error: {
            code: 'validation',
            message: 'The settings were refused.',
            detail: { errors: [null, 5, { field: 3 }] },
          },
        }),
      })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      expect(wrapper.find('.v-alert').text()).toContain('The settings were refused.')
      expect(wrapper.emitted('saved')).toBeUndefined()
    })

    it("shows the API's own message for any other refusal, without a reload", async () => {
      fakeApi({ [`PUT ${PATH}`]: apiError(500, 'error', 'The device answered with an error (HTTP 500).') })
      const wrapper = mountForm()
      await type(wrapper, SPEED, '12')
      await click(wrapper, 'Save')
      expect(wrapper.find('.v-alert').text()).toContain('The device answered with an error (HTTP 500).')
      expect(wrapper.emitted('reload')).toBeUndefined()
    })
  })

  describe('what the radar reports', () => {
    it('says the radar reports other values, with Check again, which asks for a reload', async () => {
      const wrapper = mountForm(differing({ speed_min: 7 }))
      expect(wrapper.text()).toContain('The radar reports 7 mph and 20, not the values saved.')
      await click(wrapper, 'Check again')
      expect(wrapper.emitted('reload')).toHaveLength(1)
    })

    it("names the reported unit by its label, and leaves out what the answer doesn't carry", () => {
      expect(mountForm(differing({ speed_unit: 'kmph', speed_min: 8, magnitude_min: null })).text()).toContain(
        'The radar reports 8 km/h, not the values saved.',
      )
      expect(mountForm(differing({ speed_unit: null, speed_min: null, magnitude_min: 40 })).text()).toContain(
        'The radar reports 40, not the values saved.',
      )
      expect(mountForm(differing({ speed_unit: 'knots', speed_min: 7 })).text()).toContain(
        'The radar reports 7 knots and 20, not the values saved.',
      )
      // The unit is a fact the answer carries, so it is named even with no slowest speed
      expect(mountForm(differing({ speed_unit: 'mph', speed_min: null })).text()).toContain(
        'The radar reports mph and 20, not the values saved.',
      )
    })

    it('says nothing of the kind when the radar agrees', () => {
      expect(mountForm().text()).not.toContain('not the values saved')
    })

    it('says a radar is off, and never that it reports other values', () => {
      const wrapper = mountForm({ ...RADAR_OFF, reported: RADAR_ON.reported, differs: true })
      expect(wrapper.text()).toContain(OFF)
      expect(wrapper.text()).toContain('OPS243-A, firmware 1.2.1.')
      expect(wrapper.text()).not.toContain('not the values saved')
      expect(mountForm().text()).not.toContain(OFF)
    })
  })

  describe('help and press targets', () => {
    const HELP: [string, string][] = [
      [
        'Speed unit',
        'The unit the radar reports speeds in. The Traffic Monitor sets mph unless you change it. Speeds recorded ' +
          'from then on are in the new unit; earlier records keep theirs.',
      ],
      [SPEED, 'The radar reports nothing slower than this. 0 turns the limit off.'],
      [
        THRESHOLD,
        'The radar reports nothing weaker than this. 0 turns the limit off. The maker calls it magnitude.',
      ],
      [
        'Extra commands',
        "Type each command as the maker's API note writes it, with no line ending. The device adds the ending a " +
          "command needs. A command is kept as typed in the device's settings file and in its backups, so think " +
          'twice before putting a password in one.',
      ],
    ]

    it('opens each help paragraph from its button', async () => {
      const wrapper = mountForm()
      for (const [label, text] of HELP) {
        const help = wrapper.find(`button[aria-label="Help: ${label}"]`)
        const paragraph = wrapper.find(`#${help.attributes('aria-controls')}`)
        expect(paragraph.isVisible(), label).toBe(false)
        await help.trigger('click')
        expect(paragraph.isVisible(), label).toBe(true)
        expect(paragraph.text().replace(/\s+/g, ' ')).toBe(text)
      }
    })

    it("names each help paragraph by the radar, so two forms on a page don't share one", () => {
      const one = mountForm()
      const other = mountForm(RADAR_OFF)
      const ids = (wrapper: VueWrapper) =>
        wrapper.findAll('button[aria-controls]').map((b) => b.attributes('aria-controls'))
      expect(ids(one).filter((id) => ids(other).includes(id))).toEqual([])
    })

    it('makes every button at least 44 px', async () => {
      fakeApi({ [`PUT ${PATH}`]: saved(false) })
      const wrapper = mountForm(differing({ speed_min: 7 }))
      await click(wrapper, 'Add a command')
      await type(wrapper, 'Command 1', 'BZ')
      await click(wrapper, 'Save')
      const buttons = wrapper.findAll('button')
      const texts = buttons.map((b) => b.text().trim() || b.attributes('aria-label'))
      for (const name of ['Save', 'Add a command', 'Remove', 'Check again']) expect(texts).toContain(name)
      for (const b of buttons) expect(b.attributes('style'), b.text()).toContain('44px')
    })
  })
})

// The section that holds one form per radar: what it does with a form's `saved` and `reload`
describe('the radar settings section', () => {
  beforeEach(() => document.body.replaceChildren())

  const LIST = 'GET /api/v1/radars/settings'

  async function openSection(answer: () => Response) {
    const api = fakeApi({ [LIST]: answer, [`PUT ${PATH}`]: saved(true) })
    const wrapper = mountAlone(RadarSettings_, {})
    await click(wrapper, 'Radar settings')
    const gets = () => api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/radars/settings').length
    return { wrapper, gets }
  }

  it("loads the section again when a form asks for it", async () => {
    let loads = 0
    const { wrapper, gets } = await openSection(() => {
      loads += 1
      // the second answer has the radar answering as saved, so "Check again" goes away
      return json(200, { ...RADAR_SETTINGS, radars: [loads === 1 ? differing({ speed_min: 7 }) : RADAR_ON] })
    })
    expect(gets()).toBe(1)
    expect(wrapper.text()).toContain('The radar reports 7 mph and 20, not the values saved.')
    await click(wrapper, 'Check again')
    expect(gets()).toBe(2)
    expect(wrapper.text()).not.toContain('not the values saved')
    expect(wrapper.text()).not.toContain('Check again')
  })

  it("drops the unconfirmed line when Check again loads the radar and it now agrees", async () => {
    let loads = 0
    fakeApi({
      [LIST]: () => {
        loads += 1
        return json(200, { ...RADAR_SETTINGS, radars: [RADAR_ON] })
      },
      [`PUT ${PATH}`]: saved(false),
    })
    const wrapper = mountAlone(RadarSettings_, {})
    await click(wrapper, 'Radar settings')
    await type(wrapper, SPEED, '13')
    await click(wrapper, 'Save')
    expect(wrapper.find('[data-result]').text()).toContain("Saved. The radar hasn't confirmed yet.")
    expect(loads).toBe(1)
    await click(wrapper, 'Check again')
    expect(loads).toBe(2)
    expect(wrapper.find('[data-result]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain("hasn't confirmed")
  })

  it("drops the unconfirmed line when the note's Check again loads the radar and it now agrees", async () => {
    let loads = 0
    fakeApi({
      [LIST]: () => {
        loads += 1
        return json(200, { ...RADAR_SETTINGS, radars: [RADAR_ON] })
      },
      [`PUT ${PATH}`]: saved(false, { ...differing({ speed_min: 5 }), version: 'v-00-2', speed_min: 13 }),
    })
    const wrapper = mountAlone(RadarSettings_, {})
    await click(wrapper, 'Radar settings')
    await type(wrapper, SPEED, '13')
    await click(wrapper, 'Save')
    expect(wrapper.find('[data-result]').text()).toContain("Saved. The radar hasn't confirmed yet.")
    const note = wrapper.findAll('.v-alert').find((alert) => alert.text().includes('not the values saved'))
    expect(note).toBeDefined()
    await note!.findAll('button').find((button) => button.text() === 'Check again')!.trigger('click')
    await flushPromises()
    expect(loads).toBe(2)
    expect(wrapper.find('[data-result]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain("hasn't confirmed")
  })

  it('puts the answer of a save in place of that radar, with no second request', async () => {
    const { wrapper, gets } = await openSection(() => json(200, { ...RADAR_SETTINGS, radars: [RADAR_ON] }))
    await type(wrapper, SPEED, '13') // the answer says 12, which is what the form must then show
    await click(wrapper, 'Save')
    expect(gets()).toBe(1)
    expect(wrapper.text()).toContain('Saved. The radar confirmed.')
    expect(field(wrapper, SPEED).element.value).toBe('12')
    expect(wrapper.findAll('h3').map((h) => h.text().trim())).toEqual([RADAR_ON.name])
  })
})
