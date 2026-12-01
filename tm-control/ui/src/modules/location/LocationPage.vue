<!--
  The Location page (GET /surveys), for admins only: the place the unit is at now, the places this unit knows, one
  panel each, and last the precision the database stores locations at (PUT /surveys/precision), its header and reason
  always in view and its choices in a closed panel. Opening a place's panel asks for its events and deployments
  (GET /surveys/{id}/events and /deployments). A place can be added, and a planned one edited, in PlaceForm's dialog.
  "Deploy here" on a planned place, or "Re-deploy here" on a used one, opens DeployReview to move the unit there;
  "Mounting" on the place in use opens the Mounting page, where its headings and mounting change. While a sensor of the
  place in use has mounting values from the last time the unit was there (GET /surveys/{id}/mounting), the card says
  so. A used place or the place in use can have its location, or an ended deployment's heading, corrected in
  CorrectDialog. "Time zone" on a used place or the place in use opens TimeZoneDialog
  (PUT /surveys/{id}/timezone). "Import places" adds
  planned places from a CSV in ImportPlaces. A planned or used place can be deleted (DELETE /surveys/{id}) after a
  confirmation; the place in use can't. "Exact locations" saves the places' exact locations as a CSV (GET /surveys/export)
  after a confirmation. The download of a database copy that holds them is on the Sharing page (Download your data),
  which the "Exact locations" and Precision paragraphs link to.
  A place's panel also lists its stored reference pictures (GET /pictures?survey_id=, asked for when the panel opens,
  like the events), and the line above the places says how many the device stores: the sum of the places' own counts,
  which the page reads again after a delete, a keep, or a change of the switch for keeping pictures. The same answer
  carries the takes the device will try (`waiting`), which the panel shows a line for. The place in use offers Take a
  reference picture for each of its enabled cameras, which PlacePictures opens.
-->
<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import ConfirmDialog from '../../components/ConfirmDialog.vue'
import { saveBlob } from '../../components/download'
import { ago } from '../../components/relative-time'
import StatusCard from '../../components/StatusCard.vue'
import {
  PRECISIONS,
  deployWords,
  formatExact,
  formatStored,
  isCoarser,
  type Precision,
} from './coordinates'
import CorrectDialog from './CorrectDialog.vue'
import DeployReview from './DeployReview.vue'
import { facing } from './heading'
import ImportPlaces from './ImportPlaces.vue'
import PlaceDetails, { type Details } from './PlaceDetails.vue'
import PlaceForm from './PlaceForm.vue'
import type { PictureOut, WaitingOut } from './pictures'
import TimeZoneDialog from './TimeZoneDialog.vue'
import { loadTimeZones } from './timezones'

type PlacesState = components['schemas']['PlacesState']
type SurveyOut = components['schemas']['SurveyOut']
type EventsOut = components['schemas']['EventsOut']
type DeploymentOut = components['schemas']['DeploymentOut']
type MountingState = components['schemas']['MountingState']
type PicturesState = components['schemas']['PicturesState']

const STATUS: Record<string, string> = { in_use: 'In use', planned: 'Planned', used: 'Used' }

const RECONCILE: Record<string, string> = {
  waiting_nodered:
    "Node-RED hasn't answered yet, so past places may be missing. The page checks again when you reload it.",
  config_unreadable:
    "Node-RED's config.yml couldn't be read, so the place in use may be missing. The Location check on the Status " +
    "page says what's wrong with the file.",
}

const SHARING_WORDS = {
  none: 'Not sharing',
  data: 'Sharing: data',
  exact: 'Sharing: data and the exact location',
}

const state = ref<PlacesState | null>(null)
// The unit's clock's time zone, which a place starts with; null when unknown, which includes an empty name
const clockTimeZone = computed(() => state.value?.clock_timezone || null)
const loadError = ref('')

function titleOf(place: SurveyOut) {
  return place.description ?? 'No description'
}

// The stored coordinates, padded to the precision's decimal places ("45.0", not "45")
function stored(place: SurveyOut) {
  const places = PRECISIONS.find((choice) => choice.value === state.value?.precision)?.places
  return formatStored(place.stored_lat, place.stored_lon, places)
}

