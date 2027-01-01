<script setup lang="ts">
import type { McpAuditItem } from '../../services/mcp'
defineProps<{ auditLogs: McpAuditItem[] }>()
</script>

<template>
  <div class="audit-table-scroll" tabindex="0" role="region" aria-label="审计记录">
    <table class="audit-table">
      <thead>
        <tr>
          <th scope="col">工具</th>
          <th scope="col">权限</th>
          <th scope="col">结果</th>
          <th scope="col">耗时</th>
          <th scope="col">时间（UTC）</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in auditLogs" :key="item.id">
          <td data-label="工具"><code>{{ item.tool_name }}</code></td>
          <td data-label="权限"><span class="badge">{{ item.scope }}</span></td>
          <td data-label="结果">
            <span :class="['badge', item.outcome === 'completed' ? 'success' : 'danger']">
              {{ item.outcome === 'completed' ? '成功' : item.error_code || item.outcome }}
            </span>
          </td>
          <td data-label="耗时" class="mono numeric">{{ item.duration_ms }} ms</td>
          <td data-label="时间（UTC）" class="mono muted-cell"><time>{{ item.created_at }}</time></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.audit-table-scroll {
  container: audit / inline-size;
  min-width: 0;
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
}
.audit-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 620px;
  font-size: 14px;
}
.audit-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  text-align: left;
  padding: 10px 12px;
  background: var(--color-table-header);
  box-shadow: inset 0 -1px 0 var(--color-border), var(--rim-light);
  color: var(--color-secondary);
  font-weight: 600;
  font-size: 12px;
  border-bottom: 1px solid var(--color-border);
}
.audit-table tbody td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--color-border);
  vertical-align: middle;
  color: var(--color-text);
}
.audit-table tbody tr:last-child td {
  border-bottom: 0;
}
.audit-table tbody tr:hover td {
  background: var(--color-canvas);
}
.muted-cell {
  color: var(--color-muted);
}
.numeric { text-align: right; font-variant-numeric: tabular-nums; }
@container audit (max-width: 620px) {
  .audit-table { min-width: 0; display: block; }
  .audit-table thead { display: none; }
  .audit-table tbody, .audit-table tr { display: grid; grid-template-columns: minmax(0, 1fr); }
  .audit-table tr { padding: 12px; }
  .audit-table tr + tr { border-top: 1px solid var(--color-border); }
  .audit-table tbody td { display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px; padding: 4px 0; border: 0; text-align: left; justify-items: start; }
  .audit-table :is(code, time, .badge) { white-space: normal; max-width: 100%; overflow-wrap: anywhere; }
  .audit-table td::before { content: attr(data-label); color: var(--color-text-muted); font: 13px/20px var(--font-sans); }
}
</style>
