import { inspectAccessToken } from './access.mjs';
import { businessHeaders, classifyRequest, maximumRequestBytes, safePath } from './routes.mjs';
import { entryPath, hasEntryClearance, entryCookie } from './entry.mjs';
import { machineGateway } from './mcp-gateway.mjs';

function failure(status, message, diagnostic) {
  return Response.json({ error: { code: 'PUBLIC_GATEWAY_REJECTED', message, ...(diagnostic ? { diagnostic } : {}) } }, { status, headers: { 'Cache-Control': 'no-store' } });
}

export const turnstileAction = (method, path) => method === 'POST' && path === entryPath ? 'login' : null;

async function verifyTurnstile(request, env, action) {
  if (!action) return null;
  let token = request.headers.get('X-Turnstile-Token');
  if (!token) {
    if (!/application\/json/i.test(request.headers.get('content-type') ?? '')) return 'turnstile_configuration_or_token_missing';
    try {
      const text = await request.text();
      if (text.length > 4096) return 'turnstile_configuration_or_token_missing';
      const payload = JSON.parse(text);
      if (payload.action !== action || typeof payload.token !== 'string') return 'turnstile_action_mismatch';
      token = payload.token;
    } catch { return 'turnstile_configuration_or_token_missing'; }
  }
  if (!env.TURNSTILE_SECRET || !env.TURNSTILE_HOSTNAMES || !token || token.length > 2048) return 'turnstile_configuration_or_token_missing';
  const body = new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token });
  let result;
  try {
    const response = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
      method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body,
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) return 'turnstile_provider_http_status';
    result = await response.json();
  } catch { return 'turnstile_provider_unavailable'; }
  if (!result.success) return 'turnstile_provider_rejected';
  if (result.action !== action) return 'turnstile_action_mismatch';
  const hostnames = env.TURNSTILE_HOSTNAMES.split(',').map(value => value.trim().toLowerCase()).filter(Boolean);
  if (!hostnames.includes(String(result.hostname ?? '').toLowerCase())) return 'turnstile_hostname_mismatch';
  return null;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (env.MCP_HOST && url.hostname === env.MCP_HOST) return machineGateway(request, env);
    if (url.hostname !== env.PUBLIC_HOST || !safePath(url.pathname)) return failure(404, 'Not found');
    const routePath = /^\/api\/v1\/auth\/(status|login|me|password|logout)$/.test(url.pathname) ? '/backend' + url.pathname : url.pathname;
    const route = classifyRequest(request.method, routePath, true);
    const anonymousRoute = Boolean(route?.anonymous);
    const certificate = ['GET', 'HEAD'].includes(request.method)
      && /^\/\.well-known\/(acme-challenge|vercel)\/[A-Za-z0-9._-]+$/.test(url.pathname);
    const assertion = request.headers.get('Cf-Access-Jwt-Assertion');
    const inspection = certificate || anonymousRoute ? { claims: null } : await inspectAccessToken(assertion, env);
    const claims = inspection.claims;
    if (!certificate && !anonymousRoute && !claims) return failure(403, 'Access required', inspection.reason);
    if (!env.ORIGIN_CLIENT_ID || !env.ORIGIN_CLIENT_SECRET || !env.VERCEL_ORIGIN_KEY) return failure(503, 'Gateway unavailable');
    if (!certificate && !anonymousRoute) {
      if (!env.TURNSTILE_SECRET || !/^[A-Za-z0-9_-]{10,}$/.test(env.TURNSTILE_SITE_KEY ?? '') || !env.TURNSTILE_HOSTNAMES) return failure(503, 'Login verification unavailable');
      if (url.pathname === '/__access/turnstile-config') {
        if (request.method !== 'GET' || url.search) return failure(404, 'Not found');
        return Response.json({ enabled: true, siteKey: env.TURNSTILE_SITE_KEY, action: 'login' }, { headers: { 'Cache-Control': 'private, no-store' } });
      }
      if (url.pathname === entryPath) {
        if (request.method !== 'POST') return failure(405, 'Method not allowed');
        if (request.headers.get('Origin') !== url.origin) return failure(403, 'Invalid verification origin');
        if (!env.API_RATE_LIMITER) return failure(503, 'Rate protection unavailable');
        try { if (!(await env.API_RATE_LIMITER.limit({ key: 'entry:' + claims.sub })).success) return failure(429, 'Too many verification attempts'); }
        catch { return failure(503, 'Rate protection unavailable'); }
        const rejected = await verifyTurnstile(request, env, 'login');
        if (rejected) return failure(403, 'Human verification required', rejected);
        return Response.json({ verified: true }, { headers: { 'Cache-Control': 'private, no-store', 'Set-Cookie': await entryCookie(env, assertion, claims) } });
      }
      const staticEntry = ['GET', 'HEAD'].includes(request.method) && (['/', '/index.html', '/zhanggui-icon.png'].includes(url.pathname) || /^\/assets\/[^/]+$/.test(url.pathname) || /^\/favicon[^/]*$/.test(url.pathname));
      const turnstileConfig = request.method === 'GET' && url.pathname === '/__access/turnstile-config' && !url.search;
      const authStatus = request.method === 'GET' && ['/api/v1/auth/status', '/backend/api/v1/auth/status'].includes(url.pathname) && !url.search;
      const healthzEndpoint = request.method === 'GET' && url.pathname === '/backend/api/v1/healthz' && !url.search;
      if (!staticEntry && !turnstileConfig && !authStatus && !healthzEndpoint && !await hasEntryClearance(request, env, assertion, claims)) {
        return Response.json({ error: { code: 'ENTRY_VERIFICATION_REQUIRED', message: '请先完成页面安全核验后登录。' } }, { status: 401, headers: { 'Cache-Control': 'private, no-store' } });
      }
    }
    if (request.headers.has('upgrade')) return failure(404, 'Not found');
    if (!route && (!['GET', 'HEAD'].includes(request.method)
      || /^\/(backend|api|media|docs|redoc|openapi\.json|healthz|admin|actuator)(\/|$)/.test(url.pathname)
      || /(?:^|\/)\.(?!well-known(?:\/|$))/.test(url.pathname))) return failure(404, 'Not found');
    if (route) {
      if (!env.API_RATE_LIMITER || !env.RUN_RATE_LIMITER) return failure(503, 'Rate protection unavailable');
      try {
        const rateSubject = claims?.sub ?? request.headers.get('CF-Connecting-IP') ?? 'anonymous';
        const requestLimit = await env.API_RATE_LIMITER.limit({ key: 'api:' + rateSubject });
        if (!requestLimit.success) return failure(429, 'Too many requests');
        if (request.method === 'POST' && (/\/(runs|actions|inputs)$/.test(route.upstreamPath) || ['/api/v1/catalog/requirements/draft', '/api/v1/admin/ai/proposals'].includes(route.upstreamPath))) {
          const runLimit = await env.RUN_RATE_LIMITER.limit({ key: 'run:' + rateSubject });
          if (!runLimit.success) return failure(429, 'Too many task submissions');
        }
      } catch { return failure(503, 'Rate protection unavailable'); }
    }
    const length = request.headers.get('content-length');
    const requestBytes = route?.maximumRequestBytes ?? maximumRequestBytes;
    if (length && (!/^\d+$/.test(length) || Number(length) > requestBytes)) return failure(413, 'Request too large');
    let body;
    let oversizedUpload = false;
    if (route?.upstreamPath === '/api/v1/admin/knowledge/uploads' && request.method === 'POST' && request.body) {
      let received = 0;
      body = request.body.pipeThrough(new TransformStream({ transform(chunk, controller) {
        received += chunk.byteLength;
        if (received > requestBytes) {
          oversizedUpload = true;
          controller.error(new RangeError('Request too large'));
        } else controller.enqueue(chunk);
      } }));
    } else if (!['GET', 'HEAD'].includes(request.method) && request.body) {
      const reader = request.body.getReader();
      const chunks = [];
      let received = 0;
      try {
        for (;;) {
          const chunk = await reader.read();
          if (chunk.done) break;
          received += chunk.value.byteLength;
          if (received > requestBytes) { await reader.cancel(); return failure(413, 'Request too large'); }
          chunks.push(chunk.value);
        }
      } catch { return failure(400, 'Invalid request body'); }
      finally { reader.releaseLock(); }
      body = new Uint8Array(received);
      let offset = 0;
      for (const chunk of chunks) { body.set(chunk, offset); offset += chunk.byteLength; }
    }
    const upstream = new URL(route ? env.API_ORIGIN : env.VERCEL_ORIGIN);
    if (upstream.protocol !== 'https:' || upstream.username || upstream.password || upstream.pathname !== '/') return failure(503, 'Invalid upstream');
    upstream.pathname = route ? route.upstreamPath : url.pathname;
    upstream.search = url.search;
    const headers = businessHeaders(request.headers, route?.upstreamPath);
    if (route) {
      headers.set('CF-Access-Client-Id', env.ORIGIN_CLIENT_ID);
      headers.set('CF-Access-Client-Secret', env.ORIGIN_CLIENT_SECRET);
      if (assertion) headers.set('X-Zhanggui-Access-Assertion', assertion);
    } else {
      headers.delete('authorization');
      headers.delete('cookie');
      headers.set('X-Zhanggui-Origin-Key', env.VERCEL_ORIGIN_KEY);
    }
    try {
      const response = await fetch(upstream, { method: request.method, headers, body, redirect: 'manual', cf: { cacheTtl: 0, cacheEverything: false } });
      if ([502, 503, 530].includes(response.status) && /text\/html/i.test(response.headers.get('content-type') ?? '')) {
        await response.body?.cancel();
        return Response.json({ error: { code: 'ORIGIN_TUNNEL_OFFLINE', message: '本机后端服务或公网隧道当前离线，请联系管理员启动。' } }, { status: 503, headers: { 'Cache-Control': 'no-store' } });
      }
      const outgoing = new Headers(response.headers);
      const originalFile = route?.upstreamPath.endsWith('/original');
      const versionedAsset = !route && ['GET', 'HEAD'].includes(request.method)
        && response.status === 200
        && /^\/assets\/[^/]+-[A-Za-z0-9_-]{8,}\.(?:js|css|woff2?|png|jpe?g|svg|webp|avif)$/i.test(url.pathname)
        && !/text\/html/i.test(response.headers.get('content-type') ?? '');
      const brandAsset = !route && ['GET', 'HEAD'].includes(request.method) && response.status === 200
        && url.pathname === '/zhanggui-icon.png'
        && /^image\/png(?:;|$)/i.test(response.headers.get('content-type') ?? '');
      outgoing.set('Cache-Control', versionedAsset
        ? 'private, max-age=31536000, immutable' : brandAsset ? 'private, max-age=3600' : originalFile ? 'private, no-store, no-transform' : 'private, no-store');
      outgoing.set('X-Content-Type-Options', 'nosniff');
      if (route?.media && [200, 304].includes(response.status)) outgoing.set('Cache-Control', response.headers.get('Cache-Control') || 'private, no-store');
      outgoing.set('Referrer-Policy', 'strict-origin-when-cross-origin');
      for (const name of ['server', 'set-cookie', 'cf-access-jwt-assertion', 'cf-access-client-id', 'cf-access-client-secret', 'x-zhanggui-origin-key']) outgoing.delete(name);
      if (route) {
        const cookies = response.headers.getSetCookie?.() ?? response.headers.getAll?.('Set-Cookie') ?? [];
        for (const cookie of cookies) if (!/^\s*(CF_Authorization|CF_Session)=/i.test(cookie)) outgoing.append('Set-Cookie', cookie);
      }
      const location = response.headers.get('location');
      if (location) {
        const redirect = new URL(location, upstream);
        if (redirect.origin !== upstream.origin) return failure(502, 'Unexpected upstream redirect');
        redirect.protocol = 'https:';
        redirect.host = env.PUBLIC_HOST;
        if (route) redirect.pathname = '/backend' + redirect.pathname;
        outgoing.set('location', redirect.toString());
      }
      return new Response(response.body, { status: response.status, statusText: response.statusText, headers: outgoing });
    } catch { return oversizedUpload ? failure(413, 'Request too large') : failure(503, 'Backend unavailable'); }
  },
};
