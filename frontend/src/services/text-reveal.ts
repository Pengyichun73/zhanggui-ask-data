export function createTextReveal(publish: (text: string) => void) {
  let visible = ''
  let target = ''
  let frame: number | undefined
  let lastFrame = 0
  let lastArrival = 0
  let cadence = 22
  let credit = 0
  let boundaries: number[] = []
  let cursor = 0
  let live = false
  let catchupDeadline = 0
  let finishDeadline: number | undefined
  let disposed = false
  const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : undefined

  function stop() {
    if (frame !== undefined) cancelAnimationFrame(frame)
    frame = undefined
  }

  function render(timestamp: number) {
    frame = undefined
    if (disposed || visible === target) return
    const remaining = boundaries.length - cursor
    const interval = Math.min(cadence, Math.max(1, (finishDeadline ?? catchupDeadline) - timestamp) / Math.max(1, remaining))
    credit += Math.min(48, Math.max(0, timestamp - lastFrame)) / interval
    lastFrame = timestamp
    const count = Math.min(remaining, Math.max(visible ? 0 : 1, Math.floor(credit)))
    if (count) {
      credit = Math.max(0, credit - count)
      cursor += count
      visible = target.slice(0, boundaries[cursor - 1])
      publish(visible)
    }
    if (visible !== target) frame = requestAnimationFrame(render)
    else {
      credit = 0
      if (finishDeadline !== undefined) live = false
    }
  }

  function push(text: string, animate: boolean, frozen = false, settle = false) {
    if (disposed) return
    const now = performance.now()
    const previous = target
    target = text
    if (frozen) {
      stop()
      live = false
      boundaries = []
      cursor = 0
      if (!text.startsWith(visible)) { visible = ''; publish(visible) }
      return
    }
    const finishing = settle && live && text.startsWith(previous)
    if (!text.startsWith(visible) || (!animate && !finishing) || text.length - visible.length > 4096) {
      stop()
      live = animate
      finishDeadline = undefined
      lastArrival = now
      boundaries = []
      cursor = 0
      visible = text
      publish(visible)
      return
    }
    if (finishing) finishDeadline ??= now + 240
    else {
      finishDeadline = undefined
      live = true
      const elapsed = now - lastArrival
      const added = text.startsWith(previous) ? text.length - previous.length : 0
      if (lastArrival && added && elapsed >= 30 && elapsed <= 2000) {
        const sample = Math.min(36, Math.max(8, elapsed / added))
        cadence = cadence * 0.6 + sample * 0.4
      }
      if (added) lastArrival = now
    }
    if (text !== previous || !boundaries.length) {
      catchupDeadline = now + 900
      const remaining = text.slice(visible.length)
      let end = visible.length
      const units = segmenter ? Array.from(segmenter.segment(remaining), item => item.segment) : Array.from(remaining)
      boundaries = units.map(unit => (end += unit.length))
      cursor = 0
    }
    if (visible !== target && frame === undefined) {
      lastFrame = now
      credit = 0
      frame = requestAnimationFrame(render)
    }
  }

  return { push, dispose() { stop(); disposed = true; target = ''; visible = ''; boundaries = [] } }
}
