export interface Governance {
  document_id: string
  published_revision_id: string | null
  published_source_ids?: string[]
  relations: {id: string; source_doc_id: string; target_doc_id: string; relation_type: string; effective_scope?: string; summary?: string}[]
  figures: {id: string; caption: string; page: number}[]
}

export interface Receipt {
  job_id: string
  filename: string
  status: string
  error_code?: string
  result_doc_id?: string
}

export const receiptLabels: Record<string, string> = {
  accepted: '已受理', queued: '处理中', published: '已发布', deduplicated: '已复用发布版本', failed: '失败',
}

export async function contentFingerprint(blob: Blob) {
  const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}
