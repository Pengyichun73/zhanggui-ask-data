import { catalogClient } from '../../services/catalog'
import { specLabel, type CatalogDetail } from './types'
import { detailFingerprint, selection, type SelectionEntry } from './selection-store'

export async function readSelectionDetails(ids: string[], signal: AbortSignal): Promise<CatalogDetail[]> {
  const details: CatalogDetail[] = []
  for (let index = 0; index < ids.length; index += 4) {
    signal.throwIfAborted()
    details.push(...await Promise.all(ids.slice(index, index + 4).map(id => catalogClient.detail(id, signal))))
  }
  return details
}
function cell(value: string | number): string {
  let text = String(value).replace(/\u0000/g, '')
  if (/^[\s\uFEFF]*[=+\-@]/.test(text) || /^[\t\r\n]/.test(text)) text = "'" + text
  return '"' + text.replace(/"/g, '""') + '"'
}
export async function exportSelection(items: SelectionEntry[], signal: AbortSignal): Promise<void> {
  if (!items.length || items.length > 50 || selection.persistence === 'conflict') throw new Error('请先确认有效的本机选型清单。')
  const revision = selection.revision
  const copy = items.map(item => ({ ...item }))
  const details = await readSelectionDetails(copy.map(item => item.skuId), signal)
  for (const [index, detail] of details.entries()) {
    const saved = copy[index]!
    if (saved.version !== detail.catalog_version || saved.fingerprint !== await detailFingerprint(detail)) throw new Error(`${saved.model} 的目录资料已变化；请刷新并明确确认当前版本，再导出。`)
  }
  signal.throwIfAborted()
  if (revision !== selection.revision) throw new Error('导出期间清单发生变化，请重新导出。')
  const time = new Date().toISOString()
  const rows: (string | number)[][] = [['名称', '品牌', '型号', 'SKU', '数量', '关键规格', '资料依据', '演示标记', '备注', '目录版本', '导出时间（UTC）']]
  details.forEach((detail, index) => {
    const item = copy[index]!
    const facts = detail.specifications.map(spec => `${spec.label}：${specLabel(spec)}`).join('；')
    const sources = [detail.source_title, detail.source_url ?? '', detail.source_note,
      ...detail.specifications.filter(spec => spec.source_title).map(spec => `${spec.label}：${spec.source_title}${spec.page_start ? ` PDF第${spec.page_start}${spec.page_end && spec.page_end !== spec.page_start ? '–' + spec.page_end : ''}页` : ''} ${spec.source_url ?? ''}；摘录：${spec.source_excerpt ?? ''}`)].join('\n')
    rows.push([detail.name, detail.brand, detail.model_code, detail.sku_id, item.quantity, facts, sources,
      detail.legacy_links.some(link => link.demo_mapping) ? '历史SKU关系为演示映射，非实物核验' : '厂商资料整理；无历史交易映射',
      item.note, detail.catalog_version, time])
  })
  const blob = new Blob(['\uFEFF' + rows.map(row => row.map(cell).join(',')).join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url; anchor.download = `zhanggui-selection-${time.replace(/[:.]/g, '-')}.csv`
  document.body.append(anchor)
  try { anchor.click() } finally { anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000) }
}
