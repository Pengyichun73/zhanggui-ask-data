import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const built = await build({ configFile: false, logLevel: 'error',
  define: { 'import.meta.env.VITE_API_BASE_URL': '""', 'import.meta.env.VITE_PERFORMANCE_LOGS': 'false' },
  plugins: [{ name: 'stream-contract-entry', enforce: 'pre',
    resolveId(name) { if (name.replaceAll('\\', '/').endsWith('/stream-contract-entry.ts')) return '\0stream-contract-entry'; },
    load(name) {
      if (name === '\0stream-contract-entry') return ['api', 'analytics'].map(file =>
        `export * from ${JSON.stringify(path.join(root, 'frontend/src/services/' + file + '.ts').replaceAll('\\', '/'))};`).join('\n');
    },
  }],
  build: { write: false, minify: false, lib: { entry: path.join(root, 'stream-contract-entry.ts'), formats: ['es'], fileName: 'stream-contract' } },
});
const code = (Array.isArray(built) ? built[0] : built).output.find(item => item.type === 'chunk').code;
const { PlatformApi, PlatformApiError, AnalyticsClient } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const originalFetch = globalThis.fetch;
try {
  const api = new PlatformApi('http://isolated.invalid');
  for (const response of [new Response(null, { status: 302 }), new Response('<html>Login</html>', { headers: { 'Content-Type': 'text/html' } })]) {
    globalThis.fetch = async (_url, options) => { assert.equal(options.redirect, 'manual'); return response; };
    await assert.rejects(api.getRun('run'), error => error instanceof PlatformApiError && error.status === 401);
  }
  let decoded = 0;
  globalThis.fetch = async () => new Response(new ReadableStream({ start(controller) {
    controller.enqueue(new TextEncoder().encode('id: 1\nevent: progress\ndata: {"run_id":"run","sequence":1,"type":"progress","payload":{}}\n\n'));
    controller.enqueue(new Uint8Array([0xe4, 0xb8]));
    setTimeout(() => controller.close(), 120);
  } }), { headers: { 'Content-Type': 'text/event-stream', 'X-Zhanggui-Stream-Lease-Ms': '120' } });
  const stream = await api.readEvents('run', 0, () => decoded++);
  assert.equal(stream.renewable, true);
  assert.equal(stream.lastSequence, 1);
  assert.equal(decoded, 1);

  const client = new AnalyticsClient('http://isolated.invalid');
  let reads = 0;
  client.api = {
    async readEvents() { reads++; return { renewable: true }; },
    async getRun() { return { run_id: 'run', status: reads >= 5 ? 'completed' : 'running', attempt: 1,
      last_event_sequence: reads, result: { blocks: [{ type: 'text', text: 'fixture result' }] } }; },
  };
  const result = await client.resumeRun({ run_id: 'run', status: 'running', attempt: 1 }, () => {}, new AbortController().signal);
  assert.equal(reads, 5);
  assert.equal(result.status, 'completed');
  const rejected = new AnalyticsClient('http://isolated.invalid');
  rejected.api = { async readEvents() { throw new PlatformApiError('登录已失效', 'AUTHENTICATION_REQUIRED', 401); } };
  await assert.rejects(rejected.resumeRun({ run_id: 'run', status: 'running' }, () => {}, new AbortController().signal),
    error => error.status === 401);
  console.log(JSON.stringify({ loginRedirectIsAuthenticationFailure: true, renewableStream: 'passed',
    moreThanThreeHealthyRenewals: 'passed', expiredIdentityStopsRead: true, automaticPostRetry: false }));
} finally {
  globalThis.fetch = originalFetch;
}
