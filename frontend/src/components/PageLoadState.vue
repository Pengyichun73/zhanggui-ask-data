<script setup lang="ts">
defineOptions({ inheritAttrs: false })
defineProps<{ failed?: boolean }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="page-view page-load-state" :aria-busy="!failed" aria-label="页面组件加载状态">
    <template v-if="failed">
      <h1>页面组件暂时无法加载</h1>
      <p role="status">未能读取此页面的代码资源，当前会话和任务记录未因此被删除。</p>
      <button class="button secondary" @click="$emit('retry')">重新加载页面组件</button>
      <p class="muted small">仅重载页面代码，不重新提交任务。若持续失败，请刷新浏览器后读取已有会话状态。</p>
    </template>
    <template v-else>
      <p role="status">正在加载页面组件</p>
      <div class="page-load-skeleton" aria-hidden="true"><span></span><span></span><span></span></div>
      <p class="muted small">正在读取页面代码，不会重新提交业务请求。</p>
    </template>
  </section>
</template>
