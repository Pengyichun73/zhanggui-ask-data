import type { KnowledgeStatus } from './knowledge'

export interface Governance {
  document_id: string
  published_revision_id: string | null
  published_source_ids?: string[]
  relations: {id: string; source_doc_id: string; target_doc_id: string; relation_type: string; effective_scope?: string; summary?: string}[]
  figures: {id: string; caption: string; page: number}[]
}

export interface Receipt {
  job_id: string
  filename?: string
  status: string
  error_code?: string
  result_doc_id?: string
}

export interface RecoveryRevision {
  revision_id: string
    status: KnowledgeStatus
  attempts: number
  page_count: number
  chunk_count: number
  embedded_chunks: number
  indexed_chunks: number
  updated_at: string | null
  error_code: string | null
  error_message: string | null
  lease_expired: boolean
}

export interface RecoveryItem {
  document_id: string
  title: string
  latest: RecoveryRevision | null
  published: RecoveryRevision | null
}

export interface RecoveryInventory {
  items: RecoveryItem[]
  total: number
  offset: number
  limit: number
}

export interface RecoveryPreview extends RecoveryItem {
  eligible: boolean
  blockers: string[]
  cache_status: 'ready' | 'unavailable' | 'not_inspected'
  snapshot_hash: string
  expires_at: number
  source_count: number
  scope: string
}

export interface RecoveryApproval {
  document_id: string
  snapshot_hash: string
  expires_at: number
  idempotency_key: string
}

export interface RecoveryReceipt {
  idempotency_key: string
  status: 'approved' | 'indexed_pending_publication' | 'published'
  document_id: string
  revision_id: string
  snapshot_hash: string
  approved_at: string
  execute_before: string
  preview_expires_at?: number
  indexed_chunks?: number
  message: string
}

export const receiptLabels: Record<string, string> = {
  accepted: '已受理', queued: '处理中', published: '已发布', deduplicated: '已复用发布版本', failed: '失败',
}

export async function contentFingerprint(blob: Blob) {
  const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}
