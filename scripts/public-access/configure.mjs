import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { call, tools } from './managed-hub.mjs';
import { root, runtime, read, save, environment, publicFingerprint } from './operations.mjs';

const manifest = await read('deployment.json');
const listing = await tools();
const named = suffix => {
  const matches = listing.filter(tool => tool.name === suffix || tool.name.endsWith('__' + suffix));
  if (matches.length !== 1) throw new Error(`Managed tool unavailable or ambiguous: ${suffix}`);
  return matches[0].name;
};
async function cloud(options) {
  const response = await call(named('cloudflare-api__execute'), { account_id: manifest.accountId, code: `async()=>cloudflare.request(${JSON.stringify(options)})` });
  if (!response.success) {
    await save('last-cloud-error.json', { method: options.method, path: options.path, errors: response.errors });
    throw new Error(`Cloudflare ${options.method} ${options.path} failed; private diagnostic saved`);
  }
  return response.result;
}
async function vercel(operation, argumentsList) {
  const response = await call(named('vercel__' + operation), { teamId: manifest.vercelProject.teamId, ...argumentsList });
  const result = response.result ?? response;
  return result.deployment ?? result;
}
async function snapshot(name, value) {
  try { await fs.access(path.join(runtime, 'snapshots', name + '.json')); }
  catch { await save('snapshots/' + name + '.json', value); }
}
const account = `/accounts/${manifest.accountId}`;
const zonePath = `/zones/${manifest.zoneId}`;
const zone = await cloud({ method: 'GET', path: zonePath });
if (zone.name !== manifest.domain || zone.account.id !== manifest.accountId || zone.status !== 'active') throw new Error('Bound project Zone is not active');
const project = await vercel('get_project', { idOrName: manifest.vercelProject.id });
if (project.name !== manifest.vercelProject.name || project.accountId !== manifest.vercelProject.teamId) throw new Error('Vercel project binding changed');
if (manifest.accessMode !== 'invited_email_otp') throw new Error('Set accessMode=invited_email_otp before opening public access');
if (!manifest.invitedEmails?.length || manifest.invitedEmails.some(email => !/^[^\s@]+@[^\s@]+$/.test(email))) throw new Error('Explicit invited email list required');
if (!manifest.turnstile?.hostnames?.length || manifest.turnstile.hostnames.some(hostname => !/^[a-z0-9.-]+$/.test(hostname))) throw new Error('Turnstile hostnames are required');
let turnstileSecret;
try { turnstileSecret = await read('turnstile-secret.json'); } catch { turnstileSecret = null; }
if (!turnstileSecret?.secret || !manifest.turnstile?.siteKey) {
  const widgets = await cloud({ method: 'GET', path: account + '/challenges/widgets', query: { direction: 'desc' } });
  const existing = Array.isArray(widgets) ? widgets.find(widget => widget.name === 'Zhanggui public API' &&
    Array.isArray(widget.domains) && manifest.turnstile.hostnames.every(hostname => widget.domains.includes(hostname))) : null;
  if (existing && !manifest.turnstile.siteKey) manifest.turnstile.siteKey = existing.sitekey;
  if (!existing) {
    const created = await cloud({ method: 'POST', path: account + '/challenges/widgets', body: {
      name: 'Zhanggui public API', mode: 'managed', domains: manifest.turnstile.hostnames,
    } });
    if (!created?.sitekey || !created?.secret) throw new Error('Cloudflare Turnstile widget creation did not return a site key and secret');
    manifest.turnstile.siteKey = created.sitekey;
    turnstileSecret = { secret: created.secret };
    await save('turnstile-secret.json', turnstileSecret);
  } else if (!turnstileSecret?.secret) {
    throw new Error('Existing Zhanggui Turnstile widget secret is missing; restore the ignored private secret file');
  }
  await save('deployment.json', manifest);
}
if (!manifest.turnstile.siteKey || !/^[A-Za-z0-9_-]{10,}$/.test(manifest.turnstile.siteKey)) throw new Error('Turnstile public site key is invalid');
if (!turnstileSecret?.secret || typeof turnstileSecret.secret !== 'string') throw new Error('Turnstile secret is missing');
await snapshot('project', project);
await snapshot('zone', zone);
await snapshot('dns', await cloud({ method: 'GET', path: zonePath + '/dns_records', query: { per_page: 100 } }));
await snapshot('dnssec', await cloud({ method: 'GET', path: zonePath + '/dnssec' }));
await snapshot('zone-tls', await cloud({ method: 'GET', path: zonePath + '/settings/ssl' }));
await snapshot('zone-min-tls', await cloud({ method: 'GET', path: zonePath + '/settings/min_tls_version' }));
await snapshot('access-apps', await cloud({ method: 'GET', path: account + '/access/apps' }));
await snapshot('worker-routes', await cloud({ method: 'GET', path: zonePath + '/workers/routes' }));
await snapshot('vercel-firewall', await vercel('get_firewall_config', { projectId: project.id, configVersion: 'active' }));
manifest.ready = false;
manifest.infrastructureConfigured = false;
manifest.updatedAt = new Date().toISOString();
await save('deployment.json', manifest);
await save('binding.json', { projectRoot: root, ecs: manifest.ecs, zoneId: zone.id, projectId: project.id });
const values = await environment();
await snapshot('connection', { ...manifest.ecs, serverAddress: values.SERVER_SSH_HOST });
const originalEnv = path.join(runtime, 'snapshots', 'local.env');
try { await fs.access(originalEnv); } catch { await fs.copyFile(path.join(root, '.env'), originalEnv); }
const organization = await cloud({ method: 'GET', path: account + '/access/organizations' });
const providers = await cloud({ method: 'GET', path: account + '/access/identity_providers' });
const otp = providers.find(provider => provider.type === 'onetimepin');
if (!otp) throw new Error('Existing account email OTP provider unavailable; no identity organization recreated');
const tls = await cloud({ method: 'GET', path: zonePath + '/settings/ssl' });
const minimumTls = await cloud({ method: 'GET', path: zonePath + '/settings/min_tls_version' });
if (tls.value !== 'strict') throw new Error('Zone origin TLS is not strict; no automatic compatibility change');
if (!['1.2', '1.3'].includes(minimumTls.value)) throw new Error('Zone minimum TLS is below the approved baseline');
const tokenName = 'Zhanggui gateway origin';
let serviceToken;
try { serviceToken = await read('service-token.json'); } catch (error) { if (error.code !== 'ENOENT') throw error; }
const tokens = await cloud({ method: 'GET', path: account + '/access/service_tokens' });
if (!serviceToken) {
  if (tokens.some(token => token.name === tokenName)) throw new Error('Project service token exists but local secret is missing; restore private backup');
  serviceToken = await cloud({ method: 'POST', path: account + '/access/service_tokens', body: { name: tokenName, duration: '8760h' } });
  await save('service-token.json', serviceToken);
}
if (!tokens.some(token => token.id === serviceToken.id) && tokens.some(token => token.name === tokenName)) throw new Error('Service token binding conflict');
const applications = await cloud({ method: 'GET', path: account + '/access/apps' });
async function application(body) {
  const existing = applications.find(item => item.domain === body.domain);
  if (existing && existing.name !== body.name) throw new Error(`Another application owns ${body.domain}`);
  return cloud({ method: existing ? 'PUT' : 'POST', path: account + '/access/apps' + (existing ? '/' + existing.id : ''), body });
}
const website = await application({ name: 'Zhanggui invited website', type: 'self_hosted', domain: manifest.publicHost,
  destinations: [{ type: 'public', uri: manifest.publicHost, overrides: [
    { behavior: 'public', path_pattern: '/.well-known/acme-challenge/*' }, { behavior: 'public', path_pattern: '/.well-known/vercel/*' },
    { behavior: 'public', path_pattern: '/backend/api/v1/catalog/requirements/draft' },
  ] }], session_duration: '24h', allowed_idps: [otp.id], auto_redirect_to_identity: true,
  policies: [{ name: 'Explicit invited emails', decision: 'allow', session_duration: '24h', include: manifest.invitedEmails.map(email => ({ email: { email } })) }],
});
await save('website-app.json', website);
const origin = await application({ name: 'Zhanggui private origin', type: 'self_hosted', domain: manifest.originHost,
  app_launcher_visible: false, service_auth_401_redirect: true,
  policies: [{ name: 'Only Zhanggui gateway', decision: 'non_identity', include: [{ service_token: { token_id: serviceToken.id } }] }],
});
await save('origin-app.json', origin);
const tunnelName = 'zhanggui-local-backend';
const tunnels = await cloud({ method: 'GET', path: account + '/cfd_tunnel', query: { is_deleted: false } });
let tunnel = tunnels.find(item => item.name === tunnelName && !item.deleted_at);
if (!tunnel) tunnel = await cloud({ method: 'POST', path: account + '/cfd_tunnel', body: { name: tunnelName, config_src: 'cloudflare' } });
await save('tunnel.json', tunnel);
await cloud({ method: 'PUT', path: `${account}/cfd_tunnel/${tunnel.id}/configurations`, body: { config: { ingress: [
  { hostname: manifest.originHost, path: '^/(api/v1/|media/(kb/figures/[a-f0-9]{64}|catalog/skus/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/cover)$)' + (manifest.mcpHost ? '|^/mcp$' : ''), service: 'http://127.0.0.1:19590',
    originRequest: { access: { required: true, teamName: organization.auth_domain.split('.')[0], audTag: [origin.aud] } } },
  { service: 'http_status:404' },
] } } });
const connectorToken = await cloud({ method: 'GET', path: `${account}/cfd_tunnel/${tunnel.id}/token` });
await fs.writeFile(path.join(runtime, 'tunnel-token.txt'), connectorToken, { mode: 0o600 });
let secrets;
try { secrets = await read('secrets.json'); } catch (error) {
  if (error.code !== 'ENOENT') throw error;
  secrets = { vercelOriginKey: randomBytes(32).toString('hex'), gatewaySecret: randomBytes(32).toString('hex') };
  await save('secrets.json', secrets);
}
await save('origin.json', { ACCESS_TEAM_DOMAIN: `https://${organization.auth_domain}`, ACCESS_AUDIENCE: website.aud,
  backendOrigin: `http://127.0.0.1:${values.API_PORT || 8000}`, originPort: 19590, gatewaySecret: secrets.gatewaySecret });
