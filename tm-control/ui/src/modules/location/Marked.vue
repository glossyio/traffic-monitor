<!--
  One element of the Mounting page that can be marked as changed (marks.ts): a `span` by default, or the `tag` given.
  While `on`, it has a background in the warning color, which fades out when the mark goes.
-->
<script setup lang="ts">
withDefaults(defineProps<{ on?: boolean; tag?: string }>(), { on: false, tag: 'span' })
</script>

<template>
  <component :is="tag" :class="['tm-mark', { 'tm-mark--on': on }]"><slot /></component>
</template>

<style scoped>
/* A mark comes on at once and fades out over 2 s when it goes; with reduced motion it just goes */
.tm-mark {
  border-radius: 2px;
  transition: background-color 2s ease-out;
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
