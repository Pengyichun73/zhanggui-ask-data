export const maximumRequestBytes = 1024 * 1024;
const anonymousRequirementDraftPath = '/api/v1/catalog/requirements/draft';
const identifier = '[A-Za-z0-9_-]{1,128}';
const routes = [
  ['GET', '/auth/(status|me)'], ['POST', '/auth/(login|logout|password)'],
  ['GET', '/healthz'],
  ['PATCH', '/auth/profile'], ['POST', '/auth/avatar'], ['DELETE', '/auth/avatar'],
  ['GET', '/auth/avatars/[a-f0-9]{32}'],
  ['GET', '/admin/accounts'], ['POST', '/admin/accounts'], ['PATCH', '/admin/accounts/[a-f0-9]{32}'],
  ['GET', '/admin/access'], ['GET', '/admin/audit-logs'], ['GET', '/admin/service-readiness'],
  ['GET', '/admin/feedback/summary'], ['GET', '/admin/observability/summary'],
  ['GET', '/admin/ai/proposals'], ['POST', '/admin/ai/proposals'],
  ['GET', '/admin/ai/proposals/access'],
  ['GET', '/admin/ai/proposals/unbound-documents'],
  ['GET', '/admin/ai/proposals/[a-f0-9]{32}'], ['POST', '/admin/ai/proposals/[a-f0-9]{32}/(confirm|reject)'],
  ['GET', '/admin/(express|users|products)'], ['GET', '/me/order-lines'],
  ['GET', '/me/orders'], ['GET', '/me/orders/[A-Za-z0-9_-]{1,50}'],
  ['GET', '/me/orders/[A-Za-z0-9_-]{1,50}/logistics'],
  ['GET', '/commerce/regions'], ['POST', '/commerce/quote'],
  ['GET', '/commerce/orders'], ['POST', '/commerce/orders'],
  ['GET', '/commerce/orders/[A-Za-z0-9_-]{1,50}'],
  ['POST', '/commerce/orders/[A-Za-z0-9_-]{1,50}/(pay|cancel|confirm-receipt|complete|postsale)'],
  ['POST', '/commerce/orders/[A-Za-z0-9_-]{1,50}/logistics/(advance|anomaly)'],
  ['POST', '/commerce/postsales/[A-Za-z0-9_-]{1,50}/(review|return|inspect|refund|reship|confirm-receipt)'],
  ['POST', '/commerce/postsales/[A-Za-z0-9_-]{1,50}/logistics/(advance|anomaly)'],
  ['GET', '/commerce/operations/[A-Za-z0-9_-]{8,128}'],
  ['POST', '/commerce/operations/[A-Za-z0-9_-]{8,128}/close-if-unprocessed'],
  ['DELETE', '/commerce/sandbox-orders'],
  ['GET', '/capabilities'],
  ['GET', '/mcp/status'], ['GET', '/mcp/tools'], ['GET', '/mcp/keys'], ['GET', '/mcp/audit-logs'],
  ['POST', '/mcp/keys'], ['POST', '/mcp/keys/purge-revoked'],
  ['POST', '/mcp/keys/[0-9a-f]{32}/revoke'], ['DELETE', '/mcp/keys/[0-9a-f]{32}'],
  ['POST', '/mcp/call'],
  ['GET', '/mcp/external/servers'], ['POST', '/mcp/external/servers'], ['POST', '/mcp/external/import-json'], ['PATCH', '/mcp/external/servers/[0-9a-f]{32}'],
  ['POST', '/mcp/external/servers/[0-9a-f]{32}/sync'], ['DELETE', '/mcp/external/servers/[0-9a-f]{32}'],
  ['GET', '/mcp/external/tools'], ['POST', '/mcp/external/tools/call'], ['GET', '/mcp/external/audit'],
  ['GET', '/sessions'], ['POST', '/sessions'],
  ['POST', '/service-cases'], ['GET', `/service-cases/${identifier}`],
  ['POST', `/service-cases/${identifier}/(confirm-resolution|close)`],
  ['GET', `/sessions/${identifier}`], ['PATCH', `/sessions/${identifier}`], ['DELETE', `/sessions/${identifier}`],
  ['GET', `/sessions/${identifier}/messages`],
  ['POST', `/sessions/${identifier}/(runs|actions|inputs)`],
  ['POST', `/sessions/${identifier}/inputs/${identifier}/abandon`],
  ['GET', '/runs'], ['GET', `/runs/${identifier}`],
  ['GET', `/runs/${identifier}/events`], ['POST', `/runs/${identifier}/cancel`],
  ['PUT', `/runs/${identifier}/feedback`], ['DELETE', `/runs/${identifier}/feedback`],
  ['GET', `/runs/${identifier}/suggestions`],
  ['POST', '/workspace/telemetry'], ['POST', '/workspace/autocomplete'], ['GET', '/workspace/search'],
  ['GET', '/knowledge/documents'], ['GET', `/knowledge/documents/${identifier}`], ['GET', '/knowledge/ingestion'],
  ['POST', '/admin/knowledge/uploads/preflight'], ['POST', '/admin/knowledge/uploads'],
  ['GET', '/admin/knowledge/recovery'], ['POST', '/admin/knowledge/recovery/(preview|confirm)'],
  ['GET', '/admin/knowledge/recovery/commands/[A-Za-z0-9_-]{1,128}'],
  ['POST', '/admin/knowledge/recovery/commands/[A-Za-z0-9_-]{1,128}/execute'],
  ['GET', '/knowledge/access'], ['GET', '/admin/knowledge/uploads'],
  ['GET', '/admin/knowledge/uploads/[0-9a-f]{32}'], ['PATCH', '/admin/knowledge/relations/[0-9a-f]{64}'],
  ['GET', '/knowledge/documents/[0-9a-f]{64}/governance'],
  ['PATCH', '/knowledge/documents/[0-9a-f]{64}/visibility'],
  ['GET', '/knowledge/documents/[0-9a-f]{64}/admin-content'],
  ['GET', '/knowledge/documents/[0-9a-f]{64}/admin-original'],
  ['POST', '/knowledge/documents/[0-9a-f]{64}/citation-preview'],
  ['GET', '/knowledge/evidence-pages/[0-9a-f]{64}/[0-9]{1,4}/content'],
  ['POST', '/knowledge/figures/[0-9a-f]{64}/presign'], ['GET', '/knowledge/figures/[0-9a-f]{64}/content'],
  ['GET', `/knowledge/documents/[0-9a-f]{64}/original`], ['HEAD', `/knowledge/documents/[0-9a-f]{64}/original`],
  ['GET', '/analytics/tables'], ['GET', `/analytics/tables/${identifier}/columns`], ['GET', '/analytics/metrics'],
  ['GET', '/analytics/schema-context'],
  ['POST', '/analytics/sql/explain'], ['POST', '/analytics/sql/preview'],
  ['GET', '/catalog/categories'], ['GET', '/catalog/skus'], ['POST', '/catalog/skus/batch-status'], ['POST', '/catalog/requirements/draft'], ['POST', '/catalog/selection/rank'],
  ['POST', '/catalog/compare'], ['POST', '/catalog/compare/analyze'], ['POST', '/catalog/compare/metrics'],
  ['GET', '/catalog/access'], ['POST', '/catalog/admin/products'],
  ['GET', '/catalog/admin/canonical-dictionary'],
  ['POST', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/extract-specs'],
  ['POST', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/apply-specs'],
  ['POST', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/enrich'],
  ['GET', '/catalog/admin/governance'], ['GET', '/catalog/admin/evidence-audit'], ['PUT', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/(specifications|documents)/[A-Za-z0-9][A-Za-z0-9_-]{0,63}'],
  ['GET', '/catalog/admin/commands/[A-Za-z0-9_-]{1,128}'],
  ['PUT', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}'],
  ['GET', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/gallery'],
  ['PUT', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/gallery'],
  ['POST', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/images'],
  ['DELETE', '/catalog/admin/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/images/[0-9a-f]{32}'],
  ['GET', '/catalog/images/[0-9a-f]{32}'],
  ['GET', '/catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}'], ['GET', '/catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/documents'],
  ['POST', '/catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/evidence-preview'],
  ['GET', '/catalog/evidence-pages/[0-9a-f]{64}/[0-9]{1,4}/content'],
].map(([method, pattern]) => ({ method, pattern: new RegExp(`^/api/v1${pattern}$`) }));

export function safePath(pathname) {
  return pathname.startsWith('/') && !pathname.includes('%') && !pathname.includes('//')
    && !/[\\\u0000-\u0020\u007f]/.test(pathname) && !pathname.split('/').some(item => item === '.' || item === '..');
}

export function classifyRequest(method, pathname, external = false) {
  if (!safePath(pathname)) return null;
  if (method === 'GET' && /^\/media\/(kb\/figures\/[a-f0-9]{64}|catalog\/skus\/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\/cover)$/.test(pathname)) return { upstreamPath: pathname, maximumRequestBytes, media: true };
  if (external && !pathname.startsWith('/backend/api/v1/')) return null;
  const upstreamPath = pathname.startsWith('/backend/') ? pathname.slice('/backend'.length) : pathname;
  if (!routes.some(route => route.method === method && route.pattern.test(upstreamPath))) return null;
  if (method === 'POST' && upstreamPath === '/api/v1/admin/knowledge/uploads') return { upstreamPath, maximumRequestBytes: 32 * 1024 * 1024 };
  const upload = method === 'POST' && /^\/api\/v1\/catalog\/admin\/skus\/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\/images$/.test(upstreamPath);
  const avatarUpload = method === 'POST' && upstreamPath === '/api/v1/auth/avatar';
  return {
    upstreamPath,
    anonymous: method === 'POST' && upstreamPath === anonymousRequirementDraftPath,
    maximumRequestBytes: avatarUpload ? 2 * 1024 * 1024 + 64 * 1024 : upload ? 2 * 1024 * 1024 : maximumRequestBytes,
  };
}

export function businessHeaders(incoming, upstreamPath) {
  const headers = new Headers();
  if (upstreamPath === '/api/v1/commerce/sandbox-orders') {
    for (const name of ['x-sandbox-round', 'idempotency-key']) {
      if (incoming.has(name)) headers.set(name, incoming.get(name));
    }
  }
  if (incoming.has('if-none-match')) headers.set('if-none-match', incoming.get('if-none-match'));
  if (upstreamPath === '/api/v1/mcp/call' && incoming.has('x-mcp-key')) headers.set('x-mcp-key', incoming.get('x-mcp-key'));
  for (const name of ['accept', 'accept-language', 'content-type', 'authorization', 'last-event-id', 'x-request-id', 'range', 'if-range', 'origin', 'sec-fetch-site', 'x-catalog-intent', 'x-catalog-image-metadata', 'x-knowledge-intent', 'x-mcp-intent']) {
    const value = incoming.get(name);
    if (value !== null) headers.set(name, value);
  }
  const cookie = incoming.get('cookie')?.split(';').filter(item => !/^\s*(CF_Authorization|CF_Session|__cf_bm|cf_clearance|__Host-zg_entry)=/i.test(item)).join(';');
  if (cookie) headers.set('cookie', cookie);
  return headers;
}
