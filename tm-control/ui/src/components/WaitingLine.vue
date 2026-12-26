<!--
  A wait, in one line: a spinner, what is happening and how long it usually takes (`text`), and the time so far. It
  counts from when it is put on the page, so a parent shows it with v-if. After `limitSeconds` it stops: no spinner, no
  time, and the `stopped` slot, which says what to check, in the text's place. It emits `stopped` once, at its limit, so
  a parent whose own words mention the time can change them.
  The time is the browser's clock read again each second, not a count of ticks, because a phone slows or stops the
  timers of a tab that is out of sight. A screen reader is told the text and what replaces it, never the seconds.
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { clock } from './elapsed'

const props = defineProps<{ text: string; limitSeconds: number }>()
const emit = defineEmits<{ stopped: [] }>()

const seconds = ref(0)
const stopped = computed(() => seconds.value >= props.limitSeconds)
let timer: number | undefined

onMounted(() => {
  const start = Date.now()
  timer = window.setInterval(() => {
    seconds.value = (Date.now() - start) / 1000
    if (stopped.value) {
      window.clearInterval(timer)
      emit('stopped')
    }
  }, 1000)
})
onBeforeUnmount(() => window.clearInterval(timer))
</script>

<template>
  <div class="d-flex align-start ga-3" data-waiting>
    <v-progress-circular
      v-if="!stopped"
      indeterminate
      size="20"
      width="2"
      color="primary"
      class="flex-shrink-0 mt-1"
      aria-hidden="true"
    />
    <div class="text-body-1">
      <span role="status"><slot v-if="stopped" name="stopped" /><template v-else>{{ text }}</template></span>
      {{ ' ' }}<span v-if="!stopped" class="text-no-wrap" data-elapsed>{{ clock(seconds) }} so far.</span>
    </div>
  </div>
</template>
