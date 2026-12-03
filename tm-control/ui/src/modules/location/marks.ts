// The Mounting page's lines of words and numbers, and which numbers changed since the answer before. A line is a list
// of parts; a number is a part the page shows in bold. The comparison is of the text the page shows, line by line and
// place by place, and it chooses only a highlight: it works out no value and holds no rule of the API's. The README's
// "What the bench changed, 2026-12-02" has the reasons.
import { onBeforeUnmount, ref, watch, type Ref } from 'vue'

export interface Part {
  text: string
  number?: boolean
}
export type Line = Part[]

export function words(text: string): Line {
  return [{ text }]
}

export function number(text: string): Part {
  return { text, number: true }
}

export function textOf(line: Line): string {
  return line.map((part) => part.text).join('')
}

// For each line, which of its parts to mark: a number that reads differently in the same place of the same line, or
// every part of a line that is new or whose words changed
export function changes(before: Line[], after: Line[]): boolean[][] {
  return after.map((line, index) => {
    const old = before[index]
    const sameWords =
      old !== undefined &&
      old.length === line.length &&
      line.every((part, at) => !!part.number === !!old[at].number && (part.number || part.text === old[at].text))
    return sameWords ? line.map((part, at) => part.text !== old[at].text) : line.map(() => true)
  })
}

// How long a mark holds before it fades, in ms: long enough to scroll to it on a phone
export const HOLD = 3000

// The marks for `lines`, set when they change and cleared after HOLD. A change of `epoch` (a load of the page) marks
// nothing: the lines it brings are where the next answer is compared from.
export function useMarks(lines: () => Line[], epoch: () => number): Ref<boolean[][]> {
  const marks = ref<boolean[][]>([])
  let timer: ReturnType<typeof setTimeout> | undefined
  let before: Line[] | null = null
  let seen = epoch()
  watch(
    () => [epoch(), JSON.stringify(lines())] as const,
    ([now]) => {
      const after = lines()
      if (before !== null && now === seen) {
        const found = changes(before, after)
        if (found.some((line) => line.some(Boolean))) {
          marks.value = found
          clearTimeout(timer)
          timer = setTimeout(() => (marks.value = []), HOLD)
        }
      } else {
        clearTimeout(timer)
        marks.value = []
      }
      before = after
      seen = now
    },
    { immediate: true },
  )
  onBeforeUnmount(() => clearTimeout(timer))
  return marks
}
