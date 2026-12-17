<!--
  How one place shows on the public map: `LocationChoice`, the control that asks what location leaves the device, with
  the words of this question. The value is the API's own `MapChoice` (`display` off, area, or exact, and a size); the
  control's names for the same three choices are `placeMap.ts`'s `toChoice` and `toMap`.

  What it is given: `placeId`; `areas`, the five widths at this place (empty for a place with no location, which gets a
  sentence and no choices, and a value of `off` at a size the limit allows, which it puts in the model itself);
  `limit`, what the server receives, as the API answers it, or `limitFor` for a server choice a form hasn't saved
  (sizes finer than it are greyed with their reason and a link to the Sharing page, never hidden; the exact choice is
  greyed the same way; `off` as the limit, a server that receives no location, greys both the approximate and the exact
  choice with "The server doesn't receive a location." and the same link, and leaves No location); `target`, `own` for an operator's own server, which
  is never offered the exact choice, and `file` for sharing by file, which is offered it as Traffic Monitor's server is
  and has its own words for a place that isn't shown (a copy carries the location chosen for it, not a server); and `unit`.

  `start` is where a deploy's choice starts (`MapStart`). With it, the control says what the place will show as, where
  that came from while the box is unticked ("Show this place differently"), and opens the choices only when it is
  ticked; unticking puts the start back. Without it the choices are open. `usedPlace` is a place that is no longer in
  use or planned: its street block is chosen while the device is at the place, so it is offered the exact choice only
  when it was shown that way when the control mounted, with that warning in place of the choice's own note; the
  choice stays live until the parent saves, because the API takes the block back until then. A parent that starts over gives the control a new `:key`.

  `server` is the server's choice a form hasn't saved: it goes to the preview as `location` and `location_size`, and
  `serverChanging` says that the server itself is not the saved one, which the preview can't be asked about, so the
  panel says to save it first and asks nothing. `noServerLink` leaves out the reasons' link to the Sharing page, for
  the Sharing form, where the server's choice is the control just above and the link would lead to the page it is on.
  `disabled` turns every choice off, the fallback sizes too, while the parent sends what it holds.
  The panel, "What the public map is given", is closed until opened; it
  asks the API when it opens and when the choice changes while it is open, and only the latest answer is kept. It shows
  the place's entry of the answer, or "Nothing about this place.", or the API's message when the answer was a refusal.
  The answer holds a coordinate; nothing here keeps, logs, or sends it anywhere.
-->
<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import LocationChoice from '../../components/LocationChoice.vue'
import { areaWords, type Choice, type Size } from '../../components/areas'
import type { Unit } from './lengths'
import { held, lineWords, startWords, toChoice, toMap, type MapChoice, type MapLimit, type MapStart } from './placeMap'

const model = defineModel<MapChoice>({ required: true })
const props = defineProps<{
  placeId: string
  areas: components['schemas']['AreaSize'][]
  limit: MapLimit
  unit: Unit
  target?: components['schemas']['MapState']['target']
  start?: MapStart
  usedPlace?: boolean
  server?: Choice
  serverChanging?: boolean
  noServerLink?: boolean
  disabled?: boolean
}>()

const NONE_NOTE = "This place isn't on the public map. The server still receives what you chose for it."
const NONE_NOTE_BY_FILE =
  "This place isn't on the public map. A copy you send still carries the location you choose for it."
const AREA_NOTE = 'The map shows a circle this size. Your device is somewhere in it, and can be near its edge.'
const EXACT_NOTE =
  'On the public map, Green Dormer Solutions, LLC shows the street block, never the exact spot. Its server works the block out, and a block can take a while to appear. To see it or have it corrected, contact Green Dormer.'
const FALLBACK = "Until the block is ready, or if it can't be found, show a circle this size:"
const FINER_NOTE = "The server receives a larger area, so the map can't show a smaller one."
const NO_EXACT = "The server doesn't receive the exact location."
const NO_LOCATION_AT_ALL = "The server doesn't receive a location."
const USED_EXACT_NOTE =
  "The street block is chosen while the device is at the place. If you change it here, it can't be chosen again."
const NO_LOCATION = 'This place has no location, so there is nothing to show.'
const NOTHING = 'Nothing about this place.'
const SAVE_FIRST = 'Save the new server first to see what the public map is given.'

// A size finer than the limit's can't be shown, and no location in the limit is no size at all
const finest = computed<Size | undefined>(() =>
  props.limit.display !== 'off' && props.limit.size !== null ? props.limit.size : undefined,
)

const choice = computed<Choice>({
  get: () => toChoice(model.value),
  set: (next) => {
    // What the control may hold, as the API would take it: the rule is placeMap.ts's, restated nowhere else
    model.value = held(toMap(next), props.limit)
  },
})
const defaultChoice = computed(() => (props.start ? toChoice(props.start) : undefined))

// The exact choice of a used place: only while it was shown that way when the control mounted. It stays choosable, with
// its warning, until the parent saves: the API takes the block back until then, and only a save gives it up
const shownExactAtMount = model.value.display === 'exact'
const noExact = computed(() => props.target === 'own' || (!!props.usedPlace && !shownExactAtMount))
const lockedExact = !!props.usedPlace && shownExactAtMount
const exactNote = computed(() => (lockedExact ? USED_EXACT_NOTE : EXACT_NOTE))
const noneNote = computed(() => (props.target === 'file' ? NONE_NOTE_BY_FILE : NONE_NOTE))
const noLocationAllowed = computed(() => props.limit.display === 'off')
const approximateOff = computed(() => (noLocationAllowed.value ? NO_LOCATION_AT_ALL : undefined))
const exactOff = computed(() => {
  if (noLocationAllowed.value) return NO_LOCATION_AT_ALL
  return props.limit.display !== 'exact' ? NO_EXACT : undefined
})

