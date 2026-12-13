<!--
  The setup steps, for an administrator: each step's mark, name, and the check's own words, with the check's link;
  the optional steps (no mark, because they aren't counted) after them. The page works out which rows there are
  (steps.ts) and what Hide does; this only draws them.
-->
<script setup lang="ts">
import { computed } from 'vue'
import { MARKS } from '../../components/status'
import { stepsDone, type StepRow } from './steps'

const props = defineProps<{
  rows: StepRow[]
  hiding: boolean // the Hide request is running
  error?: string // why the last Hide was refused
}>()
defineEmits<{ hide: [] }>()

const counted = computed(() => props.rows.filter((row) => !row.optional))
const optional = computed(() => props.rows.filter((row) => row.optional))
const done = computed(() => stepsDone(props.rows))
const mark = (row: StepRow) => MARKS[row.status === 'missing' ? 'unknown' : row.status]
</script>

<template>
  <section class="mt-10" data-setup-steps>
    <div class="d-flex flex-wrap align-baseline ga-x-4">
      <h2 class="text-h6">Set up this place</h2>
      <span class="text-body-2 text-secondary">{{ done.done }} of {{ done.of }} done</span>
    </div>
    <p class="text-body-2 text-secondary mb-2">Do these with the unit mounted where it will count.</p>

    <v-list bg-color="transparent" class="py-0">
      <v-list-item v-for="row in counted" :key="row.id" class="px-0 py-2">
        <div class="d-flex ga-3 pe-1">
          <v-icon :icon="mark(row).icon" :color="mark(row).color" class="flex-shrink-0" />
          <div class="flex-grow-1">
            <div class="text-body-1"><span class="d-sr-only">{{ mark(row).label }}: </span>{{ row.title }}</div>
            <div class="text-body-2 text-secondary">
              {{ row.detail }}
              <a v-if="row.link?.external" :href="row.link.to" class="text-primary">{{ row.link.text }}</a>
              <router-link v-else-if="row.link" :to="row.link.to" class="text-primary">{{ row.link.text }}</router-link>
            </div>
          </div>
        </div>
      </v-list-item>
      <v-list-item v-for="row in optional" :key="row.id" class="px-0 py-2">
        <!-- no mark: an optional step is never counted, so its row starts under the marks' own column -->
        <div class="d-flex ga-3 pe-1">
          <span class="flex-shrink-0" style="width: 24px" aria-hidden="true" />
          <div class="flex-grow-1">
            <div class="text-body-1">{{ row.title }}</div>
            <div class="text-body-2 text-secondary">
              {{ row.detail }}
              <a v-if="row.link?.external" :href="row.link.to" class="text-primary">{{ row.link.text }}</a>
              <router-link v-else-if="row.link" :to="row.link.to" class="text-primary">{{ row.link.text }}</router-link>
            </div>
          </div>
        </div>
      </v-list-item>
    </v-list>

    <p class="text-body-2 text-secondary mt-2">
      Moving the unit?
      <router-link to="/location" class="text-primary">Add the new place and deploy there</router-link>
    </p>
    <div class="d-flex flex-column align-end pe-1 pb-1 mt-2">
      <v-btn variant="outlined" color="primary" min-height="44" :loading="hiding" @click="$emit('hide')">Hide</v-btn>
      <v-alert v-if="error" type="error" density="compact" class="mt-2">{{ error }}</v-alert>
    </div>
  </section>
</template>
