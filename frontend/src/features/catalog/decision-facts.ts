import { specLabel, type CatalogDetail } from './types'

export interface DecisionFact { key: string; label: string; summary: string; digest: string }

async function digest(value: unknown) {
  const data = new TextEncoder().encode(JSON.stringify(value))
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', data)), byte => byte.toString(16).padStart(2, '0')).join('')
}

export async function decisionFacts(detail: CatalogDetail): Promise<DecisionFact[]> {
  if (!detail.decision_evidence) throw new Error('目录未返回资料版本，请稍后重新读取。')
  const facts: Promise<DecisionFact>[] = []
  function add(key: string, label: string, summary: string, value: unknown) {
    facts.push(digest(value).then(hash => ({ key, label, summary, digest: hash })))
  }
  add('model', '型号资料', `${detail.brand} ${detail.model_code}`, [detail.name, detail.brand, detail.model_code, detail.category_id, detail.category_name, detail.series, detail.variant_label, detail.description])
  add('source', '厂商出处', detail.source_title, [detail.source_title, detail.source_url, detail.source_note])
  for (const link of detail.legacy_links) add(`mapping:${link.source_system}:${link.source_sku_id}`, '历史 SKU 对应', link.source_sku_id, [link.basis, link.demo_mapping])
  for (const spec of detail.specifications) {
    const { display_order, ...fact } = spec
    add(`spec:${spec.id}`, spec.label, specLabel(spec), Object.entries(fact).sort(([a], [b]) => a.localeCompare(b, 'en')))
  }
  for (const doc of detail.decision_evidence) add(`doc:${doc.id}`, doc.title, doc.revision ?? '未关联版本', doc.fingerprint)
  return (await Promise.all(facts)).sort((a, b) => a.key < b.key ? -1 : a.key > b.key ? 1 : 0)
}

export async function detailFingerprint(detail: CatalogDetail) {
  return factsFingerprint(await decisionFacts(detail))
}

export function factIndex(facts: DecisionFact[]) {
  return Object.fromEntries(facts.map(item => [item.key, item.digest])) as Record<string, string>
}

export async function factsFingerprint(facts: DecisionFact[]) {
  return 'd2:' + await digest(facts.map(item => [item.key, item.digest]))
}

export function changedFacts(saved: DecisionFact[], current: DecisionFact[]) {
  const previous = new Map(saved.map(fact => [fact.key, fact]))
  const next = new Map(current.map(fact => [fact.key, fact]))
  return [...new Set([...previous.keys(), ...next.keys()])].flatMap(key => {
    const before = previous.get(key), after = next.get(key)
    return before?.digest === after?.digest ? [] : [{ key, before, after }]
  })
}
