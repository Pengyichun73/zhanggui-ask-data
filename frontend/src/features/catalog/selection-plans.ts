import { scopedStorageKey } from '../../services/storage-scope'
import { catalogId } from './catalog-query'
import { confirmedRequirements } from './requirement-selection'
import { decisionFacts, type DecisionFact } from './decision-facts'
import type { CatalogDetail, SpecFilter } from './types'
import { requirementVerdict } from './comparison'
import type { SelectionEntry } from './selection-store'

const prefix = 'zhanggui.selection-plan.v1.'
export const planId = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/
export interface PlanCandidate {
  skuId: string; model: string; quantity: number; note: string; version: number; facts: DecisionFact[]
}
export interface PlanRequirement { priority: string; weight?: number; text: string; categoryId: string; condition: SpecFilter | null }

export function selectionConditions(requirements: PlanRequirement[]) {
  return [...new Map(requirements.filter(item => item.priority !== 'review' && item.condition).map(item => {
    const { attribute_id, operator, value, unit } = item.condition!
    return [JSON.stringify([item.categoryId, item.priority, attribute_id, operator, value, unit]), item] as const
  })).values()]
}

export function rankSelection(requirements: PlanRequirement[], details: CatalogDetail[], method: 'equal' | 'weighted' | 'topsis' = 'weighted') {
  const conditions = selectionConditions(requirements)
  if (!conditions.length) return []
  const results = details.filter(detail => conditions.every(item => item.categoryId === detail.category_id)).map(detail => {
    const checks = conditions.map(item => {
      const condition = item.condition!
      const spec = detail.specifications.find(value => value.id === condition.attribute_id)
      return { item, spec, verdict: requirementVerdict(condition, spec) }
    })
    const eligible = checks.every(check => check.item.priority === 'required' ? check.verdict === '满足'
      : check.item.priority === 'excluded' ? check.verdict === '不满足' : true)
    const preferences = checks.filter(check => check.item.priority === 'preferred')
    const matches = preferences.filter(check => check.verdict === '满足').length
    const coverage = checks.filter(check => check.verdict !== '待核对').length / checks.length
    let earned = 0, total = 0
    for (const { item, verdict } of preferences) {
      const weight = method === 'equal' || !Number.isFinite(item.weight) ? 1 : Math.min(5, Math.max(1, item.weight!))
      earned += weight * Number(verdict === '满足')
      total += weight
    }
    const score = total ? earned / total : 0
    return { detail, eligible, matches, checks, coverage, score }
  })
  if (method === 'topsis') {
    const preferred = conditions.filter(item => item.priority === 'preferred' && (Number.isFinite(item.weight) ? item.weight! : 1) > 0)
    const eligibleIndexes = results.map((row, idx) => (row.eligible ? idx : -1)).filter(idx => idx >= 0)
    if (preferred.length && eligibleIndexes.length) {
      const weightedColumns = preferred.map(req => {
        const w = Number.isFinite(req.weight) ? req.weight! : 1
        const values = results.map(row => {
          const hit = row.checks.find(c => c.item.condition?.attribute_id === req.condition?.attribute_id && c.item.text === req.text)
          return hit?.verdict === '满足' ? 1 : 0
        })
        const norm = Math.sqrt(eligibleIndexes.reduce((sum, idx) => sum + values[idx] * values[idx], 0))
        return values.map(v => (norm ? (v / norm) * w : 0))
      })
      const ideal = weightedColumns.map(col => Math.max(...eligibleIndexes.map(idx => col[idx])))
      const anti = weightedColumns.map(col => Math.min(...eligibleIndexes.map(idx => col[idx])))
      results.forEach((row, idx) => {
        if (!row.eligible) {
          row.score = 0
          return
        }
        const best = Math.sqrt(weightedColumns.reduce((sum, col, ci) => sum + (col[idx] - ideal[ci]) ** 2, 0))
        const worst = Math.sqrt(weightedColumns.reduce((sum, col, ci) => sum + (col[idx] - anti[ci]) ** 2, 0))
        row.score = best + worst ? Number((worst / (best + worst)).toFixed(6)) : 0
      })
    }
  }
  return results.sort((left, right) => Number(right.eligible) - Number(left.eligible) || right.score - left.score || right.coverage - left.coverage
    || (left.detail.sku_id < right.detail.sku_id ? -1 : Number(left.detail.sku_id > right.detail.sku_id)))
}
export interface Plan {
  algorithm?: string
  id: string; parent: string | null; date: string; purpose: string; reason: string; chosen: string
  requirements: PlanRequirement[]; candidates: PlanCandidate[]; pending: string[]
}
export function readPlan(id: string): Plan {
  if (!planId.test(id)) throw new Error('方案地址无效。')
  const raw = localStorage.getItem(scopedStorageKey(prefix + id))
  if (!raw) throw new Error('当前浏览器没有这份选型方案。')
  const plan = JSON.parse(raw) as Plan
  if (plan?.id !== id || !(plan.parent === null || planId.test(plan.parent)) || typeof plan.date !== 'string'
    || typeof plan.purpose !== 'string' || typeof plan.reason !== 'string' || !Array.isArray(plan.requirements)
    || !plan.requirements.every(row => row && typeof row.text === 'string' && catalogId.test(row.categoryId) && ['required','excluded','preferred','review'].includes(row.priority)
      && (row.condition === null || (row.condition && catalogId.test(row.condition.attribute_id) && ['eq','gte','lte'].includes(row.condition.operator) && ['boolean','string'].includes(typeof row.condition.value) && (row.condition.unit === null || typeof row.condition.unit === 'string'))))
    || !Array.isArray(plan.pending) || !plan.pending.every(item => typeof item === 'string')
    || !Array.isArray(plan.candidates) || !plan.candidates.length || plan.candidates.length > 50
    || !plan.candidates.every(item => item && catalogId.test(item.skuId) && typeof item.model === 'string' && typeof item.note === 'string'
      && Number.isInteger(item.quantity) && item.quantity > 0 && Number.isInteger(item.version) && Array.isArray(item.facts)
      && item.facts.every(fact => fact && typeof fact.key === 'string' && typeof fact.label === 'string' && typeof fact.summary === 'string' && /^[0-9a-f]{64}$/.test(fact.digest)))
    || !plan.candidates.some(item => item.skuId === plan.chosen)) throw new Error('本机方案记录无法读取。')
  return plan
}
export function listPlans() {
  const plans: Plan[] = []
  let unreadable = 0
  for (const key of Object.keys(localStorage)) {
    if (!key.startsWith(prefix)) continue
    const id = key.slice(prefix.length).split('.account.')[0]
    if (key !== scopedStorageKey(prefix + id)) continue
    try { plans.push(readPlan(id)) } catch { unreadable++ }
  }
  return { plans: plans.sort((a, b) => b.date.localeCompare(a.date)), unreadable }
}
export function savePlan(input: Omit<Plan, 'id' | 'date'>, details: CatalogDetail[] = []) {
  if (input.requirements.some(item => item.priority === 'required' || item.priority === 'excluded')) {
    const chosen = details.find(detail => detail.sku_id === input.chosen)
    if (!chosen || input.requirements.some(item => item.priority !== 'review' && !item.condition)
      || !rankSelection(input.requirements, [chosen])[0]?.eligible) {
      throw new Error('选定商品未满足必需条件、命中排除条件或证据不足，请重新核对。')
    }
  }
  if (!input.purpose.trim() || !input.reason.trim() || !input.candidates.some(item => item.skuId === input.chosen)) throw new Error('请填写用途、选定型号及选择理由。')
  const plan: Plan = { ...input, algorithm: 'weighted-binary-v1', id: crypto.randomUUID(), date: new Date().toISOString() }
  try { localStorage.setItem(scopedStorageKey(prefix + plan.id), JSON.stringify(plan)) }
  catch { throw new Error('浏览器未能保存方案，请检查本机存储空间及权限。') }
  return plan.id
}
export async function candidate(detail: CatalogDetail, entry: Pick<SelectionEntry, 'quantity' | 'note'>): Promise<PlanCandidate> {
  return { skuId: detail.sku_id, model: `${detail.brand} ${detail.model_code}`, quantity: entry.quantity, note: entry.note,
    version: detail.catalog_version, facts: await decisionFacts(detail) }
}
export function planRequirements(details: CatalogDetail[]) {
  const current = confirmedRequirements.value
  if (!current || !details.some(detail => detail.category_id === current.categoryId)) return []
  return current.items.map(item => {
    const condition = item.condition
    const spec = details.filter(detail => detail.category_id === current.categoryId).flatMap(detail => detail.specifications).find(spec => spec.id === condition?.attribute_id)
    const constraint = condition && item.priority !== 'review' ? ` · ${spec?.label ?? condition.attribute_id} ${{eq:'=',gte:'≥',lte:'≤'}[condition.operator]} ${typeof condition.value === 'boolean' ? (condition.value ? '是' : '否') : condition.value}${condition.unit ?? ''}` : ''
    return { priority: item.priority, text: item.quote + constraint, categoryId: current.categoryId, condition: item.condition }
  })
}

export function pendingRequirements(requirements: PlanRequirement[], details: CatalogDetail[]) {
  return requirements.flatMap(item => {
    const condition = item.condition
    if (!condition || item.priority === 'review') return [item.text]
    return details.filter(detail => detail.category_id === item.categoryId && requirementVerdict(condition,
      detail.specifications.find(spec => spec.id === condition.attribute_id)) === '待核对').map(detail => `${detail.model_code} · ${item.text}`)
  })
}