await fs.writeFile(path.join(runtime, 'runtime.env'), `ZHANGGUI_GATEWAY_SECRET=${secrets.gatewaySecret}\n`, { mode: 0o600 });
const modules = await Promise.all(['worker.mjs', 'routes.mjs', 'access.mjs', 'entry.mjs', 'mcp-gateway.mjs'].map(async name => ({ name, content: await fs.readFile(path.join(root, 'scripts/public-access', name), 'utf8') })));
if (!manifest.rateLimit) {
  manifest.rateLimit = { apiNamespace: String(BigInt('0x' + randomBytes(6).toString('hex')) + 1n),
    runNamespace: String(BigInt('0x' + randomBytes(6).toString('hex')) + 1n), requestsPerMinute: 120, tasksPerMinute: 10 };
  await save('deployment.json', manifest);
}
const metadata = { main_module: 'worker.mjs', compatibility_date: '2026-12-04', observability: { enabled: false }, bindings: [
  { name: 'ORIGIN_CLIENT_ID', type: 'secret_text', text: serviceToken.client_id },
  { name: 'ORIGIN_CLIENT_SECRET', type: 'secret_text', text: serviceToken.client_secret },
  { name: 'VERCEL_ORIGIN_KEY', type: 'secret_text', text: secrets.vercelOriginKey },
  { name: 'TURNSTILE_SECRET', type: 'secret_text', text: turnstileSecret.secret },
  { name: 'API_RATE_LIMITER', type: 'ratelimit', namespace_id: manifest.rateLimit.apiNamespace, simple: { limit: manifest.rateLimit.requestsPerMinute, period: 60 } },
  { name: 'RUN_RATE_LIMITER', type: 'ratelimit', namespace_id: manifest.rateLimit.runNamespace, simple: { limit: manifest.rateLimit.tasksPerMinute, period: 60 } },
  ...Object.entries({ PUBLIC_HOST: manifest.publicHost, API_ORIGIN: `https://${manifest.originHost}`,
    ...(manifest.mcpHost ? { MCP_HOST: manifest.mcpHost } : {}),
    VERCEL_ORIGIN: manifest.vercelProject.vercelOrigin, ACCESS_TEAM_DOMAIN: `https://${organization.auth_domain}`, ACCESS_AUDIENCE: website.aud,
    TURNSTILE_SITE_KEY: manifest.turnstile.siteKey, TURNSTILE_HOSTNAMES: manifest.turnstile.hostnames.join(',') })
    .map(([name, text]) => ({ name, type: 'plain_text', text })),
] };
const uploaded = await call(named('cloudflare-api__execute'), { account_id: manifest.accountId,
  code: `async()=>{const form=new FormData();form.append('metadata',new Blob([${JSON.stringify(JSON.stringify(metadata))}],{type:'application/json'}));for(const module of ${JSON.stringify(modules)})form.append(module.name,new Blob([module.content],{type:'application/javascript+module'}),module.name);return cloudflare.request({method:'PUT',path:'${account}/workers/scripts/${manifest.workerName}',body:form});}` });
