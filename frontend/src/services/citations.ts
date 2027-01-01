import type { Block, Citation, CitationReference, Message, Run, Session } from '../types'
import { figureReferences } from './figures'
import { normalizeResultBlocks } from './result-contract'

export function citationKey(citation: Pick<Citation, 'id' | 'documentId' | 'revisionId' | 'pageStart' | 'pageEnd'>): string {
  return JSON.stringify([citation.id, citation.documentId, citation.revisionId ?? null, citation.pageStart ?? null, citation.pageEnd ?? null])
}

export function documentHref(documentId: string, revisionId?: string, page?: number): string {
  if (!/^[a-f0-9]{64}$/i.test(documentId) || (revisionId !== undefined && !/^[a-f0-9]{64}$/i.test(revisionId))) return ''
  const params = new URLSearchParams()
  if (revisionId) params.set('revision_id', revisionId)
  if (Number.isSafeInteger(page) && page! > 0) params.set('page', String(page))
  return '/knowledge/documents/' + documentId + (params.size ? '?' + params : '')
}

export function citationDocumentHref(citation: Pick<Citation, 'documentId' | 'revisionId' | 'pageStart' | 'originRunId' | 'id'>): string {
  const path = documentHref(citation.documentId, citation.revisionId, citation.pageStart)
  if (!path) return '#/knowledge/library'
  if (!citation.revisionId || !citation.originRunId || !/^[a-z0-9_-]{1,128}$/i.test(citation.originRunId)) return '#/knowledge/library'
  return '#' + path + '&run_id=' + encodeURIComponent(citation.originRunId) + '&citation_id=' + encodeURIComponent(citation.id)
}

export function citationPages(citation: Citation): string {
  const start = citation.pageStart
  const end = citation.pageEnd
  const valid = (value: number | undefined): value is number => Number.isSafeInteger(value) && value! > 0
  if (valid(start) && valid(end) && end >= start) return start === end ? `第 ${start} 页` : `第 ${start}–${end} 页`
  if (valid(start)) return `第 ${start} 页`
  if (valid(end)) return `第 ${end} 页`
  return '未提供页码'
}

export type CitationSegment = { text: string; citation?: Citation; number?: number; offset: number }

