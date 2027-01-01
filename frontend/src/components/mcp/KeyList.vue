<script setup lang="ts">
import { ref } from 'vue'
import type { McpKey, McpKeyCounts } from '../../services/mcp'
import MotionModal from '../ui/MotionModal.vue'

defineProps<{
  keys: McpKey[]
  counts: McpKeyCounts
  statusFilter: 'all' | 'active' | 'revoked' | 'expired'
  searchQuery: string
  page: number
  totalPages: number
  total: number
  busy: boolean
  loading: boolean
}>()

const pendingRevoke = defineModel<McpKey>('pendingRevoke')
const pendingDelete = ref<McpKey>()
const confirmPurge = ref(false)

const emit = defineEmits<{
  'update:statusFilter': [value: 'all' | 'active' | 'revoked' | 'expired']
  'update:searchQuery': [value: string]
  'pageChange': [next: number]
  revoke: []
  delete: [key: McpKey]
  purge: []
}>()

function statusLabel(key: McpKey) {
  if (key.revoked_at || key.status === 'revoked') return '已撤销'
  if (key.active && key.status !== 'expired') return '有效'
  return '已过期'
}

function isInactive(key: McpKey) {
  return Boolean(key.revoked_at || !key.active || key.status === 'revoked' || key.status === 'expired')
}

function confirmDeleteKey() {
  if (!pendingDelete.value) return
  emit('delete', pendingDelete.value)
  pendingDelete.value = undefined
}

function confirmPurgeAll() {
  emit('purge')
  confirmPurge.value = false
}
</script>

<template>
  <div class="key-list">
    <div class="kl-toolbar">
      <div class="kl-tabs" role="group" aria-label="密钥状态筛选">
        <button
          v-for="tab in ([
            { value: 'all', label: '全部', count: counts.all },
            { value: 'active', label: '有效', count: counts.active },
            { value: 'revoked', label: '已撤销', count: counts.revoked },
            { value: 'expired', label: '已过期', count: counts.expired },
          ] as const)"
          :key="tab.value"
          type="button"
          :aria-pressed="statusFilter === tab.value"
          :class="['kl-tab', { 'is-active': statusFilter === tab.value }]"
          @click="emit('update:statusFilter', tab.value)"
        >
          <span>{{ tab.label }}</span>
          <span class="kl-count mono">{{ tab.count }}</span>
        </button>
      </div>
      <div class="kl-actions-right">
        <input
          :value="searchQuery"
          type="search"
          class="kl-search"
          placeholder="筛选名称或前缀…"
          aria-label="筛选密钥名称或前缀"
          @input="emit('update:searchQuery', ($event.target as HTMLInputElement).value)"
        />
        <button
          v-if="counts.revoked + counts.expired > 0"
          type="button"
          class="kl-purge-btn"
          :disabled="busy || loading"
          @click="confirmPurge = true"
        >
          清理失效 ({{ counts.revoked + counts.expired }})
        </button>
      </div>
    </div>

    <div v-if="!keys.length" class="empty-hint-box">
      <p class="muted-small">当前筛选条件下暂无 API Key。</p>
    </div>

    <div v-else class="kl-items">
      <article
        v-for="key in keys"
        :key="key.id"
        :class="['key-item', { 'is-revoked': isInactive(key) }]"
      >
        <div class="key-meta">
          <div class="key-title-row">
            <strong>{{ key.label }}</strong>
            <span :class="['badge', isInactive(key) ? 'danger' : 'success']">
              {{ statusLabel(key) }}
            </span>
          </div>
          <p class="key-prefix">
            <code>{{ key.key_prefix }}…</code> · 到期（UTC）：<time class="mono">{{ key.expires_at }}</time>
          </p>
          <div class="scope-tags">
            <span v-for="scope in key.scopes" :key="scope" class="badge">{{ scope }}</span>
          </div>
        </div>
        <div class="key-row-actions">
          <button
            v-if="isInactive(key)"
            class="button secondary danger-action"
            type="button"
            :disabled="busy || loading"
            @click="pendingDelete = key"
          >
            删除
          </button>
          <button
            v-else
            class="button secondary danger-action"
            type="button"
            :disabled="busy || loading"
            @click="pendingRevoke = key"
          >
            撤销
          </button>
        </div>
      </article>
    </div>

    <nav v-if="total > 0" class="kl-pager" aria-label="密钥分页">
      <span class="kl-pager-info mono">第 {{ page }} / {{ Math.max(1, totalPages) }} 页 · 共 {{ total }} 条</span>
      <div class="kl-pager-btns">
        <button type="button" class="button secondary" :disabled="busy || loading || page <= 1" @click="emit('pageChange', page - 1)">上一页</button>
        <button type="button" class="button secondary" :disabled="busy || loading || page >= totalPages" @click="emit('pageChange', page + 1)">下一页</button>
      </div>
    </nav>
  </div>

  <MotionModal :open="!!pendingRevoke" labelled-by="revoke-heading" @close="pendingRevoke = undefined">
    <section class="confirm-panel">
      <h2 id="revoke-heading">撤销 Key？</h2>
      <p>撤销“{{ pendingRevoke?.label }}”后，持有者将无法继续通过该 Key 读取。</p>
      <div class="inline-actions">
        <button class="button secondary" type="button" autofocus @click="pendingRevoke = undefined">取消</button>
        <button class="button danger-action" type="button" :disabled="busy || loading" @click="emit('revoke')">确认撤销</button>
      </div>
    </section>
  </MotionModal>

  <MotionModal :open="!!pendingDelete" labelled-by="delete-key-heading" @close="pendingDelete = undefined">
    <section class="confirm-panel">
      <h2 id="delete-key-heading">永久删除失效密钥？</h2>
      <p>确认删除“{{ pendingDelete?.label }}”？删除后该记录将从密钥列表中永久移除，无法恢复。</p>
      <div class="inline-actions">
        <button class="button secondary" type="button" autofocus @click="pendingDelete = undefined">取消</button>
        <button class="button danger-action" type="button" :disabled="busy || loading" @click="confirmDeleteKey">确认删除</button>
      </div>
    </section>
  </MotionModal>

  <MotionModal :open="confirmPurge" labelled-by="purge-keys-heading" @close="confirmPurge = false">
    <section class="confirm-panel">
      <h2 id="purge-keys-heading">一键清理全部失效密钥？</h2>
      <p>将永久删除当前账号下所有已撤销和已过期的密钥（共 {{ counts.revoked + counts.expired }} 把），有效密钥不受影响。</p>
      <div class="inline-actions">
        <button class="button secondary" type="button" autofocus @click="confirmPurge = false">取消</button>
        <button class="button danger-action" type="button" :disabled="busy || loading" @click="confirmPurgeAll">确认清理</button>
      </div>
    </section>
  </MotionModal>
