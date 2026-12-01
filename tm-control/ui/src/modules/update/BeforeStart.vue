<!--
  "Before you start": the checks a start waits for, drawn by the Status page's CheckList, and the sentence about the
  restore point when there is something to start. The page puts it above the button that would start (Update to ...,
  Try again, or Finish the update), so a disabled button has its reason right above it. With a title of its own it also shows above Update to ..., the
  rows that stop it, when the last run's button has the full list.
-->
<script setup lang="ts">
import CheckList from '../../components/CheckList.vue'
import type { UpdateState } from './update'
import { BACKUP_DOCS } from './words'

withDefaults(
  defineProps<{
    checks: UpdateState['checks']
    restore: boolean // there is something to start, so the restore point's sentence belongs here
    title?: string
  }>(),
  { title: 'Before you start' },
)
</script>

<template>
  <section>
    <CheckList v-if="checks.length" :group="{ id: 'update-checks', title, checks }" :admin="false" :busy="null" />
    <h2 v-else class="text-h6 mb-1">{{ title }}</h2>
    <p v-if="restore" class="text-body-1 mt-2">
      The update saves the settings as a restore point. It doesn't save the counted data:
      <router-link to="/sharing" class="text-primary">download the database</router-link> first.
      <a :href="BACKUP_DOCS" target="_blank" rel="noopener noreferrer" class="text-primary text-no-wrap">How to back up</a>
    </p>
  </section>
</template>