function since(ms: number | null) {
  return ms === null ? 'Unknown' : ago((Date.now() - ms) / 1000)
}

// The place in use, as the card at the top
const inUse = computed(() => state.value?.surveys.find((place) => place.id === state.value?.in_use) ?? null)

// Where the map looks first when a place has no point yet: the place in use, when it has one
const centre = computed(() =>
  inUse.value && inUse.value.lat !== null && inUse.value.lon !== null
    ? { lat: inUse.value.lat, lon: inUse.value.lon }
    : null,
)

const cardItems = computed(() => {
  const place = inUse.value
  if (!place || !state.value) return []
  return [
    { label: 'Stored in the database', value: stored(place) },
    { label: 'Exact location', value: formatExact(place.lat, place.lon) },
    { label: 'Sharing', value: SHARING_WORDS[state.value.sharing] },
    ...state.value.sensors.map((sensor) => ({
      label: `Facing, ${sensor.sensor_name}`,
      value: facing(sensor.heading_deg),
    })),
  ]
})

// Whether a sensor of the place in use has values from last time that wait to be confirmed on the Mounting page. A
// mounting that can't be read says nothing here; the Mounting page says why. The last answer stays until the next
// arrives, and an answer that isn't the newest request's is dropped (a deploy's old place may answer last).
const mounting = ref<MountingState | null>(null)
const valuesWait = computed(() => mounting.value?.sensors.some((sensor) => sensor.previous !== null) ?? false)
let mountingRequests = 0

async function loadMounting(id: string | null) {
  const request = (mountingRequests += 1)
  let found: MountingState | null = null
  try {
    if (id !== null) {
      const { data } = await api.GET('/api/v1/surveys/{survey_id}/mounting', { params: { path: { survey_id: id } } })
      found = data as MountingState
    }
  } catch {
    found = null
  }
  if (request === mountingRequests) mounting.value = found
}

// Only the place the device made at first run, with no coordinates: most units never need more
const onlyDefault = computed(() => state.value?.surveys.length === 1 && state.value.surveys[0].lat === null)

// The precision's choices, a closed panel at the end of the page (`precisionOpen`) that names the device's choice. Rounding
// the rows already stored is offered only for a coarser choice: a finer one applies from the next deployment, because
// the rows can't get back what was rounded away. No location stored removes the location rather than rounding it, so it
// has words of its own.
const PRECISION_PANEL = 'precision'
const precisionOpen = ref<string | undefined>(undefined)
const precisionChoice = ref<Precision>('2')
const devicePrecision = computed(() => PRECISIONS.find((choice) => choice.value === state.value?.precision)?.title)
const removing = computed(() => precisionChoice.value === 'none')
const roundStored = ref(false)
const offerRound = computed(() => state.value !== null && isCoarser(precisionChoice.value, state.value.precision))
const finer = computed(() => state.value !== null && isCoarser(state.value.precision, precisionChoice.value))
const savingPrecision = ref(false)
const precisionResult = ref<{ text: string; error: boolean } | null>(null)
const confirmRound = ref(false)

function precisionChanged() {
  roundStored.value = false
  precisionResult.value = null
}

function askToSavePrecision() {
  if (offerRound.value && roundStored.value) confirmRound.value = true
  else void savePrecision()
}

async function savePrecision() {
  const round = offerRound.value && roundStored.value
  savingPrecision.value = true
  precisionResult.value = null
  try {
    const { data } = await api.PUT('/api/v1/surveys/precision', {
      body: { precision: precisionChoice.value, round_stored: round },
    })
    state.value = data as PlacesState
    precisionChoice.value = state.value.precision
    roundStored.value = false
    const removed = state.value.precision === 'none'
    const rows = removed ? 'no longer hold a location' : 'are rounded'
    precisionResult.value = { text: round ? `Saved. The rows already stored ${rows}.` : 'Saved.', error: false }
  } catch (error) {
    precisionResult.value = { text: messageOf(error), error: true }
    // A 502 is not reloaded: the file has the choice but the rows don't, and Save again is the way to finish
    if (error instanceof ApiError && error.status === 409) await load()
  } finally {
    savingPrecision.value = false
  }
}

// The exact locations as a file, after a confirmation: the CSV the API sends, saved under the name it gives
const confirmExport = ref(false)
const exporting = ref(false)
const exportError = ref('')

