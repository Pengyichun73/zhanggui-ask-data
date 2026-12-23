import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export async function hub(method, params) {
  let address = process.env.MAGPIE_HUB_URL?.trim();
  if (!address) {
    try {
      const configuration = await fs.readFile(path.join(os.homedir(), '.codex/config.toml'), 'utf8');
      const section = configuration.match(/^\[mcp_servers\.magpie\]\s*\r?\n([\s\S]*?)(?=^\[|$(?![\s\S]))/m);
      address = section?.[1].match(/^url\s*=\s*["']([^"']+)["']/m)?.[1];
    } catch { address = undefined; }
  }
  if (!address) throw new Error('Current Magpie Hub is not configured');
  const url = new URL(address);
  if (!['http:', 'https:'].includes(url.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname)) throw new Error('Hub must be loopback');
  const id = crypto.randomUUID();
  const response = await fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' },
    body: JSON.stringify({ jsonrpc: '2.0', id, method, params }), signal: AbortSignal.timeout(120000),
  });
  if (!response.ok) throw new Error(`Managed Hub HTTP ${response.status}`);
  const text = await response.text();
  const envelope = text.trim().startsWith('{') ? JSON.parse(text) : text.split('\n').filter(line => line.startsWith('data:'))
    .map(line => JSON.parse(line.slice(5).trim())).find(item => item.id === id);
  if (!envelope || envelope.error) throw new Error('Invalid managed RPC result');
  return envelope.result;
}

export async function tools() { return (await hub('tools/list', {})).tools; }

export async function call(name, args) {
  let lastError;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      let result = await hub('tools/call', { name, arguments: args });
      for (let depth = 0; depth < 6; depth++) {
        if (result?.isError || result?.error) {
          const detail = Array.isArray(result?.content) ? result.content.map(item => item.text ?? '').join(' ').slice(0, 200) : '';
          throw new Error(`Managed operation failed: ${name}${detail ? ` (${detail})` : ''}`);
        }
        if (result?.structuredContent) { result = result.structuredContent; continue; }
        if (Array.isArray(result?.content)) {
          result = JSON.parse(result.content.filter(item => item.type === 'text').map(item => item.text).join('\n'));
          continue;
        }
        if (typeof result?.code === 'number' && result.code !== 0) throw new Error(`Provider rejected: ${name}`);
        return result;
      }
      throw new Error('Unexpected managed response nesting');
    } catch (error) {
      lastError = error;
      if (attempt < 2) await new Promise(resolve => setTimeout(resolve, 1500 * (attempt + 1)));
    }
  }
  throw lastError;
}

export async function saveJson(target, value) {
  const temporary = `${target}.${crypto.randomUUID()}.tmp`;
  await fs.mkdir(path.dirname(target), { recursive: true });
  try { await fs.writeFile(temporary, JSON.stringify(value, null, 2), { mode: 0o600 }); await fs.rename(temporary, target); }
  finally { await fs.rm(temporary, { force: true }); }
}
