<!--
  The review before reference pictures go into a database download (POST /sharing/download with `pictures`). Opened from
  the Download your data card when its box is ticked; Continue hands the ticked ids back (`confirm`), and the card asks
  its question. Each time it opens it reads GET /pictures (every stored picture) and GET /surveys (the places'
  descriptions), so a picture deleted meanwhile is gone from the list, and shows every picture as a closed row, grouped
  by place: the place's description (its id when it has none), the groups in the order of their newest picture, newest
  first inside a group. A row is a `v-expansion-panel`, and more than one may be open; its content isn't rendered until
  it is first opened, so a closed row loads no image, and a device with many pictures loads only the ones the
  administrator opens. Opened, a row is PictureViews (the mark's line, both views, the restart note) and the tick
  "Include this picture. I have looked at both views.", which can't be set until both views have loaded and stays off
  when one fails: the tick is the only step between a stored picture and its leaving the device. Nothing starts ticked,
  a `person` picture included (its heading has a warning icon, since every row is closed), and there is no control that
  ticks several. A row's heading says "Included" once ticked. Closing the dialog, or opening it again, clears every
  tick and every open row. For a copy with an approximate location or none, a line says the pictures show the street.
  A list that can't be read shows the API's message and asks the administrator to close this and try again.
-->
<script setup lang="ts">
import { mdiAlert, mdiCheck } from '@mdi/js'
import { computed, reactive, ref, watch } from 'vue'
import { api, messageOf } from '../../api/client'
import PictureViews from '../location/PictureViews.vue'
import { pictureTime, reasonWords, type PictureOut } from '../location/pictures'

const TITLE = 'Choose the pictures that leave the device with this download'
const INTRO =
  "Each picture shows your street and whoever was in view. Open a picture, look at both views, and tick it to include it. A picture you don't tick stays on the device and out of the download."
const STREET =
  'These pictures show the street. Whoever has them may be able to tell where the unit is, whatever location the copy carries.'
const TICK = 'Include this picture. I have looked at both views.'
const WAITING = 'You can tick this once both views have loaded.'
const TRY_AGAIN = 'Close this and try again.'
const NONE_STORED = 'No reference picture is stored on this device.'
const PERSON = 'Frigate was tracking a person.'

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{ location: 'none' | 'approximate' | 'exact' }>()
const emit = defineEmits<{ confirm: [ids: string[]] }>()

const stored = ref<PictureOut[]>([])
const descriptions = ref<Record<string, string | null>>({})
const loading = ref(false)
const error = ref('')
const ticked = ref<string[]>([])
const openRows = reactive<Record<string, string[]>>({}) // a group's opened rows
const ready = reactive<Record<string, boolean>>({}) // a row's two views have loaded
const failed = reactive<Record<string, boolean>>({}) // a row's view failed
let latest = 0

// The groups, by the place's newest picture; newest first inside each
const groups = computed(() => {
  const newest = [...stored.value].sort((a, b) => Date.parse(b.taken_at) - Date.parse(a.taken_at))
  const places = new Map<string, PictureOut[]>()
  for (const picture of newest) places.set(picture.survey_id, [...(places.get(picture.survey_id) ?? []), picture])
  return [...places].map(([key, pictures]) => ({ key, title: descriptions.value[key] || key, pictures }))
})
const order = computed(() => groups.value.flatMap((group) => group.pictures.map((picture) => picture.id)))
const count = computed(() => ticked.value.length)

function clear() {
  ticked.value = []
  for (const record of [openRows, ready, failed] as Record<string, unknown>[]) {
    for (const key of Object.keys(record)) delete record[key]
  }
}

async function load() {
  const mine = ++latest
  stored.value = []
  error.value = ''
  loading.value = true
  try {
    const [pictures, places] = await Promise.all([api.GET('/api/v1/pictures'), api.GET('/api/v1/surveys')])
    if (mine !== latest) return
    stored.value = pictures.data!.pictures
    descriptions.value = Object.fromEntries(places.data!.surveys.map((place) => [place.id, place.description]))
  } catch (caught) {
    if (mine === latest) error.value = messageOf(caught)
  } finally {
    if (mine === latest) loading.value = false
  }
}

// Each opening starts from nothing, and so does each closing
watch(
  open,
  (now) => {
    clear()
    if (now) void load()
    else latest += 1
  },
  { immediate: true },
)

const toggle = (id: string, on: boolean | null) => {
  ticked.value = ticked.value.filter((one) => one !== id)
  if (on && ready[id]) ticked.value.push(id)
}
const setReady = (id: string, value: boolean) => {
  ready[id] = value
}
// A view that fails takes its row's tick away
const setFailed = (id: string, value: boolean) => {
  failed[id] = value
  if (value) ticked.value = ticked.value.filter((one) => one !== id)
}

function confirm() {
  const ids = order.value.filter((id) => ticked.value.includes(id))
  emit('confirm', ids)
  open.value = false
}
</script>

<template>
  <v-dialog v-model="open" max-width="720" scrollable :aria-label="TITLE">
    <v-card color="surface" rounded="lg">
      <v-card-title class="text-h6 text-wrap pt-4">{{ TITLE }}</v-card-title>
      <v-card-text>
        <p class="text-body-1 mb-4">{{ INTRO }}</p>
        <v-alert v-if="props.location !== 'exact'" type="info" variant="tonal" class="mb-4 text-body-2" data-street>
          {{ STREET }}
        </v-alert>
        <v-progress-linear v-if="loading" indeterminate color="primary" aria-label="Reading the pictures" />
        <v-alert v-else-if="error" type="error" data-error>
          {{ error }} {{ TRY_AGAIN }}
        </v-alert>
        <p v-else-if="!groups.length" class="text-body-1 mb-0">{{ NONE_STORED }}</p>
        <template v-else>
          <section v-for="group in groups" :key="group.key" class="mb-4" data-group>
            <h3 class="text-subtitle-1 font-weight-medium text-break mb-2">{{ group.title }}</h3>
            <v-expansion-panels
              multiple
              :model-value="openRows[group.key] ?? []"
              @update:model-value="openRows[group.key] = $event"
            >
              <v-expansion-panel v-for="picture in group.pictures" :key="picture.id" :value="picture.id" :data-picture="picture.id">
                <v-expansion-panel-title>
                  <div class="d-flex align-center w-100">
                    <div class="d-flex flex-column ga-1 me-2">
                      <div class="d-flex flex-wrap align-baseline gc-3">
                        <span class="text-body-1 font-weight-medium">{{ pictureTime(picture) }}</span>
                        <span class="text-body-2 text-secondary text-break">{{ picture.camera }}</span>
                      </div>
                      <span class="text-body-2">{{ reasonWords(picture.reason) }}</span>
                      <span v-if="ticked.includes(picture.id)" class="text-body-2 text-primary font-weight-medium">
                        <v-icon :icon="mdiCheck" size="small" class="me-1" />Included
                      </span>
                    </div>
                    <v-icon
                      v-if="picture.mark === 'person'"
                      :icon="mdiAlert"
                      color="warning"
                      class="ms-auto me-2"
                      role="img"
                      :aria-label="PERSON"
                      data-person
                    />
                  </div>
                </v-expansion-panel-title>
                <v-expansion-panel-text>
                  <PictureViews
                    :picture="picture"
                    :ready="ready[picture.id] ?? false"
                    :failed="failed[picture.id] ?? false"
                    @update:ready="setReady(picture.id, $event)"
                    @update:failed="setFailed(picture.id, $event)"
                  />
                  <v-checkbox
                    :model-value="ticked.includes(picture.id)"
                    :label="TICK"
                    :disabled="!ready[picture.id] && !ticked.includes(picture.id)"
                    :hint="!ready[picture.id] && !failed[picture.id] ? WAITING : ''"
                    :persistent-hint="!ready[picture.id] && !failed[picture.id]"
                    :hide-details="ready[picture.id] || failed[picture.id]"
                    color="primary"
                    @update:model-value="toggle(picture.id, $event)"
                  />
                </v-expansion-panel-text>
              </v-expansion-panel>
            </v-expansion-panels>
          </section>
        </template>
      </v-card-text>
      <v-card-actions class="flex-wrap px-4 pb-4">
        <p v-if="groups.length" class="text-body-2 mb-0" data-count>{{ count }} of {{ stored.length }} included</p>
        <v-spacer />
        <v-btn variant="text" min-height="44" @click="open = false">Close</v-btn>
        <v-btn color="primary" variant="flat" min-height="44" :disabled="count === 0" @click="confirm">Continue</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<style scoped>
/* A phone has no room to spare: the views take the row's width, so a person in view can be seen */
:deep(.v-expansion-panel-text__wrapper) {
  padding-inline: 8px;
}
</style>
