<script setup lang="ts">
import type { McpAuditItem } from '../../services/mcp'
defineProps<{ auditLogs: McpAuditItem[] }>()
</script>

<template>
  <div class="audit-table-scroll" tabindex="0" role="region" aria-label="审计记录">
    <table class="audit-table">
      <thead>
        <tr>
          <th>工具</th>
          <th>权限</th>
          <th>结果</th>
          <th>耗时</th>
          <th>时间（UTC）</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in auditLogs" :key="item.id">
          <td><code>{{ item.tool_name }}</code></td>
          <td><span class="badge">{{ item.scope }}</span></td>
          <td>
            <span :class="['badge', item.outcome === 'completed' ? 'success' : 'danger']">
              {{ item.outcome === 'completed' ? '成功' : item.error_code || item.outcome }}
            </span>
          </td>
          <td class="mono numeric">{{ item.duration_ms }} ms</td>
          <td class="mono muted-cell"><time>{{ item.created_at }}</time></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.audit-table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
}
.audit-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 620px;
  font-size: 13px;
}
.audit-table thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  text-align: left;
  padding: 10px 12px;
  background: var(--color-table-header-glass);
  backdrop-filter: blur(var(--blur-overlay));
  -webkit-backdrop-filter: blur(var(--blur-overlay));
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
</style>
