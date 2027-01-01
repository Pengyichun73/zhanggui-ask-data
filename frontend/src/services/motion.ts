import { prefersReducedMotion } from './view-transition'
export { prefersReducedMotion, runSharedElementTransition } from './view-transition'

export const motionSprings = {
  snappy: { type: 'spring', stiffness: 520, damping: 36, mass: 0.7 } as const,
  panel: { type: 'spring', stiffness: 420, damping: 34, mass: 0.8 } as const,
  gentle: { type: 'spring', stiffness: 320, damping: 30, mass: 0.9 } as const,
  layout: { type: 'spring', stiffness: 460, damping: 38, mass: 0.75 } as const,
}

export const motionTimings = {
  backdrop: { duration: 0.16, ease: [0.2, 0, 0, 1] as [number, number, number, number] },
  popover: { duration: 0.14, ease: [0.16, 1, 0.3, 1] as [number, number, number, number] },
  blockEnter: { duration: 0.22, ease: [0.16, 1, 0.3, 1] as [number, number, number, number] },
}

const instantTransition = { duration: 0 }

export function modalBackdropMotion() {
  return prefersReducedMotion()
    ? { initial: { opacity: 1 }, animate: { opacity: 1 }, exit: { opacity: 1 }, transition: instantTransition }
    : { initial: { opacity: 0 }, animate: { opacity: 1 }, exit: { opacity: 0 }, transition: motionTimings.backdrop }
}

export function modalPanelMotion() {
  return prefersReducedMotion()
    ? { initial: { opacity: 1, scale: 1, y: 0 }, animate: { opacity: 1, scale: 1, y: 0 }, exit: { opacity: 1, scale: 1, y: 0 }, transition: instantTransition }
    : { initial: { opacity: 0, scale: 0.96, y: 8 }, animate: { opacity: 1, scale: 1, y: 0 }, exit: { opacity: 0, scale: 0.97, y: 6 }, transition: motionSprings.panel }
}

export const drawerMotion = (side: 'left' | 'right' | 'bottom' = 'right') => {
  const offset = side === 'left' ? { x: -28, y: 0 } : side === 'bottom' ? { x: 0, y: 24 } : { x: 28, y: 0 }
  if (prefersReducedMotion()) return { initial: { opacity: 1, x: 0, y: 0 }, animate: { opacity: 1, x: 0, y: 0 }, exit: { opacity: 1, x: 0, y: 0 }, transition: instantTransition }
  return {
    initial: { opacity: 0, ...offset },
    animate: { opacity: 1, x: 0, y: 0 },
    exit: { opacity: 0, ...offset },
    transition: motionSprings.panel,
  }
}

export const popoverMotion = (origin: 'top' | 'bottom' = 'top') => {
  const y = origin === 'bottom' ? 6 : -6
  if (prefersReducedMotion()) return { initial: { opacity: 1, scale: 1, y: 0 }, animate: { opacity: 1, scale: 1, y: 0 }, exit: { opacity: 1, scale: 1, y: 0 }, transition: instantTransition }
  return {
    initial: { opacity: 0, scale: 0.97, y },
    animate: { opacity: 1, scale: 1, y: 0 },
    exit: { opacity: 0, scale: 0.98, y: y * 0.5 },
    transition: motionTimings.popover,
  }
}
