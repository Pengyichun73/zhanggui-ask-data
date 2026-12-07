import type { Block, Run } from '../types'
import type { StreamEvent } from './api'
import { normalizeResultBlocks } from './result-contract'


export function applyContentEvent(current: Run, event: StreamEvent): Run {
  const payload = event.payload
  const attempt = typeof payload.attempt === 'number' ? payload.attempt : current.deliveryAttempt ?? 0
  if (attempt < (current.deliveryAttempt ?? 0)) return current
  if (event.type === 'blocks.reset') return { ...current, blocks: [], deliveryVersions: {}, deliveryAttempt: attempt }
  const identifier = payload.block_id
  const version = payload.version
  if (typeof identifier !== 'string' || !identifier || identifier.length > 128 || !Number.isSafeInteger(version) || Number(version) < 1) {
    throw new Error('增量结果标识或版本无效，请恢复任务快照。')
  }
  const versions = attempt === current.deliveryAttempt ? current.deliveryVersions ?? {} : {}
  if (Number(version) <= (versions[identifier] ?? 0)) return current
  const blocks = attempt === current.deliveryAttempt ? [...current.blocks] : []
  const position = blocks.findIndex(block => block.id === identifier)
  if (event.type === 'block.invalidated') {
    if (position >= 0) blocks.splice(position, 1)
  } else {
    let block: Block
    if (event.type === 'content.delta') {
      const previous = position >= 0 ? blocks[position] : undefined
      if (previous && previous.type !== 'text') throw new Error('正文增量与原结果块类型冲突。')
      const text = previous?.type === 'text' ? previous.text : ''
      if (payload.offset_unit !== 'codepoint' || [...text].length !== payload.offset || typeof payload.text !== 'string'
        || text.length + payload.text.length > 128000) throw new Error('正文增量存在缺口，请恢复任务快照。')
      block = { type: 'text', text: text + payload.text, deliveryState: 'streaming' }
    } else {
      const normalized = normalizeResultBlocks([payload.block])
      const value = normalized[0]
      if (!value || value.type === 'unsupported') throw new Error('增量结果块格式无效。')
      block = { ...value, deliveryState: 'completed' }
    }
    block = { ...block, id: identifier, order: typeof payload.order === 'number' ? payload.order : 0, deliveryVersion: Number(version) }
    if (position < 0) blocks.push(block)
    else blocks[position] = block
  }
  blocks.sort((first, second) => (first.order ?? 0) - (second.order ?? 0) || (first.id ?? '').localeCompare(second.id ?? ''))
  return { ...current, blocks, deliveryAttempt: attempt, deliveryVersions: { ...versions, [identifier]: Number(version) } }
}