</template>

<style scoped>
.key-list { container: key-list / inline-size; display: grid; grid-template-columns: minmax(0, 1fr); overflow-wrap: anywhere; gap: 12px; }
.kl-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.kl-tabs { display: inline-flex; flex-wrap: wrap; gap: 4px; padding: 3px; border-radius: 9px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); }
.kl-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 13px;
  font-weight: 500;
  padding: 5px 9px;
  border-radius: 6px;
  cursor: pointer;
}
.kl-tab.is-active { background: var(--color-surface); color: var(--color-primary); font-weight: 600; box-shadow: var(--shadow-card); }
.kl-count { font-size: 13px; opacity: 0.78; }
.kl-actions-right { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.kl-search {
  height: 30px;
  width: 148px;
  padding: 0 9px;
  font-size: 13px;
  border-radius: 7px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
}
.kl-search:focus { outline: none; border-color: var(--color-primary); box-shadow: 0 0 0 2px color-mix(in srgb, var(--color-primary) 16%, transparent); }
.kl-purge-btn {
  height: 30px;
  padding: 0 10px;
  border-radius: 7px;
  border: 1px solid var(--color-danger-border);
  background: var(--color-danger-bg);
  color: var(--color-danger);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}
.kl-items { display: grid; gap: 9px; }
.key-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 11px 13px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
.key-item.is-revoked { opacity: 0.78; }
.key-meta { display: grid; gap: 4px; min-width: 0; }
.key-title-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.key-prefix { margin: 0; font-size: 13px; color: var(--color-secondary); }
.scope-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.key-row-actions { flex-shrink: 0; }
.kl-pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--color-border);
}
.kl-pager-info { font-size: 13px; color: var(--color-secondary); }
.kl-pager-btns { display: flex; gap: 6px; }
.empty-hint-box { padding: 24px 14px; text-align: center; border: 1px dashed var(--color-border-strong); border-radius: 10px; }
.mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
@container key-list (max-width: 560px) {
  .key-item { flex-direction: column; align-items: stretch; }
  .kl-actions-right, .kl-search { width: 100%; min-width: 0; }
  .kl-search { font-size: 16px; }
  .kl-pager-btns, .scope-tags { flex-wrap: wrap; }
  .scope-tags .badge { white-space: normal; }
  .kl-search, .kl-tab, .kl-purge-btn, .button { height: auto; min-height: 44px; white-space: normal; }
}
</style>
