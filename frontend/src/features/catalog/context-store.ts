import { computed, reactive } from 'vue'
import type { CatalogContext } from './copilot-contract'
import type { CatalogQuery } from './types'
import { PAGE_SIZE } from '../../services/pagination'

const context = reactive<CatalogContext & { stale: boolean }>({ schema_version: 'catalog-context.v1', context_id: crypto.randomUUID(),
  context_version: 1, binding: 'following', view: 'catalog', sku_ids: [], category_id: null, q: '', filters: [], sort: 'name_asc', offset: 0, limit: PAGE_SIZE, stale: false })
let page: { skuId: string | null; query: CatalogQuery | null; comparisonIds?: string[] } = { skuId: null, query: null }
function update(value: Partial<CatalogContext> & { stale?: boolean }) {
  const next = { ...context, ...value }
  if (JSON.stringify({ ...next, context_version: 0 }) === JSON.stringify({ ...context, context_version: 0 })) return
  Object.assign(context, value, { context_version: context.context_version + 1 })
}
function follow() {
  update({ binding: 'following', view: page.comparisonIds ? 'comparison' : page.skuId ? 'product' : 'catalog', sku_ids: page.comparisonIds ?? (page.skuId ? [page.skuId] : []),
    category_id: page.query?.category_id ?? null, q: page.query?.q ?? '', filters: JSON.parse(JSON.stringify(page.query?.filters ?? [])),
    domain: page.query?.domain ?? null, brand: page.query?.brand ?? null, doc_status: page.query?.doc_status ?? 'all',
    sort: page.query?.sort ?? 'name_asc', offset: page.query?.offset ?? 0, limit: page.query?.limit ?? PAGE_SIZE, stale: !page.query })
}
export const catalogContext = {
  state: context,
  label: computed(() => context.stale ? '上下文已变化，请重新跟随当前页面' : context.binding === 'unbound' ? '未绑定商品'
    : `${context.binding === 'pinned' ? '已固定' : '跟随页面'} · ${context.sku_ids.join('、') || '当前目录条件'}`),
  navigate(skuId: string | null, query: CatalogQuery | null) { page = { skuId, query }; if (context.binding === 'following') follow() },
  navigateComparison(ids: string[]) { page = { skuId: null, comparisonIds: [...ids], query: { category_id: null, q: '', filters: [], sort: 'name_asc', offset: 0, limit: PAGE_SIZE } }; if (context.binding === 'following') follow() },
  follow,
  pin() { if (context.sku_ids.length) update({ binding: 'pinned' }) },
  unbind() { update({ binding: 'unbound', view: 'catalog', sku_ids: [], category_id: null, q: '', filters: [], domain: null, brand: null, doc_status: 'all', sort: 'name_asc', offset: 0, limit: PAGE_SIZE, stale: false }) },
  stale() { update({ stale: true }) },
  snapshot(): CatalogContext {
    if (context.stale) throw new Error('请先重新跟随当前页面，再提交商品咨询。')
    return JSON.parse(JSON.stringify({ schema_version: context.schema_version, context_id: context.context_id, context_version: context.context_version,
      binding: context.binding, view: context.view, sku_ids: context.sku_ids, category_id: context.category_id, q: context.q, filters: context.filters,
      domain: context.domain, brand: context.brand, doc_status: context.doc_status,
      sort: context.sort, offset: context.offset, limit: context.limit }))
  },
}
