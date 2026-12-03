<!--
  The dialog that sets the device's default location (PUT /sharing/default): the control without the exact choice,
  because the exact location is never a default, and Save and Cancel. The default is only where a download and a newly
  chosen server start; saving it changes nothing a server receives now, which the first paragraph says. `state` is what
  GET /sharing says. The control starts at `state.default` each time the dialog opens, has no "same as the default"
  line (this is the default) and no closed panel (there is nothing to preview for a default). Save emits `saved` with
  the state the API answers and closes; a refused save shows the API's message in the dialog, which stays open, between
  the text and the buttons, where it never scrolls out of sight.
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import type { Choice } from '../../components/areas'
import LocationChoice from '../../components/LocationChoice.vue'
import { savedUnit } from '../location/lengths'

type SharingState = components['schemas']['SharingState']

const open = defineModel<boolean>({ required: true })
const props = defineProps<{ state: SharingState }>()
const emit = defineEmits<{ saved: [state: SharingState] }>()

const NONE_NOTE = "Nothing about where the device is; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "A download or a server starts with an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_AREA = 'No place this device has been at has a location yet.'

const unit = savedUnit()
const areas = computed(() => props.state.download?.areas ?? [])
const choice = ref<Choice>({ ...props.state.default })
const saving = ref(false)
const error = ref('')

// Each time the dialog opens it starts at the default, with no error from the last time
watch(open, (now) => {
  if (!now) return
  choice.value = { ...props.state.default }
  error.value = ''
})

async function save() {
  const { location, size } = choice.value
  if (location === 'exact') return // the control has no such choice
  saving.value = true
  error.value = ''
  try {
    const { data } = await api.PUT('/api/v1/sharing/default', { body: { location, size } })
    emit('saved', data as SharingState)
    open.value = false
  } catch (failure) {
    error.value = messageOf(failure)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="560" scrollable>
    <v-card color="surface" rounded="lg">
      <v-card-title class="text-h6 text-wrap pt-4">Default location</v-card-title>
      <v-card-text class="text-body-1">
        <p class="mb-4">
          A download and a newly chosen server start here. Changing it doesn't change what a server receives now.
        </p>
        <LocationChoice
          v-model="choice"
          label="Default location"
          :areas="areas"
          :unit="unit"
          :none-note="NONE_NOTE"
          :area-note="AREA_NOTE"
          :no-sizes-note="state.download ? NO_AREA : undefined"
          no-exact
          :disabled="saving"
        />
        <p class="mt-4 mb-0">The exact location is never a default: you choose it where it applies.</p>
      </v-card-text>
      <!-- Outside the text, which scrolls on a phone, so a refused save shows beside Save -->
      <v-alert v-if="error" type="error" class="mx-4 mt-2">{{ error }}</v-alert>
      <v-card-actions class="px-4 pb-4">
        <v-spacer />
        <v-btn variant="text" :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-btn color="primary" variant="flat" :loading="saving" :disabled="saving" @click="save">Save</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
