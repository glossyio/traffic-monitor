<!--
  The "System password" section of the Device page (admins only): a new password for the system account, the login
  for Cockpit and SSH. It is a folding section like "Radar settings": closed when the page opens, and opened by its
  heading or by a link to /device#system-password. It asks nothing until Set system password is pressed, then posts
  the password (POST /system/password, the root job setup uses) and follows the job as setup does: done, failed with
  the job's log, or no report in two minutes. The page never shows a system password, so the fields are emptied once
  the job has set it.
-->
<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, messageOf } from '../../api/client'
import type { Job } from '../../api/types'
import { followJob } from '../../components/jobs'

defineProps<{ user: string | null }>()

const ID = 'system-password'
const route = useRoute()
const linked = route.hash === `#${ID}`
const open = ref<string | null>(linked ? ID : null)

type Form = { validate(): Promise<{ valid: boolean }>; resetValidation(): void }
const form = ref<Form | null>(null)
const password = ref('')
const confirm = ref('')
const running = ref(false)
const error = ref('')
const job = ref<Job | null>(null)
const timedOut = ref(false)

const required = (value: string) => !!value || 'Fill this in.'
const matches = (value: string) => value === password.value || "The passwords don't match."

onMounted(async () => {
  if (!linked) return
  await nextTick()
  document.getElementById(ID)?.scrollIntoView?.() // jsdom, in the tests, has no scrollIntoView
})

// Leaving the page stops the polling
let left = false
let following: ReturnType<typeof followJob> | null = null
onBeforeUnmount(() => {
  left = true
  following?.cancel()
})

async function submit() {
  error.value = ''
  job.value = null
  timedOut.value = false
  if (!(await form.value?.validate())?.valid) return
  running.value = true
  try {
    const { data } = await api.POST('/api/v1/system/password', { body: { password: password.value } })
    if (left) return
    following = followJob((data as { id: string }).id)
    const finished = await following.done
    if (left) return
    if (finished) job.value = finished
    else timedOut.value = true
    if (finished?.status === 'succeeded') {
      password.value = ''
      confirm.value = ''
      await nextTick()
      form.value?.resetValidation()
    }
  } catch (caught) {
    error.value = messageOf(caught)
  } finally {
    running.value = false
  }
}
</script>

<template>
  <!-- One expansion panel, as "Tokens and keys" has it: the title, a button, goes inside the h2 -->
  <section :id="ID" class="mt-10 system-password">
    <v-expansion-panels v-model="open" flat>
      <v-expansion-panel :value="ID" class="border">
        <h2 class="text-h6">
          <v-expansion-panel-title class="text-h6">System password</v-expansion-panel-title>
        </h2>
        <v-expansion-panel-text>
          <p class="text-body-1 mb-6">
            The system account,
            <template v-if="user"><strong>{{ user }}</strong>, </template>is the login for Cockpit (the device's
            system tools) and SSH. Set a new password for it here. The password it has now stops working. Nothing on
            the device shows a system password, so keep the new one somewhere safe.
          </p>
          <v-form ref="form" :disabled="running" @submit.prevent="submit">
            <v-text-field
              v-model="password"
              label="New system password"
              type="password"
              hint="At least 10 characters"
              persistent-hint
              autocomplete="new-password"
              class="mb-4"
              :rules="[required]"
            />
            <v-text-field
              v-model="confirm"
              label="Confirm new system password"
              type="password"
              autocomplete="new-password"
              class="mb-2"
              :rules="[required, matches]"
            />
            <v-alert v-if="running" type="info" class="mb-6">
              Setting the system password. This usually takes a few seconds.
            </v-alert>
            <v-alert v-if="error" type="error" class="mb-6">{{ error }}</v-alert>
            <v-alert v-if="job?.status === 'succeeded'" type="success" class="mb-6">
              <template v-if="user">
                System password set. Log in to Cockpit as <strong>{{ user }}</strong> with it from now on.
              </template>
              <template v-else>System password set. Log in to Cockpit with it from now on.</template>
            </v-alert>
            <v-alert v-if="job?.status === 'failed'" type="error" class="mb-6">
              The system password wasn't set, so the account keeps the password it had. The device's log says:
              <pre v-if="job.log.length" class="text-body-2 mt-2 text-wrap">{{ job.log.join('\n') }}</pre>
            </v-alert>
            <v-alert v-if="timedOut" type="warning" class="mb-6">
              The device hasn't reported whether the system password changed. Try the new password in Cockpit. If it
              doesn't work, the old one still does.
            </v-alert>
            <div class="d-flex">
              <v-spacer />
              <v-btn type="submit" color="primary" min-height="44" :loading="running">Set system password</v-btn>
            </div>
          </v-form>
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
  </section>
</template>

<style scoped>
/* Clear the app bar when the page scrolls to the section */
.system-password {
  scroll-margin-top: 80px;
}
</style>
