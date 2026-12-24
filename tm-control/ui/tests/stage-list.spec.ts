// A list of stages: what is done, what is running, and what is to come, each with a mark and a spoken label.
import { describe, expect, it } from 'vitest'
import StageList from '../src/components/StageList.vue'
import { mountAlone } from './mount'

const rows = [
  { key: 'a', title: 'Get the new version', state: 'done' },
  { key: 'b', title: 'Check it', state: 'stopped' },
  { key: 'c', title: 'Switch to it', note: 'The unit stops answering for a few minutes.', state: 'running' },
  { key: 'd', title: 'Check that everything works', state: 'waiting' },
  { key: 'e', title: 'Clean up', state: 'failed' },
]

describe('StageList', () => {
  it('draws a row for each stage, in order, with its state said in words', () => {
    const list = mountAlone(StageList, { rows })
    const lines = list.findAll('[data-stage]').map((row) => row.text().replace(/\s+/g, ' ').trim())
    expect(lines).toEqual([
      'Done: Get the new version',
      'Stopped: Check it',
      'Running: Switch to it The unit stops answering for a few minutes.',
      'Not started: Check that everything works',
      'Failed: Clean up',
    ])
    expect(list.findAll('[data-stage]').map((row) => row.attributes('data-stage'))).toEqual(['a', 'b', 'c', 'd', 'e'])
  })

  it('shows a spinner on the running stage and a mark on every other', () => {
    const list = mountAlone(StageList, { rows })
    const running = list.get('[data-stage="c"]')
    expect(running.find('.v-progress-circular').exists()).toBe(true)
    expect(running.find('.v-icon').exists()).toBe(false)
    for (const key of ['a', 'b', 'd', 'e']) expect(list.find(`[data-stage="${key}"] .v-icon`).exists()).toBe(true)
  })

  it('draws nothing for no stages', () => {
    expect(mountAlone(StageList, { rows: [] }).find('[data-stage]').exists()).toBe(false)
  })
})
