<script setup lang="ts">
import type { McpKey } from '../../services/mcp'
import MotionModal from '../ui/MotionModal.vue'

defineProps<{ keys: McpKey[]; busy: boolean; loading: boolean; cursor: string | null }>()
const pendingRevoke = defineModel<McpKey>('pendingRevoke')
const emit = defineEmits<{ more: []; revoke: [] }>()
</script>

<template>
  <div class="key-list">
    <h3>已有凭据（{{ keys.length }}）</h3>
    <div v-if="!keys.length" class="empty-hint-box">
      <p class="muted-small">暂无个人 API Key，可在上方创建第一把凭据。</p>
    </div>
    <article
      v-for="key in keys"
      :key="key.id"
      :class="['key-item', { 'is-revoked': !!key.revoked_at }]"
    >
      <div class="key-meta">
        <div class="key-title-row">
          <strong>{{ key.label }}</strong>
          <span :class="['badge', key.revoked_at ? 'danger' : key.active ? 'success' : '']">
            {{ key.revoked_at ? '已撤销' : key.active ? '有效' : '已过期' }}
          </span>
        </div>
        <p class="key-prefix">
          <code>{{ key.key_prefix }}…</code> · 到期（UTC）：<time class="mono">{{ key.expires_at }}</time>
        </p>
        <div class="scope-tags">
          <span v-for="scope in key.scopes" :key="scope" class="badge">{{ scope }}</span>
        </div>
      </div>
      <button
        class="button secondary danger-action"
        type="button"
        :disabled="busy || loading || !!key.revoked_at"
        @click="pendingRevoke = key"
      >
        {{ key.revoked_at ? '已撤销' : '撤销' }}
      </button>
    </article>
    <button v-if="cursor" class="button secondary" type="button" :disabled="busy || loading" @click="emit('more')">
      加载更多凭据
    </button>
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
</template>

<style scoped>
.key-list {
  display: grid;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}
.key-list h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text);
}
.key-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  background: var(--color-canvas);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
}
.key-item.is-revoked {
  opacity: 0.7;
}
.key-meta {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.key-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.key-prefix {
  margin: 0;
  font-size: 12px;
  color: var(--color-secondary);
}
.scope-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
</style>
