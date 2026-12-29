import { nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref, type WatchSource } from 'vue'

export interface SlidingIndicatorStyle {
  transform: string
  width: string
  height: string
  opacity: string
}

export function useSlidingIndicator(
  container: Ref<HTMLElement | undefined>,
  activeSelector: string,
  sources: WatchSource<unknown>[],
) {
  const visible = ref(false)
  const animated = ref(false)
  const style = ref<Record<string, string>>({
    transform: 'translate3d(0, 0, 0)',
    width: '0px',
    height: '0px',
    opacity: '0',
  })

  let observer: ResizeObserver | undefined
  let frame: number | undefined

  function measure() {
    const host = container.value
    if (!host) {
      visible.value = false
      style.value = { ...style.value, opacity: '0' }
      return
    }
    const active = host.querySelector<HTMLElement>(activeSelector)
    if (!active || active.offsetWidth === 0 || active.offsetHeight === 0) {
      visible.value = false
      style.value = { ...style.value, opacity: '0' }
      return
    }
    const hostRect = host.getBoundingClientRect()
    const activeRect = active.getBoundingClientRect()
    const x = activeRect.left - hostRect.left + host.scrollLeft
    const y = activeRect.top - hostRect.top + host.scrollTop
    style.value = {
      transform: `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0)`,
      width: `${Math.round(activeRect.width)}px`,
      height: `${Math.round(activeRect.height)}px`,
      opacity: '1',
    }
    if (!visible.value) {
      visible.value = true
      if (frame) cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => { animated.value = true })
    }
  }

  function scheduleMeasure() {
    void nextTick(() => {
      if (frame) cancelAnimationFrame(frame)
      frame = requestAnimationFrame(measure)
    })
  }

  watch(sources, scheduleMeasure, { flush: 'post' })

  onMounted(() => {
    scheduleMeasure()
    if (typeof ResizeObserver !== 'undefined' && container.value) {
      observer = new ResizeObserver(() => measure())
      observer.observe(container.value)
    }
    window.addEventListener('resize', measure, { passive: true })
  })

  onBeforeUnmount(() => {
    if (frame) cancelAnimationFrame(frame)
    observer?.disconnect()
    window.removeEventListener('resize', measure)
  })

  return { style, visible, animated, measure }
}
