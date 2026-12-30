import { prefersReducedMotion } from './motion'

const INTERACTIVE_SELECTOR = [
  'button',
  'a.button',
  'a.btn-primary',
  'a.btn-secondary',
  'a.evidence-btn-primary',
  'a.evidence-btn-secondary',
  'a.v2-nav-item',
  'a.v2-dropdown-link',
  'a.pill-btn',
  'a.cm-btn',
  'a.gov-btn',
  'a.mcp-btn',
  'a.acct-btn',
  'a.kb-btn',
  'a.doc-btn',
  'a.prop-btn',
  'a.adm-btn',
  'a.rec-btn',
  'a.pg-btn',
  'a.domain-btn',
  'a.action-pill',
  'a.subnav-link',
  'a.skel-btn-outline',
  '.v2-account-trigger',
  '.admin-segmented-tabs a',
].join(',')

const IGNORED_SELECTOR = [
  '.catalog-resize-handle',
  '.resize-handle',
  '.resize-handle-full',
  '.gallery-thumb[data-unavailable]',
  '.gallery-thumbnails button[data-unavailable]',
  '.admin-segmented-tabs a[aria-current="page"]',
  '[data-no-tap-feedback]',
].join(',')

const PULSE_DURATION_MS = 380
const PULSE_DEBOUNCE_MS = 60

function resolveInteractiveTarget(node: EventTarget | null): HTMLElement | null {
  if (!(node instanceof Element)) return null
  if (node instanceof HTMLElement && node.isContentEditable) return null
  if (node.closest('input, textarea, select')) return null
  const target = node.closest<HTMLElement>(INTERACTIVE_SELECTOR)
  if (!target || target.matches(IGNORED_SELECTOR)) return null
  if (target.closest('[data-no-tap-feedback]')) return null
  if (target instanceof HTMLButtonElement && target.disabled) return null
  if (target.getAttribute('aria-disabled') === 'true') return null
  if (target.getAttribute('aria-busy') === 'true' || target.closest('[aria-busy="true"]')) return null
  return target
}

export function installButtonFeedback(root: Document = document): () => void {
  if (typeof window === 'undefined') return () => {}

  const timers = new WeakMap<HTMLElement, number>()
  const lastTriggeredAt = new WeakMap<HTMLElement, number>()

  const triggerPulse = (target: HTMLElement, clientX?: number, clientY?: number) => {
    if (prefersReducedMotion()) return

    const now = performance.now()
    const previous = lastTriggeredAt.get(target)
    if (previous !== undefined && now - previous < PULSE_DEBOUNCE_MS) return
    lastTriggeredAt.set(target, now)

    const rect = target.getBoundingClientRect()
    if (rect.width <= 0 || rect.height <= 0) return

    const offsetX = typeof clientX === 'number' ? clientX - rect.left : rect.width / 2
    const offsetY = typeof clientY === 'number' ? clientY - rect.top : rect.height / 2
    const clampedX = Math.max(0, Math.min(rect.width, offsetX))
    const clampedY = Math.max(0, Math.min(rect.height, offsetY))
    const maxDx = Math.max(clampedX, rect.width - clampedX)
    const maxDy = Math.max(clampedY, rect.height - clampedY)
    const radius = Math.ceil(Math.hypot(maxDx, maxDy))

    target.style.setProperty('--tap-x', `${Math.round(clampedX)}px`)
    target.style.setProperty('--tap-y', `${Math.round(clampedY)}px`)
    target.style.setProperty('--tap-r', `${radius}px`)

    const activeTimer = timers.get(target)
    if (activeTimer !== undefined) {
      window.clearTimeout(activeTimer)
    }

    const isStatic = window.getComputedStyle(target).position === 'static'
    target.removeAttribute('data-tap-pulse')
    target.removeAttribute('data-tap-static')
    void target.offsetWidth
    if (isStatic) target.setAttribute('data-tap-static', 'true')
    target.setAttribute('data-tap-pulse', 'active')

    const nextTimer = window.setTimeout(() => {
      target.removeAttribute('data-tap-pulse')
      target.removeAttribute('data-tap-static')
      timers.delete(target)
    }, PULSE_DURATION_MS)
    timers.set(target, nextTimer)
  }

  const onPointerDown = (event: PointerEvent) => {
    if (event.button !== 0 && event.pointerType === 'mouse') return
    const target = resolveInteractiveTarget(event.target)
    if (!target) return
    triggerPulse(target, event.clientX, event.clientY)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.repeat) return
    if (event.key !== 'Enter' && event.key !== ' ') return
    const target = resolveInteractiveTarget(event.target)
    if (!target) return
    if (event.key === ' ' && target.tagName === 'A' && target.getAttribute('role') !== 'button') return
    triggerPulse(target)
  }

  root.addEventListener('pointerdown', onPointerDown, { passive: true, capture: true })
  root.addEventListener('keydown', onKeyDown, { passive: true, capture: true })

  return () => {
    root.removeEventListener('pointerdown', onPointerDown, true)
    root.removeEventListener('keydown', onKeyDown, true)
  }
}
