export type Mode = 'auto' | 'knowledge' | 'analytics' | 'service'
export type RunStatus = 'queued' | 'running' | 'waiting_input' | 'completed' | 'failed' | 'cancelling' | 'cancelled' | 'interrupted'
export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed' | 'cancelled'
export interface Column { key: string; label: string }
export interface Citation { id: string; title: string; section: string; text: string; documentId: string; revisionId?: string; pageStart?: number; pageEnd?: number }
export interface Option { id: string; label: string }
export type OptionTarget = { kind: 'service'; actionId: string; serviceVersion: number } | { kind: 'input'; interactionId: string; interactionVersion: number }
export type Block =
  | { type: 'text'; text: string }
  | { type: 'table'; columns: Column[]; rows: Record<string, string>[]; truncated: boolean; rowCount?: number }
  | { type: 'sql'; sql: string }
  | { type: 'citation'; citation: Citation }
  | { type: 'artifact'; name: string; content: string }
  | { type: 'options'; prompt: string; options: Option[]; target: OptionTarget }
export interface Step { title: string; status: 'pending' | 'running' | 'completed' | 'failed' }
export interface Message { id: string; role: 'user' | 'assistant'; blocks: Block[]; runId?: string }
export interface Run { id: string; sessionId?: string; title: string; mode: Mode | 'document'; status: RunStatus; steps: Step[]; createdAt: string; error?: string; blocks: Block[]; note?: string; source?: 'demo' | 'backend'; backendRunId?: string }
export interface Session { id: string; title: string; messages: Message[]; draft: string; mode: Mode; attachments: { id: string; name: string; size: number }[] }
export interface Revision { id: string; status: DocumentStatus; stage: string; outline?: string[]; error?: string }
export interface KnowledgeDocument { id: string; name: string; size: number; activeRevision?: string; revisions: Revision[] }
export interface ServiceDraft { receiver_name: string; receiver_phone: string; receive_province: string; receive_city: string; receive_district: string; receive_street_address: string; postsale_type: string; postsale_reason: string }
export interface ServiceBusiness { flow: 'modify' | 'logistics' | 'order' | 'cancel' | 'postsale'; version: number; step: 'order' | 'edit' | 'confirm' | 'done'; orderId?: string; draft: ServiceDraft; suspended: boolean }
export interface PendingInput { id: string; version: number; question: string; source: 'knowledge' | 'analytics' | 'auto'; backend?: boolean }
