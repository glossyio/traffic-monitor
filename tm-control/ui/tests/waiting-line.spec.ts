// The waiting line: what is happening, how long it usually takes, and the time so far, until a stated limit.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import WaitingLine from '../src/components/WaitingLine.vue'
import { mountAlone } from './mount'

const TEXT = 'Making the copy. This can take a few minutes for a large database.'
const mountLine = (limitSeconds = 1800) =>
  mountAlone(WaitingLine, { text: TEXT, limitSeconds }, { stopped: 'Stopped waiting.' })
const elapsed = (wrapper: ReturnType<typeof mountLine>) => wrapper.get('[data-elapsed]').text()

describe('the waiting line', () => {
  beforeEach(() => {
    document.body.replaceChildren()
    vi.useFakeTimers({ now: new Date('2026-12-20T12:00:00Z') })
  })
  afterEach(() => vi.useRealTimers())

  it('says what is happening, with a spinner and the time so far', async () => {
    const wrapper = mountLine()
    expect(wrapper.get('[role="status"]').text()).toBe(TEXT)
    expect(wrapper.find('.v-progress-circular').exists()).toBe(true)
    expect(elapsed(wrapper)).toBe('0:00 so far.')
    await vi.advanceTimersByTimeAsync(72_000)
    expect(elapsed(wrapper)).toBe('1:12 so far.')
  })

  it('keeps the ticking time out of what a screen reader is told', () => {
    const wrapper = mountLine()
    const time = wrapper.get('[data-elapsed]').element
    expect(time.closest('[role="status"]')).toBeNull()
    expect(time.closest('[aria-live]')).toBeNull()
    expect(wrapper.get('.v-progress-circular').attributes('aria-hidden')).toBe('true')
  })

  it('reads the clock, so the seconds a sleeping tab missed still count', async () => {
    const wrapper = mountLine()
    vi.setSystemTime(Date.now() + 89_000) // the tab slept: no tick ran
    await vi.advanceTimersByTimeAsync(1_000)
    expect(elapsed(wrapper)).toBe('1:30 so far.')
  })

  it('never shows a time below zero when the clock is set back', async () => {
    const wrapper = mountLine()
    vi.setSystemTime(Date.now() - 60_000)
    await vi.advanceTimersByTimeAsync(1_000)
    expect(elapsed(wrapper)).toBe('0:00 so far.')
  })

  it('stops at its limit: no spinner, no time, what to check, and no timer left running', async () => {
    const before = vi.getTimerCount()
    const wrapper = mountLine(5)
    expect(vi.getTimerCount()).toBe(before + 1)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(wrapper.find('.v-progress-circular').exists()).toBe(false)
    expect(wrapper.find('[data-elapsed]').exists()).toBe(false)
    expect(wrapper.get('[role="status"]').text()).toBe('Stopped waiting.')
    expect(vi.getTimerCount()).toBe(before)
  })

  it('says once that it stopped, and not before', async () => {
    const wrapper = mountLine(5)
    await vi.advanceTimersByTimeAsync(4_000)
    expect(wrapper.emitted('stopped')).toBeUndefined()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(wrapper.emitted('stopped')).toHaveLength(1)
  })

  it('stops its timer when it is taken off the page', () => {
    const before = vi.getTimerCount()
    mountLine().unmount()
    expect(vi.getTimerCount()).toBe(before)
  })
})
