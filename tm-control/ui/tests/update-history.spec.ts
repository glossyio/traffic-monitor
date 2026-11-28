// The Software update page's History: what became of each run, newest first, in the browser's own date and time.
import { flushPromises } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import History from '../src/modules/update/History.vue'
import { INSTALLED_COMMIT, pastRun, type PastRun } from './fake-api'
import { buttonsIn, mountAlone } from './mount'

// The panel is folded: its title opens it
async function history(rows: PastRun[]) {
  const wrapper = mountAlone(History, { rows })
  await wrapper.find('button').trigger('click')
  await flushPromises()
  return wrapper
}

const items = (wrapper: Awaited<ReturnType<typeof history>>) => wrapper.findAll('[data-run]').map((li) => li.text())

const WHEN = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

describe('the update history', () => {
  it('is folded until its title is pressed', async () => {
    const wrapper = mountAlone(History, { rows: [pastRun()] })
    expect(wrapper.find('h2').text()).toBe('History')
    expect(wrapper.text()).not.toContain('0.8.0 → 0.8.1')
    expect(buttonsIn(document.body, 'History').length).toBe(1)
  })

  it('lists the runs newest first with their versions and words', async () => {
    const wrapper = await history([
      pastRun({ run_id: 'b', from_version: '0.8.1', to_version: '0.8.2', ended_at: '2026-12-01T09:30:00Z' }),
      pastRun({ run_id: 'a', status: 'failed', reason: 'build_failed', ended_at: '2026-11-26T12:40:00Z' }),
    ])
    const [first, second] = items(wrapper)
    expect(first).toContain('0.8.1 → 0.8.2')
    expect(first).toContain('Updated')
    expect(first).toContain(WHEN('2026-12-01T09:30:00Z'))
    expect(second).toContain('0.8.0 → 0.8.1')
    expect(second).toContain("The new version's images didn't build, so nothing was changed.")
    expect(second).toContain(WHEN('2026-11-26T12:40:00Z'))
  })

  it.each([
    ['ok', null, 'Updated'],
    ['failed', 'switch_failed', 'The update failed while it switched to the new version'],
    ['interrupted', null, 'Stopped before it finished'],
    ['cut_off', null, 'Cut off while switching'],
    ['refused', 'busy', "Didn't start: another install or update was running"],
  ] as const)('words a %s run', async (status, reason, words) => {
    const wrapper = await history([pastRun({ status, reason })])
    expect(items(wrapper)[0]).toContain(words)
  })

  it('shows a commit where a run names no version, and an unknown reason as the generic failure', async () => {
    const wrapper = await history([
      pastRun({
        status: 'failed',
        reason: 'a_reason_from_later',
        from_version: null,
        to_version: null,
        from_commit: INSTALLED_COMMIT,
        to_commit: '6'.repeat(40),
      }),
    ])
    const row = items(wrapper)[0]
    expect(row).toContain('commit 2da617a → commit 6666666')
    expect(row).toContain('The update failed. The log below has the details.')
    expect(row).not.toContain('a_reason_from_later')
  })

  it('shows the target alone for a run with no from side, as a refused start has', async () => {
    const wrapper = await history([
      pastRun({ run_id: 'r', status: 'refused', reason: 'busy', from_version: null, from_commit: null, to_version: null, to_commit: '1234567'.padEnd(40, '0') }),
      pastRun({ run_id: 'v', status: 'refused', reason: 'busy', from_version: null, from_commit: null, to_version: '0.8.1' }),
    ])
    const [byCommit, byVersion] = items(wrapper)
    expect(byCommit).toContain('commit 1234567')
    expect(byCommit).not.toContain('→')
    expect(byCommit).not.toContain('unknown')
    expect(byVersion).toContain('0.8.1')
    expect(byVersion).not.toContain('→')
    expect(byVersion).not.toContain('unknown')
  })

  it('keeps both sides for a row that has a from side', async () => {
    const wrapper = await history([pastRun({ from_version: null, from_commit: INSTALLED_COMMIT })])
    expect(items(wrapper)[0]).toContain('commit 2da617a → 0.8.1')
  })

  it("dates a run by its start when it has no end", async () => {
    const wrapper = await history([pastRun({ status: 'refused', ended_at: null, started_at: '2026-11-27T08:00:00Z' })])
    expect(items(wrapper)[0]).toContain(WHEN('2026-11-27T08:00:00Z'))
  })

  it('says so when there is no history', async () => {
    const wrapper = await history([])
    expect(wrapper.text()).toContain('No update has been run from this page yet.')
    expect(wrapper.findAll('[data-run]')).toEqual([])
  })
})
