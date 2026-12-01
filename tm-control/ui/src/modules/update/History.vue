<!--
  What became of each update run from this page, newest first (`history` of GET /update): when it ended (the
  browser's own date and time), the versions it went between, and one line of words from historyWords. A folded panel,
  built like the log's: its title sits inside the h2, as on the Device page. The versions are the ones the run named; a
  run that names none shows its commit, and one with no from side (a refused start) shows its target alone.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { MARKS } from '../../components/status'
import type { PastRun } from './update'
import { historyWords } from './words'

const props = defineProps<{ rows: PastRun[] }>()

// The mark for each status, in the Status page's shapes and colors
const MARK = { ok: MARKS.ok, failed: MARKS.error, interrupted: MARKS.warn, cut_off: MARKS.warn, refused: MARKS.warn }

function name(version: string | null, commit: string | null): string {
  if (version) return version
  return commit ? `commit ${commit.slice(0, 7)}` : 'an unknown version'
}

// "0.8.0 → 0.8.1". A row with no from side (a refused start never read one) shows its target alone.
function versions(row: PastRun): string {
  const to = name(row.to_version, row.to_commit)
  if (!row.from_version && !row.from_commit) return to
  return `${name(row.from_version, row.from_commit)} → ${to}`
}

function when(row: PastRun): string {
  const moment = Date.parse(row.ended_at ?? row.started_at ?? '')
  if (Number.isNaN(moment)) return ''
  return new Date(moment).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

const items = computed(() =>
  props.rows.map((row) => ({
    key: row.run_id,
    mark: MARK[row.status] ?? MARKS.unknown,
    when: when(row),
    versions: versions(row),
    words: historyWords(row),
  })),
)
</script>

<template>
  <v-expansion-panels flat>
    <v-expansion-panel value="history" class="border">
      <h2 class="text-h6">
        <v-expansion-panel-title class="text-h6">History</v-expansion-panel-title>
      </h2>
      <v-expansion-panel-text>
        <p v-if="!items.length" class="text-body-1">No update has been run from this page yet.</p>
        <v-list v-else bg-color="transparent" class="py-0">
          <v-list-item v-for="item in items" :key="item.key" class="px-0 py-2" data-run>
            <div class="d-flex ga-3">
              <v-icon :icon="item.mark.icon" :color="item.mark.color" class="flex-shrink-0" />
              <div>
                <div class="text-body-1"><span class="d-sr-only">{{ item.mark.label }}: </span>{{ item.versions }}</div>
                <div class="text-body-2">{{ item.words }}</div>
                <div v-if="item.when" class="text-body-2 text-secondary">{{ item.when }}</div>
              </div>
            </div>
          </v-list-item>
        </v-list>
      </v-expansion-panel-text>
    </v-expansion-panel>
  </v-expansion-panels>
</template>
