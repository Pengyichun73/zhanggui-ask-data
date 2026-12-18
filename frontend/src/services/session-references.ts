import { scopedStorageKey } from './storage-scope'
import type { Mode } from '../types'

export interface SessionReference {
  localId: string
  mode: Mode
  sessionId: string
  runId?: string
  caseId?: string
}

export interface ReferenceOptions {
  signal?: AbortSignal
  onReference?: (sessionId: string, runId?: string, caseId?: string) => void
}

const storageKey = 'zhanggui.session-references.v1'
const identifier = /^[A-Za-z0-9_-]{1,128}$/
let references: SessionReference[] | undefined

function parseReference(value: unknown): SessionReference | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const item = value as Record<string, unknown>
  if (typeof item.localId !== 'string' || !identifier.test(item.localId)
    || typeof item.sessionId !== 'string' || !identifier.test(item.sessionId)
    || !['auto', 'analytics', 'knowledge', 'service'].includes(String(item.mode))) return null
  for (const field of ['runId', 'caseId']) {
    if (item[field] !== undefined && (typeof item[field] !== 'string' || !identifier.test(item[field] as string))) return null
  }
  return { localId: item.localId, mode: item.mode as Mode, sessionId: item.sessionId,
    ...(typeof item.runId === 'string' ? { runId: item.runId } : {}),
    ...(typeof item.caseId === 'string' ? { caseId: item.caseId } : {}) }
}

function persist(): void {
  try { localStorage.setItem(scopedStorageKey(storageKey), JSON.stringify({ version: 1, references })) } catch {}
}

export function listSessionReferences(localId?: string): SessionReference[] {
  if (!references) {
    references = []
    try {
      const raw = localStorage.getItem(scopedStorageKey(storageKey))
      if (raw && raw.length <= 128 * 1024) {
        const data = JSON.parse(raw)
        if (data?.version === 1 && Array.isArray(data.references)) {
          for (const value of data.references.slice(-100)) {
            const item = parseReference(value)
            if (item) references = [...references.filter(prior => prior.localId !== item.localId || prior.mode !== item.mode), item]
          }
        }
      }
    } catch {}
    try {
      const legacyPrefix = 'zhanggui.service.session:'
      for (let index = 0; index < sessionStorage.length; index++) {
        const key = sessionStorage.key(index)
        if (!key?.startsWith(legacyPrefix)) continue
        const item = parseReference({ localId: key.slice(legacyPrefix.length), mode: 'service', sessionId: sessionStorage.getItem(key) })
        if (item && !references.some(prior => prior.localId === item.localId && prior.mode === item.mode)) references.push(item)
      }
      references = references.slice(-100)
    } catch {}
    persist()
  }
  return references.filter(item => !localId || item.localId === localId).map(item => ({ ...item }))
}

export function saveSessionReference(value: SessionReference): void {
  listSessionReferences()
  const item = parseReference(value)
  if (!item) return
  references = [...references!.filter(prior => prior.localId !== item.localId || prior.mode !== item.mode), item].slice(-100)
  persist()
}

export function removeSessionReference(localId: string, mode: Mode): void {
  listSessionReferences()
  references = references!.filter(item => item.localId !== localId || item.mode !== mode)
  persist()
}
