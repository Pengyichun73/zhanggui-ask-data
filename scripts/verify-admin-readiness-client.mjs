import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const result = await build({
  configFile: false, logLevel: 'error',
  plugins: [{
    name: 'isolated-admin-readiness', enforce: 'pre',
    resolveId(source, importer) {
      if (importer?.endsWith('/services/admin.ts') && ['./api', './analytics'].includes(source)) return '\0readiness-' + source.slice(2);
    },
    load(identifier) {
      if (identifier === '\0readiness-api') return 'export class PlatformApi { async getServiceReadiness() { return globalThis.readinessResponse; } }';
      if (identifier === '\0readiness-analytics') return 'export function resolveBaseUrl() { return "/backend/api/v1"; }';
    },
  }],
  build: { write: false, minify: false, lib: { entry: path.join(root, 'frontend/src/services/admin.ts'), formats: ['es'], fileName: 'admin-readiness' } },
});
const output = Array.isArray(result) ? result[0].output : result.output;
const code = output.find(item => item.type === 'chunk' && item.isEntry).code;
const { readServiceReadiness } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const valid = {
  observed_at: '2026-12-14T12:00:00Z',
  data: { skus: 4, applicable_specifications: 13, known_specifications: 10, without_current_manual: 0, without_image: 3, published_documents: 37, failed_revisions: 27, unpublished_latest_revisions: 45, expired_processing_leases: 1 },
  policy: { routing_version: 'readonly-service.v2', worker_concurrency: 3, run_timeout_seconds: 180, maximum_model_calls: 12, maximum_total_tokens: 32000,
    first_text_timeout_seconds: 6, extractive_fallback: true, progressive_delivery: true, token_delivery: true, analytics_fast_path: true },
};
const signal = new AbortController().signal;
try {
  globalThis.readinessResponse = structuredClone(valid);
  assert.deepEqual(await readServiceReadiness(signal), valid);
  for (const mutate of [value => { value.data.known_specifications = 14; }, value => { value.data.without_image = 5; },
    value => { value.policy.extractive_fallback = 'true'; }, value => { value.observed_at = 'invalid'; }, value => { value.data.failed_revisions = -1; }]) {
    globalThis.readinessResponse = structuredClone(valid);
    mutate(globalThis.readinessResponse);
    await assert.rejects(readServiceReadiness(signal));
  }
  console.log(JSON.stringify({ validReadiness: 'passed', inconsistentOrInvalidReadiness: 5, fabricatedZeroOnFailure: false }));
} finally {
  delete globalThis.readinessResponse;
}
