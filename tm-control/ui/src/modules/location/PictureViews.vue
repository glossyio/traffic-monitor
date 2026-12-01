<!--
  Both views of one stored picture, as the two reviews before a picture leaves the device show them (PictureReview for
  one picture, ArchivePictures for the pictures of a database download). Above them the line for a `person` or
  `unchecked` mark (a warning or information, from `markLine`) and, when a view fails to load, an alert saying so;
  under each view its caption; under both, as plain text, the note for a picture taken after a restart (`restartNote`).
  The images are plain <img> on the device's addresses, loaded as soon as this is on the page; the session cookie
  authorizes them and nothing is kept. `v-model:ready` says that both have loaded and none failed, and
  `v-model:failed` that one failed: the tick that lets a picture leave is the reviews' own, and it waits for `ready`.
  This keeps no tick. Another picture starts both views over, and so does taking this away (the reviews that put it
  inside a closed row see `ready` go off).
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { markLine, restartNote, storedUrl, type PictureOut } from './pictures'

const VIEW_FAILED = "A view didn't load. Close this and open it again."
const CLEAN_ALT = "The camera's view"
const ZONES_ALT = "The same view with Frigate's zone outlines"

const props = defineProps<{ picture: PictureOut }>()
const ready = defineModel<boolean>('ready', { default: false })
const failed = defineModel<boolean>('failed', { default: false })

const loaded = reactive({ clean: false, zones: false }) // each view's `load`
const opened = ref(0) // changes with each picture, so the images are made again and load again

const mark = computed(() => markLine(props.picture))
const restart = computed(() => restartNote(props.picture))

watch(
  () => props.picture.id,
  () => {
    loaded.clean = false
    loaded.zones = false
    failed.value = false
    opened.value += 1
  },
  { immediate: true },
)

watch(
  () => !failed.value && loaded.clean && loaded.zones,
  (both) => {
    ready.value = both
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  ready.value = false
  failed.value = false
})
</script>

<template>
  <div>
    <v-alert v-if="mark" :type="mark.type" variant="tonal" class="mb-4 text-body-2" data-mark>
      {{ mark.text }}
    </v-alert>
    <v-alert v-if="failed" type="error" class="mb-4" data-view-failed>{{ VIEW_FAILED }}</v-alert>
    <img
      :key="`clean-${opened}`"
      :src="storedUrl(picture.id, 'clean.jpg')"
      :alt="CLEAN_ALT"
      class="w-100 d-block rounded"
      @load="loaded.clean = true"
      @error="failed = true"
    />
    <p class="text-body-2 mt-1 mb-4">{{ CLEAN_ALT }}</p>
    <img
      :key="`zones-${opened}`"
      :src="storedUrl(picture.id, 'zones.jpg')"
      :alt="ZONES_ALT"
      class="w-100 d-block rounded"
      @load="loaded.zones = true"
      @error="failed = true"
    />
    <p class="text-body-2 mt-1 mb-4">{{ ZONES_ALT }}</p>
    <p v-if="restart" class="text-body-2 mb-4" data-restart>{{ restart }}</p>
  </div>
</template>
