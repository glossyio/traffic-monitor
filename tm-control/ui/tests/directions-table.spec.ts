// The two directions' numbers on the Mounting page as a table (DirectionsTable.vue): one column for each direction, so
// each number sits beside the other direction's, and a number the page marks as changed is highlighted in its cell.
import { describe, expect, it } from 'vitest'
import DirectionsTable from '../src/modules/location/DirectionsTable.vue'
import { mountAlone } from './mount'

const ROWS = [
  { label: 'Angle', inbound: '20.4°', outbound: '20.7°' },
  { label: 'Raises speeds', inbound: '6.7%', outbound: '6.9%' },
]

describe('DirectionsTable', () => {
  it('it draws the two directions as columns', () => {
    const wrapper = mountAlone(DirectionsTable, { rows: ROWS })
    // an empty cell over the labels, then the two headings (an empty heading would be read out as one)
    expect(wrapper.findAll('thead td')).toHaveLength(1)
    const heads = wrapper.findAll('thead th')
    expect(heads.map((th) => th.text())).toEqual(['Inbound, toward the unit', 'Outbound, going away'])
    expect(heads.map((th) => th.attributes('scope'))).toEqual(['col', 'col'])
    const body = wrapper.findAll('tbody tr').map((tr) => tr.findAll('th, td').map((cell) => cell.text()))
    expect(body).toEqual([
      ['Angle', '20.4°', '20.7°'],
      ['Raises speeds', '6.7%', '6.9%'],
    ])
    // each row is named by its first cell
    expect(wrapper.findAll('tbody th').map((th) => th.attributes('scope'))).toEqual(['row', 'row'])
    // the numbers are bold
    expect(wrapper.findAll('tbody td .font-weight-bold').map((b) => b.text())).toEqual(['20.4°', '20.7°', '6.7%', '6.9%'])
  })

  it('a marked cell is highlighted', () => {
    const wrapper = mountAlone(DirectionsTable, { rows: ROWS, marks: [[false, true, false]] })
    expect(wrapper.findAll('.tm-mark--on').map((mark) => mark.text())).toEqual(['20.4°'])
  })
})
