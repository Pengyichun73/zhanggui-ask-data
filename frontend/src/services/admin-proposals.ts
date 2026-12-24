import { ref, shallowRef } from 'vue'
import { PlatformApi, PlatformApiError } from './api'
import { resolveBaseUrl } from './analytics'

export const proposalApi = new PlatformApi(resolveBaseUrl())

export type VariantLabelChange = {
  sku_id: string
  model_code: string
  before: string | null
  after: string
  expected_version: number
}

export type DocumentBindingChange = {
  document_id: string
  document_title: string
  revision_id: string
  sku_id: string | null
  model_code: string | null
  brand: string | null
  product_name: string | null
  confidence: 'high' | 'medium' | 'low' | 'none'
  evidence_excerpt: string
  reason: string
  already_linked: boolean
  expected_version: number | null
}

export type ProposalResult = {
  changed: { sku_id: string; catalog_version: number }[]
  projection_status: 'not_required'
  bound_count?: number | null
  skipped_count?: number | null
}

type ProposalBase = {
  id: string
  status: 'pending' | 'confirmed' | 'rejected' | 'expired' | 'conflicted'
  version: number
  target_count: number
  preview_hash: string
  created_at: string
  expires_at: string
  resolved_at: string | null
  result: ProposalResult | null
}

export type VariantLabelProposal = ProposalBase & {
  command_type: 'catalog.variant_label.set'
  changes: VariantLabelChange[]
}

export type DocumentBindingProposal = ProposalBase & {
  command_type: 'catalog.document_link.bind'
  changes: DocumentBindingChange[]
}

export type Proposal = VariantLabelProposal | DocumentBindingProposal

export type ProposalAccess = {
  enabled: boolean
  can_propose: boolean
  can_confirm: boolean
  can_confirm_document_bind: boolean
  command_types: ('catalog.variant_label.set' | 'catalog.document_link.bind')[]
  max_targets: number
  ttl_seconds: number
  document_bind_ttl_seconds: number
}

export type UnboundDocumentItem = {
  document_id: string
  title: string
  published_revision_id: string
  chunk_count: number
  updated_at: string
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('提案响应结构不可确认，请取回原请求状态。')
  return value as Record<string, unknown>
}