if (!uploaded.success) throw new Error('Worker upload failed');
await cloud({ method: 'POST', path: `${account}/workers/scripts/${manifest.workerName}/subdomain`, body: { enabled: false, previews_enabled: false } });
const guardName = 'Zhanggui trusted gateway only';
const activeResponse = await vercel('get_firewall_config', { projectId: project.id, configVersion: 'active' });
const firewall = activeResponse.active ?? activeResponse;
const existingGuard = firewall.rules?.find(rule => rule.name === guardName);
if (existingGuard) {
  if (!existingGuard.active || !JSON.stringify(existingGuard).includes(secrets.vercelOriginKey)) throw new Error('Existing Vercel guard requires reconciliation');
} else {
  const validationPath = '^/\\.well-known/(acme-challenge|vercel)/[a-zA-Z0-9._-]+$';
  const groups = [];
  for (const header of [{ type: 'header', key: 'x-zhanggui-origin-key', op: 'nex' }, { type: 'header', key: 'x-zhanggui-origin-key', op: 'neq', value: secrets.vercelOriginKey }]) {
    groups.push({ conditions: [header, { type: 'path', op: 're', value: validationPath, neg: true }] });
    groups.push({ conditions: [header, { type: 'method', op: 'ninc', value: ['GET', 'HEAD'] }] });
  }
  await vercel('update_firewall_config', { projectId: project.id, requestBody: { action: 'rules.insert', value: {
    name: guardName, active: true, conditionGroup: groups, action: { mitigate: { action: 'deny' } },
  } } });
}
const effectiveResponse = await vercel('get_firewall_config', { projectId: project.id, configVersion: 'active' });
if (!(effectiveResponse.active?.rules ?? effectiveResponse.rules ?? []).some(rule => rule.name === guardName && rule.active)) throw new Error('Vercel guard is only staged; publish it before opening routes');
await vercel('create_project_env', { idOrName: project.id, upsert: 'true', requestBody: [
  { key: 'VITE_API_BASE_URL', value: '/backend', type: 'plain', target: ['production'] },
] });
const files = [];
async function collect(folder, relative) {
  for (const item of await fs.readdir(folder, { withFileTypes: true })) {
    if (item.isSymbolicLink()) throw new Error('Symlink in frontend source');
    const name = path.posix.join(relative, item.name);
    if (item.isDirectory()) await collect(path.join(folder, item.name), name);
    else files.push({ file: 'frontend/' + name, data: (await fs.readFile(path.join(folder, item.name))).toString('base64'), encoding: 'base64' });
  }
}
await collect(path.join(root, 'frontend/src'), 'src');
await collect(path.join(root, 'frontend/public'), 'public');
for (const name of ['package.json', 'package-lock.json', 'index.html', 'tsconfig.json', 'vite.config.ts', 'vercel.json']) files.push({ file: 'frontend/' + name, data: await fs.readFile(path.join(root, 'frontend', name), 'utf8'), encoding: 'utf-8' });
files.push({ file: 'frontend/.env.production', data: 'VITE_API_BASE_URL=/backend\n', encoding: 'utf-8' });
files.sort((left, right) => left.file.localeCompare(right.file));
const projectSettings = { framework: 'vite', rootDirectory: 'frontend',
  installCommand: 'npm ci', buildCommand: 'npm run build', outputDirectory: 'dist' };
