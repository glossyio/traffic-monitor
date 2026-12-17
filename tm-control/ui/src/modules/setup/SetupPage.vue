<!--
  First run, in five steps on one page: welcome, the operator agreement, the administrator account (which claims the
  device with its setup code), an optional new system password, and sharing (the Sharing page's form, when the
  ThingsBoard token is already set; nothing is shared unless the admin turns it on). The API checks everything; this
  page collects the answers, posts them, and shows the API's messages.
-->
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import type { Device, Eula, Job } from '../../api/types'
import EulaText from '../../components/EulaText.vue'
import HotspotNote from '../../components/HotspotNote.vue'
import { followJob } from '../../components/jobs'
import { goNext } from '../../next'
import { useSession } from '../../stores/session'
import SharingForm from '../sharing/SharingForm.vue'

type SharingState = components['schemas']['SharingState']

const STEPS = ['Welcome', 'Operator agreement', 'Administrator account', 'System password', 'Sharing']

const session = useSession()
const router = useRouter()
const route = useRoute()

const step = ref(1)
const progress = computed(() => (step.value / STEPS.length) * 100)

// Each step's heading takes the keyboard focus, so a screen reader announces the new step
const heading = ref<HTMLElement | null>(null)
watch(step, async () => {
  await nextTick()
  heading.value?.focus()
})

const required = (value: string) => !!value || 'Fill this in.'

// Step 2: the operator agreement
const eula = ref<Eula | null>(null)
const eulaError = ref('')
const accepted = ref(false)

async function loadEula() {
  eulaError.value = ''
  try {
    const { data } = await api.GET('/api/v1/setup/eula')
    eula.value = data as Eula
  } catch (error) {
    eulaError.value = messageOf(error)
  }
}

async function startSetup() {
  step.value = 2
  if (!eula.value) await loadEula()
}

// Step 3: the administrator account
const claimForm = ref<{ validate: () => Promise<{ valid: boolean }> } | null>(null)
const setupCode = ref('')
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const claiming = ref(false)
const claimError = ref('')
const alreadyClaimed = ref(false)

// Typed or pasted as "abcd efgh", "ABCDEFGH", or "ABCD-EFGH": shown as the card prints it, ABCD-EFGH. Nothing is cut
// off: a longer paste ("Code: ABCD-EFGH") stays too long, and wholeCode refuses it, rather than becoming another code.
function formatSetupCode(text: string) {
  const chars = text.toUpperCase().replace(/[^A-Z0-9]/g, '')
  return chars.length > 4 ? `${chars.slice(0, 4)}-${chars.slice(4)}` : chars
}

// The raw text first, then the formatted code: when formatting gives the code the field already had (a pasted
// " ABCD-EFGH" over ABCD-EFGH), Vue would see no change and leave the raw text showing.
async function onSetupCodeInput(text: string) {
  setupCode.value = text
  await nextTick()
  setupCode.value = formatSetupCode(text)
}

const passwordsMatch = (value: string) => value === password.value || "The passwords don't match."
// Checked here so a mistyped code doesn't use up one of the device's limited tries
const wholeCode = (value: string) => value.replace('-', '').length === 8 || 'The setup code has 8 letters and digits.'

async function claim() {
  claimError.value = ''
  alreadyClaimed.value = false
  if (!(await claimForm.value?.validate())?.valid) return
  claiming.value = true
  try {
    await api.POST('/api/v1/setup/claim', {
      body: {
        setup_code: setupCode.value,
        username: username.value,
        password: password.value,
        eula_version: eula.value?.version ?? '',
      },
    })
    await session.refresh()
    step.value = 4
  } catch (error) {
    const wrongCode = error instanceof ApiError && error.code === 'invalid_setup_code'
    claimError.value = wrongCode
      ? `${messageOf(error)} Check the code on the card or in the installer's output and try again.`
      : messageOf(error)
    alreadyClaimed.value = error instanceof ApiError && error.code === 'already_claimed'
  } finally {
    claiming.value = false
  }
}

// Step 4: the system password, set by a root job that the page waits for
const systemForm = ref<{ validate: () => Promise<{ valid: boolean }> } | null>(null)
const samePassword = ref(false)
const systemPassword = ref('')
const confirmSystemPassword = ref('')
const systemError = ref('')
const job = ref<Job | null>(null)
const jobRunning = ref(false)
const jobTimedOut = ref(false) // the job never reported a result within JOB_DEADLINE_MS (jobs.ts): setup goes on

const systemPasswordsMatch = (value: string) => value === systemPassword.value || "The passwords don't match."

// The system account's name, read once when this step opens. Until it arrives, or if it can't be read, the texts
// leave the name out.
const systemUser = ref<string | null>(null)
watch(step, async (now) => {
  if (now !== 4) return
  try {
    const { data } = await api.GET('/api/v1/system/device')
    systemUser.value = (data as Device).system_user ?? null
  } catch {
    // The name is a convenience: the step works without it
  }
})

watch(samePassword, (same) => {
  systemPassword.value = same ? password.value : ''
  confirmSystemPassword.value = same ? password.value : ''
})

