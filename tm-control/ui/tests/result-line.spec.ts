// What the last action said, beside the control that caused it: a success as a line with a tick, an error as an alert.
import { describe, expect, it } from 'vitest'
import ResultLine from '../src/components/ResultLine.vue'
import { mountAlone } from './mount'

const saved = { text: 'Saved. The radar confirmed.', error: false }
const failed = { text: "The radar didn't answer, so nothing was saved.", error: true }

describe('ResultLine', () => {
  it('has its place in the page before there is a result, so a result is announced when it arrives', async () => {
    const line = mountAlone(ResultLine, { note: null })
    const status = line.get('[role="status"]')
    expect(status.text()).toBe('')
    expect(line.find('.v-alert').exists()).toBe(false)
    await line.setProps({ note: saved })
    expect(line.get('[role="status"]').element).toBe(status.element) // the same place, now filled
    expect(status.text()).toBe('Saved. The radar confirmed.')
  })

  it('leaves no gap under the control until there is a result', async () => {
    const line = mountAlone(ResultLine, { note: null })
    expect(line.html()).not.toContain('mt-4')
    await line.setProps({ note: saved })
    expect(line.get('[role="status"]').classes()).toContain('mt-4')
    await line.setProps({ note: failed })
    expect(line.get('.v-alert').classes()).toContain('mt-4')
    expect(line.get('[role="status"]').classes()).not.toContain('mt-4') // one gap above the alert, not two
  })

  it('shows a success as one line with the OK mark, and no alert', () => {
    const line = mountAlone(ResultLine, { note: saved })
    expect(line.get('[role="status"]').find('.v-icon').exists()).toBe(true)
    expect(line.find('.v-alert').exists()).toBe(false)
  })

  it('puts the next step after the sentence', () => {
    const line = mountAlone(ResultLine, { note: saved }, { default: '<a href="/location/mounting">Record the mounting</a>' })
    expect(line.get('[role="status"]').text()).toBe('Saved. The radar confirmed. Record the mounting')
    expect(line.get('[role="status"] a').attributes('href')).toBe('/location/mounting')
  })

  it("shows an error as an alert with the API's message, and leaves the line empty", async () => {
    const line = mountAlone(ResultLine, { note: failed }, { default: 'never shown' })
    expect(line.get('.v-alert').text()).toBe("The radar didn't answer, so nothing was saved.")
    expect(line.get('.v-alert').attributes('role')).toBe('alert')
    expect(line.get('[role="status"]').text()).toBe('')
    await line.setProps({ note: null })
    expect(line.find('.v-alert').exists()).toBe(false)
  })
})
