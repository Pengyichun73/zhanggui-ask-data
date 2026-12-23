import readline from 'node:readline';

const apiToken = process.env.VERCEL_TOKEN;
const teamId = process.env.VERCEL_TEAM_ID;
const apiBase = 'https://api.vercel.com';
const allowedProjects = new Set([
  'prj_AhQnhHUeDHHgvxuvkM8AkzKPMT8h',
  'prj_ICqeNRzQPieywui5qjFpdCycItEk'
]);

function reply(id, result) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', id, result })}\n`);
}

function error(id, code, message) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', id, error: { code, message } })}\n`);
}

function requireAuth() {
  if (!apiToken) throw new Error('VERCEL_TOKEN is not available to the MCP process');
  if (!teamId) throw new Error('VERCEL_TEAM_ID is not available to the MCP process');
}

function requireProject(projectId) {
  if (!allowedProjects.has(projectId)) throw new Error('Project is outside the deployment cleaner allowlist');
}

async function vercel(path, options = {}) {
  requireAuth();
  const response = await fetch(`${apiBase}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${apiToken}`,
      'Content-Type': 'application/json',
      ...(options.headers ?? {})
    }
  });
  const body = await response.text();
  let parsed;
  try { parsed = body ? JSON.parse(body) : {}; } catch { parsed = { raw: body.slice(0, 500) }; }
  if (!response.ok) throw new Error(`Vercel API ${response.status}: ${parsed.error?.message ?? 'request failed'}`);
  return parsed;
}

function textResult(value) {
  return { content: [{ type: 'text', text: JSON.stringify(value, null, 2) }] };
}

async function listDeployments(args) {
  const projectId = args.projectId;
  requireProject(projectId);
  const cutoff = new Date(args.before ?? '2026-12-19T00:00:00+08:00').getTime();
  if (!Number.isFinite(cutoff)) throw new Error('before must be an ISO date');
  const deployments = [];
  let until = cutoff;
  for (let page = 0; page < 100; page += 1) {
    const query = new URLSearchParams({ teamId, projectId, until: String(until), limit: '100' });
    const result = await vercel(`/v7/deployments?${query}`);
    const pageDeployments = result.deployments;
    if (!Array.isArray(pageDeployments)) throw new Error('Vercel returned an unexpected deployments response');
    deployments.push(...pageDeployments.filter(deployment => deployment.created <= cutoff));
    const next = result.pagination?.next;
    if (pageDeployments.length < 100 || !next) return deployments;
    until = next;
  }
  throw new Error('Deployment pagination limit exceeded');
}

async function deleteDeployment(args) {
  const deploymentId = args.deploymentId;
  if (!/^dpl_[A-Za-z0-9]+$/.test(deploymentId ?? '')) throw new Error('Invalid deployment ID');
  if (args.confirm !== true) throw new Error('Deletion requires confirm=true');
  const deployment = await vercel(`/v13/deployments/${encodeURIComponent(deploymentId)}?teamId=${encodeURIComponent(teamId)}`);
  requireProject(deployment.projectId);
  const aliasResult = await vercel(`/v2/deployments/${encodeURIComponent(deploymentId)}/aliases?teamId=${encodeURIComponent(teamId)}`);
  if (!Array.isArray(aliasResult.aliases)) throw new Error('Could not verify deployment aliases; refusing deletion');
  if (aliasResult.aliases.length > 0) throw new Error('Refusing to delete a deployment with aliases');
  await vercel(`/v13/deployments/${encodeURIComponent(deploymentId)}?teamId=${encodeURIComponent(teamId)}`, { method: 'DELETE' });
  return { deleted: true, deploymentId };
}

async function handle(request) {
  if (request.method === 'initialize') {
    return { protocolVersion: request.params?.protocolVersion ?? '2024-11-05', capabilities: { tools: {} }, serverInfo: { name: 'vercel-deployment-cleaner', version: '1.0.0' } };
  }
  if (request.method === 'notifications/initialized') return null;
  if (request.method === 'tools/list') {
    return { tools: [
      { name: 'list_old_deployments', description: 'List deployments before a cutoff for an allowlisted project.', inputSchema: { type: 'object', properties: { projectId: { type: 'string' }, before: { type: 'string', format: 'date-time' } }, required: ['projectId'] } },
      { name: 'delete_deployment', description: 'Delete one allowlisted Vercel deployment. Requires confirm=true.', inputSchema: { type: 'object', properties: { deploymentId: { type: 'string' }, confirm: { type: 'boolean' } }, required: ['deploymentId', 'confirm'] } }
    ] };
  }
  if (request.method === 'tools/call') {
    const name = request.params?.name;
    const args = request.params?.arguments ?? {};
    if (name === 'list_old_deployments') return textResult(await listDeployments(args));
    if (name === 'delete_deployment') return textResult(await deleteDeployment(args));
    throw new Error(`Unknown tool: ${name}`);
  }
  return {};
}

const input = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
input.on('line', async line => {
  if (!line.trim()) return;
  let request;
  try { request = JSON.parse(line); } catch { return; }
  if (request.id === undefined) return;
  try { reply(request.id, await handle(request)); }
  catch (err) { error(request.id, -32000, err instanceof Error ? err.message : 'MCP request failed'); }
});
