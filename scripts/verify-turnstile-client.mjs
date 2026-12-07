import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const built = await build({ configFile: false, logLevel: 'error', define: { 'import.meta.env.VITE_TURNSTILE_SITE_KEY': '"fixture"' },
  build: { write: false, minify: false, lib: { entry: path.join(root, 'frontend/src/services/turnstile.ts'), formats: ['es'], fileName: 'turnstile-contract' } } });
const code = (Array.isArray(built) ? built[0] : built).output.find(item => item.type === 'chunk').code;
const original = { window: globalThis.window, document: globalThis.document, HTMLElement: globalThis.HTMLElement };
let mode = 'success';
let scriptAttempts = 0;
let identifier = 0;
const timers = new Map();
const widgets = new Map();
const removed = [];
let document;
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.style = {}; this.dataset = {}; this.isConnected = false; this.open = false; }
  append(...children) { for (const child of children) this.appendChild(child); }
  appendChild(child) {
    this.children.push(child); child.parent = this; child.isConnected = true;
    if (child.tag === 'script') {
      scriptAttempts++;
      queueMicrotask(() => {
        if (mode === 'load-failure') child.onerror();
        else { globalThis.window.turnstile = api; globalThis.window.onTurnstileLoaded(); }
      });
    }
    return child;
  }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this); this.isConnected = false; }
  setAttribute() {}
  contains(element) { return element === this || this.children.some(child => child.contains(element)); }
  showModal() { this.open = true; document.activeElement = this; }
  close() { this.open = false; }
  focus() { document.activeElement = this; }
  click() { this.onclick?.(); }
}
document = { body: new Element('body'), head: new Element('head'),
  createElement(tag) { return new Element(tag); },
  querySelector() { return this.head.children.find(item => item.tag === 'script' && item.dataset.turnstile); } };
const initialFocus = new Element('button');
document.body.append(initialFocus); initialFocus.focus();
const api = {
  render(host, options) {
    assert.notEqual(host.style.display, 'none');
    assert.equal(host.parent.open, true);
    assert.equal(options.size, 'compact');
    const key = 'widget-' + ++identifier;
    widgets.set(key, options); return key;
  },
  execute(key) {
    queueMicrotask(() => {
      const options = widgets.get(key);
      if (mode === 'success' || mode === 'load-success') options.callback('token-' + key);
      if (mode === 'error') options['error-callback']();
      if (mode === 'expired') options['expired-callback']();
    });
  },
  remove(key) { removed.push(key); widgets.delete(key); },
};
globalThis.window = { turnstile: api, innerWidth: 390,
  setTimeout(callback, milliseconds) {
    const key = ++identifier;
    timers.set(key, setTimeout(() => { timers.delete(key); callback(); }, mode === 'timeout' && milliseconds === 30000 ? 10 : milliseconds));
    return key;
  },
  clearTimeout(key) { clearTimeout(timers.get(key)); timers.delete(key); },
};
globalThis.document = document;
globalThis.HTMLElement = Element;
const tick = () => new Promise(resolve => setImmediate(resolve));
const clean = () => {
  assert.equal(document.body.children.filter(item => item.tag === 'dialog').length, 0);
  assert.equal(widgets.size, 0);
  assert.equal(timers.size, 0);
};
try {
  const { getTurnstileToken } = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
  const first = await getTurnstileToken('task'); clean();
  const second = await getTurnstileToken('task'); clean();
  assert.notEqual(first, second);
  assert.equal(removed.length, 2);
  assert.equal(document.activeElement, initialFocus);
  for (const failure of ['error', 'expired', 'timeout']) {
    mode = failure;
    await assert.rejects(getTurnstileToken('task'));
    clean();
  }
  mode = 'pending';
  const closePending = getTurnstileToken('session');
  await tick();
  const dialog = document.body.children.find(item => item.tag === 'dialog');
  dialog.oncancel({ preventDefault() {} });
  await assert.rejects(closePending, /已取消人机验证/); clean();
  const controller = new AbortController();
  const aborted = getTurnstileToken('task', controller.signal);
  await tick(); controller.abort();
  await assert.rejects(aborted, error => error.name === 'AbortError'); clean();
  mode = 'load-failure'; delete window.turnstile;
  await assert.rejects(getTurnstileToken('task'), /加载失败/); clean();
  mode = 'load-success';
  await getTurnstileToken('task'); clean();
  assert.equal(scriptAttempts, 2);
  console.log(JSON.stringify({ visibleChallenge: 'passed', compactLayout: 'passed', focusReturn: 'passed',
    freshTokens: 'passed', cancellationAndTimeoutCleanup: 'passed', sdkRetry: 'passed', realHumanChallenge: 'not_executed' }));
} finally {
  for (const timer of timers.values()) clearTimeout(timer);
  globalThis.window = original.window;
  globalThis.document = original.document;
  globalThis.HTMLElement = original.HTMLElement;
}