// A place with no location shows nothing, at a size the limit allows
watch(
  () => [props.areas.length, model.value.display, model.value.size, props.limit.size] as const,
  () => {
    if (props.areas.length) return
    const size = Math.max(model.value.size, props.limit.size ?? 8) as Size
    if (model.value.display !== 'off' || size !== model.value.size) model.value = { display: 'off', size }
  },
  { immediate: true },
)

const sizesLabelId = useId()
// No size is greyed here: the exact choice is on offer only where the limit is the street block, whose size is 1, so
// none is finer than it. (A used place's exact choice left on under a server that no longer receives it is refused
// whatever its size, with the reason shown under the choice.)
function pickFallback(size: Size) {
  model.value = { display: 'exact', size }
}

const detailsOpen = ref(false)
const answer = ref<components['schemas']['MapPreview'] | null>(null)
const failure = ref('')
const reading = ref(false)
let latest = 0

async function read() {
  const mine = ++latest
  answer.value = null
  failure.value = ''
  reading.value = true
  const { display, size } = model.value
  const query: { display: MapChoice['display']; size: Size; location?: Choice['location']; location_size?: Size } = {
    display,
    size,
  }
  if (props.server) {
    query.location = props.server.location
    query.location_size = props.server.size
  }
  try {
    const { data } = await api.GET('/api/v1/surveys/{survey_id}/map/preview', {
      params: { path: { survey_id: props.placeId }, query },
    })
    if (mine === latest && data) answer.value = data
  } catch (error) {
    if (mine === latest) failure.value = messageOf(error)
  } finally {
    if (mine === latest) reading.value = false
  }
}

// Asked when the panel opens and when the choice or the server's choice changes while it is open; closed, or with the
// server not saved yet, nothing is asked, and an answer still on its way is dropped
watch(
  [
    detailsOpen,
    () => model.value.display,
    () => model.value.size,
    () => props.server?.location,
    () => props.server?.size,
    () => props.serverChanging,
  ],
  ([open, , , , , changing]) => {
    if (open && !changing) void read()
    else {
      latest++
      reading.value = false
    }
  },
)

// The place's entry in the answer's payload, as the lines it is shown as
const LINE_KEYS = ['mode', 'lat', 'lon', 'radius_m'] as const
const entry = computed<[string, string][] | null>(() => {
  const payload = answer.value?.payload as { public_map?: { places?: Record<string, Record<string, unknown>> } } | undefined
  const found = payload?.public_map?.places?.[props.placeId]
  if (!answer.value?.listed || !found) return null
  return LINE_KEYS.filter((key) => key in found).map((key) => [key, String(found[key])])
})
</script>

<template>
  <div>
    <p v-if="!areas.length" class="text-body-1 mb-0">{{ NO_LOCATION }}</p>
    <LocationChoice
      v-else
      v-model="choice"
      v-model:details-open="detailsOpen"
      :areas="areas"
      :unit="unit"
      label="Public map"
      :none-note="noneNote"
      :area-note="AREA_NOTE"
      :exact-note="exactNote"
      :exact-off="exactOff"
      :approximate-off="approximateOff"
      :no-exact="noExact"
      :finest="finest"
      :finest-note="FINER_NOTE"
      :default-choice="defaultChoice"
      :disabled="disabled"
      different-label="Show this place differently"
      details-title="What the public map is given"
    >
      <template #line="{ different }">
        <p class="text-body-1 mb-0">{{ lineWords(model, areas, unit) }}</p>
        <p v-if="!different && start" class="text-body-2 mt-1 mb-0">{{ startWords(start.source) }}</p>
      </template>
      <template v-if="!noServerLink" #finest-link>
        <v-btn variant="text" color="primary" min-height="44" class="px-0" to="/sharing">Change what the server receives</v-btn>
      </template>
      <template v-if="limit.display !== 'exact' && !noServerLink" #exact-off-link>
        <v-btn variant="text" color="primary" min-height="44" class="px-0" to="/sharing">Change what the server receives</v-btn>
      </template>
      <template v-if="noLocationAllowed && !noServerLink" #approximate-off-link>
        <v-btn variant="text" color="primary" min-height="44" class="px-0" to="/sharing">Change what the server receives</v-btn>
      </template>
      <template #exact>
        <p :id="sizesLabelId" class="text-body-2 mt-2 mb-2">{{ FALLBACK }}</p>
        <div role="group" :aria-labelledby="sizesLabelId" class="d-flex flex-wrap ga-2 mb-2">
          <v-btn
            v-for="area in areas"
            :key="area.size"
            :data-size="area.size"
            :aria-pressed="String(area.size === model.size)"
            :variant="area.size === model.size ? 'flat' : 'outlined'"
            color="primary"
            height="44"
            :disabled="disabled"
            @click="pickFallback(area.size)"
          >
            {{ areaWords(area.across_m, unit) }}
          </v-btn>
        </div>
      </template>
      <p v-if="serverChanging" class="text-body-2 mb-0">{{ SAVE_FIRST }}</p>
      <v-progress-linear v-else-if="reading" indeterminate color="primary" aria-label="Reading what the public map is given" />
      <v-alert v-else-if="failure" type="error" density="compact">{{ failure }}</v-alert>
      <template v-else-if="answer">
        <p v-if="!entry" class="text-body-2 mb-0">{{ NOTHING }}</p>
        <template v-else>
          <p v-for="[key, text] in entry" :key="key" class="text-body-2 mb-0">{{ key }}: {{ text }}</p>
        </template>
      </template>
    </LocationChoice>
  </div>
</template>
