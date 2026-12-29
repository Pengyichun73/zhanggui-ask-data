import type { Block, Session } from '../types'

export const MAX_CHAT_TOKENS = 36_000

export type TokenBudgetLevel = 'ok' | 'warn' | 'critical' | 'exceeded'

export interface SessionTokenBudget {
  userTokens: number
  assistantTokens: number
  historyTokens: number
  draftTokens: number
  totalTokens: number
  limit: number
  remaining: number
  ratio: number
  percent: number
  level: TokenBudgetLevel
}

const CJK_RE = /[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]/g
const LATIN_WORD_RE = /[A-Za-z0-9_]+/g

export function estimateTextTokens(text: string): number {
  if (!text) return 0
  const cjkMatches = text.match(CJK_RE)
  const cjkCount = cjkMatches ? cjkMatches.length : 0
  const withoutCjk = text.replace(CJK_RE, ' ')
  const latinMatches = withoutCjk.match(LATIN_WORD_RE)
  let latinTokens = 0
  if (latinMatches) {
    for (const word of latinMatches) {
      latinTokens += Math.max(1, Math.ceil(word.length / 4))
    }
  }
  const remainder = withoutCjk.replace(LATIN_WORD_RE, '').replace(/\s+/g, '')
  return Math.ceil(cjkCount * 1.5 + latinTokens + remainder.length * 0.5)
}

export function estimateBlockTokens(block: Block): number {
  if (!block || typeof block !== 'object') return 0
  switch (block.type) {
    case 'text':
      return estimateTextTokens(block.text)
    case 'citation':
      return (
        estimateTextTokens(block.citation.title) +
        estimateTextTokens(block.citation.section) +
        estimateTextTokens(block.citation.text) +
        8
      )
    case 'table': {
      const head = block.columns.map(col => col.label).join(' ')
      const body = block.rows
        .slice(0, 60)
        .map(row => block.columns.map(col => String(row[col.key] ?? '')).join(' '))
        .join('\n')
      return estimateTextTokens(head) + estimateTextTokens(body) + 12
    }
    case 'artifact':
      return estimateTextTokens(block.name) + estimateTextTokens(block.content) + 10
    case 'options':
      return estimateTextTokens(block.prompt ?? '') + estimateTextTokens(JSON.stringify(block.options ?? [])) + 6
    case 'chart':
      return estimateTextTokens(JSON.stringify(block.series ?? [])) + 16
    default:
      try {
        return estimateTextTokens(JSON.stringify(block))
      } catch {
        return 0
      }
  }
}

export function estimateSessionTokenBudget(
  target: Pick<Session, 'messages' | 'draft'>,
  draftOverride?: string,
): SessionTokenBudget {
  let userTokens = 0
  let assistantTokens = 0

  for (const message of target.messages) {
    let messageTokens = 4
    for (const block of message.blocks) {
      messageTokens += estimateBlockTokens(block)
    }
    if (message.role === 'user') userTokens += messageTokens
    else assistantTokens += messageTokens
  }

  const historyTokens = userTokens + assistantTokens
  const draftTokens = estimateTextTokens(draftOverride ?? target.draft ?? '')
  const totalTokens = historyTokens + draftTokens
  const remaining = Math.max(0, MAX_CHAT_TOKENS - totalTokens)
  const ratio = MAX_CHAT_TOKENS > 0 ? totalTokens / MAX_CHAT_TOKENS : 0
  const percent = Math.round(ratio * 1000) / 10

  let level: TokenBudgetLevel = 'ok'
  if (totalTokens > MAX_CHAT_TOKENS) level = 'exceeded'
  else if (ratio >= 0.9) level = 'critical'
  else if (ratio >= 0.7) level = 'warn'

  return {
    userTokens,
    assistantTokens,
    historyTokens,
    draftTokens,
    totalTokens,
    limit: MAX_CHAT_TOKENS,
    remaining,
    ratio,
    percent,
    level,
  }
}

export function formatTokenCount(count: number): string {
  if (count >= 1000) {
    const k = count / 1000
    return `${k >= 10 ? k.toFixed(0) : k.toFixed(1)}K`
  }
  return count.toLocaleString('en-US')
}
