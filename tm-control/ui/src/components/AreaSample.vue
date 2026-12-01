<!--
  A made-up street grid with a circle of the chosen width over it, so a width in metres or miles can be pictured. It is
  drawn, not the device's map, so it shows how big the area is without showing where the device is, and it puts no mark
  at the circle's centre: the device can be anywhere in the area. The view is 1.25 times the circle across, and the
  circle sits on the centre of a block. Lots are drawn only when one is big enough to see (a short side of 3 px in a
  320 px view); under that the blocks are enough. A lot is a house-sized rectangle inside its lot, never a divider or
  an outline: the four middle lots of the block under the circle meet at its centre, and a line between them would
  cross there as a plus that marks it. The caption's count is of this grid, not of real homes.
-->
<script setup lang="ts">
import { computed, useId } from 'vue'
import type { Unit } from '../modules/location/lengths'
import { areaWords, BLOCK_STEP, GRID, homesInside, homesWords } from './areas'

const props = defineProps<{ acrossM: number; unit: Unit }>()

const VIEW_PX = 320
const MIN_LOT_PX = 3

const id = useId()
const captionId = `${id}-caption`
const view = computed(() => props.acrossM * 1.25)
// One pixel of the 320 px view, in the view's own units (metres)
const pixel = computed(() => view.value / VIEW_PX)
const showLots = computed(() => GRID.lotWidth / pixel.value >= MIN_LOT_PX)

const caption = computed(
  () =>
    `A made-up street grid, to show the size. About ${homesWords(homesInside(props.acrossM))} homes fit in a circle ` +
    `${areaWords(props.acrossM, props.unit)} across.`,
)

// The pattern repeats one block and its street; its origin puts a block's centre at the view's centre
const patternBox = {
  x: -BLOCK_STEP.x / 2,
  y: -BLOCK_STEP.y / 2,
  blockX: GRID.street / 2,
  blockY: GRID.street / 2,
}
// One house in each lot, from the block's corner: lots are in two columns of ten, and a house fills most of its lot
// with a margin all round, so no two touch and none reaches the block's middle
const HOUSE = { depth: GRID.lotDepth * 0.7, width: GRID.lotWidth * 0.6 }
const houses = Array.from({ length: 2 * (GRID.blockLength / GRID.lotWidth) }, (_, index) => {
  const column = index % 2
  const row = Math.floor(index / 2)
  return {
    x: patternBox.blockX + column * GRID.lotDepth + (GRID.lotDepth - HOUSE.depth) / 2,
    y: patternBox.blockY + row * GRID.lotWidth + (GRID.lotWidth - HOUSE.width) / 2,
  }
})
</script>

<template>
  <figure data-part="area-sample" class="ma-0">
    <svg
      role="img"
      :aria-labelledby="captionId"
      :viewBox="`${-view / 2} ${-view / 2} ${view} ${view}`"
      class="d-block"
      :style="{ width: '100%', maxWidth: `${VIEW_PX}px`, height: 'auto' }"
    >
      <defs>
        <pattern
          :id="`${id}-blocks`"
          :x="patternBox.x"
          :y="patternBox.y"
          :width="BLOCK_STEP.x"
          :height="BLOCK_STEP.y"
          patternUnits="userSpaceOnUse"
        >
          <rect
            :x="patternBox.blockX"
            :y="patternBox.blockY"
            :width="GRID.blockWidth"
            :height="GRID.blockLength"
            style="fill: rgb(var(--v-theme-on-surface), 0.2)"
          />
          <g v-if="showLots" data-part="lots" style="fill: rgb(var(--v-theme-on-surface), 0.3)">
            <rect
              v-for="(house, index) in houses"
              :key="index"
              data-part="lot"
              :x="house.x"
              :y="house.y"
              :width="HOUSE.depth"
              :height="HOUSE.width"
            />
          </g>
        </pattern>
      </defs>
      <rect :x="-view / 2" :y="-view / 2" :width="view" :height="view" style="fill: rgb(var(--v-theme-surface))" />
      <rect
        data-part="blocks"
        :x="-view / 2"
        :y="-view / 2"
        :width="view"
        :height="view"
        :style="{ fill: `url(#${id}-blocks)` }"
      />
      <circle
        cx="0"
        cy="0"
        :r="acrossM / 2"
        :stroke-width="pixel * 2"
        style="fill: rgb(var(--v-theme-primary), 0.2); stroke: rgb(var(--v-theme-primary))"
      />
    </svg>
    <figcaption :id="captionId" class="text-body-2 text-medium-emphasis mt-2">{{ caption }}</figcaption>
  </figure>
</template>
