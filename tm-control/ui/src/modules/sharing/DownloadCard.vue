<!--
  The Download your data card at the top of the Sharing page, for admins: the database's size, the control that asks
  which location the copy carries, and one Download button. The control (`LocationChoice`) is where the copy's kinds
  are made: no location, an approximate one of five sizes, or the exact one. It starts at an approximate location of
  the database's own size (8) whenever the page opens, and the choice is the card's own state, as are the error, the
  open section, and "started": the page reads its state again after a save and after "I've reviewed this", and a new
  `facts` changes none of them.
  Download asks first, in a question whose words depend on the choice. Either way it asks the one route,
  POST /sharing/download, with the choice; the answer is a link, which the browser opens (openDownload) and the device
  then makes the copy, which can take minutes. Once a download has started, Download and the control stay off until
  the page is reloaded, because each download makes a full copy of the database on the device.
  Under the control, "What this copy holds" is closed until it is opened. Opened, and again whenever the choice
  changes while it is open, it asks GET /sharing/download/preview for the rows the copy would hold and shows them as
  small tables. A failed read shows the API's message in the section and leaves the rest of the card working.
  When the device stores reference pictures, the card counts them and says they aren't part of this download (they are
  downloaded or deleted one at a time, under each place on the Location page).
-->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import { areaWords, type Choice } from '../../components/areas'
import { openDownload } from '../../components/download'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import LocationChoice from '../../components/LocationChoice.vue'
import StatusCard from '../../components/StatusCard.vue'
import { savedUnit } from '../location/lengths'
import { sizeWords } from './size'

type DownloadFacts = components['schemas']['DownloadFacts']
type CopyPreview = components['schemas']['CopyPreview']

const props = defineProps<{ facts: DownloadFacts }>()

const SUBTITLE = "Save a copy of this device's database on the computer or phone you're using. Nothing is uploaded."

// The words the control and the section ask for, which depend on where they sit
const NONE_NOTE = "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "The copy holds an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_SIZES_NOTE = 'No place this device has been at has a location yet, so the copy holds the database as it is.'
const NO_EXACT = 'No place this device has been at has an exact location yet.'
const DASH = '\u2014'

const WHAT_IT_HOLDS =
  "The file holds everything in this device's database: the events, radar readings, and air quality readings it recorded, its deployments, its watch log and setup history, and any comments."
const COPY_FIRST = 'The device makes a copy first, so the download can take a few minutes to start.'
const NO_MEDIA = 'The file holds no pictures or video, and no passwords or tokens.'
// The exact copy's warning, which the Location page showed before the button moved here, is word for word in `question`
const CLOSER = 'Give the copy only to someone who may know where the device is that closely.'

const choice = ref<Choice>({ location: 'approximate', size: 8 }) // whenever the page opens
const detailsOpen = ref(false)
const asking = ref(false)
const sending = ref(false)
const error = ref('')
const started = ref<'' | Choice['location']>('') // set once the request is answered; stays set until the page is reloaded

// Read once, when the card is set up: miles first for feet, metric first for metres
const unit = savedUnit()

// The size the card asks for. With no sizes offered (no place has a location, or the page read the state again after
// the last one was removed) an approximate copy is the database's own size, 8, whatever size was chosen before; the
// chosen size is kept, so it comes back with the sizes.
const size = computed(() => (props.facts.areas.length === 0 ? 8 : choice.value.size))

// An area's width in words for that size; null only when no sizes are offered, and size 8's words have no width
const width = computed(() => {
  const area = props.facts.areas.find((a) => a.size === size.value)
  return area ? areaWords(area.across_m, unit) : null
})
const exactOff = computed(() => (props.facts.exact_places === 0 ? NO_EXACT : undefined))

// The stored reference pictures are counted here and said to be outside this download: they are downloaded or deleted,
// one at a time, under each place on the Location page
const PICTURES_NOTE =
  "They aren't part of this download. Download or delete them under each place on the Location page."
