<!--
  The review step before a deploy (POST /surveys/{id}/deploy), the content of the page's dialog, named by the place's
  status (deployWords: Deploy here or Re-deploy here). It shows what deploying does rather than how: for each enabled
  sensor that a new deployment starts, with its heading then and the one to deploy with (which can be changed here);
  what the database stores for the place; what's shared. Deploy sends every sensor's heading and waits, inside the
  request, for Node-RED to start the deployments. Then the review gives way to the result: the new deployment ids to
  copy, or, when Node-RED hasn't reloaded the settings yet, a line that says the deploy is done and shouldn't be
  repeated; and the next step, the Mounting page, which says when the place has values from last time waiting there.
  The place in use is never reviewed here: its mounting and headings change on the Mounting page.

  Emits `deployed` once the API has answered, or once the connection dropped while it waited (the settings may be
  saved by then); `stale`, so the page loads the places again, when the API refused because something changed since
  the page loaded (409), when saving the time zone failed in any way (the store may have changed, whatever the
  answer), and when a deploy fails after this review saved a time zone (in this try or an earlier one), because the
  page would otherwise show the old one; and `close`. A failed deploy that saved nothing, other than a 409, asks for
  nothing.

  The box for reference pictures comes after what is shared, because this is the one step that says what will be
  recorded from now on. It starts at the place's last choice (`keep_pictures`), and Deploy sends it either way.

  The place's time zone is TimeZonePick's, after the sensors. When it differs from the place's as last saved, Deploy
  saves it first (PUT /surveys/{id}/timezone) and deploys only after that answers: a refusal shows in the review's
  alert and deploys nothing, and a retried deploy doesn't save it again. A place with none gets the clock's here, and
  with neither there is nothing to save: a null time zone is never sent. For a used place, a line under the control
  says that changing the time zone corrects the place's stored deployments, while the choice differs from the saved
  one; the dialog on the page says the same.

  While the public map is on (`state.public_map.on`) a block set apart, "On the public map", comes after what is shared
  and before the pictures box: `PlaceMapChoice` in its deploy mode, which says in full what the place will show as, where
  that came from, and under one box opens the choice. It starts at the place's `map_start`, and Deploy always sends
  `map`, the control's value (a place with no location sends no location, at the start's size). With the map off the
  review shows no block and sends no `map`. A deploy refused because the map was turned off meanwhile (409 `map_off`) or
  because the choice is finer than the server receives (422 on `map`) shows the API's message, says to close the review
  and open it again, and asks the page to load the places again, since the page's state is out of date.
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import { areaWords } from '../../components/areas'
import { copyText } from '../../components/clipboard'
import { deployWords, formatStored, startingHeadings } from './coordinates'
import { facing } from './heading'
import HeadingPick from './HeadingPick.vue'
import { savedUnit } from './lengths'
import PlaceMapChoice from './PlaceMapChoice.vue'
import type { MapChoice } from './placeMap'
import TimeZonePick from './TimeZonePick.vue'
import { startingTimeZone } from './timezones'

type PlacesState = components['schemas']['PlacesState']
type SurveyOut = components['schemas']['SurveyOut']
type DeployOut = components['schemas']['DeployOut']

const props = defineProps<{
  place: SurveyOut
  state: PlacesState
  timeZones: string[] // the device's list of time zones, loaded once by the page; empty when it couldn't be
  timeZonesError: string // why the list couldn't be loaded; empty when it was
}>()
const emit = defineEmits<{ deployed: []; stale: []; close: [] }>()

// The state as it was when the review opened, as plain constants: not reactive, on purpose. The page loads the state
// again after the deploy, while the result shows, and the review must not change under it.
const sensors = props.state.sensors
const sharing = props.state.sharing
const publicMap = props.state.public_map
const mapOn = publicMap.on
const mapStart = props.place.map_start
const mapAreas = props.place.areas
const clock = props.state.clock_timezone || null // an empty name is no name
const words = deployWords(props.place.status)

// The heading to deploy each sensor with: the place's own, else the sensor's current one. Moving to another place
// starts a new deployment for every sensor.
const chosen = ref(startingHeadings(sensors, props.place))

