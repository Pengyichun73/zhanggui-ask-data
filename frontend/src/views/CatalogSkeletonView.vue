<script setup lang="ts">
import { ref } from 'vue'
import AppShell from '../layouts/AppShell.vue'
import DemoProductCard from '../components/workspace/DemoProductCard.vue'
import GlobalSearch from '../components/workspace/GlobalSearch.vue'
import Icon from '../components/Icon.vue'
import CopilotPanel from '../components/workspace/CopilotPanel.vue'

const emptyExample = ref(false)
const previewAssistant = ref<InstanceType<typeof CopilotPanel>>()

function onPreviewEscape(event: KeyboardEvent) {
  if (previewAssistant.value?.backFromSource()) {
    event.preventDefault()
    event.stopPropagation()
  }
}
</script>

<template>
  <AppShell variant="catalog">
    <template #copilot="{ close }">
      <div class="copilot-preview-content" @keydown.esc="onPreviewEscape">
        <CopilotPanel ref="previewAssistant" @close="close" />
      </div>
    </template>

    <div class="skeleton-main">
      <header class="skeleton-header">
        <div>
          <span class="badge info">M1 空间骨架 · 仅布局演示</span>
          <h1>商品选型空间</h1>
          <p>先浏览与比较，再让 AI 陪伴每一次选型。</p>
        </div>
        <div class="header-search-wrap">
          <GlobalSearch />
        </div>
      </header>

      <div class="boundary-banner" role="note">
        <Icon name="file-text" :size="17" class="boundary-icon" />
        <span>当前为布局样例，不是真实商品目录。搜索、规格、资料与 AI 咨询请在真实目录（<code>#/catalog</code>）中体验。</span>
      </div>

      <div class="canvas-toolbar">
        <div class="toolbar-left">
          <span>{{ emptyExample ? '目录空态布局' : '商品网格布局（8 位样例）' }}</span>
          <span class="badge">{{ emptyExample ? '空态' : '网格态' }}</span>
        </div>
        <button
          type="button"
          class="skel-btn-outline"
          :aria-pressed="emptyExample"
          @click="emptyExample = !emptyExample"
        >
          {{ emptyExample ? '返回网格样例' : '查看空态样例' }}
        </button>
      </div>

      <section v-if="emptyExample" class="empty-card" aria-label="目录空态演示">
        <div class="empty-icon" aria-hidden="true">
          <Icon name="book-open" :size="24" />
        </div>
        <h2>当前为目录空态布局样例</h2>
        <p>没有真实商品数据。本骨架预览页不会查询数据库，也不会自动发起大模型请求。</p>
        <div class="empty-actions">
          <button type="button" class="skel-btn-outline" @click="emptyExample = false">返回网格样例</button>
          <a class="skel-btn-primary" href="#/workspace">返回工作台</a>
        </div>
      </section>

      <section v-else class="demo-grid" aria-label="商品网格布局样例，非真实商品">
        <DemoProductCard v-for="number in 8" :key="number" :number="number" />
      </section>
    </div>
  </AppShell>
</template>

<style scoped>
.copilot-preview-content {
  display: contents;
}

.skeleton-main {
  max-width: 1080px;
  width: 100%;
  margin: 0 auto;
  padding: 6px 4px 32px;
  display: grid;
  gap: 16px;
}

.skeleton-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.skeleton-header h1 {
  margin: 6px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text);
}
.skeleton-header p {
  margin: 0;
  font-size: 13px;
  color: var(--color-secondary);
}

.header-search-wrap {
  width: min(100%, 280px);
}
.header-search-wrap :deep(.catalog-search) {
  width: 100%;
  height: 36px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 11px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-secondary);
  box-shadow: none;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.header-search-wrap :deep(.catalog-search:focus-within) {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.header-search-wrap :deep(.catalog-search input) {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text);
}
.header-search-wrap :deep(.catalog-search input:focus),
.header-search-wrap :deep(.catalog-search input:focus-visible) {
  border: 0;
  outline: none;
  box-shadow: none;
}
.header-search-wrap :deep(.catalog-demo-label) {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  white-space: nowrap;
}

.boundary-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 8px;
  border: 1px solid var(--color-warning-border);
  background: var(--color-warning-bg);
  color: var(--color-warning);
  font-size: 13px;
  line-height: 1.5;
}
.boundary-icon {
  flex-shrink: 0;
}
.boundary-banner code {
  font-family: "SFMono-Regular", ui-monospace, Consolas, monospace;
  font-size: 12px;
  padding: 1px 5px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--color-warning) 8%, transparent);
}

.canvas-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 14px;
  border-radius: 8px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  font-size: 13px;
}
.toolbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: var(--color-text);
}

.skel-btn-outline,
.skel-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), box-shadow var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.skel-btn-outline {
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  color: var(--color-secondary);
  font-weight: 500;
}
.skel-btn-outline:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.skel-btn-primary {
  background: var(--color-primary);
  border: 1px solid var(--color-primary);
  color: var(--color-on-primary);
  font-weight: 600;
}
.skel-btn-primary:hover {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}

.demo-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.empty-card {
  background: var(--color-surface);
  border: 1px dashed var(--color-border-strong);
  border-radius: 12px;
  padding: 56px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.empty-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary);
  display: grid;
  place-items: center;
  margin-bottom: 4px;
}
.empty-card h2 {
  margin: 0;
  font-size: 17px;
  color: var(--color-text);
}
.empty-card p {
  margin: 0 0 6px;
  max-width: 420px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--color-secondary);
}
.empty-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
}

@media (max-width: 1120px) {
  .demo-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .demo-grid {
    grid-template-columns: 1fr;
  }
}
</style>