const fingerprint = createHash('sha256').update(JSON.stringify({ files, projectSettings, inheritedNodeVersion: project.nodeVersion })).digest('hex');
let deployment;
try { deployment = await read('pending-vercel.json'); } catch (error) { if (error.code !== 'ENOENT') throw error; }
if (deployment && deployment.sourceFingerprint !== fingerprint) {
  await save(`history/superseded-${deployment.id}.json`, deployment);
  await fs.unlink(path.join(runtime, 'pending-vercel.json'));
  deployment = undefined;
}
if (!deployment) {
  try {
    const completed = await read('completed-vercel.json');
    if (completed.sourceFingerprint === fingerprint && project.latestDeployment?.id === completed.id) deployment = completed;
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
}
if (!deployment) {
  try {
    await read('deployment-intent.json');
    throw new Error('Previous deployment creation outcome is unresolved; reconcile its actual ID and source before retrying');
  } catch (error) { if (error.code !== 'ENOENT') throw error; }
  const intent = { sourceFingerprint: fingerprint, projectId: project.id, requestedAt: new Date().toISOString(), status: 'creating' };
  await save('deployment-intent.json', intent);
  try {
    deployment = await vercel('create_deployment', { requestBody: { name: project.name, project: project.id, target: 'production', files,
      projectSettings, meta: { source: 'zhanggui-current-local-source', sourceFingerprint: fingerprint } } });
    if (!deployment.id) throw new Error('Vercel returned no deployment identifier');
    deployment.sourceFingerprint = fingerprint;
    await save('pending-vercel.json', deployment);
    await fs.unlink(path.join(runtime, 'deployment-intent.json'));
  } catch (error) {
    await save('deployment-intent.json', { ...intent, status: 'unknown' });
    throw error;
  }
}
if (!deployment.id) throw new Error('Vercel returned no deployment identifier');
const deadline = Date.now() + 480000;
while (Date.now() < deadline) {
  const result = await vercel('get_deployment', { idOrUrl: deployment.id });
  const state = result.readyState ?? result.state;
  deployment = { ...result, sourceFingerprint: fingerprint };
  await save('pending-vercel.json', deployment);
  if (state === 'READY') {
    await save('completed-vercel.json', deployment);
    await fs.unlink(path.join(runtime, 'pending-vercel.json'));
    break;
  }
  if (['ERROR', 'CANCELED', 'CANCELLED'].includes(state)) {
    await save(`history/${state.toLowerCase()}-${deployment.id}.json`, deployment);
    await fs.unlink(path.join(runtime, 'pending-vercel.json'));
    throw new Error(`Vercel deployment ${state}; archived, not silently reused`);
  }
  console.log(`Vercel ${deployment.id}: ${state}`);
  await new Promise(resolve => setTimeout(resolve, 5000));
}
if ((deployment.readyState ?? deployment.state) !== 'READY') throw new Error('Vercel still in progress; checkpoint retained');
const records = await cloud({ method: 'GET', path: zonePath + '/dns_records', query: { per_page: 100 } });
const originRecord = records.find(record => record.name === manifest.originHost);
if (originRecord && (originRecord.type !== 'CNAME' || originRecord.content !== `${tunnel.id}.cfargotunnel.com`)) throw new Error('Unexpected record already owns project origin');
if (!originRecord) await cloud({ method: 'POST', path: zonePath + '/dns_records', body: { type: 'CNAME', name: manifest.originHost, content: `${tunnel.id}.cfargotunnel.com`, proxied: true, ttl: 1 } });
const websiteRecord = records.find(record => record.name === manifest.publicHost);
if (!websiteRecord || websiteRecord.type !== 'CNAME') throw new Error('Existing project website CNAME missing');
const routes = await cloud({ method: 'GET', path: zonePath + '/workers/routes' });
const accessCallbackPattern = `${manifest.publicHost}/cdn-cgi/access/*`;
const accessCallbackRoute = routes.find(item => item.pattern === accessCallbackPattern);
if (accessCallbackRoute?.script) throw new Error('Access callback path is owned by a Worker; reconcile it before publishing');
if (!accessCallbackRoute) await cloud({ method: 'POST', path: zonePath + '/workers/routes', body: { pattern: accessCallbackPattern } });
const route = routes.find(item => item.pattern === `${manifest.publicHost}/*`);
if (route && route.script !== manifest.workerName) throw new Error('Another Worker owns the project route');
if (!route) await cloud({ method: 'POST', path: zonePath + '/workers/routes', body: { pattern: `${manifest.publicHost}/*`, script: manifest.workerName } });
if (!websiteRecord.proxied) await cloud({ method: 'PATCH', path: zonePath + '/dns_records/' + websiteRecord.id, body: { proxied: true, ttl: 1 } });
manifest.infrastructureConfigured = true;
manifest.sourceFingerprint = fingerprint;
manifest.stackFingerprint = await publicFingerprint();
manifest.vercelDeploymentId = deployment.id;
manifest.tunnelId = tunnel.id;
manifest.websiteApplicationId = website.id;
manifest.originApplicationId = origin.id;
manifest.zoneStatus = zone.status;
manifest.updatedAt = new Date().toISOString();
await save('deployment.json', manifest);
console.log(JSON.stringify({ infrastructureConfigured: true, ready: false, deploymentId: deployment.id, publicHost: manifest.publicHost,
  note: 'Resources configured; connector and business acceptance are separate, not automatically executed' }));
