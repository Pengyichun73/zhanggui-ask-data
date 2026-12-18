import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { call, tools, saveJson } from './managed-hub.mjs';

export const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
export const runtime = path.join(root, '.deploy/public-access');
export const read = async name => JSON.parse(await fs.readFile(path.join(runtime, name), 'utf8'));
export const save = (name, value) => saveJson(path.join(runtime, name), value);

export async function environment() {
  const python = path.join(root, 'backend/.venv/Scripts/python.exe');
  const source = 'import json,sys; from dotenv import dotenv_values; print(json.dumps(dotenv_values(sys.argv[1])))';
  return JSON.parse(execFileSync(python, ['-c', source, path.join(root, '.env')], { encoding: 'utf8', windowsHide: true }));
}

export async function fingerprint() {
  const hash = createHash('sha256');
  for (const file of ['origin.mjs', 'routes.mjs', 'access.mjs', 'stream-lease.mjs', 'mcp-origin.mjs', 'mcp-gateway.mjs']) hash.update(await fs.readFile(path.join(root, 'scripts/public-access', file)));
  hash.update(await fs.readFile(path.join(runtime, 'origin.json')));
  return hash.digest('hex');
}

export async function sourceFingerprint() {
  const hash = createHash('sha256');
  async function collect(directory) {
    for (const item of (await fs.readdir(directory, { withFileTypes: true })).sort((left, right) => left.name.localeCompare(right.name))) {
      if (['__pycache__', '.venv', '.pytest_cache'].includes(item.name) || item.name.endsWith('.egg-info')) continue;
      const target = path.join(directory, item.name);
      if (item.isSymbolicLink()) throw new Error('Unexpected source symlink');
      if (item.isDirectory()) await collect(target);
      else if (!item.name.endsWith('.pyc')) hash.update(path.relative(root, target).replaceAll('\\', '/')).update(await fs.readFile(target));
    }
  }
  for (const directory of ['backend/src', 'backend/resources', 'backend/migrations', 'deploy/ssh']) await collect(path.join(root, directory));
  for (const file of ['backend/pyproject.toml', 'backend/Dockerfile', 'backend/Dockerfile.application-update', 'backend/Dockerfile.catalog-update', 'backend/Dockerfile.mcp', 'docker-compose.local.yml', 'docker-compose.public.yml', 'docker-compose.mcp.yml']) hash.update(file).update(await fs.readFile(path.join(root, file)));
  return hash.digest('hex');
}

export async function publicFingerprint() {
  const hash = createHash('sha256').update(await sourceFingerprint());
  async function collect(directory) {
    for (const item of (await fs.readdir(directory, { withFileTypes: true })).sort((left, right) => left.name.localeCompare(right.name))) {
      const target = path.join(directory, item.name);
      if (item.isSymbolicLink()) throw new Error('Unexpected public source symlink');
      if (item.isDirectory()) await collect(target);
      else hash.update(path.relative(root, target).replaceAll('\\', '/')).update(await fs.readFile(target));
    }
  }
  for (const directory of ['frontend/src', 'frontend/public', 'scripts/public-access']) await collect(path.join(root, directory));
  for (const file of ['frontend/package.json', 'frontend/package-lock.json', 'frontend/index.html', 'frontend/tsconfig.json', 'frontend/vite.config.ts', 'frontend/vercel.json',
    'scripts/Zhanggui-Cloud.ps1', 'scripts/Resolve-EcsConnection.ps1', 'scripts/Start-PublicAccess.ps1', 'scripts/Stop-PublicAccess.ps1', 'scripts/Configure-PublicAccess.ps1', 'scripts/Confirm-PublicAccess.ps1', 'scripts/Start-Mcp.ps1', 'scripts/Stop-Mcp.ps1']) hash.update(file).update(await fs.readFile(path.join(root, file)));
  return hash.digest('hex');
}

async function aliyun(command) {
  const listing = await tools();
  const candidates = listing.filter(tool => /(^|__)AlibabaCloud___CallCLI$/.test(tool.name));
  if (candidates.length !== 1) throw new Error('Alibaba Cloud managed CLI unavailable or ambiguous');
  return call(candidates[0].name, { command });
}

