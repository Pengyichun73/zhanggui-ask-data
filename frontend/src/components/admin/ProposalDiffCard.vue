<script setup lang="ts">
import StatusBadge, { type BadgeTone } from '../ui/StatusBadge.vue'
import type { Proposal } from '../../services/admin-proposals'

defineProps<{
  proposal: Proposal
  badgeTone: BadgeTone
  changedCount: number
  expired: boolean
  canConfirm: boolean
  busy: boolean
  reviewed: boolean
}>()

const emit = defineEmits<{
  'update:reviewed': [value: boolean]
  confirm: []
  reject: []
}>()
</script>

<template>
  <section class="proposal-diff-card">
    <header class="diff-head">
      <div>
        <span class="diff-eyebrow">{{ proposal.command_type }}</span>
        <h3>AI 受控变更提案 · 预计影响 {{ changedCount }} 项</h3>
      </div>
      <StatusBadge :tone="badgeTone" dot>
        {{ expired ? '已过期' : proposal.status }}
      </StatusBadge>
    </header>

    <div class="diff-table-wrap">
      <table v-if="proposal.command_type === 'catalog.variant_label.set'" class="diff-table">
        <thead>
          <tr><th>SKU</th><th>变更前（Before）</th><th>变更后（After）</th></tr>
        </thead>
        <tbody>
          <tr v-for="change in proposal.changes" :key="change.sku_id">
            <td class="mono">{{ change.sku_id }}</td>
            <td><del class="diff-before">{{ change.before ?? '未设置' }}</del></td>
            <td><ins class="diff-after">{{ change.after }}</ins></td>
          </tr>
        </tbody>
      </table>

      <table v-else class="diff-table">
        <thead>
          <tr><th>知识文档</th><th>目标 SKU</th><th>绑定状态</th></tr>
        </thead>
        <tbody>
          <tr v-for="(change, idx) in proposal.changes" :key="idx">
            <td>{{ change.document_title ?? change.document_id }}</td>
            <td class="mono">{{ change.sku_id ?? '未匹配到 SKU' }}</td>
            <td>
              <StatusBadge :tone="change.already_linked ? 'neutral' : change.sku_id ? 'success' : 'warning'">
                {{ change.already_linked ? '已绑定（跳过）' : change.sku_id ? '待新增绑定' : '无匹配目标' }}
              </StatusBadge>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer v-if="proposal.status === 'pending'" class="diff-footer">
      <label class="review-check">
        <input
          type="checkbox"
          :checked="reviewed"
          @change="emit('update:reviewed', ($event.target as HTMLInputElement).checked)"
        />
        <span>我已逐行核对上述变更内容，确认符合目录数据规范</span>
      </label>
      <div class="diff-actions">
        <button type="button" class="btn-danger-outline" :disabled="busy" @click="emit('reject')">驳回提案</button>
        <button
          type="button"
          class="btn-approve"
          :disabled="busy || expired || !reviewed || !canConfirm || changedCount === 0"
          @click="emit('confirm')"
        >
          确认写入正式库
        </button>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.proposal-diff-card { background: var(--color-surface); border: 1px solid var(--color-border); border-radius: var(--radius-panel); box-shadow: var(--shadow-card); overflow: hidden; }
.diff-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 16px 20px; background: var(--color-surface-subtle); border-bottom: 1px solid var(--color-border); }
.diff-eyebrow { display: block; font-family: var(--font-mono); font-size: 11px; color: var(--color-secondary); }
.diff-head h3 { margin: 2px 0 0; font-size: 16px; color: var(--color-text); }
.diff-table-wrap { overflow-x: auto; }
.diff-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.diff-table th { position: sticky; top: 0; text-align: left; padding: 10px 16px; background: var(--color-table-header); color: var(--color-secondary); font-size: 12.5px; font-weight: 600; border-bottom: 1px solid var(--color-border); }
.diff-table td { padding: 11px 16px; border-bottom: 1px solid var(--color-surface-subtle); overflow-wrap: anywhere; }
.diff-table .mono { font-family: var(--font-mono); font-size: 12px; color: var(--color-primary-hover); }
.diff-before { display: inline-block; background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); padding: 2px 7px; border-radius: 5px; text-decoration: line-through; }
.diff-before::before { content: "− "; font-weight: 700; text-decoration: none; display: inline-block; margin-right: 2px; }
.diff-after { display: inline-block; background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); padding: 2px 7px; border-radius: 5px; text-decoration: none; font-weight: 600; }
.diff-after::before { content: "+ "; font-weight: 700; }
.diff-footer { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 20px; background: var(--color-surface-subtle); border-top: 1px solid var(--color-border); }
.review-check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--color-secondary); cursor: pointer; }
.diff-actions { display: flex; gap: 10px; }
.btn-danger-outline { padding: 8px 14px; border: 1px solid var(--color-danger-border); border-radius: var(--radius-control); background: var(--color-surface); color: var(--color-danger); font-size: 13px; font-weight: 600; cursor: pointer; transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.btn-danger-outline:hover:not(:disabled) { background: var(--color-danger-bg); border-color: var(--color-danger); }
.btn-approve { padding: 8px 16px; border: 0; border-radius: var(--radius-control); background: var(--color-primary); color: var(--color-on-primary); font-size: 13px; font-weight: 600; cursor: pointer; transition: background-color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
.btn-approve:hover:not(:disabled) { background: var(--color-primary-hover); }
.btn-approve:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
