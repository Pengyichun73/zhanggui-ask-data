import { scopedStorageKey } from './storage-scope'
import type { Mode } from '../types'

const prefix = () => scopedStorageKey('zhanggui.draft.v1') + ':'
export function readDrafts() {
  const result: { id: string; mode: Mode; text: string; creating: boolean; sessionId?: string }[] = []
  try {
    const start = prefix()
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)
      if (!key?.startsWith(start)) continue
      const id = key.slice(start.length)
      if (!/^[a-zA-Z0-9_-]{1,128}$/.test(id)) continue
      try {
        const item = JSON.parse(localStorage.getItem(key) ?? 'null')
        if (typeof item?.text === 'string' && item.text && ['auto', 'analytics', 'knowledge', 'service'].includes(item.mode)) {
          result.push({ id, mode: item.mode, text: item.text, creating: item.creating === true,
            sessionId: typeof item.sessionId === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(item.sessionId)
              ? item.sessionId : undefined })
        }
      } catch {}
    }
  } catch {}
  return result
}

export function storeDraft(id: string, mode: Mode, text: string, sessionId?: string, creating = false) {
  try {
    const key = prefix() + id
    if (text) localStorage.setItem(key, JSON.stringify({ mode, text, sessionId, creating }))
    else localStorage.removeItem(key)
    return true
  } catch { return false }
}
