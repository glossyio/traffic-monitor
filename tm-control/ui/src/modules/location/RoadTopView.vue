<!--
  One radar's street seen from above: the unit at the lower left, the beam as a plain wedge, each lane as a band with
  its stretch as a heavier line, and a key under the road. It draws what it is given and works none of it out: every
  number it shows is a field of the answer, and the only arithmetic is placing shapes at the drawing's scale. The
  README's "The road from above" has the layout and the reasons.
-->
<script setup lang="ts">
import { computed } from 'vue'
import type { components } from '../../api/schema'
import { shown, type Unit } from './lengths'

type Aim = components['schemas']['Aim']
type Lane = components['schemas']['Lane']

const props = defineProps<{
  aim: Aim | null
  roadAngleDeg: number | null
  laneWidthM: number | null
  unit: Unit
}>()

// The drawing, in the SVG's own units, which are pixels. The road's part is at most ROAD_MAX tall; the key follows it.
const WIDTH = 300
const UNIT_X = 20
const RIGHT = 288
const TOP = 8
const ROAD_MAX = 200
const ROAD_MIN = 130
const BELOW = 14
const ROW = 18
const EDGE = 4
const SIDE_NOTE = "Enter the radar's height and tilt to see where the beam meets each lane."
const WORDS = { inbound: 'Inbound', outbound: 'Outbound', turn: 'Turning' } as const

function length(metres: number): string {
  return `${shown(metres, props.unit)} ${props.unit}`
}

function degrees(value: number): string {
  return `${Number(value.toFixed(1))}°`
}

function round(value: number): number {
  return Math.round(value * 100) / 100
}

const lanes = computed<Lane[]>(() => props.aim?.lanes ?? [])
const drawn = computed(() => props.aim !== null && props.roadAngleDeg !== null)
const half = computed(() => (props.laneWidthM ?? 0) / 2)

// One scale for both directions, so the wedge's angle is the real one: the smaller of what fits the farthest end of a
// stretch (the range when no lane has one) across the width, and what fits the farthest lane's far edge into the
// road's part.
const scale = computed(() => {
  const range = props.aim?.range_m ?? 1
  const ends = lanes.value.flatMap((l) => (l.to_m === null ? [] : [l.to_m]))
  const along = ends.length > 0 && Math.max(...ends) > 0 ? Math.max(...ends) : range
  const across = Math.max(0, ...lanes.value.map((l) => l.centre_m + half.value))
  const fit = (RIGHT - UNIT_X) / along
  return across > 0 ? Math.min(fit, (ROAD_MAX - TOP) / across) : fit
})

const roadHeight = computed(() => {
  const across = Math.max(0, ...lanes.value.map((l) => l.centre_m + half.value))
  return Math.max(ROAD_MIN, across * scale.value + TOP)
})

// The unit's centre
const unitY = computed(() => TOP + roadHeight.value)

function bandY(lane: Lane): number {
  return unitY.value - lane.centre_m * scale.value
}

type Point = [number, number]

// The part of a convex polygon on one side of a line: Sutherland-Hodgman, one side at a time
function keep(polygon: Point[], inside: (p: Point) => number): Point[] {
  const out: Point[] = []
  polygon.forEach((from, i) => {
    const to = polygon[(i + 1) % polygon.length]
    const a = inside(from)
    const b = inside(to)
    if (a >= 0) out.push(from)
    if (a >= 0 !== b >= 0) {
      const t = a / (a - b)
      out.push([from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t])
    }
  })
  return out
}

// The wedge: the unit and the ends of two rays, half the beam either side of the angle and the range long, cut to the
// road's part of the drawing
const beam = computed(() => {
  if (props.aim === null || props.roadAngleDeg === null) return ''
  const reach = props.aim.range_m * scale.value
  const end = (angle: number): Point => [
    UNIT_X + reach * Math.cos((angle * Math.PI) / 180),
    unitY.value - reach * Math.sin((angle * Math.PI) / 180),
  ]
  const spread = props.aim.beam_across_deg / 2
  let wedge: Point[] = [[UNIT_X, unitY.value], end(props.roadAngleDeg + spread), end(props.roadAngleDeg - spread)]
  const limits: ((p: Point) => number)[] = [
    (p) => p[0] - EDGE,
    (p) => RIGHT - p[0],
    (p) => p[1] - TOP,
    (p) => unitY.value + BELOW - p[1],
  ]
  for (const limit of limits) wedge = keep(wedge, limit)
  return wedge.map(([x, y]) => `${round(x)},${round(y)}`).join(' ')
})

// An arrow as a line from its tail to its tip and the head's two strokes: left for inbound, coming toward the unit
function arrow(kind: 'inbound' | 'outbound', x: number, y: number): string {
  const [tail, tip, back] = kind === 'inbound' ? [x + 10, x, x + 4] : [x, x + 10, x + 6]
  return `${tail},${round(y)} ${tip},${round(y)} ${back},${round(y - 3)} ${tip},${round(y)} ${back},${round(y + 3)}`
}

