import { scopedStorageKey } from '../../services/storage-scope'
import { reactive } from 'vue'
import { catalogId } from './catalog-query'
import type { CatalogDetail } from './types'
import { decisionFacts, factIndex, factsFingerprint } from './decision-facts'
export { detailFingerprint } from './decision-facts'

export interface SelectionEntry { skuId: string; name: string; model: string; quantity: number; note: string; version: number; fingerprint: string; factIndex?: Record<string, string> }
const key = ['zhanggui', 'catalog-selection', 'v1'].join('.')
export const selection = reactive({
  items: [] as SelectionEntry[],
  compareIds: [] as string[],
  compareLabels: {} as Record<string, string>,
  compareOverflow: { open: false, pendingSkuId: null as string | null },
  notice: '',
  persistence: 'not_loaded' as 'not_loaded' | 'saved' | 'unavailable' | 'conflict',
  revision: 0,
})
let loaded = false
let storedValue: string | null | undefined
function parse(raw: string | null): SelectionEntry[] {
  if (!raw) return []
  if (raw.length > 2000000) throw new Error('本机清单过大，未自动加载。')
  const value = JSON.parse(raw)
  if (value?.schemaVersion !== 'catalog-selection.v1' || !Array.isArray(value.items) || value.items.length > 50) throw new Error('本机清单格式不兼容，未覆盖原记录。')
  if (!value.items.every((item: SelectionEntry) => item && typeof item.skuId === 'string' && catalogId.test(item.skuId) && typeof item.name === 'string' && item.name.length <= 255
    && typeof item.model === 'string' && item.model.length <= 191 && Number.isSafeInteger(item.quantity) && item.quantity >= 1 && item.quantity <= 999
    && typeof item.note === 'string' && item.note.length <= 500 && Number.isSafeInteger(item.version) && item.version >= 1 && typeof item.fingerprint === 'string' && /^(d2:)?[0-9a-f]{64}$/.test(item.fingerprint))
    || new Set(value.items.map((item: SelectionEntry) => item.skuId)).size !== value.items.length) throw new Error('本机清单内容无效，未自动覆盖。')
  return value.items.map((item: SelectionEntry) => ({ skuId: item.skuId, name: item.name, model: item.model, quantity: item.quantity, note: item.note, version: item.version, fingerprint: item.fingerprint,
    factIndex: item.factIndex && typeof item.factIndex === 'object' && !Array.isArray(item.factIndex) && Object.values(item.factIndex).every(hash => typeof hash === 'string' && /^[0-9a-f]{64}$/.test(hash)) ? item.factIndex : undefined }))
}
export function loadSelection(force = false) {
  if (loaded && !force) return
  loaded = true
  let raw: string | null
  try { raw = localStorage.getItem(scopedStorageKey(key)); storedValue = raw }
  catch { selection.persistence = 'unavailable'; selection.notice = '浏览器存储不可用，本次改动只保存在页面内存中。'; return }
  try { selection.items = parse(raw); selection.persistence = 'saved'; selection.revision++; selection.notice = '' }
  catch (error) { selection.persistence = 'conflict'; selection.notice = error instanceof Error ? error.message : '本机清单格式无效，未覆盖原记录。' }
}
window.addEventListener('storage', event => { if (event.key === scopedStorageKey(key) || event.key === null) { selection.persistence = 'conflict'; selection.notice = '其他标签页已修改清单，请重新载入再编辑，当前内容未自动覆盖。'; selection.revision++ } })
function canEdit(): boolean {
  if (selection.persistence === 'conflict') return false
  try {
    if (storedValue !== undefined && localStorage.getItem(scopedStorageKey(key)) !== storedValue) {
      selection.persistence = 'conflict'
      selection.notice = '其他标签页的清单已变化，本次修改未保存，请先重新载入。'
      selection.revision++
      return false
    }
  } catch { selection.persistence = 'unavailable' }
  return true
}
export { canEdit as checkSelectionStorage }
function changed() {
  selection.revision++
  try {
    const value = JSON.stringify({ schemaVersion: 'catalog-selection.v1', items: selection.items })
    localStorage.setItem(scopedStorageKey(key), value)
    storedValue = value
    selection.persistence = 'saved'
  } catch { selection.persistence = 'unavailable'; selection.notice = '浏览器保存失败，本次清单仅在内存中；刷新可能丢失。' }
}
export async function addSelection(detail: CatalogDetail) {
  loadSelection()
  if (selection.persistence === 'conflict') throw new Error('请先重新载入其他标签页更新后的清单。')
  if (selection.items.some(item => item.skuId === detail.sku_id)) { selection.notice = '该型号已在本机清单中，可在清单页修改数量。'; return }
  if (selection.items.length >= 50) throw new Error('本机选型清单最多50项。')
  const revision = selection.revision
  const facts = await decisionFacts(detail)
  const fingerprint = await factsFingerprint(facts)
  if (selection.revision !== revision) throw new Error('清单已变化，请重新加入。')
  if (!canEdit()) throw new Error(selection.notice)
  selection.items.push({ skuId: detail.sku_id, name: detail.name, model: detail.model_code, quantity: 1, note: '', version: detail.catalog_version, fingerprint, factIndex: factIndex(facts) })
  changed(); selection.notice = '已加入本机选型清单，未保存到服务器，也未创建订单。'
}
export function editSelection(id: string, quantity: number, note: string) {
  if (!canEdit()) return
  if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 999 || note.length > 500) { selection.notice = '数量需为1至999的整数，备注最多500字。'; return }
  const item = selection.items.find(value => value.skuId === id)
  if (!item) return
  Object.assign(item, { quantity, note }); changed()
}
export function removeSelection(id: string) { if (canEdit()) { selection.items = selection.items.filter(item => item.skuId !== id); changed() } }
export function removeSelections(ids: string[]) {
  if (!ids.length || selection.persistence !== 'saved' || !canEdit()) return false
  const wanted = new Set(ids)
  const next = selection.items.filter(item => !wanted.has(item.skuId))
  try {
    const value = JSON.stringify({ schemaVersion: 'catalog-selection.v1', items: next })
    localStorage.setItem(scopedStorageKey(key), value)
    selection.items = next
    selection.revision++
    storedValue = value
    selection.persistence = 'saved'
    return true
  } catch {
    selection.persistence = 'unavailable'
    selection.notice = '浏览器保存失败，本次清单未自动移除，请手动核对。'
    return false
  }
}
export async function acceptCurrentDetail(detail: CatalogDetail) {
  if (selection.persistence === 'conflict') return
  const revision = selection.revision
  const facts = await decisionFacts(detail)
  const fingerprint = await factsFingerprint(facts)
  if (revision !== selection.revision) throw new Error('清单已变化，请重新核对。')
  if (!canEdit()) throw new Error(selection.notice)
  const item = selection.items.find(value => value.skuId === detail.sku_id)
  if (item) { Object.assign(item, { name: detail.name, model: detail.model_code, version: detail.catalog_version, fingerprint, factIndex: factIndex(facts) }); changed() }
}
export function toggleComparison(id: string) {
  if (!catalogId.test(id)) return
  if (selection.compareIds.includes(id)) selection.compareIds = selection.compareIds.filter(value => value !== id)
  else if (selection.compareIds.length < 4) selection.compareIds.push(id)
  else selection.compareOverflow = { open: true, pendingSkuId: id }
}
export function removeComparison(id: string) {
  selection.compareIds = selection.compareIds.filter(value => value !== id)
}
export function clearComparison() {
  selection.compareIds = []
}
export function rememberCompareLabel(id: string, label: string) {
  const clean = label.trim()
  if (catalogId.test(id) && clean) selection.compareLabels[id] = clean
}
export function rememberCompareLabels(entries: Record<string, string>) {
  for (const [id, label] of Object.entries(entries)) rememberCompareLabel(id, label)
}
export function closeCompareOverflow() {
  selection.compareOverflow = { open: false, pendingSkuId: null }
}
export function confirmCompareOverflow(goToCompare = false) {
  const pending = selection.compareOverflow.pendingSkuId
  if (!pending || selection.compareIds.length >= 4) return
  if (!selection.compareIds.includes(pending)) selection.compareIds.push(pending)
  closeCompareOverflow()
  if (goToCompare) window.location.hash = comparisonHref(selection.compareIds).slice(1)
}
export function comparisonHref(ids = selection.compareIds) { return '#/catalog/compare' + (ids.length ? '?ids=' + ids.map(encodeURIComponent).join(',') : '') }
export function parseComparisonIds(params: URLSearchParams): string[] {
  if ([...params.keys()].some(name => name !== 'ids') || params.getAll('ids').length > 1) throw new Error('对比地址包含未知或重复参数。')
  const ids = params.get('ids')?.split(',') ?? []
  if (ids.length > 4 || ids.some(id => !catalogId.test(id)) || new Set(ids).size !== ids.length) throw new Error('对比地址仅支持至多4个不重复型号。')
  return ids
}
