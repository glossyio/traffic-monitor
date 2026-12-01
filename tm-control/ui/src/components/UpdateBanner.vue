<!--
  A line on the home page, for everyone signed in, while an update is running and for a day after one ends (the control
  app decides the day), so a viewer who opens the page during the switch knows why the device goes quiet. An admin gets
  a link to the Software update page, where the run is followed; a viewer gets the line alone. It asks when the home
  page loads and again every 10 seconds while the update runs, so the line follows the run to its end, and it works
  out "2 hours ago" again every minute. It shows nothing for no notice or when the first answer can't be read, and an
  ask that fails while it shows leaves the line as it is: the device is expected to go quiet in the switch.
-->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../api/client'
import { noticeLine } from '../modules/update/words'
import type { Notice } from '../modules/update/update'
import { useSession } from '../stores/session'

const NOTICE_POLL_MS = 10_000
const CLOCK_MS = 60_000 // how often "2 hours ago" is worked out again
const NOTICE_ASK_TIMEOUT_MS = 8000 // one ask that gets no answer in this long fails like a network error

const session = useSession()
const notice = ref<Notice | null>(null)
const now = ref(Date.now()) // when the line's last answer came, for "2 hours ago"
let stopped = false
let poll: ReturnType<typeof setTimeout> | undefined
let clock: ReturnType<typeof setInterval> | undefined

async function ask() {
  const controller = new AbortController()
  const limit = setTimeout(() => controller.abort(), NOTICE_ASK_TIMEOUT_MS)
  try {
    const { data } = await api.GET('/api/v1/update/notice', { signal: controller.signal })
    if (stopped) return
    // `null` means nothing to say; anything that isn't a notice is not one
    const answer = data as Notice | null | undefined
    notice.value = answer && typeof answer.status === 'string' ? answer : null
    now.value = Date.now()
  } catch {
    // The last line stays
  } finally {
    clearTimeout(limit)
  }
  if (!stopped && notice.value?.status === 'running') poll = setTimeout(() => void ask(), NOTICE_POLL_MS)
}

onMounted(() => {
  void ask()
  clock = setInterval(() => (now.value = Date.now()), CLOCK_MS)
})
onBeforeUnmount(() => {
  stopped = true
  clearTimeout(poll)
  clearInterval(clock)
})

const look = computed<'info' | 'success' | 'warning'>(() =>
  notice.value?.status === 'running' ? 'info' : notice.value?.status === 'ok' ? 'success' : 'warning',
)
</script>

<template>
  <v-alert v-if="notice" :type="look" class="mb-6">
    {{ noticeLine(notice, now) }}
    <template v-if="session.isAdmin" #append>
      <v-btn variant="text" size="large" to="/update">See it</v-btn>
    </template>
  </v-alert>
</template>
