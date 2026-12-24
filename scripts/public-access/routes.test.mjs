import assert from 'node:assert/strict';
import test from 'node:test';
import { businessHeaders, classifyRequest } from './routes.mjs';

test('avatar multipart budget reserves bounded overhead without changing other uploads', () => {
  const avatar = classifyRequest('POST', '/backend/api/v1/auth/avatar', true);
  assert.equal(avatar.maximumRequestBytes, 2 * 1024 * 1024 + 64 * 1024);
  const image = classifyRequest('POST', '/backend/api/v1/catalog/admin/skus/demo/images', true);
  assert.equal(image.maximumRequestBytes, 2 * 1024 * 1024);
  assert.equal(classifyRequest('GET', '/backend/api/v1/auth/avatar', true), null);
  assert.ok(classifyRequest('PATCH', '/backend/api/v1/auth/profile', true));
  assert.ok(classifyRequest('GET', `/backend/api/v1/auth/avatars/${'a'.repeat(32)}`, true));
});

test('MCP management exposes only the implemented methods and paths', () => {
  for (const path of ['status', 'tools', 'keys']) {
    assert.equal(classifyRequest('GET', `/backend/api/v1/mcp/${path}`, true)?.upstreamPath, `/api/v1/mcp/${path}`);
  }
  assert.ok(classifyRequest('POST', '/backend/api/v1/mcp/keys', true));
  assert.ok(classifyRequest('POST', '/backend/api/v1/mcp/call', true));
  assert.ok(classifyRequest('POST', `/backend/api/v1/mcp/keys/${'a'.repeat(32)}/revoke`, true));
  for (const [method, path] of [
    ['POST', '/mcp'], ['POST', '/backend/mcp'], ['GET', '/backend/api/v1/mcp/call'],
    ['POST', '/backend/api/v1/mcp/start'], ['DELETE', `/backend/api/v1/mcp/keys/${'a'.repeat(32)}`],
    ['POST', '/backend/api/v1/mcp/keys/other/revoke'], ['GET', '/backend/api/v1/mcp/keys/../status'],
    ['GET', '/backend/api/v1/mcp/%73tatus'],
  ]) {
    assert.equal(classifyRequest(method, path, true), null);
  }
});

test('MCP management intent survives forwarding without trusting client identity', () => {
  const forwarded = businessHeaders(new Headers({
    'x-mcp-intent': 'mcp-keys.v1', origin: 'https://ask.example',
    'x-zhanggui-gateway-key': 'forged', 'x-zhanggui-subject': 'forged',
    'cf-access-client-secret': 'forged',
  }));
  assert.equal(forwarded.get('x-mcp-intent'), 'mcp-keys.v1');
  assert.equal(forwarded.get('origin'), 'https://ask.example');
  for (const name of ['x-zhanggui-gateway-key', 'x-zhanggui-subject', 'cf-access-client-secret']) {
    assert.equal(forwarded.has(name), false);
  }
});

test('personal key is forwarded exclusively to the fixed console endpoint', () => {
  const headers = new Headers({ 'x-mcp-key': 'synthetic-key' });
  assert.equal(businessHeaders(headers, '/api/v1/mcp/call').get('x-mcp-key'), 'synthetic-key');
  for (const path of [undefined, '/api/v1/catalog/skus', '/media/catalog/skus/example/cover', '/']) {
    assert.equal(businessHeaders(headers, path).has('x-mcp-key'), false);
  }
});
