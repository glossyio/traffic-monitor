<!--
  Which location leaves the device: none, an approximate one of five sizes, or the exact one. Each choice's note is
  smaller text under it, never in brackets after its label. The page gives the words that depend on where the control
  sits (`noneNote`, the whole note under No location; `areaNote`, `noSizesNote`, `exactOff`, the reason the exact choice
  is off, shown under its own note; `detailsTitle`) and, in the default slot, what the copy holds, which sits in a
  closed panel under the choices. The size is kept when another choice is picked, so coming back to approximate shows
  the size that was chosen before.
-->
<script setup lang="ts">
import { computed, useId } from 'vue'
import type { components } from '../api/schema'
import type { Unit } from '../modules/location/lengths'
import AreaSample from './AreaSample.vue'
import { areaWords, type AreaSize, type Choice } from './areas'

const choice = defineModel<Choice>({ required: true })
const detailsOpen = defineModel<boolean>('detailsOpen', { default: false })
const props = defineProps<{
  areas: components['schemas']['AreaSize'][]
  unit: Unit
  noneNote: string
  areaNote: string
  noSizesNote: string
  exactOff?: string
  detailsTitle: string
  disabled?: boolean
}>()

const sizesLabelId = useId()
const chosen = computed(() => props.areas.find((area) => area.size === choice.value.size))
// A chosen exact location stays usable when it can't be chosen again, so it is still a radio that is on, not a
// disabled one that traps the choice
const exactDisabled = computed(() => !!props.exactOff && choice.value.location !== 'exact')

function pickLocation(location: string | null) {
  if (location === 'none' || location === 'approximate' || location === 'exact') {
    choice.value = { location, size: choice.value.size }
  }
}

function pickSize(size: AreaSize) {
  choice.value = { location: 'approximate', size }
}
</script>

<template>
  <div>
    <v-radio-group
      :model-value="choice.location"
      :disabled="disabled"
      aria-label="Location in this copy"
      hide-details
      @update:model-value="pickLocation"
    >
      <v-radio value="none" label="No location" />
      <p class="text-body-2 ml-8 mb-2">{{ noneNote }}</p>
      <v-radio value="approximate" label="An approximate location" />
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
              :disabled="disabled"
              @click="pickSize(area.size)"
            >
              {{ areaWords(area.across_m, unit) }}
            </v-btn>
          </div>
          <p class="text-body-2 mt-3 mb-3">{{ areaNote }}</p>
          <AreaSample v-if="chosen" :across-m="chosen.across_m" :unit="unit" />
        </template>
        <p v-else class="text-body-2 mb-0">{{ noSizesNote }}</p>
      </div>
      <v-radio value="exact" :disabled="disabled || exactDisabled" label="The exact location" />
      <p class="text-body-2 ml-8 mb-0">Whoever receives it has the device's exact spot.</p>
      <p v-if="exactOff" class="text-body-2 ml-8 mt-1 mb-0">{{ exactOff }}</p>
    </v-radio-group>
    <v-expansion-panels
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
