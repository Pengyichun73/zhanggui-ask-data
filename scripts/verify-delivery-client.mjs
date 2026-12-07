import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const built = await build({
  configFile: false, logLevel: 'error',
  define: { 'import.meta.env.VITE_PERFORMANCE_LOGS': JSON.stringify('false') },
  build: { write: false, minify: false, lib: {
    entry: path.join(root, 'frontend/src/services/run-events.ts'), formats: ['es'], fileName: 'delivery-check',
  } },
});
const code = (Array.isArray(built) ? built[0] : built).output.find(item => item.type === 'chunk').code;
const { createEventRun, reduceRunEvent, reduceRunSnapshot, RunEventDecoder } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const initial = () => createEventRun({ run_id: 'run', status: 'running', attempt: 1, last_event_sequence: 0 }, 'auto');
const event = (sequence, type, payload, attempt = 1) => ({ run_id: 'run', sequence, type, payload: { ...payload, attempt } });
const block = { block_id: 'eligibility', version: 1, order: 2, block: { type: 'text', text: '只读资格结论' } };
let current = reduceRunEvent(initial(), event(1, 'block.upsert', block));
assert.equal(current.blocks[0].text, '只读资格结论');
assert.deepEqual(reduceRunEvent(current, event(1, 'block.upsert', block)), current);
assert.equal(reduceRunEvent(current, event(2, 'block.upsert', { ...block, block: { type: 'text', text: '重复版本' } })).blocks[0].text, '只读资格结论');
current = reduceRunEvent(current, event(3, 'blocks.reset', {}, 2));
assert.equal(current.blocks.length, 0);
assert.equal(reduceRunEvent(current, event(4, 'block.upsert', block, 1)).blocks.length, 0);
current = reduceRunEvent(current, event(5, 'content.delta', { block_id: 'answer', version: 1, order: 0, text: '中文😀', offset: 0, offset_unit: 'codepoint' }, 2));
current = reduceRunEvent(current, event(6, 'content.delta', { block_id: 'answer', version: 2, order: 0, text: '继续', offset: 3, offset_unit: 'codepoint' }, 2));
assert.equal(current.blocks[0].text, '中文😀继续');
assert.throws(() => reduceRunEvent(current, event(7, 'content.delta', { block_id: 'answer', version: 3, text: '缺口', offset: 0, offset_unit: 'codepoint' }, 2)));
const snapshot = { run_id: 'run', status: 'running', attempt: 2, last_event_sequence: 6,
  result: { blocks: current.blocks, delivery: { attempt: 2, versions: current.deliveryVersions } } };
const recovered = createEventRun(snapshot, 'auto');
assert.deepEqual(recovered.blocks, current.blocks);
assert.equal(reduceRunEvent(recovered, event(6, 'content.delta', {}, 2)).blocks[0].text, '中文😀继续');
assert.equal(reduceRunEvent(recovered, event(7, 'run.failed', { error: { message: '执行失败' } }, 2)).blocks.length, 0);
assert.equal(reduceRunSnapshot(current, { ...snapshot, status: 'cancelled' }).blocks.length, 0);

const received = [];
const decoder = new RunEventDecoder('run', 0, value => received.push(value));
const packet = event(1, 'block.upsert', block);
const bytes = new TextEncoder().encode(`id: 1\nevent: block.upsert\ndata: ${JSON.stringify(packet)}\n\n`);
for (const byte of bytes) decoder.push(new Uint8Array([byte]));
assert.deepEqual(received, [packet]);

for (const filename of process.argv.slice(2)) {
  const artifact = JSON.parse(await fs.readFile(filename, 'utf8'));
  const recorded = artifact.events.map(item => item.event ?? item);
  let run = createEventRun({ run_id: artifact.snapshot.run_id, status: 'queued', attempt: 0 }, artifact.snapshot.mode);
  for (const recordedEvent of recorded) run = reduceRunEvent(run, recordedEvent);
  const normalized = createEventRun(artifact.snapshot, artifact.snapshot.mode);
  assert.deepEqual(run.blocks, normalized.blocks, path.basename(filename) + ': replay differs from final snapshot');
  assert.equal(run.status, artifact.snapshot.status);
  const contentIndex = recorded.findIndex(item => item.type === 'block.upsert');
  if (contentIndex >= 0) {
    let partial = createEventRun({ run_id: artifact.snapshot.run_id, status: 'queued', attempt: 0 }, artifact.snapshot.mode);
    for (const recordedEvent of recorded.slice(0, contentIndex + 1)) partial = reduceRunEvent(partial, recordedEvent);
    const interrupted = { ...artifact.snapshot, status: 'running', last_event_sequence: recorded[contentIndex].sequence,
      result: { blocks: partial.blocks, delivery: { attempt: partial.deliveryAttempt, versions: partial.deliveryVersions } } };
    let continued = createEventRun(interrupted, artifact.snapshot.mode);
    for (const recordedEvent of recorded.slice(contentIndex + 1)) continued = reduceRunEvent(continued, recordedEvent);
    assert.deepEqual(continued.blocks, normalized.blocks, path.basename(filename) + ': reconnect differs from final snapshot');
  }
}
console.log(JSON.stringify({ syntheticContracts: 'passed', actualArtifacts: process.argv.length - 2 }));
