// The home page's line about a software update (UpdateBanner.vue): for everyone signed in, while an update runs and for
// a day after one ends, and the words for each notice (noticeLine in words.ts).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import UpdateBanner from '../src/components/UpdateBanner.vue'
import { useSession } from '../src/stores/session'
import { noticeLine } from '../src/modules/update/words'
import { ADMIN, VIEWER, apiError, fakeApi, json, updateNotice } from './fake-api'
import { mountAlone } from './mount'

const NOTICE = 'GET /api/v1/update/notice'
const NOW = Date.parse('2026-11-28T12:00:00Z')

const asks = (api: { sent: { method: string; path: string }[] }) =>
  api.sent.filter((r) => r.method === 'GET' && r.path === '/api/v1/update/notice').length

async function mountFor(user: typeof ADMIN | typeof VIEWER, answer: unknown) {
  const api = fakeApi({ [NOTICE]: answer as never })
  const wrapper = mountAlone(UpdateBanner, {})
  useSession().user = user as never
  await vi.advanceTimersByTimeAsync(0)
  return { api, wrapper }
}

describe('the update banner', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(NOW)
    document.body.replaceChildren()
  })
  afterEach(() => vi.useRealTimers())

  it('shows nothing when there is no notice, or the answer cannot be read', async () => {
    let { wrapper } = await mountFor(ADMIN, json(200, null))
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    document.body.replaceChildren()
    ;({ wrapper } = await mountFor(ADMIN, apiError(500, 'x', 'x')))
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    document.body.replaceChildren()
    ;({ wrapper } = await mountFor(ADMIN, json(200, { unexpected: true })))
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it.each([
    ['running', {}, 'info', 'An update to 0.8.1 is running. The device stops answering for a few minutes while it switches.'],
    ['ok', { at: '2026-11-28T10:00:00Z' }, 'success', 'Updated to 0.8.1 2 hours ago.'],
    ['failed', { at: '2026-11-28T10:00:00Z' }, 'warning', "The last update didn't finish."],
    ['interrupted', {}, 'warning', 'An update stopped before it finished.'],
    ['cut_off', {}, 'warning', 'An update was cut off while it was switching.'],
  ])('words a %s notice', async (status, changes, type, words) => {
    const { wrapper } = await mountFor(ADMIN, updateNotice({ status: status as never, ...changes }))
    const alert = wrapper.find('[role="alert"]')
    expect(alert.text()).toContain(words)
    expect(alert.classes().join(' ')).toContain(`text-${type}`)
  })

  it('gives an admin a link to the Software update page, and a viewer none', async () => {
    let { wrapper } = await mountFor(ADMIN, updateNotice())
    expect(wrapper.find('[role="alert"] a[href="/update"]').text()).toBe('See it')

    document.body.replaceChildren()
    ;({ wrapper } = await mountFor(VIEWER, updateNotice()))
    expect(wrapper.find('[role="alert"]').text()).toContain('An update to 0.8.1 is running.')
    expect(wrapper.find('[role="alert"] a').exists()).toBe(false)
    expect(wrapper.find('[role="alert"] button').exists()).toBe(false)
  })

  it('asks again every 10 s only while an update is running, and stops on unmount', async () => {
    let answer = updateNotice()
    const api = fakeApi({ [NOTICE]: (() => json(200, answer)) as never })
    const wrapper = mountAlone(UpdateBanner, {})
    await vi.advanceTimersByTimeAsync(0)
    expect(asks(api)).toBe(1)
    await vi.advanceTimersByTimeAsync(9_999)
    expect(asks(api)).toBe(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(asks(api)).toBe(2)

    answer = updateNotice({ status: 'ok', at: '2026-11-28T11:59:00Z' })
    await vi.advanceTimersByTimeAsync(10_000)
    expect(asks(api)).toBe(3)
    expect(wrapper.find('[role="alert"]').text()).toContain('Updated to 0.8.1 1 minute ago.')
    await vi.advanceTimersByTimeAsync(60_000)
    expect(asks(api)).toBe(3)

    // A second banner, left while the run goes on
    answer = updateNotice()
    const second = mountAlone(UpdateBanner, {})
    await vi.advanceTimersByTimeAsync(0)
    expect(asks(api)).toBe(4)
    second.unmount()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(asks(api)).toBe(4)
  })

  it('works out "ago" again as time passes, with no new ask', async () => {
    const api = fakeApi({ [NOTICE]: updateNotice({ status: 'ok', at: '2026-11-28T11:59:50Z' }) as never })
    const wrapper = mountAlone(UpdateBanner, {})
    await vi.advanceTimersByTimeAsync(0)
    expect(wrapper.find('[role="alert"]').text()).toBe('Updated to 0.8.1 just now.')
    await vi.advanceTimersByTimeAsync(3 * 60_000)
    expect(wrapper.find('[role="alert"]').text()).toBe('Updated to 0.8.1 3 minutes ago.')
    expect(asks(api)).toBe(1)
  })

  it('keeps its line when an ask fails, and keeps asking while the run goes on', async () => {
    let fail = false
    const api = fakeApi({
      [NOTICE]: (() => (fail ? apiError(502, 'x', 'x') : json(200, updateNotice()))) as never,
    })
    const wrapper = mountAlone(UpdateBanner, {})
    await vi.advanceTimersByTimeAsync(0)
    expect(wrapper.find('[role="alert"]').text()).toContain('An update to 0.8.1 is running.')

    fail = true
    await vi.advanceTimersByTimeAsync(10_000)
    expect(asks(api)).toBe(2)
    expect(wrapper.find('[role="alert"]').text()).toContain('An update to 0.8.1 is running.')

    fail = false
    await vi.advanceTimersByTimeAsync(10_000)
    expect(asks(api)).toBe(3)
  })
})

describe('noticeLine', () => {
  const at = '2026-11-28T10:00:00Z'
  it('names the commit when there is no version, and nothing when there is neither', () => {
    const n = (changes: object) => updateNotice({ at, ...changes })
    expect(noticeLine(n({ version: null }), NOW)).toContain('An update to commit 1234567 is running.')
    expect(noticeLine(n({ version: null, commit: null }), NOW)).toContain('An update is running.')
    expect(noticeLine(n({ status: 'ok', version: null }), NOW)).toBe('Updated to commit 1234567 2 hours ago.')
    expect(noticeLine(n({ status: 'ok', version: null, commit: null }), NOW)).toBe('Updated 2 hours ago.')
  })

  it('says "just now" and cannot fail on a time it cannot read', () => {
    expect(noticeLine(updateNotice({ status: 'ok', at: '2026-11-28T11:59:55Z' }), NOW)).toBe('Updated to 0.8.1 just now.')
    expect(noticeLine(updateNotice({ status: 'ok', at: null }), NOW)).toBe('Updated to 0.8.1 at an unknown time.')
  })

  it('words a status this version does not know as an update that did not finish', () => {
    expect(noticeLine(updateNotice({ status: 'later' as never }), NOW)).toBe("The last update didn't finish.")
  })
})