async function exportExact() {
  exporting.value = true
  exportError.value = ''
  try {
    const { data } = await api.GET('/api/v1/surveys/export', { parseAs: 'blob' })
    saveBlob(data as Blob, 'traffic-monitor-places.csv')
  } catch (error) {
    exportError.value = messageOf(error)
  } finally {
    exporting.value = false
  }
}

// The open panels, by place id. Opening a place's panel the first time asks for its events and deployments.
const UNASSIGNED = 'unassigned'
const open = ref<string[]>([])
const details = reactive<Record<string, Details>>({})

async function loadDetails(id: string) {
  details[id] = { events: null, deployments: null, error: '' }
  const path = { params: { path: { survey_id: id } } }
  try {
    const [events, deployments] = await Promise.all([
      api.GET('/api/v1/surveys/{survey_id}/events', path),
      api.GET('/api/v1/surveys/{survey_id}/deployments', path),
    ])
    details[id].events = events.data as EventsOut
    details[id].deployments = (deployments.data as { deployments: DeploymentOut[] }).deployments
  } catch (error) {
    details[id].error = messageOf(error)
  }
}

// A place's stored reference pictures, loaded with its other details. The list stays on show while it is read again.
const pictures = reactive<Record<string, { list?: PictureOut[]; waiting: WaitingOut[]; error: string }>>({})

async function loadPictures(id: string) {
  pictures[id] = { list: pictures[id]?.list, waiting: pictures[id]?.waiting ?? [], error: '' }
  try {
    const { data } = await api.GET('/api/v1/pictures', { params: { query: { survey_id: id } } })
    const state = data as PicturesState
    pictures[id] = { list: state.pictures, waiting: state.waiting, error: '' }
  } catch (error) {
    pictures[id] = { list: undefined, waiting: [], error: messageOf(error) }
  }
}

watch(open, (ids) => {
  for (const id of ids) {
    if (id === UNASSIGNED) continue
    if (!(id in details)) void loadDetails(id)
    if (!(id in pictures)) void loadPictures(id)
  }
})

// How many pictures the device stores: every place's own count
const pictureTotal = computed(() => state.value?.surveys.reduce((sum, place) => sum + place.pictures, 0) ?? 0)

// The enabled cameras' keys, for the place in use only: those are the ones the unit can take a picture of now
const cameras = computed(() =>
  (state.value?.sensors ?? []).filter((sensor) => sensor.sensor_type === 'cameras').map((sensor) => sensor.sensor_name),
)

// A delete or a keep changed a place's pictures: the counts and that place's list are read again
async function picturesChanged(id: string) {
  void loadPictures(id)
  await load()
}

// Deleting a place, after a confirmation. A used place's exact location goes with it; the database keeps the
// rounded location stored with its rows. Its stored reference pictures go too, and the confirmation counts them.
const deleting = ref<SurveyOut | null>(null)
const deleteOpen = computed({
  get: () => deleting.value !== null,
  set: (value: boolean) => {
    if (!value) deleting.value = null
  },
})
const deleteTitle = computed(() => {
  const place = deleting.value
  if (!place) return ''
  return place.description ? `Delete "${place.description}"?` : `Delete place ${place.id}?`
})
const deleteText = computed(() => {
  const place = deleting.value
  const count = place?.pictures ?? 0
  const pictures =
    count === 0
      ? ''
      : count === 1
        ? ' Its reference picture is deleted from the device with it.'
        : ` Its ${count} reference pictures are deleted from the device with it.`
  if (place?.status === 'used') {
    return (
      'Its exact location is deleted with it. The database keeps the rounded location stored with each of its ' +
      `records.${pictures} This can't be undone.`
    )
  }
  return `It's removed from the list of places.${pictures} This can't be undone.`
})
const working = ref<string | null>(null) // the id of the place being deleted
const placeErrors = reactive<Record<string, string>>({})
const listResult = ref('')

async function deletePlace() {
  const place = deleting.value
  if (!place) return
  working.value = place.id
  listResult.value = ''
  placeErrors[place.id] = ''
  try {
    await api.DELETE('/api/v1/surveys/{survey_id}', { params: { path: { survey_id: place.id } } })
    listResult.value = `Deleted ${place.description ? `"${place.description}"` : `place ${place.id}`}.`
    await load()
  } catch (error) {
    placeErrors[place.id] = messageOf(error)
  } finally {
    working.value = null
  }
}

