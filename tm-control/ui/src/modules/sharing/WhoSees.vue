<!--
  "Who can see where this device is": four rows, one for each receiver of the device's location (the default, a copy
  you download, the server, the public map), each saying in words what that receiver gets. It only reports, from the
  saved state (GET /sharing); every choice is made where it applies (the download card, the form, and the default's
  dialog, which the admin's Change button asks for with `change`). It is a list of rows, label above value on a phone
  as `StatusCard`'s are, not a data table: four rows need no sorting and no column headers.
  The server's row compares its saved choice with the default as choices (no location is the same whatever size is
  kept beside it): "the same as the default" says they are equal now, nothing more, because a changed default doesn't
  change what the server receives. With the upload on and no choice in force the server receives the location as the
  database stores it, whatever the default is, and the row says so. An exact choice over http is the same: the gate
  sends the rows as stored and nothing exact. The widths come from `download.areas`, which only an admin's answer
  holds (never a viewer's: they are for the device's latitude, so they would say roughly how far north it is), so a
  viewer's rows say "An approximate location" with no width, as an admin's do while no place has a location. Then a
  server's approximate choice of another size than the default says "a smaller area" or "a larger area than the
  default", so that the two rows never read the same when they differ.
  By file (`target` "file", the upload off) the server's row is named for it and says each copy carries the location
  chosen when it is downloaded, and the public map's row counts as it does for a server.
  The public map's row says "Not live yet" until a release opens the map, "Not shown" while it is live and the
  upload or the map's choice is off, and once the map is on how many places it shows (`map_places`, which every
  user's answer holds, a viewer's too, so the row reads the same to all): "On; no place is shown yet", "1 place
  shown", or "[n] places shown", with ", [k] not listed" when the list leaves some out. While the map is live a smaller
  line under it says where each place is set; before that there is nothing to set, so it says nothing.
-->
<script setup lang="ts">
import { computed } from 'vue'
import type { components } from '../../api/schema'
import { choiceWords, exactness, type Choice } from '../../components/areas'
import { savedUnit } from '../location/lengths'
import { SERVER_NAMES } from './words'

type SharingState = components['schemas']['SharingState']

const props = defineProps<{ state: SharingState; admin: boolean }>()
defineEmits<{ change: [] }>()

const unit = savedUnit()
const areas = computed(() => props.state.download?.areas ?? [])
const words = (choice: Choice) => choiceWords(choice, areas.value, unit)

const AS_STORED = 'The location as the database stores it'

// By file the upload is off and sharing is in force: each copy carries the location chosen when it is downloaded, so
// there is no choice here to compare with the default
const byFile = computed(() => props.state.target === 'file')

const server = computed(() => {
  const { enabled, location, protocol, default: theDefault } = props.state
  if (byFile.value) return 'Each copy carries the location you choose for it'
  if (!enabled) return 'Not sharing'
  if (!location.recorded) return `${AS_STORED}; not chosen yet`
  if (location.location === 'exact' && protocol !== 'https')
    return `${AS_STORED}; the exact location goes over https only`
  const choice = { location: location.location, size: location.size }
  const [mine, others] = [exactness(choice), exactness(theDefault)]
  if (mine === others) return `${words(choice)}, the same as the default`
  // Both approximate with no width for the server's size: the words alone would read the same as the default's
  const unsized = !areas.value.some((area) => area.size === choice.size)
  if (choice.location === 'approximate' && theDefault.location === 'approximate' && unsized)
    return `An approximate location, a ${mine > others ? 'smaller' : 'larger'} area than the default`
  return words(choice)
})

const map = computed(() => {
  const { public_map_live: live, enabled, public_map, map_places: places } = props.state
  if (!live) return 'Not live yet'
  if (!((enabled || byFile.value) && public_map.granted)) return 'Not shown'
  // The API's `shown` counts every place chosen to show, the ones the list leaves out among them
  const listed = places.shown - places.left_out
  const shown = listed === 0 ? 'On; no place is shown yet' : `${listed} ${listed === 1 ? 'place' : 'places'} shown`
  return places.left_out > 0 ? `${shown}, ${places.left_out} not listed` : shown
})

const rows = computed(() => [
  { key: 'default', label: 'By default', value: words(props.state.default) },
  { key: 'copy', label: 'A copy you download', value: 'The same as the default; chosen again at each download' },
  { key: 'server', label: props.state.target ? SERVER_NAMES[props.state.target] : 'A server', value: server.value },
  {
    key: 'map',
    label: 'The public map',
    value: map.value,
    note: props.state.public_map_live ? 'Each place is set on the Location page.' : null,
  },
])
</script>

<template>
  <v-card color="surface" variant="flat" rounded="lg" class="pa-2">
    <v-card-item>
      <h2 class="text-h5 text-sm-h4 font-weight-medium text-break">Who can see where this device is</h2>
    </v-card-item>
    <v-card-text class="mt-2">
      <v-row v-for="row in rows" :key="row.key" dense data-row class="align-center mb-3 mb-sm-1">
        <v-col class="text-body-2 text-secondary" cols="12" sm="4">{{ row.label }}</v-col>
        <v-col class="text-body-1 text-break" cols="12" sm>
          <div>{{ row.value }}</div>
          <div v-if="row.note" class="text-body-2 text-secondary" data-part="note">{{ row.note }}</div>
        </v-col>
        <v-col v-if="admin && row.key === 'default'" cols="12" sm="auto">
          <v-btn
            variant="text"
            color="primary"
            size="large"
            height="44"
            class="ms-n5 ms-sm-0"
            @click="$emit('change')"
          >
            Change
          </v-btn>
        </v-col>
      </v-row>
      <p class="text-body-2 text-secondary mt-3">A later change doesn't take back what was already sent.</p>
    </v-card-text>
  </v-card>
</template>
