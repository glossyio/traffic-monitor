<!--
  One line of the Mounting page's words and numbers (marks.ts): its numbers in bold, and the parts in `marks`
  highlighted in the warning color, which fades out when the mark goes. Its parent holds the paragraph.
-->
<script setup lang="ts">
import type { Line } from './marks'

defineProps<{ line: Line; marks?: boolean[] }>()
</script>

<template>
  <span
    v-for="(part, index) in line"
    :key="index"
    :class="['tm-mark', { 'font-weight-bold': part.number, 'tm-mark--on': marks?.[index] }]"
    >{{ part.text }}</span
  >
</template>

<style scoped>
/* A mark comes on at once and fades out over 1 s when it goes; with reduced motion it just goes */
.tm-mark {
  border-radius: 2px;
  transition: background-color 1s ease-out;
}
.tm-mark--on {
  background-color: rgba(var(--v-theme-warning), 0.3);
  transition: none;
}
@media (prefers-reduced-motion: reduce) {
  .tm-mark {
    transition: none;
  }
}
</style>
