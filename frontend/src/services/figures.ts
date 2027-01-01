import type { Citation, FigureAsset } from '../types'

export type FigureLoadStatus = 'loading' | 'ready' | 'resigning' | 'failed'

function displayUrl(url: string) {
  if (!url.startsWith('/api/v1/knowledge/figures/')) return url
  return ((import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim().replace(/\/$/, '') ?? '') + url
}

export function figureUrl(value: unknown): value is string {
  if (typeof value !== 'string' || !value.trim() || value !== value.trim()) return false
  if (/^\/media\/kb\/figures\/[a-f0-9]{64}\?v=[a-f0-9]{8}&run_id=[A-Za-z0-9_-]{1,128}$/.test(value)) return true
  if (/^(?:\/backend)?\/api\/v1\/knowledge\/figures\/[a-f0-9]{64}\/content\?run_id=[A-Za-z0-9_-]{1,128}&expires=\d+&sig=[a-f0-9]{64}$/.test(value)) return true
  try {
    const url = new URL(value)
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password
  } catch { return false }
}

function readFigureCitation(item: Record<string, unknown>): FigureAsset['citation'] {
  if (!item.citation || typeof item.citation !== 'object') return
  const { id, documentId, revisionId, pageStart, pageEnd } = item.citation as Record<string, unknown>
  if (typeof id !== 'string' || !id || typeof documentId !== 'string' || documentId !== item.documentId
    || typeof revisionId !== 'string' || revisionId !== item.revisionId || !Number.isSafeInteger(pageStart)
    || Number(pageStart) < 1 || (pageEnd != null && !Number.isSafeInteger(pageEnd))
    || Number(item.page) < Number(pageStart) || Number(item.page) > Number(pageEnd ?? pageStart)) return
  return { id, documentId, revisionId, pageStart: Number(pageStart), pageEnd: pageEnd == null ? undefined : Number(pageEnd) }
}

export function figureSources(figure: FigureAsset, citations: Citation[]) {
  if (!figure.revisionId) return []
  const candidates = citations.filter(item => item.documentId === figure.documentId && item.revisionId === figure.revisionId
    && item.pageStart && figure.page >= item.pageStart && figure.page <= (item.pageEnd ?? item.pageStart))
  // 文档页按片段 ID 和页段重新判定唯一性。重复 ID 不提供会落空的链接。
  return candidates.filter(item => candidates.filter(other => other.id === item.id).length === 1)
}

export function readFigure(value: unknown): FigureAsset | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return
  const item = value as Record<string, unknown>
  if (![item.figureId, item.documentId].every(id => typeof id === 'string' && /^[A-Za-z0-9_-]{1,200}$/.test(id))
    || !Number.isSafeInteger(item.page) || Number(item.page) < 1 || typeof item.caption !== 'string' || !item.caption.trim()
    || !(figureUrl(item.url) || ((item.url == null || item.url === '') && ['loading','fallback'].includes(String(item.mediaStatus))))) return
  if (item.expiresAt !== undefined && (typeof item.expiresAt !== 'string' || !Number.isFinite(Date.parse(item.expiresAt)))) return
  return { citation: readFigureCitation(item), figureId: item.figureId as string, documentId: item.documentId as string, page: Number(item.page), caption: item.caption,
    url: typeof item.url === 'string' ? displayUrl(item.url) : '', mediaStatus: item.mediaStatus === 'loading' || item.mediaStatus === 'fallback' ? item.mediaStatus : 'ready', ...(typeof item.expiresAt === 'string' ? { expiresAt: item.expiresAt } : {}),
    ...(typeof item.documentTitle === 'string' ? { documentName: item.documentTitle } : typeof item.documentName === 'string' ? {documentName: item.documentName} : {}),
    ...(typeof item.revisionId === 'string' ? { revisionId: item.revisionId } : {}) }
}

export function readFigureSignature(value: unknown): { url: string; expiresAt?: string } {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('图示续签响应无效')
  const item = value as Record<string, unknown>
  if (!figureUrl(item.url) || (item.expiresAt !== undefined && (typeof item.expiresAt !== 'string'
    || !Number.isFinite(Date.parse(item.expiresAt)) || Date.parse(item.expiresAt) <= Date.now()))) throw new Error('图示签名已失效')
  return { url: displayUrl(item.url), ...(typeof item.expiresAt === 'string' ? { expiresAt: item.expiresAt } : {}) }
}

export function figureExpired(figure: Pick<FigureAsset, 'expiresAt'>): boolean {
  return figure.expiresAt !== undefined && Date.parse(figure.expiresAt) <= Date.now()
}

export function orderFigureBlocks<BlockType extends { type: string }>(blocks: BlockType[]): BlockType[] {
  if (!blocks.some(block => block.type === 'figure_gallery')) return blocks
  return [...blocks.filter(block => block.type === 'text'), ...blocks.filter(block => block.type === 'figure_gallery'),
    ...blocks.filter(block => block.type !== 'text' && block.type !== 'figure_gallery')]
}

export function figureReferences(text: string, figures: FigureAsset[]): string {
  return figures.map((figure, index) => ({ figure, number: index + 1 })).filter(item => item.figure.url).sort((left, right) => right.figure.url.length - left.figure.url.length)
    .reduce((content, { figure, number }) => content.split(figure.url).join(`[图 ${number} · P.${figure.page}]`), text)
}
