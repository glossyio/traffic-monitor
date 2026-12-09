<!--
  The "Radar settings" section of the Device page (admins only): one form for each radar in the settings file
  (GET /radars/settings, which says the units, the limits, and each radar's settings and what it last answered). It is
  a folding section like "Tokens and keys": closed when the page opens, and opened by its heading or by a link to
  /device#radar-settings. It asks the API only when it is first opened, and again when a form asks for it (Check
  again, or the settings changed since this page loaded) or when Try again is pressed. When a form saves, the radar it
  gives back takes the place of that radar in the list. When the API can't be read, for example while an update has
  the page and the API at different versions, the section says so and the rest of the page is unaffected.
-->
<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api/client'
import type { components } from '../../api/schema'
import RadarSettingsForm from './RadarSettingsForm.vue'

type RadarSettingsState = components['schemas']['RadarSettingsState']
type RadarSettings = components['schemas']['RadarSettings']

const ID = 'radar-settings'
const route = useRoute()
const linked = route.hash === `#${ID}`
const open = ref<string | null>(linked ? ID : null)

const state = ref<RadarSettingsState | null>(null)
const failed = ref(false)
const asked = ref(false)

async function load() {
  failed.value = false
  try {
    const { data } = await api.GET('/api/v1/radars/settings')
    state.value = data as RadarSettingsState
  } catch {
    failed.value = true
  }
}

// Ask the first time the section is open, never while it is closed
watch(
  open,
  async (value) => {
    if (value !== ID || asked.value) return
    asked.value = true
    await load()
    if (linked) {
      await nextTick() // the forms are on the page now
      document.getElementById(ID)?.scrollIntoView?.() // jsdom, in the tests, has no scrollIntoView
    }
  },
  { immediate: true },
)

// A form's save: the radar as the API gives it back takes that radar's place
function replace(radar: RadarSettings) {
  const current = state.value
  if (!current) return
  state.value = { ...current, radars: current.radars.map((each) => (each.name === radar.name ? radar : each)) }
}
</script>

<template>
  <!-- One expansion panel, as "Tokens and keys" has it: the title, a button, goes inside the h2 -->
  <section :id="ID" class="mt-10 radar-settings">
    <v-expansion-panels v-model="open" flat>
      <v-expansion-panel :value="ID" class="border">
        <h2 class="text-h6">
          <v-expansion-panel-title class="text-h6">Radar settings</v-expansion-panel-title>
        </h2>
        <v-expansion-panel-text>
          <v-alert v-if="failed" type="error">
            Couldn't load the radar settings.
            <template #append>
              <v-btn variant="text" min-height="44" @click="load">Try again</v-btn>
            </template>
          </v-alert>
          <v-progress-linear v-else-if="!state" indeterminate color="primary" />
          <p v-else-if="!state.radars.length" class="text-body-1">This device has no radar set up.</p>
          <RadarSettingsForm
            v-for="(radar, index) in state?.radars ?? []"
            :key="radar.name"
            :radar="radar"
            :units="state!.units"
            :limits="state!.limits"
            :class="{ 'mt-8': index > 0 }"
            @saved="replace"
            @reload="load"
          />
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
  </section>
</template>

<style scoped>
/* Clear the app bar when the page scrolls to the section */
.radar-settings {
  scroll-margin-top: 80px;
}
</style>