// The time zone to deploy with, and the one the place has as last saved: a retried deploy compares against what the
// first try saved
const timeZone = ref<string | null>(startingTimeZone(props.place.timezone, clock))
const savedTimeZone = ref<string | null>(props.place.timezone)
// Whether this review has sent a PUT, whatever it answered: the store may hold a time zone the page doesn't show
let putSent = false
// What changing it does to a used place: its stored deployments are corrected too
const correcting = computed(() => props.place.status === 'used' && timeZone.value !== savedTimeZone.value)

// What a move clears on the unit, or null when the deploy clears nothing: a unit's first deploy, or no sensor enabled
const cleared = computed(() => {
  if (props.state.in_use === null || !sensors.length) return null
  return sensors.some((sensor) => sensor.sensor_type === 'radars')
    ? "The mounting values and the radar's speed correction are cleared until you record them again on the Mounting page."
    : 'The mounting values are cleared until you record them again on the Mounting page.'
})

function was(heading: number | null) {
  return heading === null ? 'not set' : facing(heading)
}

// What the database stores for the place, as the API rounded it; null when it stores nothing
const stored = computed(() => {
  const { stored_lat: lat, stored_lon: lon } = props.place
  if (lat === null || lon === null) return null
  return formatStored(lat, lon)
})

// What the server receives for the place being deployed, in words: the width is this place's own, at its latitude, so a
// place with no location says "an approximate location" alone
const RECEIVES = {
  no_location: 'no location',
  approximate: 'an approximate location',
  exact: 'the exact location',
}
function sharingWords(): string {
  if (sharing.kind === 'none') return 'Not sharing'
  if (sharing.kind === 'file') {
    return 'By file: nothing is uploaded, and each copy you send carries the location you choose for it.'
  }
  const who = sharing.target === 'maintainer' ? "Traffic Monitor's server" : 'Your server'
  let what: string = RECEIVES[sharing.kind]
  if (sharing.kind === 'approximate') {
    const area = props.place.areas.find((a) => a.size === sharing.size)
    if (area) what += `, ${areaWords(area.across_m, savedUnit())} across`
  }
  return `${who} receives: ${what}`
}
const sharingLine = sharingWords()

// Whether the device keeps reference pictures at this place from now on: starts as the place's last choice, so a place
// deployed again keeps none, or keeps them, knowingly
const keepPictures = ref(props.place.keep_pictures)

// How the place will show on the public map: starts at the API's start, and a place with no location shows nothing at
// the size the limit allows (the control puts that in the model itself)
const mapChoice = ref<MapChoice>({
  display: mapStart?.display ?? 'off',
  size: mapStart?.size ?? publicMap.limit.size ?? 8,
})
const mapUnit = savedUnit()
// Whether the deploy was refused because the page's state is out of date for the map: the review says to open it again
const mapRefused = ref(false)

const deploying = ref(false)
const error = ref('')
const result = ref<DeployOut | null>(null)
const dropped = ref(false) // the connection dropped while the API waited: the settings may be saved
const reviewing = computed(() => !result.value && !dropped.value)

// The next step after a deploy, the Mounting page; a place with values from last time says they wait there
const nextStep = computed(() =>
  result.value?.previous.length
    ? "This place has mounting values from the last time the unit was here. They aren't recorded until you confirm them."
    : 'Next, record how the unit is mounted.',
)

// The two refusals that say the map's state changed under the review: the map was turned off (409 `map_off`), and a
// choice finer than the server receives (422 on the field `map`)
function isMapRefusal(failure: unknown): boolean {
  if (!(failure instanceof ApiError)) return false
  if (failure.status === 409) return failure.code === 'map_off'
  const detail = failure.detail as { field?: unknown } | null
  return failure.status === 422 && detail?.field === 'map'
}

