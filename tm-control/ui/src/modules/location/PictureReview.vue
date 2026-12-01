<!--
  The review step before a stored picture leaves the device (POST /pictures/{id}/package). It shows both views of that
  one picture at the full width of the dialog's column, so a person in view can be seen (PictureViews, which the review
  of a database download's pictures shares: the line for the mark above them, the restart note under them, and the
  alert for a view that fails); then the box for the place's exact location, as the Cameras page's
  dialog has it, and the tick "I have looked at both views", without which Download stays off. A download is one
  picture, so the tick starts off for every picture and every opening, and it is off again once the zip is saved (the
  dialog closes then). The tick can't be set until both views have loaded (each image's `load`; the box says so in its
  hint), and a view that fails to load says so in an alert above the views and keeps the box and Download
  off, because the tick is the only step between a stored picture and its leaving the device. The images are plain
  <img> on the device's addresses, loaded at once (the dialog holds exactly two); the session cookie authorizes them
  and the page keeps no copy. The zip is saved under the name in the answer's Content-Disposition. A 404 from the
  download means the picture is gone from the device: the dialog says so and asks for a reload. Any other refusal
  shows the API's message.
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import { saveBlob } from '../../components/download'
import PictureViews from './PictureViews.vue'
import type { PictureOut } from './pictures'

const TITLE = 'Look at both views before this picture leaves the device'
const INTRO =
  'This picture shows your street and whoever was in view. Anyone who has it can tell where the unit is. Look at both views before you download it.'
const GONE = 'This picture is no longer on the device. Reload the page.'
const WAITING = 'You can tick this once both views have loaded.'
const FALLBACK_NAME = 'reference-picture.zip'

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{
  picture: PictureOut | null
  hasLocation: boolean // whether the picture's place has a point the data file can hold
}>()

const looked = ref(false)
const withLocation = ref(true)
const saving = ref(false)
const error = ref('')
const gone = ref(false)
const ready = ref(false) // both views loaded and none failed, from PictureViews
const failed = ref(false)
const opened = ref(0) // changes with each reset, so the views are made again and load again

const waiting = computed(() => !failed.value && !ready.value)

// Each opening, and each other picture, starts unticked and with the box as the place allows
watch(
  [open, () => props.picture?.id],
  () => {
    looked.value = false
    withLocation.value = props.hasLocation
    error.value = ''
    gone.value = false
    ready.value = false
    failed.value = false
    opened.value += 1
  },
  { immediate: true },
)

// The file name in `attachment; filename="..."`
function fileName(header: string | null): string {
  const found = /filename="([^"]+)"/.exec(header ?? '')
  return found ? found[1] : FALLBACK_NAME
}

async function download() {
  const picture = props.picture
  if (!picture || !looked.value || !ready.value) return
  saving.value = true
  error.value = ''
  gone.value = false
  try {
    const { data, response } = await api.POST('/api/v1/pictures/{picture_id}/package', {
      params: { path: { picture_id: picture.id } },
      body: { location: withLocation.value && props.hasLocation, looked: true },
      parseAs: 'blob',
    })
    saveBlob(data as unknown as Blob, fileName(response.headers.get('Content-Disposition')))
    open.value = false
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 404) gone.value = true
    else error.value = messageOf(failure)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="720" scrollable :aria-label="TITLE">
    <v-card v-if="picture" color="surface" rounded="lg">
      <v-card-title class="text-h6 text-wrap pt-4">{{ TITLE }}</v-card-title>
      <v-card-text>
        <p class="text-body-1 mb-4">{{ INTRO }}</p>
        <v-alert v-if="gone" type="info" variant="tonal" class="mb-4" data-gone>{{ GONE }}</v-alert>
        <v-alert v-if="error" type="error" class="mb-4">{{ error }}</v-alert>
        <PictureViews :key="opened" v-model:ready="ready" v-model:failed="failed" :picture="picture" />

        <v-checkbox
          v-model="withLocation"
          label="Include this place's exact location"
          :disabled="!hasLocation"
          :hint="hasLocation ? '' : 'This place has no coordinates, so the data file holds no location.'"
          :persistent-hint="!hasLocation"
          :hide-details="hasLocation"
          color="primary"
        />
        <v-checkbox
          v-model="looked"
          label="I have looked at both views"
          :disabled="!ready"
          :hint="waiting ? WAITING : ''"
          :persistent-hint="waiting"
          :hide-details="!waiting"
          color="primary"
          class="mt-2"
        />
      </v-card-text>
      <v-card-actions class="flex-wrap px-4 pb-4">
        <v-spacer />
        <v-btn variant="text" min-height="44" @click="open = false">Close</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          min-height="44"
          :loading="saving"
          :disabled="!looked || !ready"
          @click="download"
        >
          Download
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
