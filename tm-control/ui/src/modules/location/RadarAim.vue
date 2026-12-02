<!--
  A radar's aim on the Mounting page: the angle into the road, the street, the road from above, what the correction
  does, the choice to type the angles, and what the radar reports. The page holds the form (`form`) and sends it; this
  part shows it, emits what was typed or chosen, and shows `values`, the newest answer's for this radar, as the page
  shows the side view. It works none of the numbers out. The README's "The radar's aim on the Mounting page" has the
  layout and the reasons.
-->
<script setup lang="ts">
import { computed, useId } from 'vue'
import type { components } from '../../api/schema'
import { both, type Unit } from './lengths'
import Marked from './Marked.vue'
import MarkedLine from './MarkedLine.vue'
import { useMarks, words } from './marks'
import {
  crossNote,
  directionLines,
  errorLine,
  laneLines,
  missingNote,
  outsideNote,
  radarFacts,
  rangeNote,
  readBack,
  steepNote,
  TICK_LABEL,
  TICK_NOTE,
  TICK_ZONES,
  type AimChoice,
  type AimForm,
  type AimText,
} from './radarAim'
import RoadTopView from './RoadTopView.vue'

type SensorMounting = components['schemas']['SensorMounting']

const props = defineProps<{
  form: AimForm
  values: SensorMounting | undefined // the newest answer's, else as loaded
  unit: Unit
  disabled: boolean
  canCheck: boolean
  working: boolean // a dry run is waiting or on its way
  loads: number // counts the page's loads, which mark nothing as changed
  messages: (field: string) => string[] // the API's sentence for a refused field
}>()

const emit = defineEmits<{
  text: [field: AimText, text: string]
  choose: [field: AimChoice, value: number | boolean | string | null]
  typed: [typed: boolean]
  street: [open: boolean]
  tick: [on: boolean]
  check: []
}>()

const NOT_A_NUMBER = 'Enter a number, such as 12 or 12.5.'
const COUNTS = [0, 1, 2, 3]
const NO_SIDE = 'not_set' // the side's Don't know, which the form holds as null

const aim = computed(() => props.values?.aim ?? null)
const correction = computed(() => props.values?.correction ?? null)
const lines = computed(() => (aim.value ? directionLines(aim.value, props.form.typed, props.unit) : []))
// The 5° line, then each direction's: the numbers that changed since the answer before are marked for a moment
const marks = useMarks(
  () => (aim.value ? [errorLine(aim.value), ...lines.value] : []),
  () => props.loads,
)
// The line to the Cameras page, marked for a moment when a tick brings it
const zoneMarks = useMarks(
  () => (props.form.intersection === true ? [words(TICK_ZONES.join(''))] : []),
  () => props.loads,
)
const leftOver = computed(() => (aim.value && !props.form.typed ? laneLines(aim.value) : []))
const reported = computed(() => (correction.value ? readBack(correction.value) : null))
const facts = computed(() => (correction.value?.in_force ? radarFacts(correction.value.in_force) : ''))

// The steep and outside notes sit under the drawing; a line by the field leads to each. A press scrolls to the note
// and moves the focus there, without a change to the address, which the router would read as a new page.
const steepId = useId()
const outsideId = useId()

function toNote(id: string) {
  const note = document.getElementById(id)
  note?.scrollIntoView?.({ block: 'center' })
  note?.focus()
}

function chooseSide(value: unknown) {
  emit('choose', 'inboundSide', value === NO_SIDE ? null : (value as string))
}

function errors(field: { bad: boolean }, name: string): string[] {
  return field.bad ? [NOT_A_NUMBER] : props.messages(name)
}
</script>

