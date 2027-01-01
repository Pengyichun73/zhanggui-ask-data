import { computed, onBeforeUnmount, ref, watch } from 'vue'

export interface WorkspaceRailsState {
  leftWidth: number
  rightWidth: number
  leftOpen: boolean
  rightOpen: boolean
}

const STORAGE_KEY = 'zhanggui.ws.rails.v1'

export const LEFT_RAIL = {
  min: 216,
  max: 380,
  defaultWidth: 268,
  collapseThreshold: 148,
} as const

export const RIGHT_RAIL = {
  min: 300,
  max: 560,
  defaultWidth: 388,
  collapseThreshold: 220,
} as const

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, Math.round(value)))
}

function loadSaved(): Partial<WorkspaceRailsState> {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as Partial<WorkspaceRailsState>
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

function saveState(next: WorkspaceRailsState) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  } catch {
    // ignore storage quota / privacy mode errors
  }
}

export function useDualWorkspaceRails() {
  const shell = ref<HTMLElement>()
  const availableWidth = ref(window.innerWidth)
  const isNarrow = computed(() => availableWidth.value < 1024)
  const saved = loadSaved()

  const leftWidth = ref(
    typeof saved.leftWidth === 'number'
      ? clamp(saved.leftWidth, LEFT_RAIL.min, LEFT_RAIL.max)
      : LEFT_RAIL.defaultWidth,
  )
  const rightWidth = ref(
    typeof saved.rightWidth === 'number'
      ? clamp(saved.rightWidth, RIGHT_RAIL.min, RIGHT_RAIL.max)
      : RIGHT_RAIL.defaultWidth,
  )

  const leftOpen = ref(isNarrow.value ? false : saved.leftOpen ?? true)
  const rightPreferred = ref(saved.rightOpen ?? true)
  const floatingRightOpen = ref(false)
  const resizingSide = ref<'left' | 'right' | null>(null)
  const isResizing = computed(() => resizingSide.value !== null)
  // 分隔柄以负边距覆盖边线，不额外占据正文宽度。
  const rightFloating = computed(() => isNarrow.value || (resizingSide.value !== 'right'
    && availableWidth.value - (leftOpen.value ? leftWidth.value : 0) - rightWidth.value < 600))
  const rightOpen = computed(() => rightFloating.value ? floatingRightOpen.value : rightPreferred.value)

  let activePointerId: number | null = null
  let dragStartX = 0
  let dragStartWidth = 0
  let activeHandle: HTMLElement | null = null

  function persist() {
    if (isNarrow.value) return
    saveState({
      leftWidth: leftWidth.value,
      rightWidth: rightWidth.value,
      leftOpen: leftOpen.value,
      rightOpen: rightPreferred.value,
    })
  }

  watch(shell, (element, _, cleanup) => {
    floatingRightOpen.value = false
    if (!element) {
      stopDrag()
      if (isNarrow.value) leftOpen.value = false
      return
    }
    const syncWidth = () => { availableWidth.value = element.clientWidth }
    const syncHeight = () => {
      const viewport = window.visualViewport
      if (!viewport || viewport.scale !== 1) {
        element.style.removeProperty('--visible-height')
        return
      }
      const top = Math.max(0, element.getBoundingClientRect().top - viewport.offsetTop)
      element.style.setProperty('--visible-height', `${Math.max(0, viewport.height - top)}px`)
    }
    syncWidth()
    syncHeight()
    const observer = new ResizeObserver(syncWidth)
    observer.observe(element)
    window.visualViewport?.addEventListener('resize', syncHeight)
    window.visualViewport?.addEventListener('scroll', syncHeight)
    cleanup(() => {
      observer.disconnect()
      window.visualViewport?.removeEventListener('resize', syncHeight)
      window.visualViewport?.removeEventListener('scroll', syncHeight)
    })
  }, { flush: 'post' })

  watch(isNarrow, narrow => {
    stopDrag()
    floatingRightOpen.value = false
    leftOpen.value = narrow ? false : loadSaved().leftOpen ?? true
  })
  watch(rightFloating, () => { floatingRightOpen.value = false })

  function toggleLeft() {
    setLeftOpen(!leftOpen.value)
  }

  function toggleRight() {
    setRightOpen(!rightOpen.value)
  }

  function setLeftOpen(open: boolean) {
    leftOpen.value = open
    if (open) floatingRightOpen.value = false
    persist()
  }

  function setRightOpen(open: boolean) {
    if (rightFloating.value) {
      floatingRightOpen.value = open
      if (open && isNarrow.value) leftOpen.value = false
      return
    }
    rightPreferred.value = open
    persist()
  }

  function resetWidth(side: 'left' | 'right') {
    if (side === 'left') {
      leftWidth.value = LEFT_RAIL.defaultWidth
      leftOpen.value = true
    } else {
      rightWidth.value = RIGHT_RAIL.defaultWidth
      rightPreferred.value = true
    }
    persist()
  }

  function nudgeWidth(side: 'left' | 'right', delta: number) {
    if (side === 'left') {
      leftWidth.value = clamp(leftWidth.value + delta, LEFT_RAIL.min, LEFT_RAIL.max)
      leftOpen.value = true
    } else {
      rightWidth.value = clamp(rightWidth.value - delta, RIGHT_RAIL.min, RIGHT_RAIL.max)
      rightPreferred.value = true
    }
    persist()
  }

  function onPointerMove(event: PointerEvent) {
    if (activePointerId === null || event.pointerId !== activePointerId || !resizingSide.value) return
    const deltaX = event.clientX - dragStartX
    if (resizingSide.value === 'left') {
      const next = dragStartWidth + deltaX
      if (next < LEFT_RAIL.collapseThreshold) {
        leftOpen.value = false
      } else {
        leftOpen.value = true
        leftWidth.value = clamp(next, LEFT_RAIL.min, LEFT_RAIL.max)
      }
    } else {
      const next = dragStartWidth - deltaX
      if (next < RIGHT_RAIL.collapseThreshold) {
        rightPreferred.value = false
      } else {
        rightPreferred.value = true
        rightWidth.value = clamp(next, RIGHT_RAIL.min, RIGHT_RAIL.max)
      }
    }
  }

  function stopDrag(event?: PointerEvent) {
    if (activePointerId === null) return
    if (event && event.pointerId !== activePointerId) return
    if (activeHandle) {
      try {
        activeHandle.releasePointerCapture(activePointerId)
      } catch {
        // ignore
      }
    }
    window.removeEventListener('pointermove', onPointerMove)
    window.removeEventListener('pointerup', stopDrag)
    window.removeEventListener('pointercancel', stopDrag)
    document.body.style.userSelect = ''
    document.body.style.cursor = ''
    activePointerId = null
    activeHandle = null
    resizingSide.value = null
    persist()
  }

  function startDrag(side: 'left' | 'right', event: PointerEvent) {
    if (isNarrow.value || event.button !== 0) return
    event.preventDefault()
    const target = event.currentTarget as HTMLElement | null
    activePointerId = event.pointerId
    activeHandle = target
    resizingSide.value = side
    dragStartX = event.clientX
    dragStartWidth = side === 'left'
      ? (leftOpen.value ? leftWidth.value : LEFT_RAIL.min)
      : (rightOpen.value ? rightWidth.value : RIGHT_RAIL.min)
    target?.setPointerCapture(event.pointerId)
    document.body.style.userSelect = 'none'
    document.body.style.cursor = 'col-resize'
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', stopDrag)
    window.addEventListener('pointercancel', stopDrag)
  }

  onBeforeUnmount(() => stopDrag())

  return {
    shell,
    rightFloating,
    isNarrow,
    leftWidth,
    rightWidth,
    leftOpen,
    rightOpen,
    resizingSide,
    isResizing,
    toggleLeft,
    toggleRight,
    setLeftOpen,
    setRightOpen,
    resetWidth,
    nudgeWidth,
    startDrag,
  }
}