// Adding a place, or editing a planned one, in PlaceForm's dialog
const formOpen = ref(false)
const editing = ref<SurveyOut | undefined>(undefined)

function openForm(place?: SurveyOut) {
  editing.value = place
  formOpen.value = true
}

// Deploying to a place, after DeployReview's review step. Once deployed, the list and the open panels' deployments
// are loaded again (`refresh`): the place is in use now, and the one it replaced has ended its deployments. `deployTo`
// keeps the last place after the dialog closes, so the dialog doesn't empty while it fades out; `reviews` counts the
// openings, so each one starts a fresh review.
const deployOpen = ref(false)
const deployTo = ref<SurveyOut | null>(null)
const reviews = ref(0)

function openReview(place: SurveyOut) {
  deployTo.value = place
  reviews.value += 1
  deployOpen.value = true
}

// Correcting a place's location, or one deployment's heading, in CorrectDialog. `correcting` keeps what was last
// corrected after the dialog closes, as `deployTo` does. Once corrected, the list and the open panels load again.
const correctOpen = ref(false)
const correcting = ref<{ kind: 'location' | 'heading'; place: SurveyOut; deployment?: DeploymentOut } | null>(null)

function openCorrection(kind: 'location' | 'heading', place: SurveyOut, deployment?: DeploymentOut) {
  correcting.value = { kind, place, deployment }
  correctOpen.value = true
}

// Setting a place's time zone in TimeZoneDialog. `timeZoning` keeps the place after the dialog closes, as `correcting`
// does. Once saved, the places load again: the panel's time zone comes from the list, not from the details.
const timeZoneOpen = ref(false)
const timeZoning = ref<SurveyOut | null>(null)

function openTimeZone(place: SurveyOut) {
  timeZoning.value = place
  timeZoneOpen.value = true
}

// Importing places from a CSV in ImportPlaces; `imports` counts the openings, so each one starts over
const importOpen = ref(false)
const imports = ref(0)

function openImport() {
  imports.value += 1
  importOpen.value = true
}

// The places and the open panels' details, loaded again after a deploy or a correction
async function refresh() {
  await load()
  for (const id of Object.keys(details)) delete details[id]
  for (const id of open.value) {
    if (id === UNASSIGNED) continue
    void loadDetails(id)
    void loadPictures(id)
  }
}

// The places, on opening the page and after a change. The precision's choice follows the device's; the open panels
// stay open, but for a place that's gone.
async function load() {
  loadError.value = ''
  try {
    const { data } = await api.GET('/api/v1/surveys')
    state.value = data as PlacesState
    precisionChoice.value = state.value.precision
    // Keep open only the panels whose place is still listed
    open.value = open.value.filter((id) => id === UNASSIGNED || state.value?.surveys.some((place) => place.id === id))
    void loadMounting(state.value.in_use)
  } catch (error) {
    loadError.value = messageOf(error)
  }
}

// The device's list of time zones, asked for once when the page opens and passed to every control. It doesn't hold up
// the page: with no list, a place still gets the unit's clock's time zone, and the controls say why the list is empty.
const timeZones = ref<string[]>([])
const timeZonesError = ref('')

async function loadTimeZoneList() {
  try {
    timeZones.value = await loadTimeZones()
  } catch (error) {
    timeZonesError.value = messageOf(error)
  }
}

onMounted(() => {
  void loadTimeZoneList()
  void load()
})
</script>