// The key reads top down, as the bands are stacked: the farthest lane is the first row
const rows = computed(() =>
  [...lanes.value].reverse().map((lane, index) => {
    const word = WORDS[lane.kind]
    const text =
      lane.kind === 'turn'
        ? word
        : lane.outside
          ? `${word}: outside the beam's strongest part`
          : lane.stretch_m === null
            ? word
            : `${word}: ${length(lane.stretch_m)}`
    return { lane, text, y: round(unitY.value + BELOW + 8 + index * ROW + 12) }
  }),
)

const height = computed(() =>
  round(unitY.value + BELOW + (rows.value.length > 0 ? 8 + rows.value.length * ROW + 4 : 0)),
)

// A street whose lanes have no stretch because the radar has no height or tilt: the bands, and a line saying why
const noStretch = computed(() => {
  const traffic = lanes.value.filter((l) => l.kind !== 'turn')
  return traffic.length > 0 && traffic.every((l) => l.stretch_m === null && !l.outside)
})

const note = computed(() => {
  if (!drawn.value || props.aim === null) return ''
  if (lanes.value.length === 0)
    return props.aim.street_missing.length === 0 ? "Add the street's lanes to see them here." : ''
  return noStretch.value ? SIDE_NOTE : ''
})

const alternative = computed(() => {
  if (props.aim === null || props.roadAngleDeg === null) return ''
  const parts = [
    'The road from above.',
    `The unit points ${degrees(props.roadAngleDeg)} into the road.`,
    `Worked out from the angle, inbound traffic is seen at ${degrees(props.aim.inbound.angle_deg)} and outbound at ${degrees(props.aim.outbound.angle_deg)}.`,
  ]
  if (lanes.value.length === 0) {
    parts.push('No lanes are entered.')
  } else {
    const named = lanes.value.map((lane) => {
      const word = WORDS[lane.kind].toLowerCase()
      if (lane.kind === 'turn') return word
      if (lane.outside) return `${word}, outside the beam's strongest part`
      return lane.stretch_m === null ? word : `${word}, ${length(lane.stretch_m)} in the beam`
    })
    parts.push(`Lanes, nearest first: ${named.join('; ')}.`)
  }
  return parts.join(' ')
})
</script>

<template>
  <div>
    <p v-if="!drawn" class="text-body-2 text-secondary">Enter the angle into the road to see the road from above.</p>
    <svg
      v-else
      :width="WIDTH"
      :height="height"
      :viewBox="`0 0 ${WIDTH} ${height}`"
      role="img"
      :aria-label="alternative"
    >
      <polygon
        data-beam
        class="text-primary"
        fill="currentColor"
        fill-opacity="0.15"
        stroke="currentColor"
        stroke-width="1"
        :points="beam"
      />
      <g class="text-secondary" fill="none" stroke="currentColor" stroke-width="1">
        <rect
          v-for="(lane, index) in lanes"
          :key="index"
          data-band
          :x="EDGE"
          :y="round(bandY(lane) - half * scale)"
          :width="WIDTH - 2 * EDGE"
          :height="round(2 * half * scale)"
          :stroke-dasharray="lane.kind === 'turn' ? '6 4' : undefined"
        />
        <template v-for="(lane, index) in lanes" :key="index">
          <polyline
            v-if="lane.kind !== 'turn'"
            :data-arrow="lane.kind"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            :points="arrow(lane.kind, 6, bandY(lane))"
          />
        </template>
      </g>
      <g class="text-primary" stroke="currentColor" stroke-width="4">
        <template v-for="(lane, index) in lanes" :key="index">
          <line
            v-if="lane.from_m !== null && lane.to_m !== null && !lane.outside"
            data-stretch
            :x1="round(UNIT_X + lane.from_m * scale)"
            :x2="round(UNIT_X + lane.to_m * scale)"
            :y1="round(bandY(lane))"
            :y2="round(bandY(lane))"
          />
        </template>
      </g>
      <rect
        data-unit
        class="text-primary"
        fill="currentColor"
        :x="UNIT_X - 6"
        :y="round(unitY - 6)"
        width="12"
        height="12"
        rx="2"
      />
      <g v-for="row in rows" :key="row.y">
        <polyline
          v-if="row.lane.kind !== 'turn'"
          :data-arrow="row.lane.kind"
          class="text-secondary"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          :points="arrow(row.lane.kind, 8, row.y - 4)"
        />
        <line
          v-else
          class="text-secondary"
          stroke="currentColor"
          stroke-width="1"
          stroke-dasharray="3 2"
          :x1="8"
          :x2="18"
          :y1="row.y - 4"
          :y2="row.y - 4"
        />
        <text :x="26" :y="row.y" font-size="12" fill="currentColor">{{ row.text }}</text>
      </g>
    </svg>
    <p v-if="note" class="text-body-2 text-secondary">{{ note }}</p>
  </div>
</template>
