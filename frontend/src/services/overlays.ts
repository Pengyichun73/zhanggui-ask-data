let current: { key: symbol; close: () => void } | undefined

export function claimOverlay(key: symbol, close: () => void) {
  if (current?.key === key) return
  const previous = current
  current = undefined
  previous?.close()
  current = { key, close }
}

export function releaseOverlay(key: symbol) {
  if (current?.key === key) current = undefined
}

export function dismissOverlay() {
  const previous = current
  current = undefined
  previous?.close()
}
