export const machineBodyLimit = 32768;

export function machineHeaders(incoming) {
  const headers = new Headers();
  for (const name of ['authorization', 'content-type', 'accept', 'mcp-protocol-version', 'mcp-method', 'mcp-name']) {
    if (incoming.has(name)) headers.set(name, incoming.get(name));
  }
  return headers;
}

export function machineError(status, code) {
  return Response.json({ error: { code, message: 'MCP request rejected or temporarily unavailable.' } },
    { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function machineGateway(request, env) {
  const url = new URL(request.url);
  if (url.pathname !== '/mcp' || url.search || request.method !== 'POST' || request.headers.has('upgrade')) return machineError(404, 'MCP_ENDPOINT_UNAVAILABLE');
  if (request.headers.has('origin')) return machineError(403, 'MCP_BROWSER_ORIGIN_DENIED');
  if (!/^Bearer zg_mcp_[A-Za-z0-9_-]{43}$/i.test(request.headers.get('authorization') ?? '')) return machineError(401, 'MCP_CREDENTIAL_INVALID');
  if (!env.API_RATE_LIMITER || !env.ORIGIN_CLIENT_ID || !env.ORIGIN_CLIENT_SECRET) return machineError(503, 'MCP_GATEWAY_UNAVAILABLE');
  try {
    const address = request.headers.get('cf-connecting-ip');
    if (!address || !(await env.API_RATE_LIMITER.limit({key:'mcp-ip:'+address})).success) return machineError(429, 'MCP_RATE_LIMITED');
    const origin = new URL(env.API_ORIGIN);
    if (origin.protocol !== 'https:' || origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash) return machineError(503, 'MCP_GATEWAY_UNAVAILABLE');
    const length = request.headers.get('content-length');
    if (length && (!/^\d+$/.test(length) || Number(length) > machineBodyLimit)) return machineError(413, 'MCP_INPUT_LIMIT');
    const reader = request.body?.getReader();
    const chunks = [];
    let size = 0;
    if (reader) {
      try {
        while (true) {
          const {done,value} = await reader.read();
          if (done) break;
          size += value.byteLength;
          if (size > machineBodyLimit) { await reader.cancel(); return machineError(413, 'MCP_INPUT_LIMIT'); }
          chunks.push(value);
        }
      } finally { reader.releaseLock(); }
    }
    const body = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { body.set(chunk,offset); offset += chunk.byteLength; }
    const headers = machineHeaders(request.headers);
    headers.set('CF-Access-Client-Id', env.ORIGIN_CLIENT_ID);
    headers.set('CF-Access-Client-Secret', env.ORIGIN_CLIENT_SECRET);
    origin.pathname = '/mcp';
    const response = await fetch(origin,{method:'POST',headers,body,redirect:'manual',signal:AbortSignal.timeout(35000),cf:{cacheEverything:false,cacheTtl:0}});
    if (response.status >= 300 && response.status < 400) { await response.body?.cancel(); return machineError(503,'MCP_ORIGIN_UNAVAILABLE'); }
    if (!/application\/json/i.test(response.headers.get('content-type') ?? '')) { await response.body?.cancel(); return machineError(503,'MCP_ORIGIN_UNAVAILABLE'); }
    const outgoing = new Headers({'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'});
    for (const name of ['content-type','mcp-protocol-version','retry-after']) if(response.headers.has(name)) outgoing.set(name,response.headers.get(name));
    return new Response(response.body,{status:response.status,headers:outgoing});
  } catch { return machineError(503,'MCP_ORIGIN_UNAVAILABLE'); }
}
