import { shallowRef, ref } from 'vue'
import { PlatformApi, PlatformApiError } from './api'
import { resolveBaseUrl } from './analytics'
import { readGallery } from './catalog'

export const managementApi = new PlatformApi(resolveBaseUrl())
const key = ['zhanggui', 'catalog-command', 'v1'].join('.')
export const pendingCatalogCommand = shallowRef<{ id: string; operation: string } | null>(null)
export const catalogWriting = ref(false)
let retry: (() => Promise<unknown>) | undefined
let loaded = false
export function loadCatalogCommand() {
  if (loaded) return
  loaded = true
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    if (value && typeof value.id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value.id) && typeof value.operation === 'string') pendingCatalogCommand.value = { id: value.id, operation: value.operation }
  } catch {}
}
function save() { try { if (pendingCatalogCommand.value) sessionStorage.setItem(key, JSON.stringify(pendingCatalogCommand.value)); else sessionStorage.removeItem(key) } catch {} }
function receipt(value: unknown): { sku_id: string; catalog_version: number } {
  if (!value || typeof value !== 'object' || !('sku_id' in value) || typeof value.sku_id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value.sku_id)
    || !('catalog_version' in value) || !Number.isSafeInteger(value.catalog_version) || Number(value.catalog_version) < 1) throw new Error('管理回执结构不可确认，请读取原请求状态。')
  if ('images' in value) readGallery(value)
  return value as { sku_id: string; catalog_version: number }
}
async function send() {
  if (!retry || catalogWriting.value) throw new Error('当前没有可重试的原始请求，或请求仍在等待。')
  catalogWriting.value = true
  try {
    const result = receipt(await retry())
    pendingCatalogCommand.value = null; retry = undefined; save()
    return result
  } catch (error) {
    if (error instanceof PlatformApiError && [400, 401, 403, 404, 409, 413, 415, 422].includes(error.status) || error instanceof PlatformApiError && error.code === 'REQUEST_NOT_SENT') {
      pendingCatalogCommand.value = null; retry = undefined; save()
    }
    throw error
  } finally { catalogWriting.value = false }
}
export async function runCatalogCommand(operation: string, input: Record<string, unknown>, submit: (payload: Record<string, unknown>) => Promise<unknown>) {
  loadCatalogCommand()
  if (pendingCatalogCommand.value || catalogWriting.value) throw new Error('原管理请求回执仍待核对，请先读取原请求，不要再次新建。')
  const id = crypto.randomUUID()
  const payload = structuredClone({ ...input, idempotency_key: id })
  pendingCatalogCommand.value = { id, operation }; retry = () => submit(payload); save()
  return send()
}
export function retryCatalogCommand() { return send() }
export async function recoverCatalogCommand() {
  if (!pendingCatalogCommand.value || catalogWriting.value) throw new Error('没有待核对的请求。')
  catalogWriting.value = true
  try {
    const result = await managementApi.getCatalogCommand(pendingCatalogCommand.value.id)
    if (!result || typeof result !== 'object' || !('found' in result) || result.found !== true || !('result' in result)) throw new Error('尚未取得原请求的提交回执；请稍后核对，不会自动创建新请求。')
    const value = receipt(result.result)
    pendingCatalogCommand.value = null; retry = undefined; save()
    return value
  } finally { catalogWriting.value = false }
}
export async function readCatalogAccess(signal: AbortSignal): Promise<{ can_manage: boolean; media_enabled: boolean }> {
  const value = await managementApi.getCatalogAccess(signal)
  if (!value || typeof value !== 'object' || !('can_manage' in value) || typeof value.can_manage !== 'boolean' || !('media_enabled' in value) || typeof value.media_enabled !== 'boolean') throw new Error('管理权限响应不可确认。')
  return value as { can_manage: boolean; media_enabled: boolean }
}

export interface CatalogEvidenceAudit {
  schema_version: string
  total_skus: number
  zero_spec_skus: number
  spec_coverage_rate: number
  semantic_tag_coverage_rate: number
  specifications: {
    total_spec_rows: number
    known_rows: number
    with_document_sha256: number
    with_page_number: number
    semantic_extracted_rows: number
    unknown_rows: number
  }
  evidence_anchors: {
    total_anchors: number
    skus_with_anchors: number
    bbox_anchors: number
  }
  semantic_tags: {
    total_tag_links: number
    skus_with_tags: number
  }
  matched_media_figures: {
    matched_active_figures: number
    skus_with_figures: number
  }
}

export async function readCatalogEvidenceAudit(signal: AbortSignal): Promise<CatalogEvidenceAudit> {
  const value = await managementApi.getCatalogEvidenceAudit(signal)
  if (!value || typeof value !== 'object' || !('total_skus' in value) || typeof (value as Record<string, unknown>).total_skus !== 'number') {
    throw new Error('证据健康度审计响应不可确认。')
  }
  return value as CatalogEvidenceAudit
}
