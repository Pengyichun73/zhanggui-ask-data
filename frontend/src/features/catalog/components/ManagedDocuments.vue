<script setup lang="ts">
import { catalogClient } from '../../../services/catalog'
import KnowledgeManagement from '../../../components/KnowledgeManagement.vue'
import { useCatalogRead } from '../useCatalogRead'

const props = defineProps<{ skuId: string; active: boolean }>()
const documents = useCatalogRead(
  signal => catalogClient.documents(props.skuId, signal),
  () => props.active ? `managed-documents:${props.skuId}` : null,
)
</script>

<template>
  <section :aria-busy="documents.loading.value" class="cm-panel section-card">
    <h2>关联资料</h2>
    <p>资料发布后请刷新核对关联。上传文档中的图示不会替代商品封面。</p>
    <button type="button" class="button secondary" :disabled="documents.loading.value" @click="documents.refresh()">刷新关联资料</button>
    <p v-if="documents.loading.value" role="status">正在读取商品关联资料…</p>
    <p v-if="documents.error.value" role="alert">{{ documents.error.value.message }}</p>
    <ul v-if="documents.data.value?.length">
      <li v-for="item in documents.data.value" :key="item.id"><a :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">{{ item.title }}</a> · {{ item.confirmed ? '关联已确认' : '关联待核对' }}</li>
    </ul>
    <p v-else-if="documents.data.value">当前未取得已关联资料，可从下方上传。</p>
    <KnowledgeManagement :key="skuId" :linked-sku-id="skuId" upload-only />
  </section>
</template>
