<!--
  One radar's form in the Device page's "Radar settings": the speed unit, the slowest speed it reports, its signal
  threshold, and the extra commands sent after the Traffic Monitor's own. Save sends them with
  PUT /radars/{name}/settings, which waits up to 20 seconds for the radar's answer, and the form says whether the
  radar confirmed. It works nothing out: each default and limit is in the props, and each check is the API's. Emits
  `saved` with the radar as the answer gives it back, and `reload` when the section should ask the API again (Check
  again, or the settings changed since the page loaded).
-->
<script setup lang="ts">
import { mdiAlertOutline } from '@mdi/js'
import { computed, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../../api/client'
import type { components } from '../../api/schema'
import FieldHelp from '../../components/FieldHelp.vue'
import { decimal } from '../location/lengths'
import {
  noRefusals,
  placeRefusals,
  radarFacts,
  refusalWords,
  refusalsIn,
  reportsSentence,
  unitLabel,
} from './radarSettings'

type RadarSettings = components['schemas']['RadarSettings']
type RadarUnitChoice = components['schemas']['RadarUnitChoice']
type RadarLimits = components['schemas']['RadarLimits']

const props = defineProps<{ radar: RadarSettings; units: RadarUnitChoice[]; limits: RadarLimits }>()
const emit = defineEmits<{ saved: [radar: RadarSettings]; reload: [] }>()

// The form as typed: the unit's word ("kmph"), the two boxes' text, and the commands
const unit = ref('')
const speedText = ref('')
const thresholdText = ref('')
const commands = ref<string[]>([])
const refusals = ref(noRefusals())
const saving = ref(false)
const result = ref<'confirmed' | 'unconfirmed' | 'saved' | 'changed' | null>(null)
const errorText = ref('')

// Read the form from the radar. A new radar (after a save, or when the section loads again) is read the same way, but
// the result line stays until the next edit, so "Saved. The radar confirmed." outlives the section's reload.
function load(radar: RadarSettings) {
  unit.value = radar.speed_unit
  speedText.value = radar.speed_min === null ? '' : String(radar.speed_min)
  thresholdText.value = radar.magnitude_min === null ? '' : String(radar.magnitude_min)
  // A list the file holds in a shape that can't be read starts empty; saving replaces it
  commands.value = radar.commands_readable ? [...radar.extra_commands] : []
  refusals.value = noRefusals()
}
watch(() => props.radar, load, { immediate: true })

// Check again after a save the radar hasn't confirmed: the line goes, and the section loads the radar again
function checkAgain() {
  if (result.value === 'unconfirmed') result.value = null
  emit('reload')
}

// Any edit clears what the last save said
function edited() {
  refusals.value = noRefusals()
  result.value = null
  errorText.value = ''
}

// A box as typed: blank is null; text that isn't a number is `bad` (a comma may be the decimal mark: "12,5"). So is a
// number too large to hold, which reads as Infinity and would go out in JSON as null, the same as blank.
function read(text: string): { value: number | null; bad: boolean } {
  if (!text.trim()) return { value: null, bad: false }
  const value = decimal(text)
  return value !== null && Number.isFinite(value) ? { value, bad: false } : { value: null, bad: true }
}

const ids = computed(() => {
  const name = props.radar.name
  return {
    unit: `${name}-unit`,
    speed: `${name}-speed-min`,
    threshold: `${name}-magnitude-min`,
    unitHelp: `${name}-unit-help`,
    speedHelp: `${name}-speed-min-help`,
    thresholdHelp: `${name}-magnitude-min-help`,
    commandsHelp: `${name}-commands-help`,
  }
})

const facts = computed(() => radarFacts(props.radar.reported))
// Nothing is sent to a radar that is off, so a difference is expected there and isn't shown
const reports = computed(() =>
  props.radar.enabled && props.radar.differs && props.radar.reported
    ? reportsSentence(props.radar.reported, props.units)
    : null,
)

const chosen = computed(() => props.units.find((choice) => choice.value === unit.value))
const label = computed(() => unitLabel(props.units, unit.value))
const speedHint = computed(() => (chosen.value ? `Blank uses ${chosen.value.speed_min_default} ${label.value}.` : ''))
const readInNewUnit = computed(() => unit.value !== props.radar.speed_unit && read(speedText.value).value !== null)

// A loaded command the list now holds fewer times (one of two the same counts): removing one doesn't undo what it set
const commandGone = computed(() => {
  const count = (list: string[], command: string) => list.filter((each) => each === command).length
  const loaded = props.radar.extra_commands
  return loaded.some((command) => count(commands.value, command) < count(loaded, command))
})

// Save is off while the form is as loaded. A list the file holds in a shape that can't be read is never as loaded:
// saving is what puts it right.
const changed = computed(() => {
  const radar = props.radar
  const speed = read(speedText.value)
  const threshold = read(thresholdText.value)
  return (
    unit.value !== radar.speed_unit ||
    speed.bad ||
    speed.value !== radar.speed_min ||
    threshold.bad ||
    threshold.value !== radar.magnitude_min ||
    !radar.commands_readable ||
    commands.value.length !== radar.extra_commands.length ||
    commands.value.some((command, index) => command !== radar.extra_commands[index])
  )
})

function chooseUnit(value: string) {
  unit.value = value
  edited()
}

function typeSpeed(text: string) {
  speedText.value = text
  edited()
}

function typeThreshold(text: string) {
  thresholdText.value = text
  edited()
}

function setCommand(index: number, text: string) {
  commands.value[index] = text
  edited()
}

function addCommand() {
  commands.value.push('')
  edited()
}

function removeCommand(index: number) {
  commands.value.splice(index, 1)
  edited()
}

async function save() {
  const speed = read(speedText.value)
  const threshold = read(thresholdText.value)
  edited()
  // Text that isn't a number is never sent: the API would refuse the body's type, not the value
  if (speed.bad || threshold.bad) {
    refusals.value.speed_min = speed.bad ? [refusalWords('speed_min_range')] : []
    refusals.value.magnitude_min = threshold.bad ? [refusalWords('magnitude_min_range')] : []
    return
  }
  saving.value = true
  try {
    const { data } = await api.PUT('/api/v1/radars/{name}/settings', {
      params: { path: { name: props.radar.name } },
      body: {
        speed_unit: unit.value,
        speed_min: speed.value,
        magnitude_min: threshold.value,
        extra_commands: [...commands.value],
        version: props.radar.version,
      },
    })
    const answer = data!
    result.value = answer.confirmed === true ? 'confirmed' : answer.confirmed === false ? 'unconfirmed' : 'saved'
    emit('saved', answer.radar)
  } catch (failure) {
    const named = failure instanceof ApiError && failure.status === 422 ? refusalsIn(failure.detail) : null
    if (failure instanceof ApiError && failure.status === 409) {
      result.value = 'changed'
      emit('reload')
    } else if (named) {
      refusals.value = placeRefusals(named)
      errorText.value = refusals.value.other.join(' ')
    } else {
      errorText.value = messageOf(failure)
    }
  } finally {
    saving.value = false
  }
}

const RESULT = {
  confirmed: 'Saved. The radar confirmed.',
  unconfirmed: "Saved. The radar hasn't confirmed yet.",
  saved: 'Saved.',
  changed: 'The settings changed since this page loaded. They have been loaded again.',
}
</script>

<template>
  <div>
    <h3 class="text-subtitle-1 font-weight-medium">{{ radar.name }}</h3>
    <p v-if="facts" class="text-body-2 text-secondary">{{ facts }}</p>
    <p v-if="!radar.enabled" class="text-body-1 mt-2">
      This radar is off. Its settings are saved, and sent when it is turned on.
    </p>
    <v-alert v-if="reports" variant="tonal" class="mt-4">
      {{ reports }}
      <template #append>
        <v-btn variant="text" min-height="44" @click="emit('reload')">Check again</v-btn>
      </template>
    </v-alert>

    <div class="mt-6">
      <FieldHelp label="Speed unit" :help-id="ids.unitHelp">
        <v-select
          :model-value="unit"
          :items="units"
          item-title="label"
          item-value="value"
          label="Speed unit"
          variant="outlined"
          min-width="min(14rem, 100%)"
          max-width="20rem"
          hide-details="auto"
          :error-messages="refusals.speed_unit"
          :id="ids.unit"
          :aria-describedby="`${ids.unit}-messages ${ids.unitHelp}`"
          :disabled="saving"
          @update:model-value="chooseUnit"
        />
        <template #help>
          The unit the radar reports speeds in. The Traffic Monitor sets mph unless you change it. Speeds recorded from
          then on are in the new unit; earlier records keep theirs.
        </template>
      </FieldHelp>
    </div>

    <div class="mt-6">
      <FieldHelp label="Slowest speed reported" :help-id="ids.speedHelp">
        <v-text-field
          :model-value="speedText"
          label="Slowest speed reported"
          inputmode="decimal"
          autocomplete="off"
          :suffix="label"
          min-width="min(14rem, 100%)"
          max-width="20rem"
          :hint="speedHint"
          persistent-hint
          hide-details="auto"
          :error-messages="refusals.speed_min"
          :id="ids.speed"
          :aria-describedby="`${ids.speed}-messages ${ids.speedHelp}`"
          :disabled="saving"
          @update:model-value="typeSpeed"
        />
        <template #help>The radar reports nothing slower than this. 0 turns the limit off.</template>
      </FieldHelp>
      <p v-if="readInNewUnit" class="text-body-2 mt-1">This number is now read in {{ label }}. Check it.</p>
    </div>

    <div class="mt-6">
      <FieldHelp label="Signal threshold" :help-id="ids.thresholdHelp">
        <v-text-field
          :model-value="thresholdText"
          label="Signal threshold"
          inputmode="decimal"
          autocomplete="off"
          min-width="min(14rem, 100%)"
          max-width="20rem"
          :hint="`Blank uses ${limits.magnitude_min_default}.`"
          persistent-hint
          hide-details="auto"
          :error-messages="refusals.magnitude_min"
          :id="ids.threshold"
          :aria-describedby="`${ids.threshold}-messages ${ids.thresholdHelp}`"
          :disabled="saving"
          @update:model-value="typeThreshold"
        />
        <template #help>
          The radar reports nothing weaker than this. 0 turns the limit off. The maker calls it magnitude.
        </template>
      </FieldHelp>
    </div>

    <div class="mt-6">
      <FieldHelp label="Extra commands" :help-id="ids.commandsHelp">
        <h4 class="text-subtitle-2 font-weight-medium flex-grow-1 align-self-center">Extra commands</h4>
        <template #help>
          Type each command as the maker's API note writes it, with no line ending. The device adds the ending a command
          needs. A command is kept as typed in the device's settings file and in its backups, so think twice before
          putting a password in one.
        </template>
      </FieldHelp>
      <p class="text-body-2 text-secondary mb-3">
        Sent after the Traffic Monitor's own, top to bottom, each time the radar is set up.
      </p>
      <v-alert v-if="!radar.commands_readable" variant="tonal" class="mb-3">
        The extra commands in the settings file can't be read. Saving replaces them with the list here.
      </v-alert>
      <!-- A command is kept as typed, spaces and all: the API trims it before it checks and stores it -->
      <div v-for="(command, index) in commands" :key="index" class="d-flex flex-wrap align-start ga-3 mb-2">
        <v-text-field
          :model-value="command"
          :label="`Command ${index + 1}`"
          autocomplete="off"
          autocapitalize="none"
          spellcheck="false"
          min-width="min(12rem, 100%)"
          hide-details="auto"
          :error-messages="refusals.rows[index] ?? []"
          :disabled="saving"
          @update:model-value="(text: string) => setCommand(index, text)"
        />
        <v-btn
          variant="text"
          color="primary"
          min-height="44"
          :height="56"
          :aria-label="`Remove command ${index + 1}`"
          :disabled="saving"
          @click="removeCommand(index)"
        >
          Remove
        </v-btn>
      </div>
      <p v-for="words in refusals.list" :key="words" data-list-refusal class="text-body-2 text-error mb-2">
        {{ words }}
      </p>
      <v-btn
        variant="text"
        color="primary"
        min-height="44"
        :disabled="saving || commands.length >= limits.commands_max"
        @click="addCommand"
      >
        Add a command
      </v-btn>
      <v-alert v-if="commands.length" variant="tonal" :icon="mdiAlertOutline" class="mt-4">
        A command can change the kind of report the radar sends. The Traffic Monitor may then record no speeds, or wrong
        ones.
      </v-alert>
      <p v-if="commandGone" class="text-body-2 mt-4">
        Removing a command stops sending it. It doesn't undo it: the radar keeps a setting until another command changes
        it.
      </p>
    </div>

    <div class="border-t pt-6 mt-6">
      <p class="text-body-2 text-secondary mb-4">
        Saving sends these to the radar now and each time it is set up. It starts no new deployment; the setup history
        notes what changed.
      </p>
      <v-alert v-if="errorText" type="error" class="mb-4">{{ errorText }}</v-alert>
      <div class="d-flex flex-wrap align-center ga-3">
        <v-btn
          color="primary"
          size="large"
          min-height="44"
          :loading="saving"
          :disabled="saving || !changed"
          @click="save"
        >
          Save
        </v-btn>
        <p v-if="saving" role="status" class="text-body-1">Waiting for the radar to confirm…</p>
        <div v-if="result" data-result class="d-flex flex-wrap align-center ga-3">
          <p role="status" class="text-body-1">{{ RESULT[result] }}</p>
          <v-btn v-if="result === 'unconfirmed'" variant="text" color="primary" min-height="44" @click="checkAgain">
            Check again
          </v-btn>
        </div>
      </div>
    </div>
  </div>
</template>
