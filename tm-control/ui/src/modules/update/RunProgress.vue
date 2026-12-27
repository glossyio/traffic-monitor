<!--
  Works out the rows of an update's stages (the run's `stages`, in the state file's order), each with its title and its
  state: done, running, failed, or stopped (an attempt a restart cut off). StageList.vue draws them. A failed run's last
  row is the failed one, whatever its finish time: both writers give it one. While the run goes on, the stages a run of
  this version still goes through after the current one follow as not started. The switch and restart rows carry a note
  that the device stops answering, in every state, so the silence is no surprise. The page around the list says the rest.
-->
<script setup lang="ts">
import { computed } from 'vue'
import StageList, { type StageRow } from '../../components/StageList.vue'
import type { Run } from './update'
import { STAGE_ORDER, stageNote, stageTitle } from './words'

const props = defineProps<{ run: Run }>()

const running = computed(() => props.run.status === 'running')

const rows = computed<StageRow[]>(() => {
  const stages = props.run.stages
  const last = stages.length - 1
  const drawn = stages.map((stage, index): StageRow => {
    let state: StageRow['state'] = 'done'
    if (index === last && props.run.status === 'failed') state = 'failed'
    else if (!stage.finished_at) {
      if (index < last) state = 'stopped' // a restart cut it off, and the stage began again
      else state = running.value ? 'running' : 'stopped' // stopped: interrupted, or cut off in the switch
    }
    return { key: `${index}-${stage.id}`, title: stageTitle(stage.id), note: stageNote(stage.id), state }
  })
  if (!running.value) return drawn

  // The stages still to come, when this version knows the current one (in a restart, the ones after the switch)
  const current = props.run.stage === 'reboot' ? 'switch' : (props.run.stage ?? '')
  const at = STAGE_ORDER.indexOf(current)
  if (at === -1) return drawn
  const seen = new Set(stages.map((stage) => stage.id))
  const upcoming = STAGE_ORDER.slice(at + 1)
    .filter((id) => !seen.has(id))
    .map((id): StageRow => ({ key: `next-${id}`, title: stageTitle(id), note: stageNote(id), state: 'waiting' }))
  return [...drawn, ...upcoming]
})
</script>

<template>
  <StageList :rows="rows" />
</template>
