// The home page's setup steps, worked out from the report: which rows, their words and links, the count, and whether
// the list shows.
import { describe, expect, it } from 'vitest'
import { stepRows, stepsDone, stepsOpen, showSteps } from '../src/modules/home/steps'
import { report, stepsReport } from './fake-api'

const IDS = [
  'time.plausible',
  'config.deployment',
  'config.mounting',
  'config.detection',
  'config.zones',
  'apps.first_count',
  'network.wifi',
  'config.sharing',
]

describe('the setup step rows', () => {
  it("draws the eight rows in the report's order", () => {
    const rows = stepRows(stepsReport())
    expect(rows.map((row) => row.id)).toEqual(IDS)
    expect(rows.map((row) => row.title)).toEqual([
      'Clock',
      'Location',
      'Mounting',
      'Detection',
      'Zones',
      'First count',
      'Wi-Fi (optional)',
      'Sharing (optional)',
    ])
    expect(rows.map((row) => row.optional)).toEqual([false, false, false, false, false, false, true, true])
  })

  it('takes a row\'s status and words from its check', () => {
    const rows = stepRows(stepsReport({ 'config.mounting': 'todo' }, { 'config.mounting': { detail: 'Not set yet.' } }))
    expect(rows[2]).toMatchObject({ status: 'todo', detail: 'Not set yet.' })
    expect(rows[0].status).toBe('ok')
  })

  it('counts only the rows that count', () => {
    const rows = stepRows(
      stepsReport({
        'time.plausible': 'ok',
        'config.deployment': 'todo',
        'config.mounting': 'todo',
        'config.detection': 'todo',
        'config.zones': 'todo',
        'apps.first_count': 'todo',
        'network.wifi': 'ok',
        'config.sharing': 'ok',
      }),
    )
    expect(stepsDone(rows)).toEqual({ done: 1, of: 6 })
    expect(stepsDone(stepRows(stepsReport()))).toEqual({ done: 6, of: 6 })
  })

  it('gives a counted row its fix link, and none without one', () => {
    const rows = stepRows(stepsReport({ 'config.deployment': 'todo', 'apps.first_count': 'todo' }))
    expect(rows[1].link).toEqual({ to: '/location', text: 'Open the Location page', external: false })
    expect(rows[5].detail).toBe('Waiting for detection.')
    expect(rows[5].link).toBeNull()
  })

  it('gives a counted row no link when its fix is not a link', () => {
    const fix = { kind: 'hint' as const, text: 'Wait a minute.', external: false }
    const rows = stepRows(stepsReport({ 'config.zones': 'todo' }, { 'config.zones': { fix } }))
    expect(rows[4].link).toBeNull()
  })

  it('gives an optional row its page', () => {
    const rows = stepRows(stepsReport({ 'network.wifi': 'todo', 'config.sharing': 'todo' }))
    expect(rows[6].link).toEqual({ to: '/network', text: 'Open the Network page', external: false })
    expect(rows[7].link).toEqual({ to: '/sharing', text: 'Open the Sharing page', external: false })
  })

  it('gives an optional row no link when its check has no page', () => {
    const rows = stepRows(stepsReport({}, { 'network.wifi': { page: null } }))
    expect(rows[6].link).toBeNull()
  })

  it("reads a step whose check is missing as couldn't be checked", () => {
    const full = stepsReport()
    const missing = { ...full, groups: [{ ...full.groups[0], checks: full.groups[0].checks.filter((c) => c.id !== 'config.zones') }] }
    const rows = stepRows(missing)
    expect(rows[4]).toEqual({
      id: 'config.zones',
      title: 'Zones',
      optional: false,
      status: 'missing',
      detail: "Couldn't be checked.",
      link: null,
    })
    expect(stepsDone(rows)).toEqual({ done: 5, of: 6 })
  })

  it('draws a step it has never heard of', () => {
    const full = stepsReport()
    const future = {
      ...full,
      steps: [...full.steps, { check: 'config.future', title: 'Future', optional: false }],
      groups: [
        { ...full.groups[0], checks: [...full.groups[0].checks, { id: 'config.future', title: 'Future', status: 'todo' as const, detail: 'Not yet.' }] },
      ],
    }
    const rows = stepRows(future)
    expect(rows).toHaveLength(9)
    expect(rows[8]).toMatchObject({ id: 'config.future', title: 'Future', status: 'todo', detail: 'Not yet.', link: null })
    expect(stepsDone(rows)).toEqual({ done: 6, of: 7 })
  })

  it('has no rows for a report with no steps', () => {
    expect(stepRows(report([]))).toEqual([])
    const old = { ...report([]) } as Partial<ReturnType<typeof report>>
    delete old.steps
    expect(stepRows(old as ReturnType<typeof report>)).toEqual([])
    expect(stepRows(null)).toEqual([])
  })
})

describe('whether the list shows', () => {
  const allOk = stepsReport()
  const notSaid = (() => {
    const old = { ...stepsReport({ 'config.zones': 'todo' }) } as Partial<ReturnType<typeof stepsReport>>
    delete old.steps_open
    return old as ReturnType<typeof stepsReport>
  })()

  it.each([
    ['an administrator, a step to do', stepsReport({ 'config.zones': 'todo' }), true, true],
    ['an administrator, a step unknown at a place never finished', stepsReport({ 'time.plausible': 'unknown' }), true, true],
    ['an administrator, steps unknown at a finished place', stepsReport({ 'config.detection': 'unknown', 'config.zones': 'unknown', 'apps.first_count': 'unknown' }, {}, { steps_open: false }), true, false],
    ['an administrator, a step in error at a finished place', stepsReport({ 'config.detection': 'error' }, {}, { steps_open: false }), true, false],
    ['an administrator, all six ok', allOk, true, false],
    ['an administrator, hidden', stepsReport({ 'config.zones': 'todo' }, {}, { steps_hidden: true }), true, false],
    ['a viewer', stepsReport({ 'config.zones': 'todo' }), false, false],
    ['no report', null, true, false],
    ['a report with no steps', report([]), true, false],
    ["a report that doesn't say", notSaid, true, false],
  ])('%s', (_name, input, admin, shown) => {
    expect(showSteps(input, admin)).toBe(shown)
  })

  it('says whether the list has work whoever asks and whether or not it is hidden', () => {
    expect(stepsOpen(stepsReport({ 'config.zones': 'todo' }, {}, { steps_hidden: true }))).toBe(true)
    expect(stepsOpen(stepsReport({ 'config.detection': 'unknown' }, {}, { steps_open: false }))).toBe(false)
    expect(stepsOpen(allOk)).toBe(false)
    expect(stepsOpen(notSaid)).toBe(false)
    expect(stepsOpen(null)).toBe(false)
  })
})
