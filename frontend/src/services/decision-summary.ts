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

export interface EvidenceCoverageRow {
  fact: string
  references: number[]
  status: 'supported' | 'conflict' | 'missing'
  weight: number
  reason: string
  supporting_evidence?: number[]
  missing_reason?: string | null
  conflict?: boolean
}

export interface NliSentenceVerdict {
  sentence: string
  label: 'entailment' | 'contradiction' | 'neutral'
  score: number
  cited_indices: number[]
  reason: string
}

export interface NliVerificationReport {
  engine: string
  status?: 'not_executed' | 'checked' | 'conflict'
  binding_scope?: 'none' | 'not_applicable' | 'explicit' | 'candidate_pool'
  total_sentences: number
  entailment_count: number
  contradiction_count: number
  neutral_count: number
  entailment_rate: number | null
  contradiction_rate: number | null
  verdicts: NliSentenceVerdict[]
}

export interface EvidenceAssessmentSource {
  number: number
  document_id?: string
  revision_id?: string
  chunk_id?: string
  page?: number | null
}

export interface EvidenceAssessment {
  status: string
  coverage: number | null
  weighted_coverage: number | null
  coverage_matrix: EvidenceCoverageRow[]
  missing: string[]
  conflicts: string[]
  model_code?: string
  sources?: EvidenceAssessmentSource[]
  nli_verification?: NliVerificationReport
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

export function readNliVerification(value: unknown): NliVerificationReport | undefined {
  const item = record(value)
  if (!item || typeof item.engine !== 'string') return
  const skipped = item.status === 'not_executed'
  if (!skipped && !count(item.total_sentences)) return
  const verdicts: NliSentenceVerdict[] = []
  if (!skipped && item.status !== 'conflict' && Array.isArray(item.verdicts)) {
    for (const v of item.verdicts) {
      const r = record(v)
      if (!r || typeof r.sentence !== 'string' || !['entailment', 'contradiction', 'neutral'].includes(String(r.label))) continue
      verdicts.push({
        sentence: r.sentence,
        label: r.label as NliSentenceVerdict['label'],
        score: number(r.score) ? r.score : 0,
        cited_indices: Array.isArray(r.cited_indices) ? r.cited_indices.filter((x): x is number => count(x)) : [],
        reason: typeof r.reason === 'string' ? r.reason : '',
      })
    }
  }
  return {
    engine: item.engine,
    status: skipped ? 'not_executed' : item.status === 'checked' || item.status === 'conflict' ? item.status : undefined,
    binding_scope: item.binding_scope === 'explicit' || item.binding_scope === 'candidate_pool'
      || item.binding_scope === 'none' || item.binding_scope === 'not_applicable' ? item.binding_scope : undefined,
    total_sentences: skipped ? 0 : Number(item.total_sentences),
    entailment_count: count(item.entailment_count) ? item.entailment_count : 0,
    contradiction_count: count(item.contradiction_count) ? item.contradiction_count : 0,
    neutral_count: count(item.neutral_count) ? item.neutral_count : 0,
    entailment_rate: number(item.entailment_rate) ? item.entailment_rate : null,
    contradiction_rate: number(item.contradiction_rate) ? item.contradiction_rate : null,
    verdicts,
  }
}

export function readEvidenceAssessment(value: unknown, fallbackTopLevel?: Record<string, unknown> | null): EvidenceAssessment | undefined {
  const item = record(value) ?? (fallbackTopLevel && Array.isArray(fallbackTopLevel.coverage_matrix) ? {
    status: typeof fallbackTopLevel.evidence_status === 'string' ? fallbackTopLevel.evidence_status : 'partially_supported',
    coverage: null,
    weighted_coverage: null,
    coverage_matrix: fallbackTopLevel.coverage_matrix,
    missing: fallbackTopLevel.missing_facts ?? [],
    conflicts: fallbackTopLevel.evidence_conflicts ?? [],
  } : undefined)
  if (!item || typeof item.status !== 'string' || !item.status.trim() || !Array.isArray(item.coverage_matrix)) return
  const coverage = item.coverage === null || item.coverage === undefined ? null : number(item.coverage) ? item.coverage : undefined
  const weightedCoverage = item.weighted_coverage === null || item.weighted_coverage === undefined ? null : number(item.weighted_coverage) ? item.weighted_coverage : undefined
  if (coverage === undefined || weightedCoverage === undefined || (coverage ?? 0) > 1 || (weightedCoverage ?? 0) > 1) return
  const matrix: EvidenceCoverageRow[] = []
  for (const entry of item.coverage_matrix) {
    const row = record(entry)
    if (!row || typeof row.fact !== 'string' || !Array.isArray(row.references)
      || !row.references.every(ref => count(ref) && ref >= 1)
      || !['supported', 'conflict', 'missing'].includes(String(row.status))
      || !number(row.weight) || typeof row.reason !== 'string') return
    matrix.push({
      fact: row.fact,
      references: row.references as number[],
      status: row.status as EvidenceCoverageRow['status'],
      weight: row.weight,
      reason: row.reason,
      ...(Array.isArray(row.supporting_evidence) ? { supporting_evidence: row.supporting_evidence.filter((x): x is number => count(x)) } : {}),
      ...(typeof row.missing_reason === 'string' || row.missing_reason === null ? { missing_reason: row.missing_reason as string | null } : {}),
      ...(typeof row.conflict === 'boolean' ? { conflict: row.conflict } : {}),
    })
  }
  const missing = Array.isArray(item.missing) && item.missing.every(entry => typeof entry === 'string') ? item.missing as string[] : []
  const conflicts = Array.isArray(item.conflicts) && item.conflicts.every(entry => typeof entry === 'string') ? item.conflicts as string[] : []
  let sources: EvidenceAssessmentSource[] | undefined
  if (Array.isArray(item.sources)) {
    sources = []
    for (const entry of item.sources) {
      const source = record(entry)
      if (!source || !count(source.number) || source.number < 1) continue
      sources.push({
        number: source.number,
        ...(typeof source.document_id === 'string' ? { document_id: source.document_id } : {}),
        ...(typeof source.revision_id === 'string' ? { revision_id: source.revision_id } : {}),
        ...(typeof source.chunk_id === 'string' ? { chunk_id: source.chunk_id } : {}),
        ...(source.page === null || count(source.page) ? { page: source.page as number | null } : {}),
      })
    }
  }
  const nli = readNliVerification(item.nli_verification ?? fallbackTopLevel?.nli_verification)
  return {
    status: item.status,
    coverage,
    weighted_coverage: weightedCoverage,
    coverage_matrix: matrix,
    missing,
    conflicts,
    ...(typeof item.model_code === 'string' ? { model_code: item.model_code } : {}),
    ...(sources ? { sources } : {}),
    ...(nli ? { nli_verification: nli } : {}),
  }
}

export function readEvidenceAssessments(value: unknown): Record<string, EvidenceAssessment> | undefined {
  const item = record(value)
  if (!item) return
  const parsed: Record<string, EvidenceAssessment> = Object.create(null)
  for (const [key, entry] of Object.entries(item)) {
    const assessment = readEvidenceAssessment(entry)
    if (assessment) parsed[key] = assessment
  }
  return Object.keys(parsed).length ? parsed : undefined
}
