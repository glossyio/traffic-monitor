// Words and numbers for the five area sizes. The widths come from the API (GET /sharing's download.areas); nothing here
// works out an area, only how one is said and drawn.
import type { components } from '../api/schema'
import type { Unit } from '../modules/location/lengths'

// The five widths' names. The API's object that holds a size and its width is `components['schemas']['AreaSize']`.
export type Size = 1 | 2 | 4 | 8 | 32

// What the control asks: which location leaves the device, and, for an approximate one, the size. The size is kept
// when another location is chosen, so coming back to approximate shows the same size.
export type Choice = { location: 'none' | 'approximate' | 'exact'; size: Size }

// How much of the location a choice sends, for putting two choices in order: a bigger number is more exact. None is
// 0, then the sizes from the widest (32) to the narrowest (1), then the exact location. A size kept beside none or the
// exact location counts for nothing.
const SIZE_RANK: Record<Size, number> = { 32: 1, 8: 2, 4: 3, 2: 4, 1: 5 }
export function exactness(choice: Choice): number {
  if (choice.location === 'none') return 0
  if (choice.location === 'exact') return SIZE_RANK[1] + 1
  return SIZE_RANK[choice.size]
}

const METRES_PER_MILE = 1609.344

// The sample's made-up street grid, in metres. A block is 100 wide and 200 long with 20 of street between blocks, so
// one repeats every 120 east to west and every 220 north to south. A block is two columns of ten lots, each 50 deep
// (east to west) and 20 wide (north to south).
export const GRID = { blockWidth: 100, blockLength: 200, street: 20, lotDepth: 50, lotWidth: 20 } as const
export const BLOCK_STEP = { x: GRID.blockWidth + GRID.street, y: GRID.blockLength + GRID.street }

function miles(acrossM: number): string {
  const value = acrossM / METRES_PER_MILE
  return `${value.toFixed(value < 0.5 ? 2 : 1)} mi`
}

function metric(acrossM: number): string {
  const nearest = Math.round(acrossM / 10) * 10
  return nearest < 1000 ? `${nearest} m` : `${(acrossM / 1000).toFixed(1)} km`
}

// An area's width in both units, the remembered one first: "0.42 mi (680 m)" or "680 m (0.42 mi)"
export function areaWords(acrossM: number, unit: Unit): string {
  return unit === 'ft' ? `${miles(acrossM)} (${metric(acrossM)})` : `${metric(acrossM)} (${miles(acrossM)})`
}

// A choice in words, for a line that names it: "No location", "An approximate location, 0.8 mi (1.4 km)" (without the
// width when `areas` has none for the size), or "The exact location". A size kept beside none or the exact location
// isn't said.
export function choiceWords(choice: Choice, areas: components['schemas']['AreaSize'][], unit: Unit): string {
  if (choice.location === 'none') return 'No location'
  if (choice.location === 'exact') return 'The exact location'
  const area = areas.find((one) => one.size === choice.size)
  return area ? `An approximate location, ${areaWords(area.across_m, unit)}` : 'An approximate location'
}

// How many lots of the sample grid have their centre within half of `acrossM` of the centre of a block
export function homesInside(acrossM: number): number {
  const { blockWidth, blockLength, lotDepth, lotWidth } = GRID
  const reach = Math.ceil(acrossM / 2 / Math.min(BLOCK_STEP.x, BLOCK_STEP.y)) + 1
  // Lot centres in a block, from the block's centre: two columns and ten rows
  const columns = [-blockWidth / 2 + lotDepth / 2, blockWidth / 2 - lotDepth / 2]
  const rows = Array.from({ length: blockLength / lotWidth }, (_, row) => -blockLength / 2 + lotWidth / 2 + row * lotWidth)
  let count = 0
  for (let i = -reach; i <= reach; i++) {
    for (let j = -reach; j <= reach; j++) {
      for (const x of columns) {
        for (const y of rows) {
          const dx = i * BLOCK_STEP.x + x
          const dy = j * BLOCK_STEP.y + y
          // Compared as (2 * distance)² <= across², which stays in whole numbers
          if (4 * (dx * dx + dy * dy) <= acrossM * acrossM) count++
        }
      }
    }
  }
  return count
}

// A count to two significant figures, with a thousands comma: 276 is "280" and 17596 is "18,000"
export function homesWords(count: number): string {
  const digits = String(Math.round(count)).length
  const step = digits > 2 ? 10 ** (digits - 2) : 1
  return (Math.round(count / step) * step).toLocaleString('en-US')
}