// Leaving the page (Skip and keep the current password, or the browser's back button) stops the polling
let left = false
let following: ReturnType<typeof followJob> | null = null
onBeforeUnmount(() => {
  left = true
  following?.cancel()
})

async function setSystemPassword() {
  systemError.value = ''
  job.value = null
  jobTimedOut.value = false
  if (!(await systemForm.value?.validate())?.valid) return
  jobRunning.value = true
  try {
    const { data } = await api.POST('/api/v1/system/password', { body: { password: systemPassword.value } })
    if (left) return
    following = followJob((data as { id: string }).id)
    const finished = await following.done
    if (left) return
    if (finished) job.value = finished
    else jobTimedOut.value = true
  } catch (error) {
    systemError.value = messageOf(error)
  } finally {
    jobRunning.value = false
  }
}

// Step 5: sharing, read when the step opens. With the token already set the form is offered; without one the step only
// says what sharing is, since the token is entered on the Sharing page. If the state can't be read, the same.
const sharing = ref<SharingState | null>(null)

async function loadSharing() {
  try {
    const { data } = await api.GET('/api/v1/sharing')
    sharing.value = data as SharingState
  } catch {
    sharing.value = null
  }
}

const showForm = computed(() => !!sharing.value?.token?.set && sharing.value.writable)

watch(step, (now) => {
  if (now === 5) void loadSharing()
})

function finish() {
  void goNext(router, route.query.next)
}
</script>

