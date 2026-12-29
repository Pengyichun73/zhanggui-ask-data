import http from 'node:http';
import fs from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { Transform } from 'node:stream';
import { businessHeaders, classifyRequest, maximumRequestBytes } from './routes.mjs';
import { verifyAccessToken } from './access.mjs';
import { streamLeaseMs } from './stream-lease.mjs';
import { forwardMachine } from './mcp-origin.mjs';

const position = process.argv.indexOf('--config');
if (position < 0 || !process.argv[position + 1]) throw new Error('Private origin configuration required');
const configurationText = await fs.readFile(process.argv[position + 1], 'utf8');
const configuration = JSON.parse(configurationText);
const mcpPortPath = path.join(path.dirname(process.argv[position + 1]), 'mcp-port.json');
async function readMcpPort() {
  try {
    const value = JSON.parse(await fs.readFile(mcpPortPath, 'utf8'));
    if (Number.isInteger(value.hostPort) && value.hostPort >= 1 && value.hostPort <= 65535) return value.hostPort;
  } catch {}
  return 8011;
}
const sourceHash = createHash('sha256');
for (const file of ['origin.mjs', 'routes.mjs', 'access.mjs', 'stream-lease.mjs', 'mcp-origin.mjs', 'mcp-gateway.mjs']) sourceHash.update(await fs.readFile(path.join(path.dirname(fileURLToPath(import.meta.url)), file)));
const fingerprint = sourceHash.update(configurationText).digest('hex');
const backend = new URL(configuration.backendOrigin);
if (backend.protocol !== 'http:' || backend.hostname !== '127.0.0.1' || backend.pathname !== '/' || !backend.port
  || typeof configuration.gatewaySecret !== 'string' || configuration.gatewaySecret.length < 32) throw new Error('Invalid private backend configuration');
export const server = http.createServer(async (request, response) => {
  function reject(status) { response.writeHead(status, { 'Cache-Control': 'no-store' }).end(); }
  if (request.url === '/_ops/ready' && request.method === 'GET') { response.writeHead(200, { 'Cache-Control': 'no-store', 'Content-Type': 'application/json' }).end(JSON.stringify({ fingerprint })); return; }
  if (request.url === '/mcp') { forwardMachine(request,response,await readMcpPort()); return; }
  if (!request.url?.startsWith('/') || request.url.startsWith('//') || request.headers.upgrade) { reject(404); return; }
  const target = new URL(request.url, 'http://127.0.0.1');
  if (target.pathname !== request.url.split('?')[0]) { reject(404); return; }
  const route = classifyRequest(request.method, target.pathname);
  if (!route) { reject(404); return; }
  const claims = await verifyAccessToken(request.headers['x-zhanggui-access-assertion'], configuration);
  if (!claims && !route.anonymous) { reject(403); return; }
  const leasedStream = request.method === 'GET' && route.upstreamPath.endsWith('/events');
  const leaseMs = leasedStream && claims ? streamLeaseMs(claims) : null;
  if (leaseMs === 0) { reject(401); return; }
  const length = request.headers['content-length'];
  const requestBytes = route.maximumRequestBytes ?? maximumRequestBytes;
  if (length && (!/^\d+$/.test(length) || Number(length) > requestBytes)) { reject(413); return; }
  const incomingHeaders = new Headers(Object.entries(request.headers).flatMap(([name, value]) => value === undefined ? [] : [[name, Array.isArray(value) ? value.join(', ') : value]]));
  const headers = businessHeaders(incomingHeaders, route.upstreamPath);
  headers.set('X-Zhanggui-Gateway-Key', configuration.gatewaySecret);
  headers.set('X-Zhanggui-Subject', route.anonymous ? 'anonymous-requirements' : claims.sub);
  let leaseEnded = false;
  let incomingStream;
  const upstream = http.request({ hostname: '127.0.0.1', port: backend.port, method: request.method,
    path: route.upstreamPath + target.search, headers: Object.fromEntries(headers) }, incoming => {
    incomingStream = incoming;
    const outgoing = { ...incoming.headers, 'cache-control': route.upstreamPath.endsWith('/original') ? 'private, no-store, no-transform' : 'private, no-store', 'x-content-type-options': 'nosniff' };
    if (route.media && [200, 304].includes(incoming.statusCode)) outgoing['cache-control'] = incoming.headers['cache-control'] || 'private, no-store';
    if (leaseMs !== null) outgoing['x-zhanggui-stream-lease-ms'] = String(leaseMs);
    for (const name of ['server', 'x-zhanggui-gateway-key', 'x-zhanggui-subject']) delete outgoing[name];
    incoming.on('error', () => { if (!leaseEnded) response.destroy(); });
    response.writeHead(incoming.statusCode || 502, outgoing);
    incoming.pipe(response);
  });
  const leaseTimer = leaseMs === null ? null : setTimeout(() => {
    leaseEnded = true;
    incomingStream?.unpipe(response);
    if (!response.headersSent) reject(401);
    else response.end();
    upstream.destroy();
  }, leaseMs);
  response.on('close', () => { if (leaseTimer !== null) clearTimeout(leaseTimer); });
  upstream.setTimeout(180000, () => upstream.destroy(new Error('Origin idle timeout')));
  upstream.on('error', () => { if (!leaseEnded) { if (!response.headersSent) reject(503); else response.destroy(); } });
  request.on('aborted', () => upstream.destroy());
  request.on('error', () => upstream.destroy());
  response.on('close', () => { if (!response.writableFinished) upstream.destroy(); });
  let received = 0;
  const limiter = new Transform({ transform(chunk, encoding, callback) {
    received += chunk.length;
    if (received > requestBytes) { if (!response.headersSent) reject(413); callback(new Error('Request too large')); }
    else callback(null, chunk);
  } });
  limiter.on('error', () => upstream.destroy());
  request.pipe(limiter).pipe(upstream);
});
server.on('upgrade', (request, socket) => socket.destroy());
server.requestTimeout = 30000;
server.listen(configuration.originPort, '127.0.0.1', () => console.log('Zhanggui private origin ready'));
