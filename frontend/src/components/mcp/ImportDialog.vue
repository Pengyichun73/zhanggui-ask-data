<script setup lang="ts">
import MotionModal from '../ui/MotionModal.vue'

defineProps<{ open: boolean; busy: boolean; error: string; notice: string }>()
const jsonDraft = defineModel<string>('draft', { required: true })
const autoSync = defineModel<boolean>('autoSync', { required: true })
const emit = defineEmits<{ close: []; submit: []; sample: [] }>()
</script>

<template>
  <MotionModal :open="open" :busy="busy" labelled-by="import-heading" @close="emit('close')">
    <div class="import-card" :aria-busy="busy">
      <div class="ext-card-head">
        <div>
          <h2 id="import-heading">粘贴 HTTP <code>mcp.json</code> 添加个人服务</h2>
          <p class="ext-sub">仅放行 <code>streamable-http</code> / <code>sse</code> 协议；Authorization / API Key 请求头将在服务端经 Fernet 加密入库，保存后永不展示明文。严格拒绝本地 <code>command / args / stdio</code>。</p>
        </div>
        <button type="button" class="button secondary" :disabled="busy" @click="emit('sample')">填入示例 JSON</button>
      </div>

      <div v-if="error" class="ext-alert is-danger" role="alert">{{ error }}</div>
      <div v-if="notice" class="ext-alert is-success" role="status">{{ notice }}</div>

      <label class="sr-only" for="ext-mcp-json">HTTP MCP JSON 配置</label>
      <textarea
        id="ext-mcp-json"
        v-model="jsonDraft"
        class="ext-json-input"
        rows="10" autofocus
        spellcheck="false"
        :disabled="busy"
        placeholder='粘贴 {"mcpServers": { "trends-hub": { "type": "streamable-http", "url": "https://..." } }}'
      ></textarea>

      <div class="ext-form-foot">
        <label class="ext-check">
          <input v-model="autoSync" type="checkbox" :disabled="busy" />
          <span>导入后立即执行一次 <code>tools/list</code> 探测</span>
        </label>
        <div class="ext-actions">
          <button type="button" class="button secondary" :disabled="busy" @click="emit('close')">关闭</button>
          <button type="button" class="button primary" :disabled="busy || !jsonDraft.trim()" @click="emit('submit')">
            {{ busy ? '正在导入…' : '校验并导入 HTTP MCP' }}
          </button>
        </div>
      </div>
    </div>
  </MotionModal>
</template>

<style scoped>
.import-card { display: grid; gap: 14px; background: var(--color-surface); padding: 22px; border-radius: var(--radius-panel); }
.ext-card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.ext-card-head h2 { margin: 0; font-size: 15px; font-weight: 700; color: var(--color-text); }
.ext-sub { margin: 4px 0 0; font-size: 12.5px; color: var(--color-secondary); line-height: 1.5; }
.ext-json-input { width: 100%; box-sizing: border-box; padding: 12px 14px; border: 1px solid var(--color-border-strong); border-radius: 8px; background: var(--color-surface-subtle); font-family: var(--font-mono); font-size: 12.5px; line-height: 1.55; color: var(--color-text); resize: vertical; }
.ext-json-input:focus { outline: none; border-color: var(--color-primary); background: var(--color-surface); box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent); }
.ext-form-foot { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.ext-check { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--color-secondary); cursor: pointer; }
.ext-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.ext-alert { padding: 10px 12px; border-radius: 8px; font-size: 12.5px; line-height: 1.5; }
.ext-alert.is-danger { background: var(--color-danger-bg); border: 1px solid var(--color-danger-border); color: var(--color-danger); }
.ext-alert.is-success { background: var(--color-success-bg); border: 1px solid var(--color-success-border); color: var(--color-success); }
</style>