async function deploy() {
  deploying.value = true
  error.value = ''
  mapRefused.value = false
  try {
    if (timeZone.value !== null && timeZone.value !== savedTimeZone.value) {
      // Nothing is deployed yet, so a failure here, a dropped connection too, is an ordinary error
      putSent = true
      try {
        await api.PUT('/api/v1/surveys/{survey_id}/timezone', {
          params: { path: { survey_id: props.place.id } },
          body: { timezone: timeZone.value },
        })
      } catch (failure) {
        error.value = messageOf(failure)
        emit('stale') // the store may hold the time zone, whatever the answer was
        return
      }
      savedTimeZone.value = timeZone.value
    }
    const { data } = await api.POST('/api/v1/surveys/{survey_id}/deploy', {
      params: { path: { survey_id: props.place.id } },
      body: { headings: chosen.value, keep_pictures: keepPictures.value, ...(mapOn ? { map: mapChoice.value } : {}) },
    })
    result.value = data as DeployOut
    emit('deployed')
  } catch (failure) {
    if (failure instanceof ApiError && failure.status === 0) {
      // Not the client's "try again": config.yml may be written already, and a second deploy would write it again
      dropped.value = true
      emit('deployed')
      return
    }
    error.value = messageOf(failure)
    mapRefused.value = mapOn && isMapRefusal(failure)
    // A 409 means the page is out of date, and so does a 422 on the map (the server's choice changed elsewhere); so is
    // a page that doesn't show the time zone this review saved
    if (putSent || mapRefused.value || (failure instanceof ApiError && failure.status === 409)) emit('stale')
  } finally {
    deploying.value = false
  }
}

// Copying one deployment id; "Copied." shows beside its button for two seconds
const copied = ref<{ id: string; text: string } | null>(null)
let timer: ReturnType<typeof setTimeout> | undefined
onBeforeUnmount(() => clearTimeout(timer))

async function copy(id: string) {
  clearTimeout(timer)
  if (await copyText(id)) {
    copied.value = { id, text: 'Copied.' }
    timer = setTimeout(() => (copied.value = null), 2000)
  } else {
    copied.value = { id, text: "This browser didn't let the page copy." }
  }
}
</script>

