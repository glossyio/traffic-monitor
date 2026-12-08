<!--
  The Sharing page (GET /sharing), laid out by who can see where the device is. Top to bottom: the review alert (an
  upload found on that nobody chose; an admin can mark it reviewed, POST /sharing/reviewed); for admins the Download
  your data card (DownloadCard); the table "Who can see where this device is" (WhoSees), whose Change opens the
  default's dialog (DefaultDialog), with one sentence under it for everyone (a copy can be matched to its place on the
  public map by its counts); and "Sharing with a server", one expansion panel that holds the form (SharingForm:
  server, access token, what the device shares, the notice, and its own Save). Closed, its header says the three things
  a closed section must: which server, how it last answered, and whether data is shared. By file it says "Nothing is
  uploaded" in place of how the server answered, and a save by file starts no wait for a first upload. For a viewer the header is
  plain text with one sentence under it, since there is nothing to open.
  The section's open state is the page's own, and nothing but the admin closes it: a refused save, the token's note,
  and the first-upload check all show inside it, and each makes the page read the state again, so a section that
  closed with the state would hide the very thing the admin is waiting for. A page opened at #token (the Status page's
  "Set the token") opens it and scrolls to the token once it has rendered.
  After a save that leaves the upload on, the page reads the state again every 5 seconds, for up to a minute, while the
  server hasn't answered yet (waiting, or Node-RED not answering), so the admin sees whether the first upload was taken.
  Saving the default hands back the state, which replaces the page's: the form starts over from it and the card
  follows it while its box is unticked. It starts no checking and leaves the section as it was.
-->
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import { agoAt } from '../../components/relative-time'
import { useSession } from '../../stores/session'
import DefaultDialog from './DefaultDialog.vue'
import DownloadCard from './DownloadCard.vue'
import SharingForm from './SharingForm.vue'
import { SERVER_NAMES } from './words'
import WhoSees from './WhoSees.vue'

type SharingState = components['schemas']['SharingState']

const POLL_MS = 5000
const POLL_LIMIT_MS = 60_000

// The Status page's check says the same thing
const REVIEW_TEXT =
  'This device\'s upload was turned on without a choice on the Sharing page. It shares data with the location as the ' +
  'database stores it. Review the choices.'

const session = useSession()
const route = useRoute()
const state = ref<SharingState | null>(null)
const loadError = ref('')

async function load() {
  loadError.value = ''
  try {
    const { data } = await api.GET('/api/v1/sharing')
    state.value = data as SharingState
  } catch (error) {
    loadError.value = messageOf(error)
  }
}

// The section "Sharing with a server" is open: the admin's choice, never changed by the page reading its state again
const open = ref(false)
const defaultOpen = ref(false)
const editable = computed(() => session.isAdmin && !!state.value?.writable)

// Opens the section and scrolls to the token, once the section's content has rendered (a closed panel holds none) and
// has finished growing: scrolling while it grows stops at the page's old end, short of the token.
async function showToken() {
  open.value = true
  for (let tries = 0; tries < 20 && !document.getElementById('token'); tries++) await nextTick()
  const token = document.getElementById('token')
  if (!token) return
  const panel = token.closest('.v-expansion-panel-text')
  await new Promise<void>((resolve) => {
    const done = (event?: Event) => {
      if (event && event.target !== panel) return // a transition of something inside it
      clearTimeout(timer)
      panel?.removeEventListener('transitionend', done)
      resolve()
    }
    const timer = setTimeout(done, 600) // no transition to wait for (reduced motion)
    panel?.addEventListener('transitionend', done)
  })
  token.scrollIntoView?.() // jsdom, in the tests, has no scrollIntoView
}

onMounted(async () => {
  await load()
  if (route.hash === '#token' && state.value && editable.value) await showToken()
})

// The review: an admin has seen what an upload found on shares
const reviewing = ref(false)
const reviewError = ref('')

async function reviewed() {
  reviewing.value = true
  reviewError.value = ''
  try {
    await api.POST('/api/v1/sharing/reviewed')
    await load()
  } catch (error) {
    reviewError.value = messageOf(error)
  } finally {
    reviewing.value = false
  }
}

// Checking again after a save, until the server has answered the first upload or a minute has passed
let poll: ReturnType<typeof setInterval> | undefined
let giveUpAt = 0

function stopPolling() {
  clearInterval(poll)
  poll = undefined
}

// One check while polling. A failed read is not shown (the form above still works); the checking just stops.
async function check(): Promise<boolean> {
  try {
    const { data } = await api.GET('/api/v1/sharing')
    state.value = data as SharingState
    return true
  } catch {
    return false
  }
}