const items = computed(() => [
  ...(props.facts.database_bytes === null
    ? []
    : [{ label: 'Database size', value: sizeWords(props.facts.database_bytes) }]),
  ...(props.facts.pictures > 0
    ? [{ label: 'Reference pictures stored', value: String(props.facts.pictures), note: PICTURES_NOTE }]
    : []),
])

// The copy's file ends in this name, by kind (the Dashboard's plain download is `tmdb`)
const FILE_KINDS = { none: 'no', approximate: 'approximate', exact: 'exact' } as const
const fileName = computed(() => (started.value ? `tmdb-${FILE_KINDS[started.value]}-locations.tar.gz` : ''))

// What the copy holds, in one sentence
const holds = computed(() => {
  const { location } = choice.value
  if (location === 'none') return "No location: each place's latitude and longitude are left out."
  if (location === 'exact') return "Each place's location rounded to about 1 km (0.6 mi), and its exact location."
  if (size.value === 8) return "Each place's location rounded to about 1 km (0.6 mi), as the database stores it."
  if (size.value === 32) return `A ${width.value} area that holds the device, and no rounded location.`
  return `Each place's location rounded to about 1 km (0.6 mi), and a ${width.value} area that holds the device.`
})

// A paragraph of the question as pieces: a plain string stays as it is and `[text]` is put in bold. The words are the
// same with or without the bold; it marks the part that changes with the choice.
type Piece = { text: string; bold?: boolean }
const say = (...parts: (string | [string])[]): Piece[] =>
  parts.map((part) => (typeof part === 'string' ? { text: part } : { text: part[0], bold: true }))
// The last sentence of an approximate copy's question
const NO_EXACT_BOLD = say('The file holds ', ['no exact location'], ', no pictures or video, and no passwords or tokens.')

// The question: what the file holds first, the copy's first-step last, and between them what depends on the choice
const question = computed(() => {
  const { location } = choice.value
  let title = 'Download the database with approximate locations?'
  let between: (string | Piece[])[]
  if (location === 'none') {
    title = 'Download the database without locations?'
    between = [
      say(
        'This copy holds ',
        ['no location'],
        ": each place's latitude and longitude are left out. Each place's id and time zone stay. The database on this device still stores each location rounded to about 1 km (0.6 mi).",
      ),
      NO_MEDIA,
    ]
  } else if (location === 'exact') {
    title = 'Download the database with exact locations?'
    between = [
      say(
        'This copy of the database includes ',
        ['the exact location'],
        ' of each place the device has been at. The database on this device keeps its rounded locations. Give the copy only to someone who should know where the device was.',
      ),
      NO_MEDIA,
    ]
  } else if (size.value === 8) {
    between = [
      say(
        "Each place's location is in it ",
        ['rounded to about 1 km (0.6 mi)'],
        ', as the database stores it. The file holds ',
        ['no exact location'],
        ', no pictures or video, and no passwords or tokens.',
      ),
    ]
  } else if (size.value === 32) {
    between = [
      say(
        'This copy holds, for each place the device has been at, an area ',
        [width.value ?? ''],
        ' across that holds the device. ',
        ['The rounded location is left out'],
        ', because it is closer than that.',
      ),
      NO_EXACT_BOLD,
    ]
  } else {
    between = [
      say(
        'This copy adds, for each place the device has been at, an area ',
        [width.value ?? ''],
        ` across that holds the device. That is closer than the rounded location the database stores. ${CLOSER}`,
      ),
      NO_EXACT_BOLD,
    ]
  }
  return { title, paragraphs: [WHAT_IT_HOLDS, ...between, COPY_FIRST] }
})

async function download() {
  sending.value = true
  error.value = ''
  const { location } = choice.value
  try {
    const { data } = await api.POST('/api/v1/sharing/download', { body: { location, size: size.value } })
    openDownload(data!.url)
    started.value = location
  } catch (caught) {
    error.value = messageOf(caught)
  } finally {
    sending.value = false
  }
}

// What this copy holds. Only the latest answer is kept, so a slow answer to an earlier choice never replaces it.
const preview = ref<CopyPreview | null>(null)
const previewError = ref('')
const reading = ref(false)
let latest = 0

