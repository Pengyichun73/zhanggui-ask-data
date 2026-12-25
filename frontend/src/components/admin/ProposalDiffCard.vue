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
.proposal-diff-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; }
.diff-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 16px 20px; background: #f8fafc; border-bottom: 1px solid #e2e8f0; }
.diff-eyebrow { display: block; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: #64748b; }
.diff-head h3 { margin: 2px 0 0; font-size: 16px; color: #0f172a; }
.diff-table-wrap { overflow-x: auto; }
.diff-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.diff-table th { text-align: left; padding: 10px 16px; background: #f8fafc; color: #475569; border-bottom: 1px solid #e2e8f0; }
.diff-table td { padding: 11px 16px; border-bottom: 1px solid #f1f5f9; }
.diff-table .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: #1e3a8a; }
.diff-before { background: #fef2f2; color: #b91c1c; padding: 2px 6px; border-radius: 4px; text-decoration: line-through; }
.diff-after { background: #ecfdf5; color: #047857; padding: 2px 6px; border-radius: 4px; text-decoration: none; font-weight: 600; }
.diff-footer { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 14px 20px; background: #f8fafc; border-top: 1px solid #e2e8f0; }
.review-check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: #334155; cursor: pointer; }
.diff-actions { display: flex; gap: 10px; }
.btn-danger-outline { padding: 8px 14px; border: 1px solid #fecaca; border-radius: 8px; background: #fff; color: #b91c1c; font-size: 13px; font-weight: 600; cursor: pointer; }
.btn-approve { padding: 8px 16px; border: 0; border-radius: 8px; background: #1e3a8a; color: #fff; font-size: 13px; font-weight: 600; cursor: pointer; }
.btn-approve:disabled { opacity: 0.45; cursor: not-allowed; }
</style>
