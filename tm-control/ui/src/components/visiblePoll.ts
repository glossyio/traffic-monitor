// Calls `load` every `ms` while the document is visible, `active()` is true, and `busy()` is false; calls it at once
// when the document becomes visible again (if `active()` is true); stops when the component unmounts. It doesn't make
// the first call: the component starts with its own.
import { onBeforeUnmount, onMounted } from 'vue'

export function useVisiblePoll(
  load: () => void,
  options: { ms: number; active?: () => boolean; busy?: () => boolean },
): void {
  const visible = () => document.visibilityState === 'visible'
  const active = () => options.active?.() ?? true
  const busy = () => options.busy?.() ?? false

  function onVisibility() {
    if (visible() && active()) load()
  }

  let timer: ReturnType<typeof setInterval> | undefined

  onMounted(() => {
    timer = setInterval(() => {
      if (visible() && active() && !busy()) load()
    }, options.ms)
    document.addEventListener('visibilitychange', onVisibility)
  })

  onBeforeUnmount(() => {
    clearInterval(timer)
    document.removeEventListener('visibilitychange', onVisibility)
  })
}
