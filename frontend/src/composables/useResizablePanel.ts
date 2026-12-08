import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'

export function useResizablePanel(container: Ref<HTMLElement | undefined>) {
  const storageKey = 'zhanggui.v2.layout.v1'
  let savedWidth: number | undefined
  let savedCollapsed = false
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(storageKey) ?? 'null')
    if (saved && typeof saved === 'object') {
      const value = saved as Record<string, unknown>
      if (typeof value.width === 'number' && Number.isFinite(value.width) && value.width >= 360 && value.width <= 420) savedWidth = value.width
      savedCollapsed = value.collapsed === true
    }
  } catch {}
  const available = ref(window.innerWidth)
  const mode = computed(() => available.value >= 1100 ? 'docked' : available.value <= 480 ? 'sheet' : 'overlay')
  const maximum = computed(() => Math.max(360, Math.min(420, available.value - 512)))
  const minimum = 360
  const defaultWidth = () => available.value >= 1440 ? 400 : 360
  const width = ref(savedWidth ?? defaultWidth())
  const opened = ref(mode.value === 'docked' && !savedCollapsed)
  const dragging = ref(false)
  let observer: ResizeObserver | undefined
  let measureFrame = 0
  let finishDrag: ((cancelled: boolean) => void) | undefined
  function persist() {
    try { localStorage.setItem(storageKey, JSON.stringify({ width: savedWidth, collapsed: savedCollapsed })) } catch {}
  }
  function clamp(value: number) { return Math.min(maximum.value, Math.max(minimum, Math.round(value))) }
  function measure() {
    cancelAnimationFrame(measureFrame)
    measureFrame = requestAnimationFrame(() => {
      available.value = container.value?.clientWidth || window.innerWidth
      width.value = clamp(savedWidth ?? defaultWidth())
    })
  }
  watch(mode, value => {
    finishDrag?.(true)
    opened.value = value === 'docked' && !savedCollapsed
  })
  function setOpen(value: boolean) {
    opened.value = value
    if (!value) finishDrag?.(true)
    if (mode.value === 'docked') { savedCollapsed = !value; persist() }
  }
  function setWidth(value: number) {
    width.value = clamp(value)
    savedWidth = width.value
    persist()
  }
  function resetWidth() {
    savedWidth = undefined
    width.value = defaultWidth()
    persist()
  }
  function resize(event: PointerEvent) {
    if (mode.value !== 'docked' || !event.isPrimary || event.button !== 0 || !(event.currentTarget instanceof HTMLElement)) return
    finishDrag?.(true)
    const handle = event.currentTarget
    const pointer = event.pointerId
    const startX = event.clientX
    const startWidth = width.value
    let pending = startWidth
    let frame = 0
    const previousWidth = savedWidth
    function move(next: PointerEvent) {
      if (next.pointerId !== pointer) return
      pending = startWidth + startX - next.clientX
      if (!frame) frame = requestAnimationFrame(() => { frame = 0; width.value = clamp(pending) })
    }
    function finish(cancelled: boolean) {
      cancelAnimationFrame(frame)
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', release)
      handle.removeEventListener('pointercancel', cancel)
      handle.removeEventListener('lostpointercapture', cancel)
      finishDrag = undefined
      dragging.value = false
      if (cancelled) { savedWidth = previousWidth; width.value = startWidth }
      else if (pending < 290) {
        setOpen(false)
        void nextTick(() => document.getElementById('catalog-copilot-trigger')?.focus({ preventScroll: true }))
      } else setWidth(pending)
      if (handle.hasPointerCapture(pointer)) handle.releasePointerCapture(pointer)
    }
    function release(next: PointerEvent) {
      if (next.pointerId !== pointer) return
      pending = startWidth + startX - next.clientX
      finish(false)
    }
    function cancel(next: PointerEvent) { if (next.pointerId === pointer) finish(true) }
    event.preventDefault()
    handle.focus({ preventScroll: true })
    try { handle.setPointerCapture(pointer) } catch { return }
    dragging.value = true
    finishDrag = finish
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', release)
    handle.addEventListener('pointercancel', cancel)
    handle.addEventListener('lostpointercapture', cancel)
  }
  function keyboard(event: KeyboardEvent) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape'].includes(event.key)) return
    if (event.key === 'Escape' && !dragging.value) return
    event.preventDefault()
    event.stopPropagation()
    if (event.key !== 'Escape') finishDrag?.(true)
    if (event.key === 'Escape') finishDrag?.(true)
    else if (event.key === 'Home') resetWidth()
    else if (event.key === 'End') setWidth(maximum.value)
    else setWidth(width.value + (event.key === 'ArrowLeft' ? 16 : -16))
  }
  onMounted(() => {
    observer = new ResizeObserver(measure)
    if (container.value) observer.observe(container.value)
    window.addEventListener('resize', measure)
    measure()
  })
  onBeforeUnmount(() => {
    finishDrag?.(true)
    cancelAnimationFrame(measureFrame)
    observer?.disconnect()
    window.removeEventListener('resize', measure)
  })
  return { mode, width, minimum, maximum, opened, dragging, setOpen, resize, keyboard, resetWidth }
}
