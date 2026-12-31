let epoch = 0
let lifetime = new AbortController()
const listeners = new Set<() => void>()

export function captureAccess() { return epoch }
export function isCurrentAccess(value: number) { return value === epoch }
export function accessSignal(signal?: AbortSignal | null) {
  return signal ? AbortSignal.any([lifetime.signal, signal]) : lifetime.signal
}
export function invalidateAccess() {
  const previous = lifetime
  epoch++
  lifetime = new AbortController()
  previous.abort()
  for (const clear of [...listeners]) clear()
}
export function onAccessInvalidated(clear: () => void) {
  listeners.add(clear)
  return () => { listeners.delete(clear) }
}
