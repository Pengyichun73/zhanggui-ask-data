import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from '../frontend/node_modules/vite/dist/node/index.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const entry = path.join(root, 'frontend/src/selection-readiness-contract.ts');
const result = await build({ configFile: false, logLevel: 'error',
  plugins: [{ name: 'selection-readiness', resolveId(source) { if (source === entry) return entry; },
    load(source) { if (source === entry) return [
      './features/catalog/decision-facts', './features/catalog/selection-plans',
      './features/catalog/comparison', './services/decision-summary', './services/storage-scope',
    ].map(source => `export * from ${JSON.stringify(source)};`).join('\n'); },
  }],
  build: { write: false, minify: false, lib: { entry, formats: ['es'], fileName: 'selection-readiness' } },
});
const code = (Array.isArray(result) ? result[0] : result).output.find(item => item.type === 'chunk' && item.isEntry).code;
const api = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const originalStorage = globalThis.localStorage;
const values = {};
globalThis.localStorage = new Proxy(values, { get(target, key) {
  if (key === 'getItem') return name => target[name] ?? null;
  if (key === 'setItem') return (name, value) => { target[name] = value; };
  return target[key];
} });
const detail = {
  sku_id: 'synthetic-router', name: '合成路由器', brand: '合成品牌', model_code: 'R1',
  category_id: 'router', category_name: '路由器', catalog_version: 1, series: null, variant_label: null,
  description: '合成选型验收', source_title: '合成规格', source_url: null, source_note: '', legacy_links: [],
  image_path: null, images: [], decision_evidence: [{ id: 'manual', title: '合成资料', revision: 'v1', fingerprint: 'v1' }],
  specifications: [{ id: 'mimo', category_id: 'router', key: 'mu_mimo', label: 'MU-MIMO', value_type: 'boolean',
    canonical_unit: null, comparable: true, filterable: true, display_order: 1, quality: 'unknown', value: null,
    source_title: '合成规格', source_excerpt: '尚未核对', source_document_sha256: 'a'.repeat(64) }],
};
try {
  const facts = await api.decisionFacts(detail);
  const fingerprint = await api.detailFingerprint(detail);
  const imageOnly = { ...detail, catalog_version: 2, image_path: '/synthetic-image', images: [{ id: 'new' }] };
  assert.equal(await api.detailFingerprint(imageOnly), fingerprint);
  assert.deepEqual(api.changedFacts(facts, await api.decisionFacts(imageOnly)), []);
  const updated = structuredClone(detail);
  Object.assign(updated.specifications[0], { quality: 'known', evidence_origin: 'published_document', evidence_status: 'verified' }); updated.specifications[0].value = true;
  const changes = api.changedFacts(facts, await api.decisionFacts(updated));
  assert.deepEqual(changes.map(item => item.key), ['spec:mimo']);
  const sourceChanged = structuredClone(detail);
  sourceChanged.specifications[0].source_document_sha256 = 'b'.repeat(64);
  assert.notEqual(await api.detailFingerprint(sourceChanged), fingerprint);
  const condition = { attribute_id: 'mimo', operator: 'eq', value: true, unit: null };
  assert.equal(api.requirementVerdict(condition, detail.specifications[0]), '待核对');
  assert.equal(api.requirementVerdict(condition, updated.specifications[0]), '满足');
  const input = { parent: null, purpose: '合成选型', reason: '先核对未知规格', chosen: detail.sku_id,
    requirements: [{ categoryId: 'router', priority: 'preferred', text: '优先支持 MU-MIMO', condition }],
    candidates: [await api.candidate(detail, { quantity: 2, note: '合成备注' })], pending: ['MU-MIMO 待核对'] };
  const first = api.savePlan(input);
  const known = { ...updated, sku_id: 'verified' };
  const ranking = api.rankSelection([...input.requirements, ...input.requirements], [detail, known]);
  assert.deepEqual(ranking.map(row => [row.detail.sku_id, row.matches]), [['verified', 1], [detail.sku_id, 0]]);
  assert.deepEqual(api.rankSelection(input.requirements, [known, { ...known, sku_id: 'first' }])
    .map(row => row.detail.sku_id), ['first', 'verified']);
  const withoutExcerpt = { ...known.specifications[0], source_excerpt: null };
  assert.equal(api.requirementVerdict(condition, withoutExcerpt), '待核对');
  const required = [{ ...input.requirements[0], priority: 'required' }];
  assert.deepEqual(api.rankSelection(required, [detail, known]).map(row => row.eligible), [true, false]);
  assert.equal(api.rankSelection(required, [detail]).some(row => row.eligible), false);
  const excluded = [{ ...required[0], priority: 'excluded' }];
  const allowed = structuredClone(known);
  allowed.specifications[0].value = false;
  assert.deepEqual(api.rankSelection(excluded, [detail, known, allowed]).map(row => row.eligible), [true, false, false]);
  assert.throws(() => api.savePlan({ ...input, requirements: required }, [detail]), /证据不足/);
  assert.throws(() => api.savePlan({ ...input, requirements: excluded }, [detail]), /证据不足/);
  const preferences = [5, 3, 3].map((weight, index) => ({ ...input.requirements[0], weight,
    condition: { ...condition, attribute_id: `feature-${index}` } }));
  const options = [[true, false, false], [false, true, true]].map((flags, index) => ({ ...known,
    sku_id: `option-${index}`, specifications: flags.map((value, position) => ({ ...known.specifications[0],
      id: `feature-${position}`, value })) }));
  for (const [method, winner, score] of [['equal', 1, 2/3], ['weighted', 1, 6/11], ['topsis', 0, 5/(5+Math.sqrt(18))]]) {
    const ranked = api.rankSelection(preferences, options, method);
    assert.equal(ranked[0].detail.sku_id, `option-${winner}`);
    assert.ok(Math.abs(ranked[0].score - score) < 1e-10);
    assert.deepEqual(api.rankSelection(preferences, [...options].reverse(), method), ranked);
  }
  const weightedPlan = api.savePlan({ ...input, requirements: preferences });
  assert.deepEqual(api.readPlan(weightedPlan).requirements, preferences);
  assert.equal(api.readPlan(weightedPlan).algorithm, 'weighted-binary-v1');
  assert.deepEqual(api.readPlan(first).candidates, input.candidates);
  const second = api.savePlan({ ...input, parent: first, reason: '核对后另存版本' });
  assert.notEqual(first, second);
  assert.equal(api.readPlan(second).parent, first);
  assert.equal(api.readPlan(first).reason, input.reason);
  values['zhanggui.selection-plan.v1.invalid'] = 'invalid';
  assert.equal(api.listPlans().plans.length, 3);
  assert.equal(api.listPlans().unreadable, 1);
  api.setStorageAccount('customer-a');
  const scoped = api.savePlan(input);
  assert.deepEqual(api.listPlans().plans.map(plan => plan.id), [scoped]);
  api.setStorageAccount('customer-b');
  assert.deepEqual(api.listPlans(), { plans: [], unreadable: 0 });
  assert.throws(() => api.readPlan(scoped), /没有这份选型方案/);
  api.setStorageAccount('customer-a');
  assert.equal(api.readPlan(scoped).id, scoped);
  api.setStorageAccount('');
  assert.equal(api.listPlans().unreadable, 1);
  assert.deepEqual(api.pendingRequirements(input.requirements, [detail]), ['R1 · 优先支持 MU-MIMO']);
  assert.deepEqual(api.pendingRequirements(input.requirements, [updated]), []);
  const summary = { schema_version: 'decision-summary.v1', route: 'knowledge', state: 'needs_review',
    goals: ['资料查证'], rules: ['按当前发布资料核对'], evidence_scope: '合成证据范围', evidence_count: 1,
    sources: [{ title: '合成资料', page_start: 1, page_end: 2 }],
    fallback: { used: true, reasons: ['首段超时，提供原文摘录'] }, limitations: [], metrics: null };
  const decodedSummary = api.readDecisionSummary(summary);
  assert.equal(decodedSummary.schema_version, summary.schema_version);
  assert.equal(decodedSummary.route, summary.route);
  assert.equal(decodedSummary.state, summary.state);
  assert.deepEqual(decodedSummary.goals, summary.goals);
  assert.deepEqual(decodedSummary.rules, summary.rules);
  assert.equal(decodedSummary.evidence_scope, summary.evidence_scope);
  assert.equal(decodedSummary.evidence_count, summary.evidence_count);
  assert.deepEqual(decodedSummary.sources, summary.sources);
  assert.deepEqual(decodedSummary.fallback, summary.fallback);
  assert.deepEqual(decodedSummary.limitations, summary.limitations);
  assert.deepEqual(decodedSummary.metrics, summary.metrics);
  assert.equal(decodedSummary.answer_kind, 'unrecorded');
  assert.equal(decodedSummary.processing_path, 'unrecorded');
  assert.equal(api.readDecisionSummary({ ...summary, evidence_count: 0 }), undefined);
  assert.equal(api.readDecisionSummary({ ...summary, metrics: { execution_ms: NaN } }), undefined);
  console.log(JSON.stringify({ selectionPersistence: 'passed', independentRevision: 'passed', coverOnlyChangeIgnored: 'passed',
    sourceChangeDetected: 'passed', unknownNotFalse: 'passed', decisionDecoder: 'passed', realStorageOrNetwork: false }));
} finally {
  if (originalStorage === undefined) delete globalThis.localStorage;
  else globalThis.localStorage = originalStorage;
}
