import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';

const root = fileURLToPath(new URL('../', import.meta.url));
const allowedExtensions = new Set(['.py', '.ts', '.vue', '.css', '.sql', '.json', '.mjs', '.yml', '.yaml', '.txt']);
const requiredRuntimeGates = ['migration_and_seed_import', 'm1_m4_runtime_acceptance', 'browser_and_csv_acceptance',
  'public_identity_and_release_readback', 'ga04_user_publication_authorization'];

function within(relative) {
  if (typeof relative !== 'string' || path.isAbsolute(relative)) throw new Error('Release artifact path must be workspace-relative');
  const absolute = path.resolve(root, relative);
  const actual = path.relative(root, absolute);
  if (actual.startsWith('..') || path.isAbsolute(actual) || actual.split(path.sep).some(part => part.startsWith('.') || part === 'node_modules' || part === '__pycache__')) {
    throw new Error('Private or external paths cannot enter the release inventory');
  }
  return absolute;
}

async function inspect() {
  const manifest = JSON.parse(await fs.readFile(path.join(root, 'deploy/catalog-ga.json'), 'utf8'));
  if (manifest.schemaVersion !== 'catalog-ga.v1' || !Array.isArray(manifest.gates) || typeof manifest.ready !== 'boolean') {
    throw new Error('Catalog release manifest is invalid');
  }
  for (const id of requiredRuntimeGates) {
    const gates = manifest.gates.filter(gate => gate.id === id);
    const expected = manifest.ready ? 'passed' : 'pending';
    if (gates.length !== 1 || gates[0].status !== expected || (manifest.ready && !gates[0].evidence)) {
      throw new Error('Runtime or publication gates do not match the ready flag');
    }
  }
  const paths = new Set(manifest.sourceFiles);
  async function collect(relative) {
    for (const entry of await fs.readdir(within(relative), { withFileTypes: true })) {
      if (entry.isSymbolicLink()) throw new Error('Symlinks are not supported in release inventory');
      if (entry.name.startsWith('.') || entry.name === '__pycache__') continue;
      const child = `${relative}/${entry.name}`;
      if (entry.isDirectory()) await collect(child);
      else if (allowedExtensions.has(path.extname(entry.name))) paths.add(child);
    }
  }
  for (const directory of manifest.sourceRoots) await collect(directory);
  const digest = createHash('sha256');
  for (const relative of [...paths].sort()) {
    const absolute = within(relative);
    if ((await fs.lstat(absolute)).isSymbolicLink()) throw new Error('Symlinks are not supported in release inventory');
    const content = await fs.readFile(absolute);
    if (content.length > 4 * 1024 * 1024) throw new Error('Source artifact exceeds inventory size budget');
    digest.update(relative + '\0');
    digest.update(createHash('sha256').update(content).digest('hex') + '\n');
  }
  for (const gate of manifest.gates.filter(gate => gate.evidence)) await fs.access(within(gate.evidence));
  return { schemaVersion: manifest.schemaVersion, status: manifest.status, sourceFingerprint: digest.digest('hex'),
    inventoriedFiles: paths.size, ready: manifest.ready,
    decision: manifest.ready ? 'READY_FOR_PUBLICATION' : 'NOT_READY_FOR_PUBLICATION',
    completedStaticGates: manifest.gates.filter(gate => gate.status === 'completed_static_only').map(gate => gate.id),
    runtimeGates: requiredRuntimeGates, scope: 'Readonly source inventory; no services, tests, credentials, data changes or deployment' };
}

try {
  if (process.argv.slice(2).some(argument => argument !== '--require-ready')) throw new Error('Only --require-ready is supported');
  const report = await inspect();
  console.log(JSON.stringify(report, null, 2));
  if (process.argv.includes('--require-ready') && !report.ready) process.exitCode = 2;
} catch (error) {
  console.error(JSON.stringify({ code: 'CATALOG_RELEASE_INVENTORY_INVALID', message: error.message }));
  process.exitCode = 1;
}
