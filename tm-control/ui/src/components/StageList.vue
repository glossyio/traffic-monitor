<!--
  A list of stages, for a wait that has several: each with its title, a note where there is one, and a mark for its
  state, which a screen reader hears in words ("Done: "). Only the list: the caller works out the rows and says the rest
  around it. RunProgress.vue does that for an update's run.
-->
<script lang="ts">
export type StageState = 'done' | 'running' | 'failed' | 'stopped' | 'waiting'

export interface StageRow {
  key: string
  title: string
  note?: string | null
  state: StageState
}
</script>

<script setup lang="ts">
import { mdiCircleOutline } from '@mdi/js'
import { MARKS } from './status'

defineProps<{ rows: StageRow[] }>()

// The mark for each state, in the Status page's shapes and colors where there is one
const LOOK: Record<StageState, { icon: string | null; color: string; label: string }> = {
  done: { icon: MARKS.ok.icon, color: MARKS.ok.color, label: 'Done' },
  running: { icon: null, color: 'primary', label: 'Running' }, // a spinner
  failed: { icon: MARKS.error.icon, color: MARKS.error.color, label: 'Failed' },
  stopped: { icon: MARKS.warn.icon, color: MARKS.warn.color, label: 'Stopped' },
  waiting: { icon: mdiCircleOutline, color: 'secondary', label: 'Not started' },
}
</script>

<template>
  <v-list v-if="rows.length" bg-color="transparent" class="py-0">
    <v-list-item v-for="row in rows" :key="row.key" class="px-0" min-height="40" :data-stage="row.key">
      <div class="d-flex align-center ga-3">
        <v-progress-circular
          v-if="row.state === 'running'"
          indeterminate
          size="24"
          width="3"
          :color="LOOK.running.color"
          class="flex-shrink-0"
        />
        <v-icon v-else :icon="LOOK[row.state].icon!" :color="LOOK[row.state].color" class="flex-shrink-0" />
        <span class="text-body-1" :class="{ 'text-secondary': row.state === 'waiting' }">
          <span class="d-sr-only">{{ LOOK[row.state].label }}: </span>{{ row.title }}
          <span v-if="row.note" class="text-secondary">{{ row.note }}</span>
        </span>
      </div>
    </v-list-item>
  </v-list>
</template>