function saved(next: SharingState) {
  state.value = next
  stopPolling()
  if (!next.enabled) return
  giveUpAt = Date.now() + POLL_LIMIT_MS
  poll = setInterval(async () => {
    const read = await check()
    const answered = state.value && !['waiting', 'unknown'].includes(state.value.server.state)
    if (!read || answered || Date.now() >= giveUpAt) stopPolling()
  }, POLL_MS)
}

// The default's dialog hands back the state, and that is all: a default changes nothing a server receives, so there is
// no first upload to check for, and the section's open state is the admin's
function defaultSaved(next: SharingState) {
  state.value = next
}

onBeforeUnmount(stopPolling)

// How the server last answered, in words (the Status page's check says the same, longer)
function serverStatus(server: SharingState['server']) {
  const words: Record<SharingState['server']['state'], string> = {
    off: 'Off',
    waiting: 'Waiting for the first upload',
    ok: server.at ? `Accepted an upload ${agoAt(server.at)}` : 'Accepted an upload',
    stale: server.at ? `No upload accepted since ${agoAt(server.at)}` : 'No upload accepted for a while',
    unreachable: "Can't be reached",
    refused: 'Refused the token',
    rejected: 'Refused an upload',
    server_error: 'Answered with an error',
    unknown: "Not known: Node-RED didn't answer",
  }
  return words[server.state]
}

// The section's header line: the server, how it last answered, and whether data is shared
const serverLine = computed(() => {
  const current = state.value
  if (!current) return ''
  const name = current.target ? SERVER_NAMES[current.target] : 'No server chosen'
  // By file the upload is off, so its status would read "Off": the line says what is true, nothing is uploaded
  if (current.target === 'file') return [name, 'Nothing is uploaded', 'Sharing data'].join(' \u00b7 ')
  return [name, serverStatus(current.server), current.enabled ? 'Sharing data' : 'Not sharing'].join(' \u00b7 ')
})
</script>

<template>
  <div>
    <h1 class="text-h5 text-primary mb-6">Sharing</h1>

    <v-alert v-if="loadError" type="error" class="mb-6">
      {{ loadError }}
      <template #append>
        <v-btn variant="text" @click="load">Try again</v-btn>
      </template>
    </v-alert>
    <v-progress-linear v-else-if="!state" indeterminate color="primary" />

    <template v-if="state">
      <v-alert v-if="state.review_needed" type="warning" class="mb-6">
        {{ REVIEW_TEXT }}
        <template v-if="session.isAdmin" #append>
          <v-btn variant="text" :loading="reviewing" :disabled="reviewing" @click="reviewed">I've reviewed this</v-btn>
        </template>
      </v-alert>
      <v-alert v-if="reviewError" type="error" class="mb-6">{{ reviewError }}</v-alert>

      <DownloadCard
        v-if="session.isAdmin && state.download"
        :facts="state.download"
        :default-choice="state.default"
        :by-file="state.target === 'file'"
        class="mb-6"
      />

      <WhoSees :state="state" :admin="session.isAdmin" @change="defaultOpen = true" />
      <p v-if="state.public_map_live" class="text-body-1 mt-4">
        A copy of your data can be matched to its place on the public map by its counts.
      </p>
      <DefaultDialog v-if="session.isAdmin" v-model="defaultOpen" :state="state" @saved="defaultSaved" />

      <section class="mt-6" data-part="server-section">
        <v-expansion-panels
          v-if="editable"
          :model-value="open ? 0 : undefined"
          flat
          @update:model-value="open = $event === 0"
        >
          <v-expansion-panel bg-color="surface" rounded="lg">
            <h2>
              <v-expansion-panel-title class="py-4">
                <span class="d-block">
                  <span class="text-h6 d-block">Sharing with a server</span>
                  <span class="text-body-1 text-secondary d-block mt-1" data-part="server-line">{{ serverLine }}</span>
                </span>
              </v-expansion-panel-title>
            </h2>
            <v-expansion-panel-text>
              <SharingForm :state="state" @saved="saved" @reload="load" />
            </v-expansion-panel-text>
          </v-expansion-panel>
        </v-expansion-panels>
        <div v-else class="px-6">
          <h2 class="text-h6">Sharing with a server</h2>
          <p class="text-body-1 text-secondary mt-1" data-part="server-line">{{ serverLine }}</p>
          <p class="text-body-1 mt-3">An administrator chooses what this device shares.</p>
        </div>
      </section>
    </template>
  </div>
</template>