export function citationSegments(text: string, references: CitationReference[] | undefined, citations: Citation[]): CitationSegment[] {
  if (!references?.length) return [{ text, offset: 0 }]
  const matches = new Map<string, Citation | null>()
  for (const citation of citations) {
    const key = citationKey(citation)
    const previous = matches.get(key)
    const same = previous && previous.title === citation.title && previous.section === citation.section && previous.text === citation.text
    matches.set(key, !matches.has(key) || same ? citation : null)
  }
  const numbers = new Map<number, Citation | null>()
  for (const reference of references ?? []) {
    if (!Number.isSafeInteger(reference.number) || reference.number < 1) continue
    const citation = matches.get(citationKey(reference)) ?? null
    const previous = numbers.get(reference.number)
    numbers.set(reference.number, !numbers.has(reference.number) || (previous && citation && citationKey(previous) === citationKey(citation)) ? citation : null)
  }
  const segments: CitationSegment[] = []
  let start = 0
  let cursor = 0
  function closingBracket(open: number, left: string, right: string): number {
    let depth = 0
    for (let index = open; index < text.length; index++) {
      if (text[index] === '\\') { index++; continue }
      if (text[index] === left) depth++
      if (text[index] === right && --depth === 0) return index
    }
    return text.length - 1
  }
  while (cursor < text.length && numbers.size) {
    if (cursor === 0 || text[cursor - 1] === '\n') {
      const fence = /^ {0,3}(`{3,}|~{3,})[^\n]*(?:\n|$)/.exec(text.slice(cursor))
      if (fence) {
        const end = new RegExp(`^ {0,3}${fence[1]![0]}{${fence[1]!.length},}[ \\t]*(?:\\n|$)`, 'gm')
        end.lastIndex = cursor + fence[0].length
        const close = end.exec(text)
        cursor = close ? end.lastIndex : text.length
        continue
      }
      if (/^(?: {4}|\t)/.test(text.slice(cursor))) {
        const end = text.indexOf('\n', cursor)
        cursor = end < 0 ? text.length : end + 1
        continue
      }
    }
    if (text[cursor] === '\\') { cursor += 2; continue }
    if (text[cursor] === '`') {
      const delimiter = /^`+/.exec(text.slice(cursor))![0]
      let end = text.indexOf(delimiter, cursor + delimiter.length)
      while (end >= 0 && (text[end - 1] === '`' || text[end + delimiter.length] === '`')) end = text.indexOf(delimiter, end + delimiter.length)
      cursor = end < 0 ? text.length : end + delimiter.length
      continue
    }
    const url = /^(?:https?:\/\/|www\.)[^\s]+|^<[^>\n]*>/.exec(text.slice(cursor))
    if (url) { cursor += url[0].length; continue }
    if (text[cursor] === '[' || text.slice(cursor, cursor + 2) === '![') {
      const open = text[cursor] === '!' ? cursor + 1 : cursor
      const close = closingBracket(open, '[', ']')
      const suffix = text[close + 1]
      if (suffix === '(' || suffix === '[') {
        cursor = closingBracket(close + 1, suffix, suffix === '(' ? ')' : ']') + 1
        continue
      }
      if (suffix === ':') {
        const end = text.indexOf('\n', close)
        cursor = end < 0 ? text.length : end + 1
        continue
      }
      const marker = /^\[([1-9]\d*)\]$/.exec(text.slice(cursor, close + 1))
      const number = marker ? Number(marker[1]) : undefined
      const citation = number === undefined ? undefined : numbers.get(number)
      if (citation) {
        if (cursor > start) segments.push({ text: text.slice(start, cursor), offset: start })
        segments.push({ text: text.slice(cursor, close + 1), citation, number, offset: cursor })
        start = close + 1
      }
      cursor = close + 1
      continue
    }
    cursor++
  }
  if (start < text.length || !segments.length) segments.push({ text: text.slice(start), offset: start })
  return segments
}

// 出现位置仅在视图层使用，不写回消息或更改原片段键。
export type PositionedCitation = Citation & { position?: { block: number; offset: number } }
export interface AnswerCitation extends PositionedCitation {
  sessionId: string
  messageId: string
  question: string
  occurrence: number
  occurrences: number
  latest: boolean
  ambiguous: boolean
}
export function markerKey(item: PositionedCitation): string {
  return JSON.stringify([citationKey(item), item.position?.block, item.position?.offset])
}
export function occurrenceKey(item: AnswerCitation): string {
  return JSON.stringify([item.sessionId, item.originRunId, item.messageId, markerKey(item)])
}

export function textMarkers(block: Extract<Block, { type: 'text' }>, citations: Citation[], index: number): CitationSegment[] {
  return citationSegments(block.text, block.citations, citations).map(segment => {
    if (!segment.citation) return segment
    const citation: PositionedCitation = {
      ...segment.citation, sourceNumber: segment.number, position: { block: index, offset: segment.offset },
    }
    return { ...segment, citation }
  })
}

export function messageOrigin(message: Message, run?: Run): string | undefined {
  if (run) return run.source === 'backend' ? run.backendRunId : undefined
  const id = message.runId
  return id && message.blocks.some(block => block.type === 'citation' && block.citation.originRunId === id) ? id : undefined
}

export function answerCitations(session: Session, runs: Run[]): AnswerCitation[] {
  const byId = new Map(runs.map(run => [run.id, run]))
  let question = ''
  const latest = session.messages.at(-1)
  const groups: AnswerCitation[][] = []
  for (const message of session.messages) {
    if (message.role === 'user') {
      question = message.blocks.flatMap(block => block.type === 'text' ? [block.text] : []).join(' ').trim()
      continue
    }
    const run = message.runId ? byId.get(message.runId) : undefined
    if (run?.readDenied || run?.displayFrozen || run?.status === 'cancelling' || (run?.sessionId && run.sessionId !== session.id)) continue
    if (!message.blocks.some(block => block.type === 'citation')) continue
    const origin = messageOrigin(message, run)
    const blocks = normalizeResultBlocks(message.blocks)
    const sources = blocks.flatMap(block => block.type === 'citation' ? [block.citation] : [])
    const figures = blocks.flatMap(block => block.type === 'figure_gallery' ? block.figures : [])
    const links = new Map<string, PositionedCitation[]>()
    let index = 0
    for (const block of blocks) {
      if (block.type !== 'text') continue
      const text = figureReferences(block.text, figures)
      for (const { citation } of textMarkers({ ...block, text }, sources, index++)) {
        if (!citation) continue
        const key = citationKey(citation)
        const positions = links.get(key) ?? []
        positions.push(citation)
        links.set(key, positions)
      }
    }
    const group: AnswerCitation[] = []
    for (const [key, source] of new Map(sources.map(source => [citationKey(source), source]))) {
      const ambiguous = sources.some(other => citationKey(other) === key
        && (source.text !== other.text || source.title !== other.title || source.section !== other.section))
      const positions = links.get(key) ?? [source]
      positions.forEach((item, idx) => group.push({
        ...item, sessionId: session.id, messageId: message.id, question, latest: message === latest, ambiguous,
        occurrence: idx + 1, occurrences: positions.length,
        originRunId: ambiguous ? undefined : origin,
      }))
    }
    group.sort((a, b) => (a.position?.block ?? Infinity) - (b.position?.block ?? Infinity)
      || (a.position?.offset ?? Infinity) - (b.position?.offset ?? Infinity))
    groups.push(group)
  }
  return groups.reverse().flat()
}
