<!--
  What the last action said, beside the control that caused it, until the next action there replaces it: a success as
  one line with the OK mark, an error as an alert with the API's message as it is. An alert means something needs doing,
  so a success is never one. The default slot follows a success's sentence: the next step, with its link.
  The line's place (role="status") is in the page before there is anything to say, because a screen reader announces
  what arrives in a place it already knows, not a place that arrives with its text. Empty, it takes no room; the caller
  spaces the whole.
-->
<script setup lang="ts">
import { MARKS, type Note } from './status'

defineProps<{ note: Note | null }>()
</script>

<template>
  <div data-result>
    <!-- The mark stays beside the first line of a sentence that takes two -->
    <p role="status" class="d-flex align-start ga-2 text-body-1">
      <template v-if="note && !note.error">
        <v-icon :icon="MARKS.ok.icon" :color="MARKS.ok.color" class="flex-shrink-0" />
        <span>{{ note.text }} <slot /></span>
      </template>
    </p>
    <v-alert v-if="note?.error" type="error">{{ note.text }}</v-alert>
  </div>
</template>
