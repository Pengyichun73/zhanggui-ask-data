import type { Mode } from '../types'

// 示例只填入草稿，数据和结论均由服务端提供。
const prompts = [
  { mode: 'knowledge', icon: 'book-open', tag: '知识问答', title: '查手册里的具体参数',
    text: '根据 Tenda AC10 V4.0 手册，列出端口规格并标明出处。' },
  { mode: 'analytics', icon: 'chart-column', tag: '智能问数', title: '比较地区销售额',
    text: '统计今年各地区销售总额，按销售总额降序。' },
  { mode: 'service', icon: 'headset', tag: '订单服务', title: '跟进我的物流',
    text: '查询我最近一笔订单的物流进度。' },
  { mode: 'service', icon: 'file-text', tag: '售后服务', title: '核对退换货资格',
    text: '查询我最近一笔订单的售后资格，说明判断依据。' },
] as const

export function promptsForMode(mode: Mode) {
  return prompts.filter(item => mode === 'auto' || mode === item.mode)
}