<template>
  <div>
    <h1 class="text-h5 text-primary mb-6">Location</h1>

    <v-alert v-if="loadError" type="error" class="mb-6">
      {{ loadError }}
      <template #append>
        <v-btn variant="text" @click="load">Try again</v-btn>
      </template>
    </v-alert>
    <v-progress-linear v-else-if="!state" indeterminate color="primary" />

    <template v-if="state">
      <v-alert v-if="state.reconcile !== 'done'" type="warning" class="mb-6">{{ RECONCILE[state.reconcile] }}</v-alert>
      <v-alert v-else-if="!state.nodered" type="warning" class="mb-6">
        Node-RED didn't answer, so the page can't say when each place was used.
      </v-alert>

      <StatusCard v-if="inUse" :title="titleOf(inUse)" :subtitle="['In use', inUse.id]" :items="cardItems">
        <div v-if="valuesWait" class="mt-4">
          <v-alert type="warning" variant="tonal">
            <p class="text-body-1 mb-3">
              This place has mounting values from the last time the unit was here. They aren't recorded until you
              confirm them.
            </p>
            <v-btn variant="outlined" color="primary" min-height="44" to="/location/mounting">Mounting</v-btn>
          </v-alert>
        </div>
      </StatusCard>
      <p v-else class="text-body-1">No place is in use.</p>

      <section class="mt-10">
        <h2 class="text-h6 mb-2">Places</h2>
        <p v-if="onlyDefault" class="text-body-1 mb-4">
          This unit records against one place. Add a location only if you plan to move the unit or share data.
        </p>
        <div class="d-flex flex-wrap ga-3 mb-4">
          <v-btn variant="outlined" color="primary" size="large" @click="openForm()">Add a place</v-btn>
          <v-btn variant="outlined" color="primary" size="large" @click="openImport">Import places</v-btn>
        </div>
        <p v-if="listResult" class="text-body-1 mb-4">{{ listResult }}</p>
        <p v-if="pictureTotal > 0" class="text-body-1 mb-4" data-picture-count>
          The device stores {{ pictureTotal }} reference {{ pictureTotal === 1 ? 'picture' : 'pictures' }}.
        </p>

        <!-- One panel per place, in the API's order: in use, then planned, then used. Each title, a button, goes inside
             an h3, so the headings stay headings for screen readers, as on the Detection page. -->
        <v-expansion-panels v-model="open" multiple flat bg-color="background" class="ga-3">
          <v-expansion-panel v-for="place in state.surveys" :key="place.id" :value="place.id" class="border">
            <h3 class="text-body-1">
              <v-expansion-panel-title>
                <span class="d-flex flex-column ga-1">
                  <span class="d-flex flex-wrap align-center ga-2">
                    <span class="text-subtitle-1 font-weight-medium">{{ titleOf(place) }}</span>
                    <v-chip
                      size="small"
                      variant="outlined"
                      :color="place.status === 'in_use' ? 'primary' : undefined"
                    >
                      {{ STATUS[place.status] ?? place.status }}
                    </v-chip>
                  </span>
                  <span class="text-body-2 text-secondary">{{ place.id }}</span>
                  <span class="text-body-2">{{ stored(place) }}</span>
                </span>
              </v-expansion-panel-title>
            </h3>
            <v-expansion-panel-text>
              <PlaceDetails
                :place="place"
                :details="details[place.id]"
                :nodered="state.nodered"
                :clock-time-zone="clockTimeZone"
                :mounting-sensors="mounting?.sensors ?? null"
                :pictures="pictures[place.id]?.list"
                :pictures-error="pictures[place.id]?.error"
                :cameras="place.status === 'in_use' ? cameras : []"
                :waiting="pictures[place.id]?.waiting ?? []"
                @retry="loadDetails(place.id)"
                @retry-pictures="loadPictures(place.id)"
                @pictures-changed="picturesChanged(place.id)"
                @correct-heading="(deployment) => openCorrection('heading', place, deployment)"
              />
              <div class="d-flex flex-wrap ga-3">
                <v-btn v-if="place.status === 'in_use'" color="primary" size="large" to="/location/mounting">
                  Mounting
                </v-btn>
                <v-btn v-else color="primary" size="large" :disabled="working !== null" @click="openReview(place)">
                  {{ deployWords(place.status).action }}
                </v-btn>
                <v-btn
                  v-if="place.status === 'planned'"
                  variant="outlined"
                  color="primary"
                  size="large"
                  @click="openForm(place)"
                >
                  Edit
                </v-btn>
                <!-- A place with no point can't be corrected to one: that's a new place -->
                <v-btn
                  v-if="place.status !== 'planned' && place.lat !== null"
                  variant="outlined"
                  color="primary"
                  size="large"
                  @click="openCorrection('location', place)"
                >
                  Correct location
                </v-btn>
                <v-btn
                  v-if="place.status !== 'planned'"
                  variant="outlined"
                  color="primary"
                  size="large"
                  @click="openTimeZone(place)"
                >
                  Time zone
                </v-btn>
                <v-btn
                  v-if="place.status !== 'in_use'"
                  variant="outlined"
                  color="primary"
                  size="large"
                  :loading="working === place.id"
                  :disabled="working !== null"
                  @click="deleting = place"
                >
                  Delete
                </v-btn>
              </div>
              <v-alert v-if="placeErrors[place.id]" type="error" class="mt-4">{{ placeErrors[place.id] }}</v-alert>
            </v-expansion-panel-text>
          </v-expansion-panel>

          <!-- Deployments Node-RED recorded before the unit had any place: counted, not listed -->
          <v-expansion-panel v-if="state.unassigned" :value="UNASSIGNED" class="border">
            <h3 class="text-body-1">
              <v-expansion-panel-title>
                <span class="d-flex flex-column ga-1">
                  <span class="text-subtitle-1 font-weight-medium">Before any place was recorded</span>
                  <span class="text-body-2 text-secondary">
                    {{ state.unassigned.deployment_count }}
                    {{ state.unassigned.deployment_count === 1 ? 'deployment' : 'deployments' }}
                  </span>
                </span>
              </v-expansion-panel-title>
            </h3>
            <v-expansion-panel-text>
              <p class="text-body-1 mb-4">
                These deployments were recorded before the unit had a place, so they belong to none. The database keeps
                them as they are.
              </p>
              <v-row dense>
                <v-col cols="6" sm="4">
                  <div class="text-body-2 text-secondary">First started</div>
                  <div class="text-body-1">{{ since(state.unassigned.first_start) }}</div>
                </v-col>
                <v-col cols="6" sm="4">
                  <div class="text-body-2 text-secondary">Last ended</div>
                  <div class="text-body-1">{{ since(state.unassigned.last_end) }}</div>
                </v-col>
              </v-row>
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>
      </section>

      <section class="mt-10">
        <h2 class="text-h6 mb-2">Exact locations</h2>
        <p class="text-body-1 mb-4">
          The database keeps a rounded location. You can save each place's exact one as a list here. To download the
          database with the exact locations in it, go to
          <router-link to="/sharing" class="text-primary">Sharing</router-link>.
        </p>
        <div class="d-flex flex-wrap ga-3">
          <v-btn
            variant="outlined"
            color="primary"
            size="large"
            :loading="exporting"
            :disabled="exporting"
            @click="confirmExport = true"
          >
            Export exact locations
          </v-btn>
        </div>
        <v-alert v-if="exportError" type="error" class="mt-4">{{ exportError }}</v-alert>
      </section>

      <section class="mt-10">
        <h2 class="text-h6 mb-2">Precision</h2>
        <p class="text-body-1 mb-4">
          To better protect your privacy, by default the database stores each place's location rounded to about 1 km. A
          shared copy of the database holds only the rounded location. This device keeps the exact location you enter,
          outside the database. To give someone a copy of the database with each place's exact location, for analysis and
          mapping, tick Include each place's exact location under Download your data on
          <router-link to="/sharing" class="text-primary">the Sharing page</router-link>.
        </p>
        <!-- One panel, styled as a place's: most devices never need to change this -->
        <v-expansion-panels v-model="precisionOpen" flat bg-color="background">
          <v-expansion-panel :value="PRECISION_PANEL" class="border">
            <h3 class="text-body-1">
              <v-expansion-panel-title>
                <span class="d-flex flex-column ga-1">
                  <span class="text-subtitle-1 font-weight-medium">Change the precision</span>
                  <span class="text-body-2 text-secondary">Now: {{ devicePrecision }}</span>
                </span>
              </v-expansion-panel-title>
            </h3>
            <v-expansion-panel-text>
              <p class="text-body-1 mb-4">This setting is for the whole device, not for one place.</p>
              <v-radio-group v-model="precisionChoice" hide-details @update:model-value="precisionChanged">
                <v-radio v-for="choice in PRECISIONS" :key="choice.value" :value="choice.value" :label="choice.title" />
              </v-radio-group>
              <template v-if="offerRound">
                <v-checkbox
                  v-model="roundStored"
                  :label="removing ? 'Also remove it from the rows already stored' : 'Also round the rows already stored'"
                  hide-details
                  class="mt-2"
                />
                <p v-if="removing" class="text-body-2 text-secondary">
                  No location stored removes the stored location from the deployments running now at once. Tick the box
                  to remove it from every row already in the database as well. The exact location stays on this device,
                  but the database can't get the rounded values back.
                </p>
                <p v-else class="text-body-2 text-secondary">
                  The deployments running now take the new precision at once. Older rows keep theirs unless you tick the
                  box.
                </p>
              </template>
              <p v-if="finer" class="text-body-2 text-secondary mt-2">
                A finer precision applies from the next deployment. The rows already stored stay as they are.
              </p>
              <v-btn
                color="primary"
                size="large"
                class="mt-4"
                :loading="savingPrecision"
                :disabled="precisionChoice === state.precision"
                @click="askToSavePrecision"
              >
                Save
              </v-btn>
              <v-alert v-if="precisionResult?.error" type="error" class="mt-4">{{ precisionResult.text }}</v-alert>
              <p v-else-if="precisionResult" class="text-body-1 mt-4">{{ precisionResult.text }}</p>
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>
      </section>
    </template>

    <PlaceForm
      v-if="state"
      v-model:open="formOpen"
      :sensors="state.sensors"
      :survey="editing"
      :map="state.map"
      :centre="centre"
      :time-zones="timeZones"
      :time-zones-error="timeZonesError"
      :clock-time-zone="clockTimeZone"
      @saved="load"
      @stale="load"
    />
    <!-- Persistent: a click beside the dialog doesn't close it, so a deploy that's waiting for Node-RED can't be lost -->
    <v-dialog
      v-model="deployOpen"
      persistent
      max-width="560"
      :aria-label="deployTo ? deployWords(deployTo.status).action : undefined"
    >
      <DeployReview
        v-if="deployTo && state"
        :key="reviews"
        :place="deployTo"
        :state="state"
        :time-zones="timeZones"
        :time-zones-error="timeZonesError"
        @deployed="refresh"
        @stale="load"
        @close="deployOpen = false"
      />
    </v-dialog>
    <CorrectDialog
      v-if="correcting && state"
      v-model:open="correctOpen"
      :kind="correcting.kind"
      :place="correcting.place"
      :deployment="correcting.deployment"
      :map="state.map"
      :centre="centre"
      @corrected="refresh"
      @stale="load"
    />
    <TimeZoneDialog
      v-if="timeZoning && state"
      v-model:open="timeZoneOpen"
      :place="timeZoning"
      :time-zones="timeZones"
      :time-zones-error="timeZonesError"
      :clock-time-zone="clockTimeZone"
      @saved="load"
      @stale="load"
    />
    <!-- Scrollable: a long preview scrolls inside the dialog, and the title and buttons stay in view. Persistent: a
         click beside it doesn't hide a request in progress, or the result it ends with. -->
    <v-dialog v-model="importOpen" persistent max-width="560" scrollable aria-label="Import places">
      <ImportPlaces
        v-if="state"
        :key="imports"
        :sensors="state.sensors"
        @imported="load"
        @close="importOpen = false"
      />
    </v-dialog>
    <ConfirmDialog
      v-model="confirmRound"
      :title="removing ? 'Remove the stored location from every row?' : 'Round the rows already stored?'"
      :text="
        removing
          ? 'Every row in the database loses its stored location. This can\'t be undone.'
          : 'Every location the database already holds is rounded to the new precision. This can\'t be undone.'
      "
      :confirm-text="removing ? 'Save and remove' : 'Save and round'"
      @confirm="savePrecision"
    />
    <ConfirmDialog
      v-model="confirmExport"
      title="Export the exact locations?"
      text="This file says exactly where the device has been. Anyone you give it to can match it to the database by place id."
      confirm-text="Export"
      confirm-color="primary"
      @confirm="exportExact"
    />
    <ConfirmDialog
      v-model="deleteOpen"
      :title="deleteTitle"
      :text="deleteText"
      confirm-text="Delete"
      @confirm="deletePlace"
    />
  </div>
</template>
