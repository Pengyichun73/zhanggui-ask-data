import assert from 'node:assert/strict';
import worker from './public-access/worker.mjs';
import { entryCookie } from './public-access/entry.mjs';

const keys = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048,
  publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign', 'verify']);
const publicKey = { ...await crypto.subtle.exportKey('jwk', keys.publicKey), kid: 'isolated-key', alg: 'RS256', use: 'sig' };
const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');
async function assertion(expiry) {
  const value = encode({ alg: 'RS256', kid: publicKey.kid }) + '.' + encode({
    iss: 'https://isolated.cloudflareaccess.com', aud: ['isolated'], sub: 'isolated-user', email: 'test@example.invalid', exp: expiry,
  });
  const signature = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', keys.privateKey, new TextEncoder().encode(value));
  return value + '.' + Buffer.from(signature).toString('base64url');
}
const env = {
  PUBLIC_HOST: 'isolated.invalid', ACCESS_TEAM_DOMAIN: 'https://isolated.cloudflareaccess.com', ACCESS_AUDIENCE: 'isolated',
  ORIGIN_CLIENT_ID: 'synthetic', ORIGIN_CLIENT_SECRET: 'synthetic', VERCEL_ORIGIN_KEY: 'synthetic',
  API_ORIGIN: 'https://api.isolated.invalid', VERCEL_ORIGIN: 'https://frontend.isolated.invalid',
  TURNSTILE_SECRET: 'entry-fixture-secret', TURNSTILE_SITE_KEY: 'fixture-public-site-key', TURNSTILE_HOSTNAMES: 'isolated.invalid',
  API_RATE_LIMITER: { async limit() { return { success: true }; } },
  RUN_RATE_LIMITER: { async limit() { return { success: true }; } },
};
const originalFetch = globalThis.fetch;
let forwarded = 0;
try {
  globalThis.fetch = async (url, options) => {
    if (new URL(url).pathname === '/cdn-cgi/access/certs') return Response.json({ keys: [publicKey] });
    assert.equal(new URL(url).hostname, 'api.isolated.invalid');
    assert.equal(options.headers.has('x-zhanggui-subject'), false);
    assert.equal(options.headers.has('x-zhanggui-gateway-key'), false);
    assert.equal(options.headers.has('x-zhanggui-access-assertion'), true);
    forwarded++;
    return Response.json({ run_id: 'run', status: 'cancelling' });
  };
  const token = await assertion(Math.floor(Date.now() / 1000) + 60);
  const request = (operation, jwt = token) => new Request('https://isolated.invalid/backend/api/v1/' + operation, {
    method: 'POST', headers: { ...(jwt ? { 'Cf-Access-Jwt-Assertion': jwt } : {}),
      'X-Zhanggui-Subject': 'forged', 'X-Zhanggui-Gateway-Key': 'forged' }, body: '{}',
  });
  assert.equal((await worker.fetch(request('runs/run/cancel'), env)).status, 200);
  assert.equal(forwarded, 1);
  assert.equal((await worker.fetch(request('runs/run/cancel', ''), env)).status, 403);
  assert.equal((await worker.fetch(request('runs/run/cancel', await assertion(1)), env)).status, 403);
  assert.equal((await worker.fetch(request('sessions/session/runs'), env)).status, 401);
  const receipt = (await entryCookie(env, token, {exp:Math.floor(Date.now()/1000)+60})).split(';')[0];
  const creation = request('sessions/session/runs');
  creation.headers.set('cookie', receipt);
  assert.equal((await worker.fetch(creation, env)).status, 200);
  env.API_RATE_LIMITER.limit = async () => ({ success: false });
  assert.equal((await worker.fetch(request('runs/run/cancel'), env)).status, 429);
  assert.equal(forwarded, 2);
  console.log(JSON.stringify({ authenticatedCancellation: 'passed', missingOrExpiredIdentity: 'denied',
    creationStillProtected: true, rateLimitRetained: true, forgedIdentityStripped: true }));
} finally {
  globalThis.fetch = originalFetch;
}