<template>
  <v-card color="surface" rounded="lg">
    <v-card-title class="text-h6 text-wrap pt-4">{{ words.action }}</v-card-title>
    <v-card-text>
      <p class="text-subtitle-1 font-weight-medium text-break">{{ place.description ?? 'No description' }}</p>
      <p class="text-body-2 text-secondary mb-6">{{ place.id }}</p>

      <!-- The review: what each sensor does, then what's stored and shared -->
      <template v-if="reviewing">
        <ul class="sensors d-flex flex-column ga-5 mb-6">
          <li
            v-for="(sensor, index) in sensors"
            :key="`${sensor.sensor_type}/${sensor.sensor_name}`"
            :data-sensor="sensor.sensor_name"
          >
            <div class="text-body-1 font-weight-medium text-break">{{ sensor.sensor_name }}</div>
            <div class="text-body-2 text-primary">New deployment starts</div>
            <div class="d-flex flex-wrap align-center ga-2 mt-2">
              <span class="text-body-1 text-no-wrap">Was {{ was(sensor.heading_deg) }}, now</span>
              <HeadingPick
                v-model="chosen[index].heading_deg"
                :aria-label="`Heading to deploy ${sensor.sensor_name} with`"
                :disabled="deploying"
                density="compact"
                class="heading"
              />
            </div>
          </li>
        </ul>
        <div class="mb-6">
          <TimeZonePick
            v-model="timeZone"
            :time-zones="timeZones"
            :clock-time-zone="clock"
            :error="timeZonesError"
            :disabled="deploying"
          />
          <p v-if="correcting" class="text-body-1 mt-2">Changing it corrects this place's stored deployments.</p>
        </div>
        <!-- The pair stays on one line: "45.0," at the end of one line and "-122.0" on the next reads as two values -->
        <p v-if="stored" class="text-body-1">
          Stored in the database: <span class="text-no-wrap">{{ stored }}</span>
        </p>
        <p v-else class="text-body-1">Nothing stored in the database</p>
        <p class="text-body-1 my-4">{{ sharingLine }}</p>
        <v-sheet v-if="mapOn" border rounded="lg" class="pa-4 mb-4" data-map-block>
          <h3 class="text-subtitle-1 font-weight-medium mb-2">On the public map</h3>
          <PlaceMapChoice
            v-model="mapChoice"
            :place-id="place.id"
            :areas="mapAreas"
            :limit="publicMap.limit"
            :target="publicMap.target"
            :unit="mapUnit"
            :start="mapStart ?? undefined"
            :disabled="deploying"
          />
        </v-sheet>
        <v-checkbox
          v-model="keepPictures"
          label="Keep reference pictures at this place"
          color="primary"
          hide-details
          :disabled="deploying"
        />
        <p class="text-body-2 text-secondary">
          About 10 minutes after you deploy, and after a camera's mounting or its setup in Frigate changes, the device
          takes a picture of each camera's view and keeps it on its card. It waits until Frigate tracks nobody in view,
          and takes it again in daylight.
        </p>
        <p class="text-body-2 text-secondary mt-2">
          The pictures show your street. They stay on the device until you delete them.
        </p>
        <p class="text-body-1 mt-4">Counts from now on attach to the new deployment.</p>
        <p v-if="cleared" class="text-body-1 mt-2" data-part="cleared">{{ cleared }}</p>

        <div v-if="deploying" role="status" class="mt-6">
          <v-progress-linear indeterminate color="primary" class="mb-2" />
          <p class="text-body-2 text-secondary">Waiting for Node-RED to reload the settings</p>
        </div>
        <v-alert v-if="error" type="error" class="mt-4">
          {{ error }}
          <p v-if="mapRefused" class="mt-1 mb-0">Close this and open it again to see what changed.</p>
        </v-alert>
      </template>

      <!-- The result -->
      <v-alert v-else-if="dropped" type="warning">
        The connection dropped before the answer came. The settings may already be saved: close this and check the
        place before deploying again.
      </v-alert>
      <template v-else-if="result">
        <v-alert v-if="!result.reloaded" type="warning">
          The settings are saved. Node-RED hasn't reloaded them yet; the deployments appear once it does. Don't deploy
          again.
        </v-alert>
        <template v-else>
          <v-alert type="success" class="mb-4">Deployed. Counts from now on attach to these deployments.</v-alert>
          <ul class="sensors d-flex flex-column ga-4">
            <li v-for="deployment in result.deployments" :key="deployment.id">
              <div class="text-body-2 text-secondary text-break">{{ deployment.sensor_name }}</div>
              <div class="d-flex flex-wrap align-center ga-3">
                <span class="text-body-1 text-break">{{ deployment.id }}</span>
                <v-btn variant="outlined" color="primary" min-height="44" @click="copy(deployment.id)">Copy</v-btn>
                <span role="status" class="text-body-2 text-secondary">
                  {{ copied?.id === deployment.id ? copied.text : '' }}
                </span>
              </div>
            </li>
          </ul>
        </template>
        <div class="mt-6">
          <p class="text-body-1 mb-3">{{ nextStep }}</p>
          <v-btn variant="outlined" color="primary" min-height="44" to="/location/mounting">Mounting</v-btn>
        </div>
      </template>
    </v-card-text>
    <v-card-actions class="px-4 pb-4">
      <v-spacer />
      <template v-if="reviewing">
        <v-btn variant="text" min-height="44" :disabled="deploying" @click="emit('close')">Cancel</v-btn>
        <v-btn color="primary" variant="flat" min-height="44" :loading="deploying" @click="deploy">
          {{ words.confirm }}
        </v-btn>
      </template>
      <v-btn v-else color="primary" variant="flat" min-height="44" @click="emit('close')">Close</v-btn>
    </v-card-actions>
  </v-card>
</template>

<style scoped>
.sensors {
  list-style: none;
  padding: 0;
}

/* Wide enough for "NE (40°)" and the menu's arrow. The row wraps rather than squeeze it when the words before it are
   long, as "Was NE (40°), now" is on a phone. */
.heading {
  flex: none;
  width: 11rem;
}
</style>