export async function resolveConnection(startIfStopped = false) {
  const manifest = await read('deployment.json');
  const { region, instanceId } = manifest.ecs;
  if (!/^cn-[a-z0-9-]+$/.test(region) || !/^i-[a-z0-9]+$/.test(instanceId)) throw new Error('Invalid project ECS binding');
  const bound = await read('binding.json');
  if (bound.projectRoot !== root || bound.ecs.instanceId !== instanceId || bound.ecs.region !== region) throw new Error('Project ECS binding changed; explicit reconciliation required');
  const deadline = Date.now() + 300000;
  let requested = false;
  while (Date.now() < deadline) {
    const response = await aliyun(`aliyun ecs DescribeInstances --RegionId ${region} --InstanceIds '["${instanceId}"]' --region ${region}`);
    const instances = response.Instances?.Instance;
    if (!Array.isArray(instances) || instances.length !== 1 || instances[0].InstanceId !== instanceId || instances[0].RegionId !== region) throw new Error('ECS response does not match project binding');
    const instance = instances[0];
    if (instance.OperationLocks?.LockReason?.length) throw new Error('ECS has operation locks');
    if (instance.Status === 'Stopped') {
      if (!startIfStopped) throw new Error('ECS stopped; only an explicit project start may start it');
      if (!requested) { await aliyun(`aliyun ecs StartInstance --InstanceId ${instanceId} --region ${region}`); requested = true; }
    } else if (instance.Status === 'Running') {
      const addresses = instance.PublicIpAddress?.IpAddress;
      if (Array.isArray(addresses) && addresses.length === 1) {
        const address = addresses[0];
        const octets = address.split('.').map(Number);
        if (!/^\d+\.\d+\.\d+\.\d+$/.test(address) || octets.some(value => value > 255)
          || [0, 10, 127].includes(octets[0]) || octets[0] >= 224 || (octets[0] === 169 && octets[1] === 254)
          || (octets[0] === 172 && octets[1] >= 16 && octets[1] <= 31) || (octets[0] === 192 && octets[1] === 168)
          || (octets[0] === 100 && octets[1] >= 64 && octets[1] <= 127)) throw new Error('ECS has no acceptable public IPv4');
        const values = await environment();
        const alias = `zhanggui-${instanceId}`;
        const knownHosts = path.resolve(root, values.SERVER_SSH_KNOWN_HOSTS_FILE);
        const original = await read('snapshots/connection.json');
        if (original.instanceId !== instanceId || original.region !== region) throw new Error('Trusted key snapshot does not match ECS');
        const contents = await fs.readFile(knownHosts, 'utf8');
        if (!contents.split(/\r?\n/).some(line => line.split(/\s+/)[0]?.split(',').includes(alias))) {
          const host = String(values.SERVER_SSH_PORT || '22') === '22' ? original.serverAddress : `[${original.serverAddress}]:${values.SERVER_SSH_PORT}`;
          const matches = execFileSync('ssh-keygen', ['-F', host, '-f', knownHosts], { encoding: 'utf8', windowsHide: true })
            .split(/\r?\n/).filter(line => line && !line.startsWith('#')).map(line => line.split(/\s+/));
          if (!matches.length) throw new Error('Original trusted SSH host key is missing; do not scan and trust a replacement');
          await fs.writeFile(knownHosts, contents.trimEnd() + '\n' + matches.map(fields => `${alias} ${fields[1]} ${fields[2]}`).join('\n') + '\n', { mode: 0o600 });
        }
        const target = path.join(root, '.env');
        let text = await fs.readFile(target, 'utf8');
        for (const [key, value] of Object.entries({ SERVER_SSH_HOST: address, SERVER_SSH_HOST_KEY_ALIAS: alias })) {
          const expression = new RegExp(`^${key}=.*$`, 'm');
          text = expression.test(text) ? text.replace(expression, `${key}=${value}`) : text.trimEnd() + `\n${key}=${value}\n`;
        }
        const temporary = target + '.public-access.tmp';
        await fs.writeFile(temporary, text, { mode: 0o600 });
        await fs.rename(temporary, target);
        const connection = { instanceId, region, serverAddress: address, hostKeyAlias: alias, resolvedAt: new Date().toISOString(), startRequested: requested };
        await save('connection.json', connection);
        return connection;
      }
    } else if (instance.Status !== 'Starting') throw new Error(`Unexpected ECS state: ${instance.Status}`);
    await new Promise(resolve => setTimeout(resolve, 5000));
  }
  throw new Error('ECS readiness timed out; no cached IP used');
}

