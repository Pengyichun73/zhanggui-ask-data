import type { BadgeTone } from '../components/ui/StatusBadge.vue'

export interface StatusPresentation {
  tone: BadgeTone
  label: string
}

const KNOWLEDGE_STATUS_MAP: Record<string, StatusPresentation> = {
  published: { tone: 'success', label: '已发布可检索' },
  queued: { tone: 'info', label: '排队处理中' },
  parsing: { tone: 'info', label: '解析中' },
  chunking: { tone: 'info', label: '分段切块中' },
  embedding: { tone: 'info', label: '向量化中' },
  indexing: { tone: 'info', label: '索引写入中' },
  needs_ocr: { tone: 'warning', label: '待 OCR 补全' },
  failed: { tone: 'danger', label: '入库失败' },
}

export function knowledgeStatusTone(status?: string | null): BadgeTone {
  if (!status) return 'neutral'
  return KNOWLEDGE_STATUS_MAP[status]?.tone ?? 'neutral'
}

export function knowledgeStatusText(status?: string | null): string {
  if (!status) return '未知状态'
  return KNOWLEDGE_STATUS_MAP[status]?.label ?? status
}

const TASK_STATUS_MAP: Record<string, StatusPresentation> = {
  completed: { tone: 'success', label: '已完成' },
  running: { tone: 'info', label: '执行中' },
  queued: { tone: 'info', label: '排队中' },
  waiting_input: { tone: 'warning', label: '待用户确认' },
  interrupted: { tone: 'warning', label: '待核对' },
  failed: { tone: 'danger', label: '失败' },
  cancelled: { tone: 'danger', label: '已取消' },
}

export function taskStatusTone(status?: string | null): BadgeTone {
  if (!status) return 'neutral'
  return TASK_STATUS_MAP[status]?.tone ?? 'neutral'
}

export function taskStatusText(status?: string | null): string {
  if (!status) return '未知'
  return TASK_STATUS_MAP[status]?.label ?? status
}
