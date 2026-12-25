import { reactive } from 'vue'
import { PAGE_SIZE } from '../../services/pagination'
import { PlatformApi } from '../../services/api'
import { resolveBaseUrl } from '../../services/analytics'
import { normalizeResultBlocks } from '../../services/result-contract'
import { catalogClient } from '../../services/catalog'
import { catalogContext } from './context-store'
import { copilot } from './copilot-store'
import { catalogHref } from './catalog-query'
import type { UiActionBlock } from './copilot-contract'
import { comparisonHref, selection } from './selection-store'

const api = new PlatformApi(resolveBaseUrl())
export const storefrontUi = reactive({ actions: {} as Record<string, 'pending' | 'applied' | 'rejected'>, notice: '', highlightedSpec: '', navigationVersion: 0 })
export function canApplyAction(block: UiActionBlock, runId?: string | null): boolean {
  if (!runId || !copilot.liveRuns.has(runId)) return false
  const run = copilot.runs[runId]
  return !!run && run.status === 'completed' && !run.readDenied && !run.displayFrozen && !catalogContext.state.stale
    && block.contextId === catalogContext.state.context_id && block.contextVersion === catalogContext.state.context_version
    && !storefrontUi.actions[block.actionId] && run.blocks.filter(value => value.type === 'ui_action' && value.actionId === block.actionId).length === 1
}
export async function applyStorefrontAction(block: UiActionBlock, runId?: string | null) {
  if (!canApplyAction(block, runId)) return
  storefrontUi.actions[block.actionId] = 'pending'
  storefrontUi.notice = ''
  const version = catalogContext.state.context_version
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 30000)
  try {
    const snapshot = await api.getRun(runId!, controller.signal)
    const blocks = normalizeResultBlocks((snapshot.result as { blocks?: unknown } | undefined)?.blocks)
    if (snapshot.status !== 'completed' || blocks.filter(value => value.type === 'ui_action' && value.actionId === block.actionId).length !== 1
      || !blocks.some(value => value.type === 'ui_action' && JSON.stringify(value.action) === JSON.stringify(block.action)
        && value.contextId === block.contextId && value.contextVersion === block.contextVersion && value.actionId === block.actionId)) throw new Error('原任务或建议已不可用。')
    const action = block.action
    const ids = action.kind === 'open_comparison' ? action.skuIds : action.kind === 'apply_filters' ? [] : [action.skuId]
    const cards = blocks.flatMap(value => value.type === 'product_cards' ? value.items : [])
    const details = await Promise.all(ids.map(async id => {
      const expected = cards.find(card => card.skuId === id)
      if (!expected) throw new Error('建议对象不在本次目录快照中。')
      const current = await catalogClient.detail(id, controller.signal)
      if (current.catalog_version !== expected.catalogVersion) throw new Error('目录版本已变化，请重新咨询。')
      return current
    }))
    if (action.kind === 'apply_filters') await catalogClient.list({ ...action.filters, offset: 0, limit: PAGE_SIZE, sort: 'name_asc' }, controller.signal)
    const currentRun = copilot.runs[runId!]
    if (catalogContext.state.context_version !== version || !currentRun || currentRun.readDenied || currentRun.displayFrozen
      || currentRun.status !== 'completed' || !currentRun.blocks.some(value => value.type === 'ui_action' && value.actionId === block.actionId)) throw new Error('当前页面或授权已变化，建议未执行。')
    if (action.kind === 'highlight_spec' && !details[0]?.specifications.some(spec => spec.id === action.attributeId)) throw new Error('该规格不属于当前商品。')
    if (action.kind === 'open_comparison') { selection.compareIds = [...action.skuIds]; window.location.hash = comparisonHref(action.skuIds).slice(1) }
    else if (action.kind === 'apply_filters') window.location.hash = catalogHref({ ...action.filters, offset: 0, limit: PAGE_SIZE, sort: 'name_asc' }).slice(1)
    else {
      storefrontUi.highlightedSpec = action.kind === 'highlight_spec' ? `${action.skuId}:${action.attributeId}` : ''
      window.location.hash = `/catalog/sku/${encodeURIComponent(action.skuId)}`
    }
    storefrontUi.actions[block.actionId] = 'applied'
    storefrontUi.navigationVersion += 1
    storefrontUi.notice = action.kind === 'open_comparison' ? '已打开确定性规格对比；跨类或缺少依据时不会生成结论。' : '已更新本机视图，未执行交易操作。'
  } catch (error) {
    storefrontUi.actions[block.actionId] = 'rejected'
    storefrontUi.notice = error instanceof Error ? error.message : '建议未执行，请重新咨询。'
  } finally { clearTimeout(timer) }
}
