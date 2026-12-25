import { createApp, nextTick } from '../frontend/node_modules/vue'
import ChatView from '../frontend/src/views/ChatView.vue'
import { session, state } from '../frontend/src/platform'
import { createEventRun, reduceRunEvent } from '../frontend/src/services/run-events'
import type { StreamEvent } from '../frontend/src/services/api'
import '../frontend/src/design-tokens.css'
import '../frontend/src/styles.css'
import '../frontend/src/themes.css'
import '../frontend/src/workspace.css'

async function acceptance() {
  const requests: string[] = []
  globalThis.fetch = async input => {
    requests.push(String(input))
    throw new Error('Business network access is disabled in isolated DOM acceptance')
  }
  let run = createEventRun({ run_id: 'queue-dom-run', status: 'running', attempt: 1, last_event_sequence: 0 }, 'auto')
  run.sessionId = session.value.id
  state.runs.splice(0, state.runs.length, run)
  session.value.messages.splice(0, session.value.messages.length, {
    id: 'queue-dom-message', role: 'assistant', runId: run.id, blocks: [],
  })
  createApp(ChatView).mount('#app')
  const history: { step: string; texts: string[] }[] = []
  const texts = () => [...document.querySelectorAll('.answer-card .answer-text')].map(element => element.textContent ?? '')
  const settle = async () => {
    await nextTick()
    await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
    await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
  }
  const apply = async (event: StreamEvent, expected: string[], step: string) => {
    run = reduceRunEvent(run, event)
    state.runs[0] = run
    session.value.messages[0]!.blocks = run.blocks
    await settle()
    const rendered = texts()
    history.push({ step, texts: rendered })
    if (JSON.stringify(rendered) !== JSON.stringify(expected)) throw new Error(step + ': unexpected rendered blocks ' + JSON.stringify(rendered))
  }
  const packet = (sequence: number, type: string, payload: Record<string, unknown>, attempt = 1): StreamEvent => ({
    run_id: 'queue-dom-run', sequence, type, payload: { ...payload, attempt },
  })
  for (const [index, identifier] of ['B1', 'B2', 'B3'].entries()) {
    await apply(packet(index + 1, 'block.upsert', {
      block_id: identifier, version: 1, order: index, block: { type: 'text', text: identifier },
    }), ['B1', 'B2', 'B3'].slice(0, index + 1), 'add_' + identifier)
  }
  await apply(packet(4, 'block.invalidated', { block_id: 'B1', version: 2 }), ['B2', 'B3'], 'invalidate_B1')
  await apply(packet(5, 'blocks.reset', {}, 2), [], 'reset_attempt_2')
  await apply(packet(6, 'block.upsert', { block_id: 'B4', version: 1, order: 0, block: { type: 'text', text: 'B4' } }, 2), ['B4'], 'add_B4')
  await apply(packet(6, 'block.upsert', { block_id: 'B4', version: 1, order: 0, block: { type: 'text', text: 'B4' } }, 2), ['B4'], 'duplicate_frame')
  await apply(packet(7, 'block.upsert', { block_id: 'B2', version: 2, order: 0, block: { type: 'text', text: 'STALE' } }, 1), ['B4'], 'stale_attempt')
  for (let frame = 0; frame < 12; frame++) {
    await settle()
    const rendered = texts()
    history.push({ step: 'stable_frame_' + frame, texts: rendered })
    if (JSON.stringify(rendered) !== '["B4"]') throw new Error('Old/duplicate content reappeared after reset')
  }
  const answer = document.querySelector('.answer-card')
  if (!answer || /B1|B2|B3|STALE/.test(answer.textContent ?? '')) throw new Error('Reset content remains in actual ChatView DOM')
  if (requests.length) throw new Error('Unexpected business request during isolated rendering')
  return { schema_version: 'queue-frontend-dom.v1', id: 'TC-EB-04', status: 'passed',
    component: 'frontend/src/views/ChatView.vue', reducer: 'frontend/src/services/run-events.ts',
    layer: 'real_headless_chrome_DOM_actual_Vue_components_synthetic_events',
    browser_frames_observed: 12, final_texts: texts(), business_requests: requests.length, history }
}

acceptance().then(result => {
  ;(globalThis as typeof globalThis & { queueDomResult?: unknown }).queueDomResult = result
}, error => {
  ;(globalThis as typeof globalThis & { queueDomResult?: unknown }).queueDomResult = {
    schema_version: 'queue-frontend-dom.v1', id: 'TC-EB-04', status: 'failed', error: String(error),
  }
})
