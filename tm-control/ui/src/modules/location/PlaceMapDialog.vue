<!--
  The dialog that changes how a used place or the place in use shows on the public map (PUT /surveys/{id}/map): the
  control for a place, `PlaceMapChoice`, with its choices open, then Save and Cancel. It starts at the place's own
  display (`place.map`), or, for a place no one has chosen for, at No location at the size the server's limit allows
  (the API refuses a smaller one). `map` is the page's `public_map`: its `limit` and `target` are the API's, used as
  they come. A used place is offered the street block only when it is shown that way already, which the control says.
  Save is always on, as in TimeZoneDialog: a choice the place already has is sent and the API writes nothing.
  Changing a listed place between an area and its street block asks first (ConfirmDialog, "Change how it shows?"): a
  neighbour who saw both can put them together. Cancel in the question sends nothing and leaves this dialog open, with
  the focus back on Save. Changing a size, turning a place off, and showing a place that isn't listed ask nothing.
  The dialog starts over each time it opens (a new key for the control). Emits `saved` with the place the API answered
  with, then closes. A refusal stays in the dialog, in the API's words. `stale` is emitted when the page is out of date
  (any 409, a 422 for a choice finer than the server receives, which means the server's choice changed elsewhere, or a
  failure of the server, which can leave part of the save), so the page loads its state again; a 409
  `map_off` (the map was turned off since the page loaded) also closes the dialog, so it emits `refused` with the
  message first, for the page to show beside the place.
-->
<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import { savedUnit } from './lengths'
import PlaceMapChoice from './PlaceMapChoice.vue'
import type { MapChoice, MapState } from './placeMap'

type SurveyOut = components['schemas']['SurveyOut']

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{
  place: SurveyOut // a used place or the place in use
  map: MapState // what the server receives (`limit`, `target`), as the API answered it
}>()
const emit = defineEmits<{ saved: [place: SurveyOut]; stale: []; refused: [message: string] }>()

const unit = savedUnit()
const choice = ref<MapChoice>({ display: 'off', size: 8 })
const openings = ref(0) // the control decides its box once, so each opening gives it a new key
const saving = ref(false)
const error = ref('')
const asking = ref(false)
const saveButton = ref<{ $el: HTMLElement } | null>(null)

// The place's own display; with none chosen, No location at a size the limit allows
function startingChoice(): MapChoice {
  const { display, size } = props.place.map
  return display === null || size === null ? { display: 'off', size: props.map.limit.size ?? 8 } : { display, size }
}

watch(
  open,
  (isOpen) => {
    if (!isOpen) return
    choice.value = startingChoice()
    openings.value += 1
    error.value = ''
    asking.value = false
  },
  { immediate: true },
)

// The question's words, for a listed place going between an area and its street block; null when nothing is asked
function question(): string | null {
  const { display, listed } = props.place.map
  if (!listed) return null
  const kind = display === 'area' ? 'an approximate location' : display === 'exact' ? 'its street block' : null
  const between =
    (display === 'area' && choice.value.display === 'exact') || (display === 'exact' && choice.value.display === 'area')
  if (!between || kind === null) return null
  return (
    `This place has been shown as ${kind}. Someone who saw both can put them together, which narrows down where ` +
    'the device is. Change it?'
  )
}

const questionText = ref('')

function save() {
  const text = question()
  if (text === null) {
    void send()
    return
  }
  questionText.value = text
  asking.value = true
}

// The question closing puts the focus back on Save: the dialog behind it has no activator for Vuetify to return it to
watch(asking, async (now) => {
  if (now) return
  await nextTick()
  saveButton.value?.$el?.focus()
})

async function send() {
  saving.value = true
  error.value = ''
  try {
    const { data } = await api.PUT('/api/v1/surveys/{survey_id}/map', {
      params: { path: { survey_id: props.place.id } },
      body: { display: choice.value.display, size: choice.value.size },
    })
    emit('saved', data as SurveyOut)
    open.value = false
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 409 && failure.code === 'map_off') {
      emit('refused', failure.message)
      emit('stale')
      open.value = false
    } else {
      error.value = messageOf(failure)
      // A 409, a 422 (a choice finer than the server receives, which a current page never sends: the server's choice
      // changed elsewhere), and a server failure all mean the page may be out of date
      if (failure instanceof ApiError && (failure.status === 409 || failure.status === 422 || failure.status >= 500))
        emit('stale')
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" persistent scrollable max-width="560" aria-label="Public map">
    <v-card color="surface" rounded="lg">
      <v-card-title class="text-h6 text-wrap text-break pt-4">
        Public map: {{ place.description ?? 'No description' }}
      </v-card-title>
      <v-card-text>
        <PlaceMapChoice
          :key="openings"
          v-model="choice"
          :place-id="place.id"
          :areas="place.areas"
          :limit="map.limit"
          :target="map.target"
          :unit="unit"
          :used-place="place.status === 'used'"
          :disabled="saving"
        />
      </v-card-text>
      <div v-if="error" class="px-6 pb-2">
        <v-alert type="error">{{ error }}</v-alert>
      </div>
      <v-card-actions class="px-4 pb-4">
        <v-spacer />
        <v-btn variant="text" min-height="44" :disabled="saving" @click="open = false">Cancel</v-btn>
        <v-btn ref="saveButton" color="primary" variant="flat" min-height="44" :loading="saving" @click="save">
          Save
        </v-btn>
      </v-card-actions>
      <ConfirmDialog
        v-model="asking"
        title="Change how it shows?"
        :text="questionText"
        confirm-text="Change it"
        confirm-color="primary"
        @confirm="send"
      />
    </v-card>
  </v-dialog>
</template>
