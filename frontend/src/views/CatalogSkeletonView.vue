<script setup lang="ts">
import { ref } from 'vue'
import WorkspaceLayout from '../layouts/WorkspaceLayout.vue'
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
  <WorkspaceLayout>
    <template #copilot="{ close }"><div class="copilot-preview-content" @keydown.esc="onPreviewEscape"><CopilotPanel ref="previewAssistant" @close="close" /></div></template>
    <div class="catalog-heading"><div><span class="catalog-demo-label">M1 空间骨架 · 仅布局演示</span><h1>商品选型空间</h1><p>先浏览与比较，再让 AI 陪伴每一次选型。</p></div><GlobalSearch /></div>
    <div class="catalog-boundary-note"><Icon name="file-text" :size="17" /><p>当前为布局样例，不是真实商品目录。搜索、规格、资料与 AI 咨询将在后续阶段接入。</p></div>
    <div class="catalog-canvas-toolbar"><span>{{ emptyExample ? '目录空态布局' : '商品网格布局' }}</span><button type="button" class="catalog-text-button" :aria-pressed="emptyExample" @click="emptyExample = !emptyExample">{{ emptyExample ? '返回网格样例' : '查看空态样例' }}</button></div>
    <section v-if="emptyExample" class="catalog-empty-example" aria-label="目录空态演示"><Icon name="book-open" :size="28" /><h2>当前为目录空态布局样例</h2><p>没有真实商品数据。本阶段不会查询数据库或自动发起模型请求。</p><a class="button secondary" href="#/workspace">返回工作台</a></section>
    <div v-else class="catalog-grid" aria-label="商品网格布局样例，非真实商品"><DemoProductCard v-for="number in 8" :key="number" :number="number" /></div>
  </WorkspaceLayout>
</template>

<style scoped>
.copilot-preview-content { display: contents; }
.catalog-grid { --catalog-card-min: 224px; }
</style>
