import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';
import { turnstileAction } from './public-access/worker.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const built = await build({
  configFile: false, logLevel: 'error',
  define: { 'import.meta.env.VITE_PERFORMANCE_LOGS': 'false' },
  plugins: [{ name: 'isolated-human-verification', enforce: 'pre',
    resolveId(source) { if (source === './turnstile') return '\0turnstile-contract'; },
    load(identifier) {
      if (identifier === '\0turnstile-contract') return 'export async function getTurnstileToken() { globalThis.verificationCalls++; return "synthetic"; }';
    },
  }],
  build: { write: false, minify: false, lib: {
    entry: path.join(root, 'frontend/src/services/api.ts'), formats: ['es'], fileName: 'cancellation-api-contract',
  } },
});
const code = (Array.isArray(built) ? built[0] : built).output.find(item => item.type === 'chunk').code;
const { PlatformApi } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const api = new PlatformApi('http://isolated.invalid');
const original = { fetch: globalThis.fetch, timeout: AbortSignal.timeout, verificationCalls: globalThis.verificationCalls };
const keepAlive = setTimeout(() => {}, 1000);
try {
  globalThis.verificationCalls = 0;
  let posts = 0;
  globalThis.fetch = async (_url, init) => {
    posts++;
    assert.equal(init.method, 'POST');
    assert.equal(init.cache, 'no-store');
    assert.equal(init.headers.has('X-Turnstile-Token'), false);
    return Response.json({ run_id: 'run', status: 'cancelling' });
  };
  assert.equal((await api.cancelRun('run')).status, 'cancelling');
  assert.equal(globalThis.verificationCalls, 0);
  assert.equal(turnstileAction('POST', '/api/v1/runs/run/cancel'), null);
  assert.equal(turnstileAction('POST', '/api/v1/sessions'), null);
  assert.equal(turnstileAction('POST', '/api/v1/sessions/session/runs'), null);
  assert.equal(turnstileAction('POST', '/api/v1/sessions/session/inputs'), null);
  assert.equal(turnstileAction('POST', '/__access/verify'), 'login');

  globalThis.fetch = async () => { posts++; throw new TypeError('synthetic lost response'); };
  const before = posts;
  await assert.rejects(api.cancelRun('run'), /synthetic lost response/);
  assert.equal(posts, before + 1, 'A failed business POST must not be automatically repeated');

  globalThis.fetch = async (_url, init) => new Promise((_resolve, reject) => {
    init.signal.throwIfAborted();
    init.signal.addEventListener('abort', () => reject(init.signal.reason), { once: true });
  });
  const control = new AbortController();
  const pending = api.cancelRun('run', control.signal);
  control.abort();
  await assert.rejects(pending, error => error.name === 'AbortError');

  AbortSignal.timeout = milliseconds => original.timeout(milliseconds === 15000 ? 15 : milliseconds);
  await assert.rejects(api.cancelRun('run'), error => error.name === 'TimeoutError');

  globalThis.fetch = async (_url, init) => {
    assert.equal(init.headers.has('X-Turnstile-Token'), false);
    return Response.json({ session_id: 'session', version: 1 });
  };
  await api.createSession('knowledge');
  assert.equal(globalThis.verificationCalls, 0, 'Login verification must not run again during chat session creation');
  console.log(JSON.stringify({ cancellationTransport: 'passed', responseLoss: 'passed', timeout: 'passed', humanVerificationBoundary: 'passed' }));
} finally {
  clearTimeout(keepAlive);
  globalThis.fetch = original.fetch;
  AbortSignal.timeout = original.timeout;
  if (original.verificationCalls === undefined) delete globalThis.verificationCalls;
  else globalThis.verificationCalls = original.verificationCalls;
}
