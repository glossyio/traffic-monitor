<!--
  The Download your data card at the top of the Sharing page, for admins: the database's size, the control that asks
  which location the copy carries, and one Download button. The control (`LocationChoice`) is where the copy's kinds
  are made: no location, an approximate one of five sizes, or the exact one. It starts at the device's default
  (`defaultChoice`, from GET /sharing's `default`, never the exact location) whenever the page opens, shown as a line
  with a box, "Different for this copy", that opens the choices. The choice is the card's own state, as are the error,
  the open section, and "started": the page reads its state again after a save and after "I've reviewed this", and a
  new `facts` changes none of them. An unticked box follows a default that changes; a ticked one keeps its choice.
  With `byFile` (sharing by file is in force) one line above the control says the copy is how the data leaves.
  Download asks first, in a question whose words depend on the choice. Either way it asks the one route,
  POST /sharing/download, with the choice; the answer is a link, which the browser opens (openDownload) and the device
  then makes the copy, which can take minutes. Once a download has started, the card shows the wait (`WaitingLine`)
  with the time so far, until the web proxy would have given up on the copy; nothing tells the page when the browser
  starts saving the file. Once the line stops, the sentence under it no longer says that the time keeps counting.
  Download and the control stay off until the page is reloaded, because each download makes a full copy of the database
  on the device.
  When the device would put the public map's choices in the file (`facts.map_choices`) and the copy has a location,
  the question adds a paragraph that says so, after the location's and the pictures' and before the copy-first sentence.
  Under the control, "What this copy holds" is closed until it is opened. Opened, and again whenever the choice
  changes while it is open, it asks GET /sharing/download/preview for the rows the copy would hold and shows them as
  small tables. A failed read shows the API's message in the section and leaves the rest of the card working.
  Under the control, a box "Include reference pictures (n stored)" (off whenever the page opens; greyed, with its line,
  when none is stored). With it ticked, Download opens ArchivePictures, where the administrator opens, looks at, and
  ticks each picture that leaves; its Continue hands the ids back and the question follows, with words that name the
  count. Confirming posts `pictures` and `looked: true` with the choice, only when the review gave at least one id.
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
import WaitingLine from '../../components/WaitingLine.vue'
import { savedUnit } from '../location/lengths'
import ArchivePictures from './ArchivePictures.vue'
import { sizeWords } from './size'

type DownloadFacts = components['schemas']['DownloadFacts']
type CopyPreview = components['schemas']['CopyPreview']

const props = defineProps<{ facts: DownloadFacts; defaultChoice: Choice; byFile?: boolean }>()

// Said above the control while sharing is by file, where this card is the way the data leaves
const BY_FILE = 'You share by file. Download a copy here and send it yourself.'
const SUBTITLE = "Save a copy of this device's database on the computer or phone you're using. Nothing is uploaded."

// The words the control and the section ask for, which depend on where they sit
const NONE_NOTE = "Left out of this copy; this device's database still stores about 1 km, or 0.6 mi."
const AREA_NOTE =
  "The copy holds an area this size for each place. The device is somewhere in it, and can be near its edge. Widths are for this device's latitude."
const NO_SIZES_NOTE = 'No place this device has been at has a location yet, so the copy holds the database as it is.'
const NO_EXACT = 'No place this device has been at has an exact location yet.'
const DASH = '\u2014'

const WHAT_IT_HOLDS =
  "The file holds everything in this device's database: the events, radar readings, and air quality readings it recorded, its deployments, and its watch log and setup history."
const COPY_FIRST = 'The device makes a copy first, so the download can take a few minutes to start.'
// Said only for a copy with a location, when GET /sharing's `download.map_choices` says the file would hold them
const MAP_CHOICES =
  "It also holds what you chose for the public map: whether the map is on, the kind of server that choice is for, and the places you chose to show, none more exactly than this copy's location."
// The wait after a download has started, and how long the card counts it: `proxy_read_timeout` in
// container/revproxy/tm/locations/storefiles.conf.j2, held together by script/tests/test_download_wait_limit.py
const MAKING = 'Making the copy. This can take a few minutes for a large database.'
const WAIT_LIMIT_S = 30 * 60
const PICTURES_WHEN_TICKED = 'You choose the pictures, and look at each one, after you press Download.'
const NO_PICTURES = 'No reference picture is stored on this device.'
// The exact copy's warning, which the Location page showed before the button moved here, is word for word in `question`
const CLOSER = 'Give the copy only to someone who may know where the device is that closely.'

const choice = ref<Choice>({ ...props.defaultChoice }) // whenever the page opens
const detailsOpen = ref(false)
const asking = ref(false)
const reviewing = ref(false) // the review of the reference pictures
const withPictures = ref(false) // the box
const chosen = ref<string[]>([]) // the ids the review handed back
const sending = ref(false)
const error = ref('')
const started = ref<'' | Choice['location']>('') // set once the request is answered; stays set until the page is reloaded
const startedPictures = ref(false) // whether the download that started had pictures
const waitStopped = ref(false) // whether the waiting line reached its limit, so no time is shown any more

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

// The box is off when none is stored, whatever it was before the page read the state again
const stored = computed(() => props.facts.pictures)
const picturesOn = computed(() => withPictures.value && stored.value > 0)
const items = computed(() =>
  props.facts.database_bytes === null ? [] : [{ label: 'Database size', value: sizeWords(props.facts.database_bytes) }],
)

// The copy's file ends in this name, by kind (the Dashboard's plain download is `tmdb`)
const FILE_KINDS = { none: 'no', approximate: 'approximate', exact: 'exact' } as const
const fileName = computed(() =>
  started.value
    ? `tmdb-${FILE_KINDS[started.value]}-locations${startedPictures.value ? '-with-pictures' : ''}.tar.gz`
    : '',
)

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
const noExactBold = (media: string) =>
  say('The file holds ', ['no exact location'], `, ${media}, and no passwords or tokens.`)
const pluralPictures = (n: number) => `${n} reference ${n === 1 ? 'picture' : 'pictures'}`

// The question: what the file holds first, the copy's first-step last, and between them what depends on the choice
const question = computed(() => {
  const { location } = choice.value
  const pictures = picturesOn.value ? chosen.value.length : 0
  // The archive holds pictures only when some were chosen, and then it says so in its own paragraph
  const media = pictures > 0 ? 'no video' : 'no pictures or video'
  const noMedia = `The file holds ${media}, and no passwords or tokens.`
  const words = pluralPictures(pictures)
  let title = `Download the database with approximate locations${pictures > 0 ? ` and ${words}` : ''}?`
  let between: (string | Piece[])[]
  if (location === 'none') {
    title = `Download the database without locations${pictures > 0 ? `, with ${words}` : ''}?`
    between = [
      say(
        'This copy holds ',
        ['no location'],
        ": each place's latitude and longitude are left out. Each place's id and time zone stay. The database on this device still stores each location rounded to about 1 km (0.6 mi).",
      ),
      noMedia,
    ]
  } else if (location === 'exact') {
    title = `Download the database with exact locations${pictures > 0 ? ` and ${words}` : ''}?`
    between = [
      say(
        'This copy of the database includes ',
        ['the exact location'],
        ' of each place the device has been at. The database on this device keeps its rounded locations. Give the copy only to someone who should know where the device was.',
      ),
      noMedia,
    ]
  } else if (size.value === 8) {
    between = [
      say(
        "Each place's location is in it ",
        ['rounded to about 1 km (0.6 mi)'],
        ', as the database stores it. The file holds ',
        ['no exact location'],
        `, ${media}, and no passwords or tokens.`,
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
      noExactBold(media),
    ]
  } else {
    between = [
      say(
        'This copy adds, for each place the device has been at, an area ',
        [width.value ?? ''],
        ` across that holds the device. That is closer than the rounded location the database stores. ${CLOSER}`,
      ),
      noExactBold(media),
    ]
  }
  if (pictures > 0) {
    between.push(
      `It also holds the ${words} you included, in a folder named reference-pictures. Each has its two views, a data file, and a drawing of the zones.`,
    )
  }
  if (props.facts.map_choices && location !== 'none') between.push(MAP_CHOICES)
  return { title, paragraphs: [WHAT_IT_HOLDS, ...between, COPY_FIRST] }
})

// Download: the review of the pictures when the box is ticked, else the question. Each review starts from nothing.
function ask() {
  if (picturesOn.value) {
    chosen.value = []
    reviewing.value = true
  } else {
    asking.value = true
  }
}

// The review's Continue: the ids it holds, and then the question
function chose(ids: string[]) {
  chosen.value = ids
  asking.value = true
}

async function download() {
  sending.value = true
  error.value = ''
  const { location } = choice.value
  const pictures = picturesOn.value ? chosen.value : []
  try {
    const { data } = await api.POST('/api/v1/sharing/download', {
      body: { location, size: size.value, ...(pictures.length ? { pictures, looked: true } : {}) },
    })
    openDownload(data!.url)
    started.value = location
    startedPictures.value = pictures.length > 0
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
    <p v-if="byFile" class="text-body-1 mt-4" data-part="by-file">{{ BY_FILE }}</p>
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
      :default-choice="defaultChoice"
      different-label="Different for this copy"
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
    <v-checkbox
      :model-value="picturesOn"
      :label="`Include reference pictures (${stored} stored)`"
      :disabled="stored === 0 || started !== ''"
      :hint="stored === 0 ? NO_PICTURES : picturesOn ? PICTURES_WHEN_TICKED : ''"
      :persistent-hint="stored === 0 || picturesOn"
      :hide-details="stored > 0 && !picturesOn"
      color="primary"
      class="mt-2"
      @update:model-value="withPictures = !!$event"
    />
    <v-btn
      color="primary"
      variant="flat"
      size="large"
      class="mt-4"
      :loading="sending"
      :disabled="sending || started !== ''"
      @click="ask"
    >
      Download
    </v-btn>
    <v-alert v-if="error" type="error" class="mt-4">{{ error }}</v-alert>
    <div v-if="started" class="mt-4" data-part="waiting">
      <WaitingLine :text="MAKING" :limit-seconds="WAIT_LIMIT_S" @stopped="waitStopped = true">
        <template #stopped>
          This page stopped counting after 30 minutes. If this browser didn't start the download, look at the
          <router-link to="/status" class="text-primary">Status page</router-link>, then reload this page and try again.
        </template>
      </WaitingLine>
      <p class="text-body-2 text-secondary mt-2">
        The download starts by itself when the copy is ready. Look for it in this browser's downloads: this page isn't
        told when it starts<template v-if="!waitStopped">, so the time above keeps counting</template>. The file's name
        ends in {{ fileName }}.
      </p>
      <p class="text-body-2 text-secondary mt-2">
        Download and the choices above stay off until you reload this page, because each download makes a full copy of
        the database on the unit.
      </p>
    </div>
    <!-- A download changes nothing on the device, so the question's button is the primary colour, not a warning one -->
    <ConfirmDialog
      v-model="asking"
      :title="question.title"
      :paragraphs="question.paragraphs"
      confirm-text="Download"
      confirm-color="primary"
      @confirm="download"
    />
    <ArchivePictures v-model:open="reviewing" :location="choice.location" @confirm="chose" />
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
