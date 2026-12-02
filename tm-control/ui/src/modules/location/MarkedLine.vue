<!--
  One line of the Mounting page's words and numbers (marks.ts): its numbers in bold, and the parts in `marks`
  highlighted (Marked.vue). Its parent holds the paragraph.
-->
<script setup lang="ts">
import Marked from './Marked.vue'
import type { Line } from './marks'

defineProps<{ line: Line; marks?: boolean[] }>()
</script>

<template>
  <Marked
    v-for="(part, index) in line"
    :key="index"
    :on="marks?.[index] === true"
    :class="{ 'font-weight-bold': part.number }"
    >{{ part.text }}</Marked
  >
</template>
