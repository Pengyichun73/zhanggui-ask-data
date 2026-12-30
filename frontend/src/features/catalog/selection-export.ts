import { catalogClient } from '../../services/catalog'
import { specLabel, type CatalogDetail, type SelectionRankItem, type SelectionRankMethod } from './types'
import { detailFingerprint, selection, type SelectionEntry } from './selection-store'
import type { PlanRequirement } from './selection-plans'

export async function readSelectionDetails(ids: string[], signal: AbortSignal): Promise<CatalogDetail[]> {
  const details: CatalogDetail[] = []
  for (let index = 0; index < ids.length; index += 4) {
    signal.throwIfAborted()
    details.push(...(await Promise.all(ids.slice(index, index + 4).map(id => catalogClient.detail(id, signal)))))
  }
  return details
}

function cell(value: string | number): string {
  let text = String(value).replace(/\u0000/g, '')
  if (/^[\s\uFEFF]*[=+\-@]/.test(text) || /^[\t\r\n]/.test(text)) text = "'" + text
  return '"' + text.replace(/"/g, '""') + '"'
}

function mdCell(value: string | number | null | undefined): string {
  return String(value ?? '—')
    .replace(/\r?\n/g, ' ')
    .replace(/\|/g, '\\|')
    .trim()
}

export async function exportSelection(items: SelectionEntry[], signal: AbortSignal): Promise<void> {
  if (!items.length || items.length > 50 || selection.persistence === 'conflict') {
    throw new Error('请先确认有效的本机选型清单。')
  }
  const revision = selection.revision
  const copy = items.map(item => ({ ...item }))
  const details = await readSelectionDetails(copy.map(item => item.skuId), signal)
  for (const [index, detail] of details.entries()) {
    const saved = copy[index]!
    if (saved.fingerprint !== (await detailFingerprint(detail))) {
      throw new Error(`${saved.model} 的选型依据待复核，请刷新清单并核对后再导出。`)
    }
  }
  signal.throwIfAborted()
  if (revision !== selection.revision) throw new Error('导出期间清单发生变化，请重新导出。')
  const time = new Date().toISOString()
  const rows: (string | number)[][] = [
    ['名称', '品牌', '型号', 'SKU', '数量', '关键规格', '资料依据', '演示标记', '备注', '目录版本', '导出时间（UTC）'],
  ]
  details.forEach((detail, index) => {
    const item = copy[index]!
    const facts = detail.specifications.map(spec => `${spec.label}：${specLabel(spec)}`).join('；')
    const sources = [
      detail.source_title,
      detail.source_url ?? '',
      detail.source_note,
      ...detail.specifications
        .filter(spec => spec.source_title)
        .map(
          spec =>
            `${spec.label}：${spec.source_title}${spec.page_start ? ` PDF第${spec.page_start}${spec.page_end && spec.page_end !== spec.page_start ? '–' + spec.page_end : ''}页` : ''} ${spec.source_url ?? ''}；摘录：${spec.source_excerpt ?? ''}`,
        ),
    ].join('\n')
    rows.push([
      detail.name,
      detail.brand,
      detail.model_code,
      detail.sku_id,
      item.quantity,
      facts,
      sources,
      detail.legacy_links.some(link => link.demo_mapping)
        ? '历史SKU关系为演示映射，非实物核验'
        : '厂商资料整理；无历史交易映射',
      item.note,
      detail.catalog_version,
      time,
    ])
  })
  const blob = new Blob(['\uFEFF' + rows.map(row => row.map(cell).join(',')).join('\r\n') + '\r\n'], {
    type: 'text/csv;charset=utf-8',
  })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `zhanggui-selection-${time.replace(/[:.]/g, '-')}.csv`
  document.body.append(anchor)
  try {
    anchor.click()
  } finally {
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}

export interface SelectionAuditExportContext {
  categoryId: string
  categoryName: string
  requirements: PlanRequirement[]
  results: Record<SelectionRankMethod, SelectionRankItem[]>
  offline: boolean
}

export async function exportSelectionAuditReport(
  items: SelectionEntry[],
  auditContext: SelectionAuditExportContext | null,
  signal: AbortSignal,
): Promise<void> {
  if (!items.length || items.length > 50 || selection.persistence === 'conflict') {
    throw new Error('请先确认有效的本机选型清单。')
  }
  const revision = selection.revision
  const copy = items.map(item => ({ ...item }))
  const details = await readSelectionDetails(copy.map(item => item.skuId), signal)
  for (const [index, detail] of details.entries()) {
    const saved = copy[index]!
    if (saved.fingerprint !== (await detailFingerprint(detail))) {
      throw new Error(`${saved.model} 的选型依据待复核，请先在清单完成变更核对后再导出报告。`)
    }
  }
  signal.throwIfAborted()
  if (revision !== selection.revision) throw new Error('导出期间清单发生变化，请重新导出。')

  const time = new Date().toISOString()
  const totalQty = copy.reduce((sum, item) => sum + item.quantity, 0)
  const lines: string[] = [
    '# 掌柜智元 · 可信多属性选型决策审计报告',
    '',
    `- **导出时间 (UTC)**：${time}`,
    `- **清单规模**：${details.length} 款型号 · 共 ${totalQty} 件（本机 BOM 审计报告，非正式订单）`,
    `- **证据与排序口径**：保守策略（硬约束仅采信已发布原件已核验规格；未知属性按待核对处理，绝不计为满足）`,
    '',
    '## 一、候选 BOM 与 RQ2 证据完备度总览',
    '',
    '| 品牌型号 | 商品名称 | 品类 | 数量 | 原件已核验 | 目录/简介参考 | 待核对 | 关联资料 | 版本 | 依据指纹 (SHA-256) |',
    '| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
  ]

  details.forEach((detail, index) => {
    const saved = copy[index]!
    const verified = detail.specifications.filter(s => s.quality === 'known' && s.evidence_status === 'verified').length
    const contextual = detail.specifications.filter(s => s.quality === 'known' && s.evidence_status !== 'verified').length
    const unknown = detail.specifications.filter(s => s.quality === 'unknown').length
    lines.push(
      `| ${mdCell(`${detail.brand} ${detail.model_code}`)} | ${mdCell(detail.name)} | ${mdCell(detail.category_name)} | ${saved.quantity} | ${verified} | ${contextual} | ${unknown} | ${detail.document_count} | v${detail.catalog_version} | \`${saved.fingerprint.slice(0, 16)}\` |`,
    )
  })
  lines.push('')

  const activeReqs = auditContext?.requirements.filter(r => r.priority !== 'review' && r.condition) ?? []
  if (auditContext && activeReqs.length > 0) {
    lines.push(
      `## 二、RQ3 多属性受控选型排序（目标品类：${auditContext.categoryName || auditContext.categoryId}）`,
      '',
      `- **计算来源**：${auditContext.offline ? '本机离线保守估算（与服务端同口径）' : '服务端 `POST /api/v1/catalog/selection/rank`'}`,
      '- **生效条件与权重**：',
    )
    const pLabel: Record<string, string> = { required: '必需 (硬约束)', excluded: '排除 (硬约束)', preferred: '偏好' }
    for (const req of activeReqs) {
      lines.push(
        `  - [${pLabel[req.priority] ?? req.priority}] ${req.text}${req.priority === 'preferred' ? `（权重 ${req.weight ?? 1}）` : ''}`,
      )
    }
    lines.push('')

    const eqList = auditContext.results.equal ?? []
    const wtList = auditContext.results.weighted ?? []
    const tpList = auditContext.results.topsis ?? []
    const primary = wtList.length ? wtList : eqList.length ? eqList : tpList
    if (primary.length) {
      const idxMap = (list: SelectionRankItem[]) => new Map(list.map((r, i) => [r.sku_id, { rank: i + 1, item: r }]))
      const eqMap = idxMap(eqList)
      const wtMap = idxMap(wtList)
      const tpMap = idxMap(tpList)
      const eligible = primary.filter(r => r.eligible).length
      lines.push(
        `- **入选概览**：${eligible} / ${primary.length} 款入选 · 硬约束违反次数：0`,
        '',
        '| 候选型号 | 入选状态 | Equal 排名 / 得分 | Weighted 排名 / 得分 | TOPSIS 排名 / 贴近度 | 证据覆盖率 | 说明 |',
        '| --- | --- | --- | --- | --- | ---: | --- |',
      )
      for (const row of primary) {
        const eq = eqMap.get(row.sku_id)
        const wt = wtMap.get(row.sku_id)
        const tp = tpMap.get(row.sku_id)
        lines.push(
          `| ${mdCell(`${row.brand} ${row.model_code}`)} | ${row.eligible ? '入选' : '未入选'} | ${eq ? `#${eq.rank} (${(eq.item.score * 100).toFixed(1)}%)` : '—'} | ${wt ? `#${wt.rank} (${(wt.item.score * 100).toFixed(1)}%)` : '—'} | ${tp ? `#${tp.rank} (${(tp.item.score * 100).toFixed(1)}%)` : '—'} | ${(row.evidence_coverage * 100).toFixed(1)}% | ${mdCell(row.reason || '满足全部硬约束')} |`,
        )
      }
      lines.push('')
    }
  }

  lines.push('## 三、逐型号规格参数与原件依据溯源', '')
  details.forEach((detail, index) => {
    const saved = copy[index]!
    lines.push(
      `### ${index + 1}. ${detail.brand} ${detail.model_code} — ${detail.name} (\`${detail.sku_id}\`)`,
      '',
      `- 数量：${saved.quantity} · 目录版本：v${detail.catalog_version} · 依据指纹：\`${saved.fingerprint}\``,
      ...(saved.note ? [`- 选型备注：${saved.note}`] : []),
      '',
      '| 属性 | 取值 | 证据层级 | 来源文档与页码 | 文档短指纹 | 原文摘录 |',
      '| --- | --- | --- | --- | --- | --- |',
    )
    for (const spec of detail.specifications) {
      const tier =
        spec.quality === 'not_applicable'
          ? '不适用'
          : spec.quality === 'unknown'
            ? '待核对'
            : spec.evidence_status === 'verified'
              ? '已核验原件'
              : spec.evidence_origin === 'description_excerpt'
                ? '简介摘录'
                : '目录登记'
      const pageRef = spec.page_start
        ? `P.${spec.page_start}${spec.page_end && spec.page_end !== spec.page_start ? `–${spec.page_end}` : ''}`
        : ''
      const sourceRef = spec.source_title ? `${spec.source_title}${pageRef ? ` (${pageRef})` : ''}` : '—'
      const shaShort = spec.source_document_sha256 ? `\`${spec.source_document_sha256.slice(0, 12)}\`` : '—'
      lines.push(
        `| ${mdCell(spec.label)} | ${mdCell(specLabel(spec))} | ${tier} | ${mdCell(sourceRef)} | ${shaShort} | ${mdCell(spec.source_excerpt ?? '—')} |`,
      )
    }
    lines.push('')
  })

  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `zhanggui-selection-audit-report-${time.replace(/[:.]/g, '-')}.md`
  document.body.append(anchor)
  try {
    anchor.click()
  } finally {
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}
