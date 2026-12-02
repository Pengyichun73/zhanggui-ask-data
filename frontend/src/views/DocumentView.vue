<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { documentLabels, navigate, notify, state } from '../platform'
import Icon from '../components/Icon.vue'

const props = defineProps<{ documentId: string }>()
const document = computed(() => state.documents.find(item => item.id === props.documentId))
const selectedRevision = ref('')
const section = ref(0)
watch(document, value => { selectedRevision.value = value?.activeRevision ?? value?.revisions[0]?.id ?? ''; section.value = 0 }, { immediate: true })
const revision = computed(() => document.value?.revisions.find(item => item.id === selectedRevision.value))
</script>

<template>
  <section class="page-view">
    <button class="text-button back-link" @click="navigate('/knowledge')"><Icon name="arrow-left" :size="16" />返回知识库</button>
    <template v-if="document && revision">
      <div class="page-heading"><div><span class="eyebrow plain">文档详情 · 演示内容</span><h1>{{ document.name }}</h1><p>当前显示所选修订，不将新版本的处理状态与旧版正文混合。</p></div><button class="button secondary" @click="notify('原型没有上传原件；正式接入后将通过受控资源接口查看。')"><Icon name="file-text" :size="17" />查看原件</button></div>
      <div class="revision-bar"><label>修订版本 <select v-model="selectedRevision" @change="section = 0"><option v-for="item in document.revisions" :key="item.id" :value="item.id">{{ item.id }} · {{ item.id === document.activeRevision ? '当前已发布' : documentLabels[item.status] }}</option></select></label><span :class="['badge', revision.status]">{{ documentLabels[revision.status] }}</span><span class="muted small">{{ revision.stage }}</span></div>
      <div class="processing-strip"><span v-for="(stage, index) in ['上传登记', '文档解析', '标题切片', '向量生成', '发布']" :key="stage" :class="{ complete: revision.status === 'ready' }"><span class="mini-step">{{ index + 1 }}</span>{{ stage }}</span></div>
      <div v-if="revision.outline" class="document-layout"><aside class="panel outline"><h2>标题结构</h2><button v-for="(title, index) in revision.outline" :key="title" :class="{ selected: section === index }" @click="section = index">{{ title }}</button></aside><article class="panel document-content"><span class="badge subtle">{{ selectedRevision }} · 演示结构</span><h2>{{ revision.outline[section] }}</h2><p>这里是选中章节的阅读区域。正式正文、标题路径与图片资源会来自该修订的结构清单。</p><p>当前仅演示文档浏览布局，不将概括文字冒充原文，也不生成设备参数或操作阈值。</p><div class="source-note"><Icon name="book-open" /><span>来源：{{ document.name }}<br /><small>修订 {{ selectedRevision }} · 原件与图片按资源归属读取</small></span></div></article></div>
      <div v-else class="panel empty-state"><Icon name="file-text" :size="38" /><h2>{{ revision.status === 'failed' ? '当前修订解析失败' : '结构尚未就绪' }}</h2><p>{{ revision.error ?? '等待当前修订生成自己的结构清单。此处不会借用旧版本的标题与正文。' }}</p><button class="button secondary" @click="navigate('/tasks')">查看处理任务</button></div>
    </template>
    <div v-else class="empty-state"><h1>没有找到这份文档</h1><p>文档可能已不在当前原型会话中，请从知识库重新选择。</p></div>
  </section>
</template>
