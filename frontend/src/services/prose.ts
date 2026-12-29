import type { CitationSegment } from './citations'

export type ProseInlineToken =
  | { kind: 'text'; text: string; key: string }
  | { kind: 'code'; text: string; key: string }
  | { kind: 'strong'; text: string; key: string }
  | { kind: 'citation'; segment: CitationSegment; key: string }

export type ProseBlock =
  | { kind: 'heading'; level: 1 | 2 | 3; tokens: ProseInlineToken[]; key: string }
  | { kind: 'paragraph'; tokens: ProseInlineToken[]; key: string }
  | { kind: 'blockquote'; lines: ProseInlineToken[][]; key: string }
  | { kind: 'list'; ordered: boolean; items: ProseInlineToken[][]; key: string }
  | { kind: 'code'; language: string; code: string; key: string }

function tokenizeInline(segments: CitationSegment[], baseKey: string): ProseInlineToken[] {
  const tokens: ProseInlineToken[] = []
  let idx = 0
  for (const seg of segments) {
    if (seg.citation && seg.number) {
      tokens.push({ kind: 'citation', segment: seg, key: `${baseKey}-c-${seg.offset}` })
      continue
    }
    const raw = seg.text
    const pattern = /`([^`\n]+)`|\*\*([^*\n]+)\*\*/g
    let last = 0
    let match: RegExpExecArray | null
    while ((match = pattern.exec(raw)) !== null) {
      if (match.index > last) {
        tokens.push({ kind: 'text', text: raw.slice(last, match.index), key: `${baseKey}-t-${idx++}` })
      }
      if (match[1] !== undefined) {
        tokens.push({ kind: 'code', text: match[1], key: `${baseKey}-k-${idx++}` })
      } else if (match[2] !== undefined) {
        tokens.push({ kind: 'strong', text: match[2], key: `${baseKey}-s-${idx++}` })
      }
      last = match.index + match[0].length
    }
    if (last < raw.length) {
      tokens.push({ kind: 'text', text: raw.slice(last), key: `${baseKey}-t-${idx++}` })
    }
  }
  return tokens
}

interface SegmentLine {
  raw: string
  offset: number
  segments: CitationSegment[]
}

function splitSegmentsByLine(segments: CitationSegment[]): SegmentLine[] {
  const lines: SegmentLine[] = []
  let currentSegs: CitationSegment[] = []
  let currentRaw = ''
  let lineOffset = segments[0]?.offset ?? 0

  const flush = (nextOffset: number) => {
    lines.push({ raw: currentRaw, offset: lineOffset, segments: currentSegs })
    currentSegs = []
    currentRaw = ''
    lineOffset = nextOffset
  }

  for (const seg of segments) {
    if (seg.citation && seg.number) {
      currentSegs.push(seg)
      currentRaw += seg.text
      continue
    }
    const parts = seg.text.split('\n')
    let cursor = seg.offset
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i] ?? ''
      if (part.length) {
        currentSegs.push({ text: part, offset: cursor })
        currentRaw += part
      }
      cursor += part.length
      if (i < parts.length - 1) {
        cursor += 1
        flush(cursor)
      }
    }
  }
  lines.push({ raw: currentRaw, offset: lineOffset, segments: currentSegs })
  return lines
}

function sliceLineSegments(line: SegmentLine, stripChars: number): CitationSegment[] {
  if (stripChars <= 0) return line.segments
  let remaining = stripChars
  const result: CitationSegment[] = []
  for (const seg of line.segments) {
    if (remaining <= 0) {
      result.push(seg)
      continue
    }
    if (seg.citation) {
      result.push(seg)
      remaining = 0
      continue
    }
    if (seg.text.length <= remaining) {
      remaining -= seg.text.length
      continue
    }
    result.push({ text: seg.text.slice(remaining), offset: seg.offset + remaining })
    remaining = 0
  }
  return result
}

export function parseProseBlocks(segments: CitationSegment[]): ProseBlock[] {
  if (!segments.length) return []
  const lines = splitSegmentsByLine(segments)
  const blocks: ProseBlock[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]!
    const trimmed = line.raw.trim()

    if (!trimmed) {
      i++
      continue
    }

    const fenceMatch = /^ {0,3}(`{3,}|~{3,})([^\n]*)$/.exec(line.raw)
    if (fenceMatch) {
      const fenceChar = fenceMatch[1]![0]!
      const fenceLen = fenceMatch[1]!.length
      const language = (fenceMatch[2] ?? '').trim().split(/\s+/)[0] ?? ''
      const closeRe = new RegExp(`^ {0,3}${fenceChar}{${fenceLen},}[ \t]*$`)
      const startOffset = line.offset
      const codeLines: string[] = []
      i++
      while (i < lines.length && !closeRe.test(lines[i]!.raw)) {
        codeLines.push(lines[i]!.raw)
        i++
      }
      if (i < lines.length) i++
      blocks.push({ kind: 'code', language, code: codeLines.join('\n'), key: `code-${startOffset}` })
      continue
    }

    const headingMatch = /^(#{1,3})\s+(.+)$/.exec(line.raw)
    if (headingMatch) {
      const level = headingMatch[1]!.length as 1 | 2 | 3
      const prefixLen = headingMatch[1]!.length + (line.raw.slice(headingMatch[1]!.length).match(/^\s+/)?.[0].length ?? 1)
      blocks.push({
        kind: 'heading',
        level,
        tokens: tokenizeInline(sliceLineSegments(line, prefixLen), `h-${line.offset}`),
        key: `h-${line.offset}`,
      })
      i++
      continue
    }

    if (/^>\s?/.test(line.raw)) {
      const startOffset = line.offset
      const quoteLines: ProseInlineToken[][] = []
      while (i < lines.length && /^>\s?/.test(lines[i]!.raw)) {
        const cur = lines[i]!
        const prefix = /^>\s?/.exec(cur.raw)![0].length
        quoteLines.push(tokenizeInline(sliceLineSegments(cur, prefix), `q-${cur.offset}`))
        i++
      }
      blocks.push({ kind: 'blockquote', lines: quoteLines, key: `q-${startOffset}` })
      continue
    }

    const ulMatch = /^\s*[-*•]\s+/.exec(line.raw)
    if (ulMatch) {
      const startOffset = line.offset
      const items: ProseInlineToken[][] = []
      while (i < lines.length) {
        const cur = lines[i]!
        const m = /^\s*[-*•]\s+/.exec(cur.raw)
        if (!m) break
        items.push(tokenizeInline(sliceLineSegments(cur, m[0].length), `ul-${cur.offset}`))
        i++
      }
      blocks.push({ kind: 'list', ordered: false, items, key: `ul-${startOffset}` })
      continue
    }

    const olMatch = /^\s*\d+[.)]\s+/.exec(line.raw)
    if (olMatch) {
      const startOffset = line.offset
      const items: ProseInlineToken[][] = []
      while (i < lines.length) {
        const cur = lines[i]!
        const m = /^\s*\d+[.)]\s+/.exec(cur.raw)
        if (!m) break
        items.push(tokenizeInline(sliceLineSegments(cur, m[0].length), `ol-${cur.offset}`))
        i++
      }
      blocks.push({ kind: 'list', ordered: true, items, key: `ol-${startOffset}` })
      continue
    }

    const startOffset = line.offset
    const paraSegs: CitationSegment[] = []
    while (i < lines.length) {
      const cur = lines[i]!
      if (!cur.raw.trim()) break
      if (/^ {0,3}(`{3,}|~{3,})/.test(cur.raw) || /^#{1,3}\s+/.test(cur.raw) || /^>\s?/.test(cur.raw) || /^\s*[-*•]\s+/.test(cur.raw) || /^\s*\d+[.)]\s+/.test(cur.raw)) {
        break
      }
      if (paraSegs.length) paraSegs.push({ text: '\n', offset: cur.offset - 1 })
      paraSegs.push(...cur.segments)
      i++
    }
    blocks.push({
      kind: 'paragraph',
      tokens: tokenizeInline(paraSegs, `p-${startOffset}`),
      key: `p-${startOffset}`,
    })
  }

  return blocks
}
