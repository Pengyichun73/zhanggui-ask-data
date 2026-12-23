export interface DecisionMetrics {
  execution_ms: number
  knowledge_ttft_ms: number | null
  model_calls: number
  usage_reported_calls: number
  usage_complete: boolean
  input_tokens: number | null
  output_tokens: number | null
  total_tokens: number | null
  monetary_cost: null
}
export interface DecisionSummary {
  schema_version: 'decision-summary.v1'
  route: 'catalog' | 'knowledge' | 'analytics' | 'service' | 'auto' | 'unknown'
  state: 'needs_input' | 'needs_review' | 'returned'
  goals: string[]
  answer_kind: 'model' | 'extractive_fallback' | 'mixed' | 'unrecorded'
  processing_path: 'model' | 'deterministic' | 'extractive' | 'mixed' | 'unrecorded'
  outcomes?: { goal: string; status: 'succeeded' | 'awaiting_input' | 'not_found' | 'insufficient_evidence' | 'unavailable' | 'failed'; evidence_count: number; processing_path?: 'model' | 'deterministic' | 'extractive' | 'mixed' }[]
  rules: string[]
  evidence_scope: string
  evidence_count: number
  sources: { title: string; page_start: number | null; page_end: number | null }[]
  fallback: { used: boolean; reasons: string[] }
  limitations: string[]
  metrics: DecisionMetrics | null
}

function record(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : undefined
}
function labels(value: unknown, maximum: number): value is string[] {
  return Array.isArray(value) && value.length <= maximum && value.every(item => typeof item === 'string' && item.length <= 512)
}
function number(value: unknown): value is number { return typeof value === 'number' && Number.isFinite(value) && value >= 0 }
function count(value: unknown): value is number { return number(value) && Number.isSafeInteger(value) }

export function readDecisionSummary(value: unknown): DecisionSummary | undefined {
  const item = record(value)
  const answerKind = item?.answer_kind ?? 'unrecorded'
  const processingPath = item?.processing_path ?? 'unrecorded'
  if (!item || item.schema_version !== 'decision-summary.v1'
    || !['catalog', 'knowledge', 'analytics', 'service', 'auto', 'unknown'].includes(String(item.route))
    || !['needs_input', 'needs_review', 'returned'].includes(String(item.state))
    || !['model', 'extractive_fallback', 'mixed', 'unrecorded'].includes(String(answerKind))
    || !['model', 'deterministic', 'extractive', 'mixed', 'unrecorded'].includes(String(processingPath))
    || !labels(item.goals, 4) || !labels(item.rules, 4) || !labels(item.limitations, 16)
    || typeof item.evidence_scope !== 'string' || item.evidence_scope.length > 512 || !count(item.evidence_count)
    || !Array.isArray(item.sources) || item.sources.length > 8 || item.evidence_count < item.sources.length) return
  const fallback = record(item.fallback)
  if (!fallback || typeof fallback.used !== 'boolean' || !labels(fallback.reasons, 3)) return
  let outcomes: DecisionSummary['outcomes']
  if (item.outcomes !== undefined) {
    if (!Array.isArray(item.outcomes) || item.outcomes.length > 4) return
    outcomes = []
    for (const value of item.outcomes) {
      const outcome = record(value)
      if (!outcome || typeof outcome.goal !== 'string' || outcome.goal.length > 128
        || !['succeeded', 'awaiting_input', 'not_found', 'insufficient_evidence', 'unavailable', 'failed'].includes(String(outcome.status))
        || (outcome.processing_path !== undefined && !['model', 'deterministic', 'extractive', 'mixed'].includes(String(outcome.processing_path)))
        || !count(outcome.evidence_count)) return
      outcomes.push({ goal: outcome.goal, status: outcome.status as NonNullable<DecisionSummary['outcomes']>[number]['status'], evidence_count: outcome.evidence_count,
        ...(outcome.processing_path ? { processing_path: outcome.processing_path as NonNullable<DecisionSummary['outcomes']>[number]['processing_path'] } : {}) })
    }
  }
  const sources: DecisionSummary['sources'] = []
  for (const value of item.sources) {
    const source = record(value)
    if (!source || typeof source.title !== 'string' || source.title.length > 512) return
    if (source.page_start !== null || source.page_end !== null) {
      if (!count(source.page_start) || !count(source.page_end) || source.page_start < 1 || source.page_end < source.page_start) return
    }
    sources.push({ title: source.title, page_start: source.page_start as number | null, page_end: source.page_end as number | null })
  }
  let metrics: DecisionMetrics | null = null
  if (item.metrics !== null) {
    const data = record(item.metrics)
    if (!data || !number(data.execution_ms) || !(data.knowledge_ttft_ms === null || number(data.knowledge_ttft_ms))
      || !count(data.model_calls) || !count(data.usage_reported_calls) || data.usage_reported_calls > data.model_calls
      || typeof data.usage_complete !== 'boolean' || data.usage_complete !== (data.model_calls === data.usage_reported_calls)
      || !['input_tokens', 'output_tokens', 'total_tokens'].every(key => data[key] === null || count(data[key]))
      || data.monetary_cost !== null) return
    metrics = data as unknown as DecisionMetrics
  }
  return { schema_version: 'decision-summary.v1', route: item.route as DecisionSummary['route'],
    state: item.state as DecisionSummary['state'], goals: item.goals, answer_kind: answerKind as DecisionSummary['answer_kind'],
    processing_path: processingPath as DecisionSummary['processing_path'], outcomes, rules: item.rules,
    evidence_scope: item.evidence_scope, evidence_count: item.evidence_count, sources,
    fallback: { used: fallback.used, reasons: fallback.reasons }, limitations: item.limitations, metrics }
}