async function readPreview() {
  const mine = ++latest
  const { location } = choice.value
  preview.value = null
  previewError.value = ''
  reading.value = true
  try {
    const { data } = await api.GET('/api/v1/sharing/download/preview', { params: { query: { location, size: size.value } } })
    if (mine === latest) preview.value = data!
  } catch (caught) {
    if (mine === latest) previewError.value = messageOf(caught)
  } finally {
    if (mine === latest) reading.value = false
  }
}

// Asked when the section opens and when the choice changes while it is open; closed, nothing is asked
watch([detailsOpen, () => choice.value.location, size], ([open]) => {
  if (open) void readPreview()
})

const more = computed(() => {
  const count = preview.value?.more_places ?? 0
  return count > 0 ? `and ${count} more ${count === 1 ? 'place' : 'places'}` : ''
})
</script>

<template>
  <StatusCard title="Download your data" :subtitle="SUBTITLE" :items="items">
    <h3 class="text-subtitle-1 font-weight-medium mt-4 mb-1">Location in this copy</h3>
    <LocationChoice
      v-model="choice"
      v-model:details-open="detailsOpen"
      label="Location in this copy"
      :areas="facts.areas"
      :unit="unit"
      :none-note="NONE_NOTE"
      :area-note="AREA_NOTE"
      :no-sizes-note="NO_SIZES_NOTE"
      :exact-off="exactOff"
      details-title="What this copy holds"
      :disabled="started !== ''"
    >
      <p class="text-body-2 mb-3">{{ holds }}</p>
      <v-progress-linear v-if="reading" indeterminate color="primary" aria-label="Reading what the copy holds" />
      <v-alert v-else-if="previewError" type="error" density="compact">{{ previewError }}</v-alert>
      <template v-else-if="preview">
        <!-- Out to the panel's edges, because a phone has no room to spare -->
        <div class="mx-n6">
          <v-table v-for="table in preview.tables" :key="table.name" density="compact" class="copy-rows mb-3">
            <caption class="text-body-2 text-secondary text-start px-2 py-2">
              {{ table.name }}
            </caption>
            <thead>
              <tr>
                <th v-for="column in table.columns" :key="column" class="text-caption">
                  <!-- A column's name can break after an underscore, so a phone keeps more columns in view -->
                  <template v-for="(part, at) in column.split(/(?<=_)/)" :key="at">{{ part }}<wbr /></template>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, index) in table.rows" :key="index">
                <td v-for="(cell, at) in row" :key="at" class="text-no-wrap text-caption">{{ cell === null ? DASH : cell }}</td>
              </tr>
            </tbody>
          </v-table>
        </div>
        <p v-if="more" class="text-body-2 mb-0">{{ more }}</p>
      </template>
    </LocationChoice>
    <v-btn
      color="primary"
      variant="flat"
      size="large"
      class="mt-4"
      :loading="sending"
      :disabled="sending || started !== ''"
      @click="asking = true"
    >
      Download
    </v-btn>
    <v-alert v-if="error" type="error" class="mt-4">{{ error }}</v-alert>
    <v-alert v-if="started" type="info" class="mt-4">
      The device is making a copy of the database. The download starts by itself when the copy is ready, which can take a
      few minutes for a large database. The file's name ends in {{ fileName }}.
    </v-alert>
    <!-- A download changes nothing on the device, so the question's button is the primary colour, not a warning one -->
    <ConfirmDialog
      v-model="asking"
      :title="question.title"
      :paragraphs="question.paragraphs"
      confirm-text="Download"
      confirm-color="primary"
      @confirm="download"
    />
  </StatusCard>
</template>

<style scoped>
/* The tables are the database's own columns, and four of them are wide on a phone: closer cells keep more in view,
   and the table scrolls sideways for the rest */
.copy-rows :deep(.v-table__wrapper > table > thead > tr > th),
.copy-rows :deep(.v-table__wrapper > table > tbody > tr > td) {
  padding-inline: 8px;
}
</style>
