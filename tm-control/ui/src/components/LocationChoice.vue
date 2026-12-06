<!--
  Which location leaves the device: none, an approximate one of five sizes, or the exact one. Each choice's note is
  smaller text under it, never in brackets after its label, and its radio names the notes under it
  (`aria-describedby`). The page gives the words that depend on where the control sits: `label`, the radio group's
  name; `noneNote`, the whole note under No location; `areaNote`, `noSizesNote` (with no widths, the note in place of
  the sizes; without it the approximate radio stands alone, for a page that doesn't know why there are none);
  `exactOff`, the reason the exact choice is off, shown under its own note; and `detailsTitle`. In the default slot goes
  what the choice sends or holds, which sits in a closed panel under the choices; without a `detailsTitle` there is no
  panel (a dialog that sets a default has nothing to preview). `noExact` leaves the exact choice, its note, and
  `exactOff` out. The size is kept when another choice is picked, so coming back to approximate shows the size that was
  chosen before.

  With a `defaultChoice` it works as `TimeZonePick` does for a time zone. It says the value in a line, "{choice}, the
  same as the default", with one box, named by `differentLabel`, and shows the choices only when the box is ticked.
  The line compares the value with the default as a choice: no location is the same whatever size is kept beside it,
  and an approximate location is the same at the same size. Ticking opens the choices, starting at the default.
  Unticking puts the default back, also from the exact location, so a download or a save that starts next never sends
  what was chosen behind the box. While the box is unticked the value is always the default, so a new `defaultChoice`
  moves it; ticked, the control keeps its own value. Whether the box is ticked is decided once, when the control
  mounts: ticked when the value differs from the default. A parent that starts over (another server, a reset form)
  gives the control a new `:key`, so it decides again. `disabled` turns the box off too. Without a `defaultChoice`
  there is no line and no box. A parent that has its own words for the line fills the scoped slot `line` (slot props
  `{ different }`, whether the box is ticked): it replaces that paragraph and shows ticked or not, above the box.

  For a place on the public map the parent can also hold sizes back and word the exact choice itself, all optional.
  `finest` disables the sizes finer than it (a disabled button, so neither a click nor the keyboard picks it), and
  `finestNote` is shown under the sizes while any is disabled, each disabled size naming it with `aria-describedby`;
  the slot `finest-link` follows that note. `exactNote` replaces the exact choice's own note, the slot `exact-off-link`
  follows `exactOff`, and the slot `exact` goes under them while the exact choice is the one on. `approximateOff` does
  for the approximate choice what `exactOff` does for the exact one: the radio is disabled unless it is the choice
  that is on, the reason shows under it and the radio names it with `aria-describedby`, and the slot
  `approximate-off-link` follows it. A slot's wrapper is drawn only when the slot is given, so a parent that fills
  none of them gets the control as it was.
-->
<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import type { components } from '../api/schema'
import type { Unit } from '../modules/location/lengths'
import AreaSample from './AreaSample.vue'
import { areaWords, choiceWords, exactness, type Choice, type Size } from './areas'

const choice = defineModel<Choice>({ required: true })
const detailsOpen = defineModel<boolean>('detailsOpen', { default: false })
const props = defineProps<{
  areas: components['schemas']['AreaSize'][]
  unit: Unit
  noneNote: string
  areaNote: string
  noSizesNote?: string
  exactOff?: string
  approximateOff?: string
  exactNote?: string
  finest?: Size
  finestNote?: string
  noExact?: boolean
  detailsTitle?: string
  label: string
  disabled?: boolean
  defaultChoice?: Choice
  differentLabel?: string
}>()

// The box under the line: ticked when the value differs from the default, decided once when the control mounts
const different = ref(!!props.defaultChoice && exactness(choice.value) !== exactness(props.defaultChoice))
const showChoices = computed(() => !props.defaultChoice || different.value)

function setDifferent(on: boolean | null) {
  different.value = !!on
  if (!on && props.defaultChoice) choice.value = { ...props.defaultChoice }
}

// Unticked, the value is the default: a default that changes while the page is open moves it
watch(
  () => (props.defaultChoice ? `${props.defaultChoice.location}:${props.defaultChoice.size}` : null),
  () => {
    if (props.defaultChoice && !different.value) choice.value = { ...props.defaultChoice }
  },
)

const sizesLabelId = useId()
// Each note's id, so a radio can name the notes under it (`aria-describedby`)
const noneNoteId = useId()
const areaNoteId = useId()
const noSizesNoteId = useId()
const exactNoteId = useId()
const exactOffId = useId()
const finestNoteId = useId()
const approximateOffId = useId()
const approximateNoteId = computed(() => {
  const ids: string[] = []
  if (choice.value.location === 'approximate') {
    if (props.areas.length) ids.push(areaNoteId)
    else if (props.noSizesNote) ids.push(noSizesNoteId)
  }
  if (props.approximateOff) ids.push(approximateOffId)
  return ids.length ? ids.join(' ') : undefined
})
const exactNoteIds = computed(() => (props.exactOff ? `${exactNoteId} ${exactOffId}` : exactNoteId))
// A size finer than `finest` can't be chosen; the note and its link show while there is one
const tooFine = (size: Size) => props.finest !== undefined && size < props.finest
const anyTooFine = computed(() => props.areas.some((area) => tooFine(area.size)))
const chosen = computed(() => props.areas.find((area) => area.size === choice.value.size))
// A chosen exact location stays usable when it can't be chosen again, so it is still a radio that is on, not a
// disabled one that traps the choice
const exactDisabled = computed(() => !!props.exactOff && choice.value.location !== 'exact')
const approximateDisabled = computed(() => !!props.approximateOff && choice.value.location !== 'approximate')

function pickLocation(location: string | null) {
  if (location === 'none' || location === 'approximate' || location === 'exact') {
    choice.value = { location, size: choice.value.size }
  }
}

function pickSize(size: Size) {
  choice.value = { location: 'approximate', size }
}
</script>

<template>
  <div>
    <template v-if="defaultChoice">
      <slot name="line" :different="different">
        <p v-if="!different" class="text-body-1">{{ choiceWords(defaultChoice, areas, unit) }}, the same as the default</p>
      </slot>
      <v-checkbox
        :model-value="different"
        :label="differentLabel"
        color="primary"
        hide-details
        :disabled="disabled"
        @update:model-value="setDifferent"
      />
    </template>
    <v-radio-group
      v-if="showChoices"
      :model-value="choice.location"
      :disabled="disabled"
      :aria-label="label"
      hide-details
      @update:model-value="pickLocation"
    >
      <v-radio value="none" label="No location" :aria-describedby="noneNoteId" />
      <p :id="noneNoteId" class="text-body-2 ml-8 mb-2">{{ noneNote }}</p>
      <v-radio
        value="approximate"
        :disabled="disabled || approximateDisabled"
        label="An approximate location"
        :aria-describedby="approximateNoteId"
      />
      <template v-if="approximateOff">
        <p :id="approximateOffId" class="text-body-2 ml-8 mt-1 mb-2">{{ approximateOff }}</p>
        <div v-if="$slots['approximate-off-link']" class="ml-8"><slot name="approximate-off-link" /></div>
      </template>
      <div v-if="choice.location === 'approximate'" class="ml-8 mb-2">
        <template v-if="areas.length">
          <div :id="sizesLabelId" class="text-body-2 mb-2">Area size</div>
          <div role="group" :aria-labelledby="sizesLabelId" class="d-flex flex-wrap ga-2">
            <v-btn
              v-for="area in areas"
              :key="area.size"
              :data-size="area.size"
              :aria-pressed="String(area.size === choice.size)"
              :variant="area.size === choice.size ? 'flat' : 'outlined'"
              color="primary"
              height="44"
              :disabled="disabled || tooFine(area.size)"
              :aria-describedby="tooFine(area.size) && finestNote ? finestNoteId : undefined"
              @click="pickSize(area.size)"
            >
              {{ areaWords(area.across_m, unit) }}
            </v-btn>
          </div>
          <template v-if="anyTooFine && finestNote">
            <p :id="finestNoteId" class="text-body-2 mt-3 mb-0">{{ finestNote }}</p>
            <slot name="finest-link" />
          </template>
          <p :id="areaNoteId" class="text-body-2 mt-3 mb-3">{{ areaNote }}</p>
          <AreaSample v-if="chosen" :across-m="chosen.across_m" :unit="unit" />
        </template>
        <p v-else-if="noSizesNote" :id="noSizesNoteId" class="text-body-2 mb-0">{{ noSizesNote }}</p>
      </div>
      <template v-if="!noExact">
        <v-radio
          value="exact"
          :disabled="disabled || exactDisabled"
          label="The exact location"
          :aria-describedby="exactNoteIds"
        />
        <p :id="exactNoteId" class="text-body-2 ml-8 mb-0">
          {{ exactNote ?? "Whoever receives it has the device's exact spot." }}
        </p>
        <template v-if="exactOff">
          <p :id="exactOffId" class="text-body-2 ml-8 mt-1 mb-0">{{ exactOff }}</p>
          <div v-if="$slots['exact-off-link']" class="ml-8"><slot name="exact-off-link" /></div>
        </template>
        <div v-if="choice.location === 'exact' && $slots.exact" class="ml-8"><slot name="exact" /></div>
      </template>
    </v-radio-group>
    <v-expansion-panels
      v-if="detailsTitle"
      flat
      static
      bg-color="transparent"
      class="mt-2"
      :model-value="detailsOpen ? 0 : undefined"
      @update:model-value="detailsOpen = $event === 0"
    >
      <v-expansion-panel>
        <v-expansion-panel-title class="text-body-2">{{ detailsTitle }}</v-expansion-panel-title>
        <v-expansion-panel-text>
          <slot />
        </v-expansion-panel-text>
      </v-expansion-panel>
    </v-expansion-panels>
  </div>
</template>
