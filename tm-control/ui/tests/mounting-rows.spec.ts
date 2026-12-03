// Which of the Mounting page's folding rows are open, and the words each row's title shows (rows.ts).
import { describe, expect, it } from 'vitest'
import type { AimForm, NumberField, ReadBack } from '../src/modules/location/radarAim'
import {
  cosineTitle,
  mountWanted,
  opened,
  reportTitle,
  ROW_OF_FIELD,
  streetTitle,
  wanted,
  type RowsOpen,
} from '../src/modules/location/rows'

function number(value: number | null): NumberField {
  const text = value === null ? '' : String(value)
  return { value, text, bad: false, put: { text, value } }
}

// A form with nothing entered; each test sets the fields it needs
function form(over: Partial<AimForm> = {}): AimForm {
  return {
    road: number(null),
    laneDistance: number(null),
    laneWidth: number(null),
    lanesInbound: null,
    lanesOutbound: null,
    turnLane: null,
    inboundSide: null,
    intersection: null,
    typed: false,
    inbound: number(null),
    outbound: number(null),
    street: false,
    ...over,
  }
}

const closed: RowsOpen = { heading: false, street: false, intersection: false, cosine: false, report: false }

function readBack(kind: ReadBack['kind']): ReadBack {
  return { kind, text: '' }
}

describe('wanted', () => {
  it('opens the heading while it is not set, and nothing else when nothing is asking', () => {
    const facts = { heading: null, intersection: false, cosineTyped: false, report: 'agrees' as const }
    expect(wanted(facts)).toEqual({ heading: true, street: false, intersection: false, cosine: false, report: false })
  })

  it('opens the rows whose box is ticked, whose angles are typed, or whose radar reports other angles', () => {
    const facts = { heading: 155, intersection: true, cosineTyped: true, report: 'differs' as const }
    expect(wanted(facts)).toEqual({ heading: false, street: false, intersection: true, cosine: true, report: true })
  })

  it('leaves the report folded for no answer, no angles, and a sensor that is not a radar', () => {
    const base = { heading: 155, intersection: false, cosineTyped: false }
    expect(wanted({ ...base, report: 'none' }).report).toBe(false)
    expect(wanted({ ...base, report: 'no_angles' }).report).toBe(false)
    expect(wanted({ ...base, report: null }).report).toBe(false)
  })
})

describe('opened', () => {
  it('opens a folded row whose reason has just become true', () => {
    const now = { ...closed, intersection: true }
    expect(opened(closed, closed, now)).toEqual(now)
  })

  it('leaves a row the person folded as it is while its reason stays true', () => {
    const reasons = { ...closed, intersection: true }
    expect(opened(closed, reasons, reasons)).toEqual(closed)
  })

  it('closes nothing when a reason goes away', () => {
    const open = { ...closed, cosine: true }
    expect(opened(open, open, closed)).toEqual(open)
  })
})

describe('mountWanted', () => {
  it('is true while no sensor has a height, and with no sensors', () => {
    expect(mountWanted([{ height_m: null }, { height_m: null }])).toBe(true)
    expect(mountWanted([])).toBe(true)
  })

  it('is false once one sensor has a height', () => {
    expect(mountWanted([{ height_m: null }, { height_m: 3 }])).toBe(false)
  })
})

describe('ROW_OF_FIELD', () => {
  it('names the row of each field the API can refuse', () => {
    expect(ROW_OF_FIELD).toEqual({
      heading_deg: 'heading',
      lane_distance_m: 'street',
      lane_width_m: 'street',
      lanes_inbound: 'street',
      lanes_outbound: 'street',
      turn_lane: 'street',
      inbound_side: 'street',
      intersection: 'intersection',
      cosine_typed: 'cosine',
      cosine_inbound_deg: 'cosine',
      cosine_outbound_deg: 'cosine',
    })
  })
})

describe('streetTitle', () => {
  it('says "Not filled in" when none of the six is entered', () => {
    expect(streetTitle(form())).toBe('Not filled in')
  })

  it('says "No lanes yet" when something is entered and no lane either way', () => {
    expect(streetTitle(form({ laneWidth: number(3.5) }))).toBe('No lanes yet')
    expect(streetTitle(form({ lanesInbound: 0, lanesOutbound: 0 }))).toBe('No lanes yet')
  })

  it('counts a 0 or an unticked turning lane as entered', () => {
    expect(streetTitle(form({ lanesInbound: 0 }))).toBe('No lanes yet')
    expect(streetTitle(form({ turnLane: false }))).toBe('No lanes yet')
  })

  it('says "1 lane each way" or "n lanes each way" for equal counts', () => {
    expect(streetTitle(form({ lanesInbound: 1, lanesOutbound: 1 }))).toBe('1 lane each way')
    expect(streetTitle(form({ lanesInbound: 2, lanesOutbound: 2 }))).toBe('2 lanes each way')
  })

  it('gives both counts when they differ', () => {
    expect(streetTitle(form({ lanesInbound: 2, lanesOutbound: 1 }))).toBe('2 lanes inbound, 1 outbound')
    expect(streetTitle(form({ lanesInbound: 1, lanesOutbound: 3 }))).toBe('1 lane inbound, 3 outbound')
  })

  it('names the one way that has lanes', () => {
    expect(streetTitle(form({ lanesInbound: 1 }))).toBe('1 lane inbound')
    expect(streetTitle(form({ lanesOutbound: 2 }))).toBe('2 lanes outbound')
    expect(streetTitle(form({ lanesInbound: 0, lanesOutbound: 2 }))).toBe('2 lanes outbound')
  })

  it('adds the turning lane after the lane words', () => {
    expect(streetTitle(form({ lanesInbound: 2, lanesOutbound: 2, turnLane: true }))).toBe(
      '2 lanes each way and a turning lane',
    )
    expect(streetTitle(form({ lanesInbound: 2, lanesOutbound: 1, turnLane: true }))).toBe(
      '2 lanes inbound, 1 outbound and a turning lane',
    )
    expect(streetTitle(form({ lanesOutbound: 1, turnLane: true }))).toBe('1 lane outbound and a turning lane')
  })
})

describe('cosineTitle', () => {
  it('says the angle is worked out when it is not typed', () => {
    expect(cosineTitle(false, '', '')).toBe('Worked out from the angle')
    expect(cosineTitle(false, '20.4', '20.7')).toBe('Worked out from the angle')
  })

  it('shows both typed angles with their degree signs', () => {
    expect(cosineTitle(true, '20.4', '20.7')).toBe('Typed: 20.4° inbound, 20.7° outbound')
  })

  it('says only "Typed" while a field is empty', () => {
    expect(cosineTitle(true, '20.4', '')).toBe('Typed')
    expect(cosineTitle(true, '', '20.7')).toBe('Typed')
    expect(cosineTitle(true, ' ', '20.7')).toBe('Typed')
  })
})

describe('reportTitle', () => {
  it('shows the angles the radar reported', () => {
    expect(reportTitle(readBack('agrees'), 20.4, 20.7)).toBe('20.4° inbound, 20.7° outbound')
  })

  it('shows only the angle the radar gave', () => {
    expect(reportTitle(readBack('agrees'), 20.4, null)).toBe('20.4° inbound')
    expect(reportTitle(readBack('agrees'), null, 20.7)).toBe('20.7° outbound')
  })

  it('says what the radar has not given otherwise', () => {
    expect(reportTitle(readBack('none'), null, null)).toBe('No answer yet')
    expect(reportTitle(readBack('differs'), 19, 19)).toBe('Other angles than saved')
    expect(reportTitle(readBack('no_angles'), null, null)).toBe('No angles')
  })
})
