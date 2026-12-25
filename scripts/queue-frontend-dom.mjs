import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';
import vue from '../frontend/node_modules/@vitejs/plugin-vue/dist/index.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const output = path.join(root, '.deploy/queue-acceptance/20261224/frontend-dom');
await fs.mkdir(output, { recursive: true });
const built = await build({
  root: path.join(root, 'frontend'), configFile: false, envDir: false, logLevel: 'error', plugins: [vue()],
  define: { 'import.meta.env.VITE_PERFORMANCE_LOGS': JSON.stringify('false'), 'import.meta.env.VITE_API_BASE_URL': JSON.stringify(''),
    'process.env.NODE_ENV': JSON.stringify('production') },
  build: { write: false, minify: false, lib: {
    entry: path.join(root, 'scripts/queue-frontend-dom-entry.ts'), formats: ['iife'], name: 'QueueDomAcceptance',
  }, rollupOptions: { output: { inlineDynamicImports: true } } },
});
const files = (Array.isArray(built) ? built[0] : built).output;
const code = files.find(item => item.type === 'chunk').code;
const css = files.filter(item => item.type === 'asset' && item.fileName.endsWith('.css')).map(item => item.source).join('\n');
const html = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>' + css + '</style><div id="app"></div><script src="/acceptance.js"></script>';
const server = http.createServer((request, response) => {
  if (request.url === '/acceptance.js') {
    response.writeHead(200, { 'Content-Type': 'application/javascript' });
    response.end(code);
  } else if (request.url === '/') {
    response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    response.end(html);
  } else { response.writeHead(404); response.end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const profile = path.join(output, 'profile-' + crypto.randomUUID());
const chrome = path.join(process.env.ProgramFiles || 'C:/Program Files', 'Google/Chrome/Application/chrome.exe');
const child = spawn(chrome, ['--headless=new', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
  '--user-data-dir=' + profile, '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
  '--disable-component-update', '--window-size=1440,1000', 'about:blank'], { windowsHide: true, stdio: 'ignore' });
let socket;
let closed = false;
let processError;
child.on('error', error => { processError = error; });
child.on('exit', () => { closed = true; });
const waits = new Map();
let sequence = 0;
const request = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  const id = ++sequence;
  const timeout = setTimeout(() => { waits.delete(id); reject(new Error('CDP timeout: ' + method)); }, 15000);
  waits.set(id, { resolve, reject, timeout });
  socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
});
let report;
const browserErrors = [];
try {
  let active;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (processError || closed) throw processError ?? new Error('Isolated Chrome exited');
    try { active = await fs.readFile(path.join(profile, 'DevToolsActivePort'), 'utf8'); break; }
    catch { await new Promise(resolve => setTimeout(resolve, 100)); }
  }
  if (!active) throw new Error('Isolated Chrome CDP readiness timeout');
  const [port, endpoint] = active.trim().split(/\r?\n/);
  socket = new WebSocket('ws://127.0.0.1:' + port + endpoint);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  socket.addEventListener('message', message => {
    const value = JSON.parse(message.data);
    if (value.method === 'Runtime.exceptionThrown') browserErrors.push(value.params.exceptionDetails.exception?.description ?? value.params.exceptionDetails.text);
    const pending = waits.get(value.id);
    if (!pending) return;
    clearTimeout(pending.timeout);
    waits.delete(value.id);
    if (value.error) pending.reject(new Error(value.error.message)); else pending.resolve(value.result);
  });
  const target = await request('Target.createTarget', { url: 'about:blank' });
  const attached = await request('Target.attachToTarget', { targetId: target.targetId, flatten: true });
  const sessionId = attached.sessionId;
  await request('Runtime.enable', {}, sessionId);
  await request('Page.enable', {}, sessionId);
  await request('Page.navigate', { url: 'http://127.0.0.1:' + server.address().port + '/' }, sessionId);
  for (let attempt = 0; attempt < 150; attempt++) {
    const result = await request('Runtime.evaluate', { expression: 'JSON.stringify(globalThis.queueDomResult ?? null)', returnByValue: true }, sessionId);
    if (result.result?.value && result.result.value !== 'null') { report = JSON.parse(result.result.value); break; }
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  if (!report) throw new Error('Actual ChatView DOM acceptance did not finish: ' + browserErrors.join('; '));
  const dom = await request('Runtime.evaluate', { expression: 'document.documentElement.outerHTML', returnByValue: true }, sessionId);
  await fs.writeFile(path.join(output, 'rendered.html'), dom.result.value, 'utf8');
  const screenshot = await request('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, sessionId);
  await fs.writeFile(path.join(output, 'rendered.png'), Buffer.from(screenshot.data, 'base64'));
  report.browser = await request('Browser.getVersion');
} catch (error) {
  report = { schema_version: 'queue-frontend-dom.v1', id: 'TC-EB-04', status: 'failed', error: String(error), browser_errors: browserErrors };
} finally {
  if (socket?.readyState === WebSocket.OPEN) {
    try { await request('Browser.close'); } catch { }
    socket.close();
  }
  for (let attempt = 0; attempt < 30 && !closed; attempt++) await new Promise(resolve => setTimeout(resolve, 100));
  if (!closed) child.kill();
  await new Promise(resolve => server.close(resolve));
  const relative = path.relative(output, profile);
  if (relative && !relative.startsWith('..') && !path.isAbsolute(relative) && path.basename(profile).startsWith('profile-')) {
    try { await fs.rm(profile, { recursive: true, force: true, maxRetries: 3, retryDelay: 200 }); report.isolated_profile_removed = true; }
    catch { report.isolated_profile_removed = false; }
  }
  await fs.writeFile(path.join(output, 'report.json'), JSON.stringify(report, null, 2) + '\n', 'utf8');
}
console.log(JSON.stringify({ report: path.join(output, 'report.json'), status: report.status, isolated_profile_removed: report.isolated_profile_removed }));
if (report.status !== 'passed') process.exitCode = 1;
