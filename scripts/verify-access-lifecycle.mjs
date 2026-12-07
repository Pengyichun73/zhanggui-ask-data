import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { streamLeaseMs, maximumStreamLeaseMs } from './public-access/stream-lease.mjs';
import { requiredChecks, validateEvidence } from './public-access/acceptance.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const expected = { stackFingerprint: 'fixture', vercelDeploymentId: 'fixture-deployment' };
const evidence = { ...expected, operator: 'fixture', executedAt: new Date().toISOString(), checks: Object.fromEntries(
  requiredChecks.map(name => [name, { status: 'passed', evidence: 'isolated contract only', method: 'human_browser' }])) };
assert.equal(validateEvidence(evidence, expected).approved, true);
for (const name of requiredChecks) {
  assert.throws(() => validateEvidence({ ...evidence, checks: { ...evidence.checks, [name]: { status: 'pending' } } }, expected));
}
assert.throws(() => validateEvidence(evidence, { ...expected, stackFingerprint: 'stale' }));
assert.throws(() => validateEvidence({ ...evidence, checks: { ...evidence.checks,
  turnstile_success: { status: 'passed', evidence: 'synthetic only', method: 'test_key' } } }, expected));
assert.equal(streamLeaseMs({ exp: 100 }, 100001), 0);
assert.equal(streamLeaseMs({ exp: 102 }, 100000), 2000);
assert.equal(streamLeaseMs({ exp: 1000 }, 0), maximumStreamLeaseMs);
assert.equal(streamLeaseMs({ exp: 'untrusted' }), 0);

const keys = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048,
  publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign', 'verify']);
const jwk = { ...await crypto.subtle.exportKey('jwk', keys.publicKey), kid: 'lease-fixture', alg: 'RS256', use: 'sig' };
const encode = object => Buffer.from(JSON.stringify(object)).toString('base64url');
const original = { fetch: globalThis.fetch, argv: process.argv };
const directory = path.join(root, '.deploy/latency-security-20261207');
await fs.mkdir(directory, { recursive: true });
const configPath = path.join(directory, 'origin-fixture.json');
let origin;
let streams = 0;
const backend = http.createServer((request, response) => {
  assert.equal(request.headers['x-zhanggui-subject'], 'fixture-user');
  assert.equal(request.url, '/api/v1/runs/fixture/events');
  streams++;
  response.writeHead(200, { 'Content-Type': 'text/event-stream' });
  response.write(': isolated stream\n\n');
  response.on('close', () => streams--);
});
await new Promise(resolve => backend.listen(0, '127.0.0.1', resolve));
try {
  await fs.writeFile(configPath, JSON.stringify({ ACCESS_TEAM_DOMAIN: 'https://lease-fixture.cloudflareaccess.com',
    ACCESS_AUDIENCE: 'lease-fixture', backendOrigin: `http://127.0.0.1:${backend.address().port}`,
    originPort: 0, gatewaySecret: 'fixture-only-'.repeat(4) }));
  globalThis.fetch = async (url, options) => new URL(url).pathname === '/cdn-cgi/access/certs'
    ? Response.json({ keys: [jwk] }) : original.fetch(url, options);
  process.argv = [process.argv[0], path.join(root, 'scripts/public-access/origin.mjs'), '--config', configPath];
  origin = (await import(pathToFileURL(path.join(root, 'scripts/public-access/origin.mjs')).href)).server;
  if (!origin.listening) await new Promise(resolve => origin.once('listening', resolve));
  const payload = encode({ alg: 'RS256', kid: jwk.kid }) + '.' + encode({ iss: 'https://lease-fixture.cloudflareaccess.com',
    aud: ['lease-fixture'], sub: 'fixture-user', email: 'test@example.invalid', exp: Math.floor(Date.now() / 1000) + 3 });
  const signature = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', keys.privateKey, new TextEncoder().encode(payload));
  const token = payload + '.' + Buffer.from(signature).toString('base64url');
  const url = `http://127.0.0.1:${origin.address().port}/api/v1/runs/fixture/events`;
  assert.equal((await original.fetch(url)).status, 403);
  const started = performance.now();
  const response = await original.fetch(url, { headers: { 'X-Zhanggui-Access-Assertion': token }, signal: AbortSignal.timeout(5000) });
  assert.equal(response.status, 200);
  assert.ok(Number(response.headers.get('X-Zhanggui-Stream-Lease-Ms')) <= 3000);
  assert.match(await response.text(), /isolated stream/);
  assert.ok(performance.now() - started < 4500);
  assert.equal((await original.fetch(url, { headers: { 'X-Zhanggui-Access-Assertion': token } })).status, 403);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(streams, 0);
  console.log(JSON.stringify({ readyGate: 'passed', originExpiryDisconnect: 'passed', expiredReconnect: 'denied',
    backendTaskCancelled: false, classification: 'isolated contract, not live Cloudflare revocation' }));
} finally {
  process.argv = original.argv;
  globalThis.fetch = original.fetch;
  if (origin) { origin.closeAllConnections(); await new Promise(resolve => origin.close(resolve)); }
  backend.closeAllConnections();
  await new Promise(resolve => backend.close(resolve));
}