async function middleware(action) {
  const manifest = await read('deployment.json');
  const services = ['mysql', 'etcd', 'minio', 'milvus', 'elasticsearch'];
  const instance = manifest.ecs.instanceId;
  const inspect = execFileSync('workbench', ['exec', '--instance-id', instance, '--timeout', '20', '--output', 'json', '--command',
    "docker ps --filter label=com.docker.compose.project=zhanggui --format '{{.Label \"com.docker.compose.service\"}}'"], { encoding: 'utf8', windowsHide: true, timeout: 30000 });
  const inventory = JSON.parse(inspect);
  if (inventory.exit_code || inventory.timed_out) throw new Error('Cannot identify project cloud containers');
  const running = inventory.stdout.trim().split(/\r?\n/).filter(service => services.includes(service));
  const attemptIndex = process.argv.indexOf('--attempt');
  const attempt = attemptIndex < 0 ? undefined : process.argv[attemptIndex + 1];
  if (action === 'rollback') {
    const before = await read('middleware-before-start.json');
    if (!attempt || before.attempt !== attempt) return { action, changed: false };
    const added = running.filter(service => !before.running.includes(service));
    if (!added.length) return { action, changed: false };
    const shell = `docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml stop ${added.join(' ')}`;
    const response = JSON.parse(execFileSync('workbench', ['exec', '--instance-id', instance, '--command', shell, '--timeout', '120', '--output', 'json'], { encoding: 'utf8', windowsHide: true, timeout: 135000 }));
    if (response.exit_code || response.timed_out) throw new Error('New middleware cleanup failed');
    return { action, stopped: added };
  }
  if (action === 'start') await save('middleware-before-start.json', { attempt, running, at: new Date().toISOString() });
  const argumentsList = action === 'start' ? 'up -d --no-build --pull never' : 'stop';
  const shell = `docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml ${argumentsList} ${services.join(' ')}`;
  const response = JSON.parse(execFileSync('workbench', ['exec', '--instance-id', instance, '--command', shell, '--timeout', '120', '--output', 'json'], { encoding: 'utf8', windowsHide: true, timeout: 135000 }));
  if (response.exit_code || response.timed_out) throw new Error('Project middleware operation failed');
  return { action, previouslyRunning: running };
}

async function connectionsReady() {
  const source = `import asyncio,json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from zhanggui.core.config import Settings
async def main():
    settings=Settings()
    assert settings.environment=='production' and settings.trusted_gateway_secret and not settings.knowledge_ingest_enabled
    for dsn in [settings.database_dsn,settings.analytics_meta_dsn,settings.analytics_dw_dsn,settings.customer_dsn]:
        if not dsn: raise RuntimeError('Database configuration missing')
        engine=create_async_engine(dsn,poolclass=NullPool)
        try:
            async with engine.connect() as connection: await connection.execute(text('SELECT 1'))
        finally: await engine.dispose()
    import httpx
    async with httpx.AsyncClient(timeout=10) as client:
        response=await client.get(settings.elasticsearch_url+'/_cluster/health',params={'wait_for_status':'yellow','timeout':'5s'})
        response.raise_for_status()
        health=response.json()
        if health.get('timed_out') or health.get('status') not in {'green','yellow'}: raise RuntimeError('Elasticsearch not ready')
        from urllib.parse import quote
        response=await client.get(settings.elasticsearch_url+'/'+quote(settings.elasticsearch_value_index,safe='')+'/_count')
        response.raise_for_status()
    from pymilvus import MilvusClient
    client=MilvusClient(uri=settings.milvus_uri,timeout=5)
    try:
        collections=set(client.list_collections())
        required={settings.milvus_column_collection,settings.milvus_metric_collection,settings.knowledge_ingest_collection}
        if not required.issubset(collections): raise RuntimeError('Required vector collection missing')
        for name in sorted(required):
            if str(client.get_load_state(collection_name=name)['state'])!='Loaded': client.load_collection(collection_name=name,timeout=5)
            if str(client.get_load_state(collection_name=name)['state'])!='Loaded': raise RuntimeError('Vector collection not loaded')
    finally: client.close()
    print(json.dumps({'database_connections':4,'elasticsearch':True,'milvus':True}))
asyncio.run(asyncio.wait_for(main(),timeout=25))`;
  const deadline = Date.now() + 120000;
  while (Date.now() < deadline) {
    try {
      return JSON.parse(execFileSync('docker', ['compose', '--project-name', 'zhanggui-offline', '--env-file', path.join(root, '.env'), '--env-file', path.join(runtime, 'runtime.env'),
        '-f', path.join(root, 'docker-compose.local.yml'), '-f', path.join(root, 'docker-compose.public.yml'), 'exec', '-T', 'api', 'python', '-c', source], { encoding: 'utf8', windowsHide: true, timeout: 30000, stdio: ['ignore', 'pipe', 'pipe'] }));
    } catch { await new Promise(resolve => setTimeout(resolve, 3000)); }
  }
  throw new Error('Private database, Elasticsearch or Milvus connection did not become ready');
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const action = process.argv[2];
  let result;
  if (action === 'resolve') result = await resolveConnection(process.argv.includes('--start-if-stopped'));
  else if (action === 'middleware-start') result = await middleware('start');
  else if (action === 'middleware-stop') result = await middleware('stop');
  else if (action === 'middleware-rollback') result = await middleware('rollback');
  else if (action === 'connections-ready') result = await connectionsReady();
  else if (action === 'fingerprint') result = { origin: await fingerprint(), backend: await sourceFingerprint(), public: await publicFingerprint() };
  else throw new Error('Unknown project operation');
  console.log(JSON.stringify(result));
}