<template>
  <div class="mt-6">
    <!-- Clear empties the angle: empty is no correction, while 0 is an angle -->
    <div data-field="road_angle_deg" class="d-flex align-start ga-3">
      <v-text-field
        :model-value="form.road.text"
        label="Angle into the road"
        inputmode="decimal"
        autocomplete="off"
        suffix="°"
        max-width="20rem"
        hide-details="auto"
        :error-messages="errors(form.road, 'road_angle_deg')"
        :disabled="disabled"
        @update:model-value="(text: string) => emit('text', 'road', text)"
      />
      <v-btn
        size="large"
        :height="56"
        variant="outlined"
        aria-label="Clear the angle into the road"
        :disabled="disabled || form.road.text === ''"
        @click="emit('text', 'road', '')"
      >
        Clear
      </v-btn>
    </div>
    <p class="text-body-2 text-secondary mt-1">
      How far the radar points across the road. 0 is straight along the road, 90 is straight across. Leave it empty for
      no correction: speeds stay as the radar reads them. 0 is an angle too: with the street filled in, it still
      corrects for lanes off to the side. Stand behind the unit, sight along it, and compare with the kerb. The radar
      calls traffic coming toward the unit inbound, and traffic going away outbound.
    </p>
    <p v-if="aim" class="text-body-2 text-secondary mt-1"><MarkedLine :line="errorLine(aim)" :marks="marks[0]" /></p>
    <p v-if="aim?.steep" class="text-body-2 mt-1">
      <a :href="`#${steepId}`" class="text-warning" @click.prevent="toNote(steepId)">
        This angle is steep: see the note below.
      </a>
    </p>
    <p v-if="aim?.outside" class="text-body-2 mt-1">
      <a :href="`#${outsideId}`" class="text-warning" @click.prevent="toNote(outsideId)">
        A lane is outside the beam: see the note below.
      </a>
    </p>
    <p v-if="working" class="text-body-2 text-secondary mt-1">Working it out…</p>
    <p v-else-if="aim" class="text-body-2 text-secondary mt-1">
      The numbers below are worked out again after each change.
    </p>

    <v-expansion-panels
      :model-value="form.street ? 'street' : null"
      flat
      bg-color="background"
      class="mt-4"
      @update:model-value="(open: unknown) => emit('street', open === 'street')"
    >
      <v-expansion-panel value="street" class="border">
        <v-expansion-panel-title>The street (optional)</v-expansion-panel-title>
        <v-expansion-panel-text>
          <p class="text-body-2 text-secondary mb-4">
            You can leave these out. They make the correction a little more exact and add the drawing.
          </p>
          <v-text-field
            :model-value="form.laneDistance.text"
            label="Distance to the nearest traffic lane"
            inputmode="decimal"
            autocomplete="off"
            :suffix="unit"
            max-width="20rem"
            :hint="both(form.laneDistance.value, unit)"
            persistent-hint
            hide-details="auto"
            :error-messages="errors(form.laneDistance, 'lane_distance_m')"
            :disabled="disabled"
            @update:model-value="(text: string) => emit('text', 'laneDistance', text)"
          />
          <p class="text-body-2 text-secondary mt-1">
            Straight across, from the unit to the near edge of the first lane that carries traffic.
          </p>
          <v-text-field
            :model-value="form.laneWidth.text"
            label="Width of one lane"
            inputmode="decimal"
            autocomplete="off"
            :suffix="unit"
            max-width="20rem"
            :hint="both(form.laneWidth.value, unit)"
            persistent-hint
            hide-details="auto"
            class="mt-4"
            :error-messages="errors(form.laneWidth, 'lane_width_m')"
            :disabled="disabled"
            @update:model-value="(text: string) => emit('text', 'laneWidth', text)"
          />
          <v-radio-group
            :model-value="form.lanesInbound"
            data-field="lanes_inbound"
            inline
            hide-details="auto"
            class="mt-4"
            :error-messages="messages('lanes_inbound')"
            :disabled="disabled"
            @update:model-value="(value: unknown) => emit('choose', 'lanesInbound', value as number)"
          >
            <!-- Vuetify's group label is one line cut short; this one wraps on a phone -->
            <template #label><span class="text-wrap">Inbound lanes (coming toward the unit)</span></template>
            <v-radio v-for="count in COUNTS" :key="count" :value="count" :label="String(count)" />
          </v-radio-group>
          <v-radio-group
            :model-value="form.lanesOutbound"
            data-field="lanes_outbound"
            inline
            hide-details="auto"
            class="mt-2"
            :error-messages="messages('lanes_outbound')"
            :disabled="disabled"
            @update:model-value="(value: unknown) => emit('choose', 'lanesOutbound', value as number)"
          >
            <!-- Vuetify's group label is one line cut short; this one wraps on a phone -->
            <template #label><span class="text-wrap">Outbound lanes (going away from it)</span></template>
            <v-radio v-for="count in COUNTS" :key="count" :value="count" :label="String(count)" />
          </v-radio-group>
          <v-checkbox
            :model-value="form.turnLane === true"
            label="A turning lane in the middle"
            hide-details="auto"
            :error-messages="messages('turn_lane')"
            :disabled="disabled"
            @update:model-value="(value: boolean | null) => emit('choose', 'turnLane', value === true)"
          />
          <!-- Don't know is chosen while the side is empty; its word is this part's own and leaves it as null -->
          <v-radio-group
            :model-value="form.inboundSide ?? NO_SIDE"
            data-field="inbound_side"
            label="Inbound traffic is on"
            hide-details="auto"
            :error-messages="messages('inbound_side')"
            :disabled="disabled"
            @update:model-value="chooseSide"
          >
            <v-radio value="near" label="the near side" />
            <v-radio value="far" label="the far side" />
            <v-radio
              :value="NO_SIDE"
              label="Don't know, or one shared lane (both directions use one angle, the angle into the road)"
            />
          </v-radio-group>
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>

    <v-checkbox
      :model-value="form.intersection === true"
      :label="TICK_LABEL"
      hide-details="auto"
      class="mt-4"
      :error-messages="messages('intersection')"
      :disabled="disabled"
      @update:model-value="(value: boolean | null) => emit('tick', value === true)"
    />
    <p class="text-body-2 text-secondary mt-1">{{ TICK_NOTE }}</p>
    <p v-if="aim" class="text-body-2 text-secondary mt-1">{{ crossNote(aim) }}</p>
    <Marked
      v-if="form.intersection === true"
      tag="p"
      :on="zoneMarks[0]?.[0] === true"
      class="text-body-2 text-secondary mt-1"
    >
      {{ TICK_ZONES[0] }}<router-link to="/cameras" class="text-primary">{{ TICK_ZONES[1] }}</router-link
      >{{ TICK_ZONES[2] }}
    </Marked>

    <div class="mt-6">
      <RoadTopView
        :aim="aim"
        :road-angle-deg="values?.road_angle_deg ?? null"
        :lane-width-m="values?.lane_width_m ?? null"
        :unit="unit"
      />
    </div>

    <template v-if="aim">
      <p v-for="(line, index) in lines" :key="index" class="text-body-1 mt-4">
        <MarkedLine :line="line" :marks="marks[index + 1]" />
      </p>
      <p v-for="line in leftOver" :key="line" class="text-body-2 text-secondary mt-2">{{ line }}</p>
      <p class="text-body-2 text-secondary mt-2">Every lane in a direction gets the same correction.</p>
      <v-alert v-if="aim.steep" :id="steepId" tabindex="-1" type="warning" variant="tonal" class="mt-4">
        {{ steepNote(aim) }}
      </v-alert>
      <v-alert v-if="aim.outside" :id="outsideId" tabindex="-1" type="warning" variant="tonal" class="mt-4">
        {{ outsideNote(aim, unit) }}
      </v-alert>
      <v-alert v-if="correction?.range_assumed" type="info" variant="tonal" class="mt-4">{{ rangeNote(aim) }}</v-alert>
      <p v-if="aim.street_missing.length" class="text-body-1 mt-4">{{ missingNote(aim) }}</p>
    </template>

    <v-radio-group
      :model-value="form.typed ? 'typed' : 'worked'"
      data-field="cosine_typed"
      label="Speed correction"
      hide-details="auto"
      class="mt-6"
      :error-messages="messages('cosine_typed')"
      :disabled="disabled"
      @update:model-value="(value: unknown) => emit('typed', value === 'typed')"
    >
      <v-radio value="worked" label="Worked out from the angle" />
      <v-radio value="typed" label="I'll type the angles" />
    </v-radio-group>
    <template v-if="form.typed">
      <v-text-field
        :model-value="form.inbound.text"
        label="Inbound angle"
        inputmode="decimal"
        autocomplete="off"
        suffix="°"
        max-width="20rem"
        hint="Coming toward the unit"
        persistent-hint
        hide-details="auto"
        class="mt-2"
        :error-messages="errors(form.inbound, 'cosine_inbound_deg')"
        :disabled="disabled"
        @update:model-value="(text: string) => emit('text', 'inbound', text)"
      />
      <v-text-field
        :model-value="form.outbound.text"
        label="Outbound angle"
        inputmode="decimal"
        autocomplete="off"
        suffix="°"
        max-width="20rem"
        hint="Going away from the unit"
        persistent-hint
        hide-details="auto"
        class="mt-4"
        :error-messages="errors(form.outbound, 'cosine_outbound_deg')"
        :disabled="disabled"
        @update:model-value="(text: string) => emit('text', 'outbound', text)"
      />
      <p class="text-body-2 text-secondary mt-2">
        What the typed angles do to speeds is shown just above Save.
      </p>
    </template>

    <template v-if="reported">
      <p v-if="reported.kind === 'agrees'" class="text-body-1 mt-6">{{ reported.text }}</p>
      <v-alert v-else variant="tonal" class="mt-6">
        {{ reported.text }}
        <template v-if="reported.kind !== 'no_angles'" #append>
          <v-btn variant="text" min-height="44" :disabled="!canCheck" @click="emit('check')">Check again</v-btn>
        </template>
      </v-alert>
      <p v-if="facts" class="text-body-1 mt-2">{{ facts }}</p>
    </template>
  </div>
</template>
