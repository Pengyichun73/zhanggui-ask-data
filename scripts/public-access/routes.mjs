export const maximumRequestBytes = 1024 * 1024;
const identifier = '[A-Za-z0-9_-]{1,128}';
const routes = [
  ['GET', '/capabilities'],
  ['GET', '/sessions'], ['POST', '/sessions'],
  ['POST', '/service-cases'], ['GET', `/service-cases/${identifier}`],
  ['POST', `/service-cases/${identifier}/(confirm-resolution|close)`],
  ['GET', `/sessions/${identifier}`], ['GET', `/sessions/${identifier}/messages`],
  ['POST', `/sessions/${identifier}/(runs|actions|inputs)`],
  ['POST', `/sessions/${identifier}/inputs/${identifier}/abandon`],
  ['GET', '/runs'], ['GET', `/runs/${identifier}`],
  ['GET', `/runs/${identifier}/events`], ['POST', `/runs/${identifier}/cancel`],
  ['GET', '/knowledge/documents'], ['GET', `/knowledge/documents/${identifier}`], ['GET', '/knowledge/ingestion'],
  ['GET', `/knowledge/documents/[0-9a-f]{64}/original`], ['HEAD', `/knowledge/documents/[0-9a-f]{64}/original`],
  ['GET', '/analytics/tables'], ['GET', `/analytics/tables/${identifier}/columns`], ['GET', '/analytics/metrics'],
  ['GET', '/catalog/categories'], ['GET', '/catalog/skus'],
  ['GET', '/catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}'], ['GET', '/catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/documents'],
].map(([method, pattern]) => ({ method, pattern: new RegExp(`^/api/v1${pattern}$`) }));

export function safePath(pathname) {
  return pathname.startsWith('/') && !pathname.includes('%') && !pathname.includes('//')
    && !/[\\\u0000-\u0020\u007f]/.test(pathname) && !pathname.split('/').some(item => item === '.' || item === '..');
}

export function classifyRequest(method, pathname, external = false) {
  if (!safePath(pathname)) return null;
  if (external && !pathname.startsWith('/backend/api/v1/')) return null;
  const upstreamPath = pathname.startsWith('/backend/') ? pathname.slice('/backend'.length) : pathname;
  if (!routes.some(route => route.method === method && route.pattern.test(upstreamPath))) return null;
  return { upstreamPath };
}

export function businessHeaders(incoming) {
  const headers = new Headers();
  for (const name of ['accept', 'accept-language', 'content-type', 'authorization', 'last-event-id', 'x-request-id', 'range', 'if-range']) {
    const value = incoming.get(name);
    if (value !== null) headers.set(name, value);
  }
  const cookie = incoming.get('cookie')?.split(';').filter(item => !/^\s*(CF_Authorization|CF_Session|__cf_bm|cf_clearance|__Host-zg_entry)=/i.test(item)).join(';');
  if (cookie) headers.set('cookie', cookie);
  return headers;
}