<template>
  <div>
    <HotspotNote />
    <p class="text-body-2 text-secondary mb-2">Step {{ step }} of {{ STEPS.length }}: {{ STEPS[step - 1] }}</p>
    <v-progress-linear :model-value="progress" color="primary" rounded height="4" class="mb-8" />

    <section v-if="step === 1">
      <h1 ref="heading" tabindex="-1" class="text-h5 text-primary mb-4">Set up this Traffic Monitor</h1>
      <p class="text-body-1 mb-4">
        Setup takes a few minutes. You'll accept the operator agreement, create the administrator account for this
        device, and can give the device a new system password.
      </p>
      <p class="text-body-1 mb-8">
        You need the setup code. It's printed on the card that came with the device, or at the end of the installer's
        output if you installed Traffic Monitor yourself.
      </p>
      <v-btn color="primary" size="large" block @click="startSetup">Start setup</v-btn>
    </section>

    <section v-else-if="step === 2">
      <h1 ref="heading" tabindex="-1" class="text-h5 text-primary mb-4">Read the operator agreement</h1>
      <v-alert v-if="eulaError" type="error" class="mb-4">
        {{ eulaError }}
        <template #append>
          <v-btn variant="text" @click="loadEula">Try again</v-btn>
        </template>
      </v-alert>
      <v-progress-linear v-else-if="!eula" indeterminate color="primary" class="mb-4" />
      <EulaText v-else :markdown="eula.markdown" />
      <v-checkbox
        v-model="accepted"
        :disabled="!eula"
        label="I accept the operator agreement"
        hide-details
        class="mt-4 mb-6 ms-n2"
      />
      <div class="d-flex ga-3">
        <v-btn variant="text" size="large" @click="step = 1">Back</v-btn>
        <v-spacer />
        <v-btn color="primary" size="large" :disabled="!accepted" @click="step = 3">Continue</v-btn>
      </div>
    </section>

    <section v-else-if="step === 3">
      <h1 ref="heading" tabindex="-1" class="text-h5 text-primary mb-4">Create the administrator account</h1>
      <p class="text-body-1 mb-6">
        The administrator can change settings and add accounts for other people. Choose a password you don't use
        anywhere else.
      </p>
      <v-form ref="claimForm" @submit.prevent="claim">
        <v-text-field
          :model-value="setupCode"
          label="Setup code"
          placeholder="XXXX-XXXX"
          hint="8 letters and digits, from the card that came with the device or the end of the installer's output"
          persistent-hint
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          class="setup-code mb-4"
          :rules="[required, wholeCode]"
          @update:model-value="onSetupCodeInput"
        />
        <v-text-field
          v-model="username"
          label="Username"
          hint="3 to 32 characters: lowercase letters, digits, dots, dashes, or underscores"
          persistent-hint
          autocomplete="username"
          autocapitalize="none"
          spellcheck="false"
          class="mb-4"
          :rules="[required]"
        />
        <v-text-field
          v-model="password"
          label="Password"
          type="password"
          hint="At least 10 characters"
          persistent-hint
          autocomplete="new-password"
          class="mb-4"
          :rules="[required]"
        />
        <v-text-field
          v-model="confirmPassword"
          label="Confirm password"
          type="password"
          autocomplete="new-password"
          class="mb-2"
          :rules="[required, passwordsMatch]"
        />
        <v-alert v-if="claimError" type="error" class="mb-6">
          {{ claimError }}
          <div v-if="alreadyClaimed" class="mt-3">
            <v-btn color="primary" variant="flat" to="/login">Log in</v-btn>
          </div>
        </v-alert>
        <div class="d-flex ga-3">
          <v-btn variant="text" size="large" @click="step = 2">Back</v-btn>
          <v-spacer />
          <v-btn type="submit" color="primary" size="large" :loading="claiming">Claim this device</v-btn>
        </div>
      </v-form>
    </section>

    <section v-else-if="step === 4">
      <h1 ref="heading" tabindex="-1" class="text-h5 text-primary mb-4">Set the system password</h1>
      <template v-if="job?.status === 'succeeded'">
        <v-alert type="success" class="mb-6">
          <template v-if="systemUser">
            System password set. From now on, log in to Cockpit (the device's system tools) and over SSH as
            <strong>{{ systemUser }}</strong> with this password.
          </template>
          <template v-else>
            System password set. Use it from now on to log in to Cockpit (the device's system tools) and over SSH.
          </template>
        </v-alert>
        <v-btn color="primary" size="large" block @click="step = 5">Continue</v-btn>
      </template>
      <template v-else-if="jobTimedOut">
        <v-alert type="warning" class="mb-6">
          The device hasn't reported whether the system password changed. It may still change in a moment, and you
          can go on with setup.
          <template v-if="systemUser">
            Later, log in to Cockpit as <strong>{{ systemUser }}</strong> with the new password.
          </template>
          <template v-else>Later, log in to Cockpit with the new password.</template>
          If it doesn't work, use the old one, and change it on Cockpit's Accounts page.
        </v-alert>
        <v-btn color="primary" size="large" block @click="step = 5">Continue</v-btn>
      </template>
      <template v-else>
        <p class="text-body-1 mb-6">
          The device also has a system account,
          <template v-if="systemUser"><strong>{{ systemUser }}</strong>, </template>for Cockpit (the device's system
          tools) and SSH. Give it a new password now, or skip this and keep the password it has. If the device came
          with a printed card, the password it has is the one on the card: set a new one if anyone else has seen the
          card.
        </p>
        <v-form ref="systemForm" :disabled="jobRunning" @submit.prevent="setSystemPassword">
          <v-checkbox
            v-model="samePassword"
            label="Use the same password as my account"
            hint="One password to remember, but no spare: the system password is how a lost administrator password is reset."
            persistent-hint
            class="mb-4 ms-n2 same-password"
          />
          <v-text-field
            v-model="systemPassword"
            label="System password"
            type="password"
            hint="At least 10 characters"
            persistent-hint
            autocomplete="new-password"
            class="mb-4"
            :rules="[required]"
          />
          <v-text-field
            v-model="confirmSystemPassword"
            label="Confirm system password"
            type="password"
            autocomplete="new-password"
            class="mb-2"
            :rules="[required, systemPasswordsMatch]"
          />
          <v-alert v-if="jobRunning" type="info" class="mb-6">
            Setting the system password. This usually takes a few seconds; you can skip ahead without waiting.
          </v-alert>
          <v-alert v-if="systemError" type="error" class="mb-6">{{ systemError }}</v-alert>
          <v-alert v-if="job?.status === 'failed'" type="error" class="mb-6">
            The system password wasn't set, so the account keeps the password it had. The device's log says:
            <pre v-if="job.log.length" class="text-body-2 mt-2 text-wrap">{{ job.log.join('\n') }}</pre>
          </v-alert>
          <!-- Stacked, the main action on top: the skip button's words don't fit beside it in the step's column -->
          <v-btn type="submit" color="primary" size="large" block class="mb-3" :loading="jobRunning">
            Set system password
          </v-btn>
          <!-- While the job runs it sets the new password anyway, so the button then promises nothing about it -->
          <v-btn variant="text" size="large" block @click="step = 5">
            {{ jobRunning ? 'Continue without waiting' : 'Skip and keep the current password' }}
          </v-btn>
        </v-form>
      </template>
    </section>

    <section v-else>
      <h1 ref="heading" tabindex="-1" class="text-h5 text-primary mb-4">Sharing</h1>
      <p class="text-body-1 mb-6">
        This device shares nothing unless you turn it on. You can send its counts and speeds to Traffic Monitor's
        server or to your own, and choose how much of its location goes with them. You can do this now or later on the
        Sharing page.
      </p>
      <SharingForm
        v-if="sharing && showForm"
        :state="sharing"
        first-run
        class="mb-6"
        @saved="finish"
        @reload="loadSharing"
      />
      <!-- With no form it is the only button, so it is the filled one; under the form's Save it is the quiet one -->
      <v-btn :variant="showForm ? 'outlined' : 'flat'" color="primary" size="large" @click="finish">Not now</v-btn>
    </section>
  </div>
</template>

<style scoped>
/* The setup code reads like the card it's printed on: monospace, larger, spaced out */
.setup-code :deep(input) {
  font-family: ui-monospace, 'SF Mono', 'Cascadia Mono', 'Roboto Mono', Menlo, Consolas, monospace;
  font-size: 1.375rem;
  letter-spacing: 0.15em;
}

/* The tick box's sentence starts where its label does, not under the box */
.same-password :deep(.v-input__details) {
  padding-inline-start: 40px;
}
.same-password :deep(.v-messages__message) {
  line-height: 1.4; /* a sentence of two lines, not a one-line hint */
  hyphens: manual;
}
</style>
