const enabled = import.meta.env.VITE_PERFORMANCE_LOGS === 'true'
const runs = new Map<string, { start: number; first: boolean }>()

export function markAcknowledged(runId: string, start: number): void {
  if (!enabled) return
  if (runs.size >= 100) runs.delete(runs.keys().next().value!)
  runs.set(runId, { start, first: false })
  console.info('latency.frontend', { run_id: runId, ack_ms: performance.now() - start })
}

export function markRendered(runId: string, started: number, useful: boolean, terminal: boolean): void {
  if (!enabled) return
  const now = performance.now()
  const state = runs.get(runId)
  const fields: Record<string, string | number> = { run_id: runId, frontend_render_ms: now - started }
  if (state && useful && !state.first) {
    fields.ttfr_ms = now - state.start
    state.first = true
  }
  if (state && terminal) {
    fields.total_ms = now - state.start
    runs.delete(runId)
  }
  console.info('latency.frontend', fields)
}
