// useVisiblePoll: calls a loader every so often while the page is visible, active, and not busy.
import { mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { useVisiblePoll } from '../src/components/visiblePoll'
import { setVisibility } from './mount'

const MS = 10_000

function host(load: () => void, options: { active?: () => boolean; busy?: () => boolean } = {}) {
  return mount(
    defineComponent({
      setup() {
        useVisiblePoll(load, { ms: MS, ...options })
        return () => h('div')
      },
    }),
  )
}

describe('useVisiblePoll', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    Reflect.deleteProperty(document, 'visibilityState')
  })

  it('makes no first call, then calls every interval while the page is visible', async () => {
    const load = vi.fn()
    host(load)
    expect(load).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(MS)
    expect(load).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(MS * 2)
    expect(load).toHaveBeenCalledTimes(3)
  })

  it('stays quiet while hidden, and calls at once when visible again', async () => {
    const load = vi.fn()
    host(load)
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(MS * 6)
    expect(load).not.toHaveBeenCalled()
    setVisibility('visible')
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('stays quiet while not active, including when the page becomes visible', async () => {
    const load = vi.fn()
    let on = false
    host(load, { active: () => on })
    await vi.advanceTimersByTimeAsync(MS * 3)
    expect(load).not.toHaveBeenCalled()
    setVisibility('hidden')
    setVisibility('visible')
    expect(load).not.toHaveBeenCalled()
    on = true
    await vi.advanceTimersByTimeAsync(MS)
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('skips a tick while busy', async () => {
    const load = vi.fn()
    let busy = true
    host(load, { busy: () => busy })
    await vi.advanceTimersByTimeAsync(MS * 3)
    expect(load).not.toHaveBeenCalled()
    busy = false
    await vi.advanceTimersByTimeAsync(MS)
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('stops once the component unmounts', async () => {
    const load = vi.fn()
    const wrapper = host(load)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(MS * 3)
    setVisibility('hidden')
    setVisibility('visible')
    expect(load).not.toHaveBeenCalled()
  })
})
