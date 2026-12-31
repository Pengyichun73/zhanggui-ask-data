import { scopedStorageKey } from './storage-scope'

export interface SessionMetaRecord {
  pinned?: boolean
  customTitle?: string
  updatedAt?: number
}

export interface MessageFeedbackRecord {
  rating: 'up' | 'down'
  reason?: 'missing_citation' | 'inaccurate' | 'incomplete' | 'other'
  comment?: string
  createdAt: number
}

interface WorkspaceStoreBlob {
  meta: Record<string, SessionMetaRecord>
  deleted: string[]
  feedback: Record<string, MessageFeedbackRecord>
}

const STORAGE_KEY = 'zhanggui.workspace.session-meta.v1'

function readBlob(): WorkspaceStoreBlob {
  try {
    const raw = window.localStorage.getItem(scopedStorageKey(STORAGE_KEY))
    if (!raw) return { meta: {}, deleted: [], feedback: {} }
    const parsed = JSON.parse(raw) as Partial<WorkspaceStoreBlob>
    return {
      meta: parsed.meta && typeof parsed.meta === 'object' ? parsed.meta : {},
      deleted: Array.isArray(parsed.deleted) ? parsed.deleted : [],
      feedback: parsed.feedback && typeof parsed.feedback === 'object' ? parsed.feedback : {},
    }
  } catch {
    return { meta: {}, deleted: [], feedback: {} }
  }
}

function writeBlob(blob: WorkspaceStoreBlob) {
  try {
    window.localStorage.setItem(scopedStorageKey(STORAGE_KEY), JSON.stringify(blob))
  } catch {
    // Ignore quota/storage errors in private browsing mode
  }
}

export const workspaceSessionClient = {
  getAllMeta(): Record<string, SessionMetaRecord> {
    return readBlob().meta
  },
  getDeletedIds(): Set<string> {
    return new Set(readBlob().deleted)
  },
  togglePin(sessionId: string): boolean {
    const blob = readBlob()
    const current = blob.meta[sessionId] ?? {}
    const nextPinned = !current.pinned
    blob.meta[sessionId] = { ...current, pinned: nextPinned, updatedAt: Date.now() }
    writeBlob(blob)
    return nextPinned
  },
  rename(sessionId: string, title: string): void {
    const clean = title.trim().slice(0, 80)
    if (!clean) return
    const blob = readBlob()
    const current = blob.meta[sessionId] ?? {}
    blob.meta[sessionId] = { ...current, customTitle: clean, updatedAt: Date.now() }
    writeBlob(blob)
  },
  markDeleted(sessionId: string): void {
    const blob = readBlob()
    if (!blob.deleted.includes(sessionId)) blob.deleted.push(sessionId)
    delete blob.meta[sessionId]
    writeBlob(blob)
  },
  touch(sessionId: string): void {
    const blob = readBlob()
    const current = blob.meta[sessionId] ?? {}
    blob.meta[sessionId] = { ...current, updatedAt: Date.now() }
    writeBlob(blob)
  },
  saveFeedback(messageId: string, record: Omit<MessageFeedbackRecord, 'createdAt'>): MessageFeedbackRecord {
    const blob = readBlob()
    const saved: MessageFeedbackRecord = { ...record, createdAt: Date.now() }
    blob.feedback[messageId] = saved
    writeBlob(blob)
    return saved
  },
  getFeedback(messageId: string): MessageFeedbackRecord | undefined {
    return readBlob().feedback[messageId]
  },
}