export function readProposal(value: unknown): Proposal {
  const row = object(value)
  const cmdType = row.command_type
  if (typeof row.id !== 'string' || !/^[a-f0-9]{32}$/.test(row.id)
    || (cmdType !== 'catalog.variant_label.set' && cmdType !== 'catalog.document_link.bind')
    || !['pending', 'confirmed', 'rejected', 'expired', 'conflicted'].includes(String(row.status))
    || !Number.isSafeInteger(row.version) || Number(row.version) < 1 || !Number.isSafeInteger(row.target_count)
    || typeof row.preview_hash !== 'string' || !/^[a-f0-9]{64}$/.test(row.preview_hash)
    || !Array.isArray(row.changes) || row.changes.length !== row.target_count || row.changes.length < 1 || row.changes.length > 50
    || !['created_at', 'expires_at'].every(key => typeof row[key] === 'string' && Number.isFinite(Date.parse(row[key] as string)))
    || !(row.resolved_at === null || typeof row.resolved_at === 'string' && Number.isFinite(Date.parse(row.resolved_at)))) {
    throw new Error('提案状态不可确认，请取回原请求。')
  }

  const settled = ['confirmed', 'rejected', 'conflicted'].includes(String(row.status))
  if (settled !== (row.result !== null) || (row.status === 'pending') !== (row.resolved_at === null)) {
    throw new Error('提案终态与回执不一致，请取回原请求。')
  }

  if (cmdType === 'catalog.variant_label.set') {
    const changes = row.changes.map(item => {
      const change = object(item)
      if (typeof change.sku_id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(change.sku_id)
        || typeof change.model_code !== 'string' || !(change.before === null || typeof change.before === 'string')
        || typeof change.after !== 'string' || !change.after.trim() || change.after.length > 128
        || !Number.isSafeInteger(change.expected_version) || Number(change.expected_version) < 1) {
        throw new Error('提案差异不可确认。')
      }
      return change as VariantLabelChange
    })
    if (new Set(changes.map(change => change.sku_id)).size !== changes.length) throw new Error('提案存在重复目标。')
    if (row.result !== null) {
      const result = object(row.result)
      if (result.projection_status !== 'not_required' || !Array.isArray(result.changed) || result.changed.length > changes.length || result.changed.some(item => {
        const change = object(item)
        const target = changes.find(target => target.sku_id === change.sku_id)
        return !target || target.before === target.after || !Number.isSafeInteger(change.catalog_version) || Number(change.catalog_version) !== target.expected_version + 1
      })) throw new Error('提案执行回执不可确认。')
      const changedIds = result.changed.map(item => object(item).sku_id)
      if (new Set(changedIds).size !== changedIds.length || (row.status !== 'confirmed' && changedIds.length > 0)
        || row.status === 'confirmed' && changedIds.length !== changes.filter(change => change.before !== change.after).length) {
        throw new Error('提案变更数量不可确认。')
      }
    }
    return { ...row, command_type: 'catalog.variant_label.set', changes } as VariantLabelProposal
  }

  const changes = row.changes.map(item => {
    const change = object(item)
    if (typeof change.document_id !== 'string' || !/^[a-f0-9]{64}$/.test(change.document_id)
      || typeof change.document_title !== 'string'
      || typeof change.revision_id !== 'string' || !/^[a-f0-9]{64}$/.test(change.revision_id)
      || !(change.sku_id === null || typeof change.sku_id === 'string')
      || !['high', 'medium', 'low', 'none'].includes(String(change.confidence))
      || typeof change.evidence_excerpt !== 'string'
      || typeof change.reason !== 'string'
      || typeof change.already_linked !== 'boolean') {
      throw new Error('文档绑定提案差异不可确认。')
    }
    return change as DocumentBindingChange
  })
  return { ...row, command_type: 'catalog.document_link.bind', changes } as DocumentBindingProposal
}

export async function readProposalAccess(signal: AbortSignal): Promise<ProposalAccess> {
  const value = object(await proposalApi.getProposalAccess(signal))
  if (!['enabled', 'can_propose', 'can_confirm'].every(key => typeof value[key] === 'boolean')
    || value.max_targets !== 50 || value.ttl_seconds !== 300 || !Array.isArray(value.command_types)
    || value.command_types.some(item => item !== 'catalog.variant_label.set' && item !== 'catalog.document_link.bind')
    || !value.enabled && (value.can_propose || value.can_confirm)) {
    throw new Error('提案权限不可确认。')
  }
  return {
    enabled: Boolean(value.enabled),
    can_propose: Boolean(value.can_propose),
    can_confirm: Boolean(value.can_confirm),
    can_confirm_document_bind: Boolean(value.can_confirm_document_bind),
    command_types: value.command_types as ProposalAccess['command_types'],
    max_targets: 50,
    ttl_seconds: 300,
    document_bind_ttl_seconds: Number(value.document_bind_ttl_seconds ?? 1800),
  }
}

export async function readUnboundDocuments(signal?: AbortSignal): Promise<UnboundDocumentItem[]> {
  const value = object(await proposalApi.getUnboundProposalDocuments(signal))
  if (!Array.isArray(value.items)) throw new Error('未绑定文档列表不可确认。')
  return value.items as UnboundDocumentItem[]
}

export async function recoverProposal(reference: string, byKey: boolean): Promise<Proposal | null> {
  const value = await proposalApi.getAdminProposal(reference, byKey)
  if (!byKey) return readProposal(value)
  const receipt = object(value)
  if (receipt.found === false && receipt.proposal === null) return null
  if (receipt.found !== true) throw new Error('提案回执不可确认。')
  return readProposal(receipt.proposal)
}

