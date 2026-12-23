<!--
  The home page: a line about a software update, for everyone, and one about a Wi-Fi join in progress, for an admin;
  then the device card, with the Status page's verdict as a link to it; then, for an admin while the report says the
  list has work (steps_open) and it isn't hidden, the setup steps (SetupSteps.vue, from the same GET /status, which
  this page asks again every 10 seconds while the list shows and the page is visible); then a tile for each app the
  device has.
  Viewers get only the apps everyone may use; the API leaves the admin-only ones out for them, and they get no steps
  and no polling.
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import type { Device, DeviceApp } from '../../api/types'
import JoinBanner from '../../components/JoinBanner.vue'
import StatusCard from '../../components/StatusCard.vue'
import UpdateBanner from '../../components/UpdateBanner.vue'
import { MARKS, verdict } from '../../components/status'
import { useVisiblePoll } from '../../components/visiblePoll'
import { useSession } from '../../stores/session'
import { appDetails, appHref } from './apps'
import SetupSteps from './SetupSteps.vue'
import { showSteps, stepRows } from './steps'

type Report = components['schemas']['Report']

const session = useSession()

const device = ref<Device | null>(null)
const error = ref('')

// The report from GET /status: the verdict is worked out from it, and so are the setup steps. The checks can take a
// few seconds, so it arrives after the card; if the first read fails the card goes without it. A later read that
// fails leaves the last report as it was, because the device may be busy and the page shouldn't flicker.
const report = ref<Report | null>(null)
const loadingHealth = ref(false)

const health = computed(() => (report.value ? verdict(report.value.summary) : null))
const rows = computed(() => stepRows(report.value))
const stepsShown = computed(() => showSteps(report.value, session.isAdmin))

// Bumped when Hide answers: a read that was asked before then answers with what the device said before it, and must
// not put the list back.
let hideAnswers = 0

async function loadHealth() {
  loadingHealth.value = true
  const asked = hideAnswers
  try {
    const { data } = await api.GET('/api/v1/status')
    if (data && asked === hideAnswers) report.value = data as Report
  } catch {
    // keep what is drawn
  } finally {
    loadingHealth.value = false
  }
}

// Hide: the device remembers it, and its answer says whether the list is hidden now
const hiding = ref(false)
const hideError = ref('')

async function hideSteps() {
  hiding.value = true
  hideError.value = ''
  try {
    const { data } = await api.PUT('/api/v1/status/steps', { body: { hidden: true } })
    hideAnswers += 1
    if (data && report.value) report.value = { ...report.value, steps_hidden: data.hidden }
  } catch (caught) {
    hideError.value = messageOf(caught)
  } finally {
    hiding.value = false
  }
}

useVisiblePoll(() => void loadHealth(), {
  ms: 10_000,
  active: () => stepsShown.value,
  busy: () => loadingHealth.value,
})

// The device's own clock, as it reports it: "2026-10-27 14:32 (UTC-04:00)"
function deviceTime(iso: string) {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(Z|[+-]\d{2}:\d{2})?$/.exec(iso)
  if (!match) return iso
  const offset = !match[3] || match[3] === 'Z' ? '+00:00' : match[3]
  return `${match[1]} ${match[2]} (UTC${offset})`
}

const facts = computed(() =>
  device.value
    ? [
        { label: 'Serial number', value: device.value.serial },
        { label: 'Device time', value: deviceTime(device.value.time) },
      ]
    : [],
)

const groups = computed(() => {
  const apps = device.value?.apps ?? []
  return [
    { title: 'Apps', apps: apps.filter((app) => !app.admin_only) },
    { title: 'Device administration', apps: apps.filter((app) => app.admin_only) },
  ].filter((group) => group.apps.length > 0)
})

function tile(app: DeviceApp) {
  return { ...app, ...appDetails(app.id, device.value?.system_user ?? null), href: appHref(app) }
}

async function load() {
  error.value = ''
  try {
    const { data } = await api.GET('/api/v1/system/device')
    device.value = data as Device
  } catch (caught) {
    error.value = messageOf(caught)
  }
}

onMounted(() => {
  void load()
  void loadHealth()
})
</script>

<template>
  <div>
    <h1 class="d-sr-only">Home</h1>
    <v-alert v-if="error" type="error" class="mb-6">
      {{ error }}
      <template #append>
        <v-btn variant="text" @click="load">Try again</v-btn>
      </template>
    </v-alert>
    <v-progress-linear v-else-if="!device" indeterminate color="primary" />

    <template v-if="device">
      <UpdateBanner />
      <JoinBanner />
      <StatusCard :title="device.hostname" :subtitle="`Traffic Monitor ${device.tm_version}`" :items="facts">
        <div v-if="health" class="d-flex align-center ga-2 mt-4">
          <v-icon :icon="MARKS[health.status].icon" :color="MARKS[health.status].color" />
          <router-link to="/status" class="text-body-1 text-primary">{{ health.text }}</router-link>
        </div>
      </StatusCard>

      <SetupSteps v-if="stepsShown" :rows="rows" :hiding="hiding" :error="hideError" @hide="hideSteps" />

      <section v-for="group in groups" :key="group.title" class="mt-10">
        <h2 class="text-h6 mb-4">{{ group.title }}</h2>
        <v-row>
          <v-col v-for="app in group.apps.map(tile)" :key="app.id" cols="12" sm="6">
            <v-card :href="app.href" variant="outlined" rounded="lg" height="100%">
              <v-card-item>
                <template #prepend>
                  <v-icon :icon="app.icon" color="primary" size="28" />
                </template>
                <v-card-title class="text-subtitle-1 font-weight-medium">{{ app.title }}</v-card-title>
              </v-card-item>
              <v-card-text v-if="app.description" class="text-body-2 text-secondary pt-0">
                {{ app.description }}
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
      </section>

      <p v-if="groups.length === 0" class="text-body-1 mt-10">
        No apps are installed on this device yet. Run the installer to add them.
      </p>
    </template>
  </div>
</template>
