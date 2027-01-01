export type Mode = 'auto' | 'knowledge' | 'analytics' | 'service'
export type RunStatus = 'queued' | 'running' | 'waiting_input' | 'completed' | 'failed' | 'cancelling' | 'cancelled' | 'interrupted'
export type RunExecutionChannel = 'shared' | 'analytics' | 'general'
export type CancelControlState = 'idle' | 'requesting' | 'accepted' | 'unconfirmed'
export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed' | 'cancelled'
export interface Column { key: string; label: string }
export interface CitationBbox { page: number; bbox: [number, number, number, number]; text?: string; confidence?: number; kind?: string }
export interface Citation { id: string; title: string; section: string; text: string; documentId: string; revisionId?: string; pageStart?: number; pageEnd?: number; sourceNumber?: number; originRunId?: string; rerankRank?: number; rerankScore?: number; retrievalChannel?: 'hybrid' | 'dense' | 'bm25' | 'parent_child'; skuId?: string; hasBbox?: boolean; bboxes?: CitationBbox[] }
export interface CitationReference { number: number; id: string; documentId: string; revisionId?: string; pageStart?: number; pageEnd?: number }
export interface Option { id: string; label: string }
export interface AnalyticsScope {
  domain: 'zg_dw'; factGrain: string; timeBasis: string; whereSql: string | null; joinsSql: string[]; groupBySql: string[]; orderBySql: string[]; limitSql: string | null
  databaseDate: string | null; sessionTimeZone: string | null; systemTimeZone: string | null
}
export interface AnalyticsColumn {
  key: string; label: string; dataType: 'category' | 'integer' | 'decimal' | 'float'; precision: 'not_applicable' | 'exact' | 'approximate'; unit: string | null; metricId: string | null
}
export interface AnalyticsDataset {
  schemaVersion: 'analytics-blocks.v1'; policyVersion: 'analytics-semantics.v1'; columns: AnalyticsColumn[]; rows: Record<string, string | null>[]
  scope: AnalyticsScope; truncated: boolean; returnedRows: number
}
export type OptionTarget = { kind: 'service'; actionId: string; serviceVersion: number } | { kind: 'input'; interactionId: string; interactionVersion: number }
export interface DeliveryMetadata { id?: string; order?: number; deliveryVersion?: number; deliveryState?: 'streaming' | 'completed' }
export interface FigureAsset {
  mediaStatus?: 'loading' | 'ready' | 'fallback'
  figureId: string; documentId: string; page: number; caption: string; url: string
  expiresAt?: string; documentName?: string; revisionId?: string
  citation?: Pick<Citation, 'id' | 'documentId' | 'revisionId' | 'pageStart' | 'pageEnd'>
}
export interface FigureGalleryBlock { type: 'figure_gallery'; figures: FigureAsset[]; status?: 'loading' | 'ready' | 'fallback' | 'empty'; sourcePage?: {documentId: string; page: number} }
export type ResultBlock = Block
export type Block = DeliveryMetadata & (
  | FigureGalleryBlock
  | import('./features/catalog/copilot-contract').CatalogBlock
  | { type: 'text'; text: string; citations?: CitationReference[] }
  | { type: 'table'; columns: Column[]; rows: Record<string, string>[]; truncated: boolean; rowCount?: number; id?: string; dataset?: AnalyticsDataset }
  | { type: 'sql'; sql: string }
  | { type: 'citation'; citation: Citation }
  | { type: 'artifact'; name: string; content: string }
  | { type: 'options'; prompt: string; options: Option[]; target: OptionTarget }
  | { type: 'metric'; schemaVersion: 'analytics-blocks.v1'; tableId: string; columnKey: string; rowIndex: 0; metricId: string }
  | { type: 'chart'; schemaVersion: 'analytics-blocks.v1'; tableId: string; kind: 'bar'; xKey: string; series: { columnKey: string; metricId: string }[] }
  | { type: 'unsupported'; reason: 'unsupported_type' | 'unsupported_version' | 'invalid_block' }
)
export interface Step { id?: string; title: string; status: 'pending' | 'running' | 'completed' | 'failed'; durationMs?: number }
export interface Message { id: string; role: 'user' | 'assistant'; blocks: Block[]; runId?: string }
export interface Run { id: string; sessionId?: string; title: string; mode: Mode | 'document'; status: RunStatus; steps: Step[]; createdAt: string; error?: string; blocks: Block[]; note?: string; source?: 'demo' | 'backend'; backendRunId?: string; lastEventSequence?: number; deliveryAttempt?: number; deliveryVersions?: Record<string, number>; executionChannel?: RunExecutionChannel; queueWaitMs?: number | null; displayFrozen?: boolean; cancelControl?: CancelControlState; contentResetSequence?: number; readDenied?: boolean; decisionSummary?: import('./services/decision-summary').DecisionSummary; evidenceAssessment?: import('./services/decision-summary').EvidenceAssessment; evidenceAssessments?: Record<string, import('./services/decision-summary').EvidenceAssessment> }
export interface Session { id: string; title: string; messages: Message[]; draft: string; mode: Mode; catalogSkuHint?: string; catalogBrandHint?: string; catalogModelHint?: string; attachments: { id: string; name: string; size: number }[] }
export interface Revision { id: string; status: DocumentStatus; stage: string; outline?: string[]; error?: string }
export interface KnowledgeDocument { id: string; name: string; size: number; activeRevision?: string; revisions: Revision[] }
export interface ServiceDraft { receiver_name: string; receiver_phone: string; receive_province: string; receive_city: string; receive_district: string; receive_street_address: string; postsale_type: string; postsale_reason: string }
export interface ServiceBusiness { flow: 'modify' | 'logistics' | 'order' | 'cancel' | 'postsale'; version: number; step: 'order' | 'edit' | 'confirm' | 'done'; orderId?: string; draft: ServiceDraft; suspended: boolean }
export interface PendingInput { id: string; version: number; question: string; source: Mode; backend?: boolean; service?: { sessionId: string; runId: string; version: number; options: Option[] } }