type Resolution = { idempotency_key: string; expected_version: number; preview_hash: string; reviewed: true }
type Pending = { createKey?: string; proposalId?: string; action?: 'confirm' | 'reject'; resolution?: Resolution }
const storageKey = 'zhanggui.admin-proposal.pending.v1'
export const pendingProposal = shallowRef<Pending | null>(null)
export const proposalWriting = ref(false)
let original: (() => Promise<unknown>) | undefined
let loaded = false

export function loadPendingProposal() {
  if (loaded) return
  loaded = true
  try {
    const value = object(JSON.parse(sessionStorage.getItem(storageKey) ?? 'null'))
    if (typeof value.createKey === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value.createKey)) pendingProposal.value = { createKey: value.createKey }
    else if (typeof value.proposalId === 'string' && /^[a-f0-9]{32}$/.test(value.proposalId) && ['confirm', 'reject'].includes(String(value.action))) {
      const input = object(value.resolution)
      if (typeof input.idempotency_key !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(input.idempotency_key)
        || !Number.isSafeInteger(input.expected_version) || Number(input.expected_version) < 1 || input.reviewed !== true
        || typeof input.preview_hash !== 'string' || !/^[a-f0-9]{64}$/.test(input.preview_hash)) return
      const action = value.action as 'confirm' | 'reject'
      const id = value.proposalId
      const resolution = { idempotency_key: input.idempotency_key, expected_version: Number(input.expected_version), preview_hash: input.preview_hash, reviewed: true } as const
      pendingProposal.value = { proposalId: id, action, resolution }
      original = () => proposalApi.resolveAdminProposal(id, action, resolution)
    }
  } catch {}
}

function savePending(value: Pending | null) {
  pendingProposal.value = value
  try { if (value) sessionStorage.setItem(storageKey, JSON.stringify(value)); else sessionStorage.removeItem(storageKey) } catch {}
}

export async function retryProposal() {
  if (proposalWriting.value || !original) throw new Error('没有可重试的原始请求，请取回提案状态。')
  proposalWriting.value = true
  try {
    const value = readProposal(await original())
    original = undefined
    savePending(null)
    return value
  } catch (error) {
    if (error instanceof PlatformApiError && [400, 404, 409, 422, 429, 502, 503].includes(error.status)) {
      original = undefined
      savePending(null)
    }
    throw error
  } finally { proposalWriting.value = false }
}

export function createProposal(ids: string[], label: string) {
  if (pendingProposal.value || proposalWriting.value) throw new Error('请先核对原请求状态。')
  const input = { sku_ids: [...ids], variant_label: label, command_type: 'catalog.variant_label.set', idempotency_key: crypto.randomUUID() }
  savePending({ createKey: input.idempotency_key })
  original = () => proposalApi.createAdminProposal(input)
  return retryProposal()
}

export function createDocumentBindingProposal(documentIds: string[]) {
  if (pendingProposal.value || proposalWriting.value) throw new Error('请先核对原请求状态。')
  const input = { document_ids: [...documentIds], command_type: 'catalog.document_link.bind', idempotency_key: crypto.randomUUID() }
  savePending({ createKey: input.idempotency_key })
  original = () => proposalApi.createAdminProposal(input)
  return retryProposal()
}

export function resolveProposal(proposal: Proposal, action: 'confirm' | 'reject') {
  if (pendingProposal.value || proposalWriting.value) throw new Error('请先核对原请求状态。')
  const input: Resolution = { idempotency_key: crypto.randomUUID(), expected_version: proposal.version, preview_hash: proposal.preview_hash, reviewed: true }
  savePending({ proposalId: proposal.id, action, resolution: input })
  original = () => proposalApi.resolveAdminProposal(proposal.id, action, input)
  return retryProposal()
}

export function settleRecoveredProposal(proposal: Proposal) {
  if (pendingProposal.value?.createKey || proposal.status !== 'pending') { savePending(null); original = undefined }
}

export function abandonDraftWait() {
  if (proposalWriting.value || !pendingProposal.value?.createKey) throw new Error('确认回执不明时不能放弃核对。')
  savePending(null); original = undefined
}
