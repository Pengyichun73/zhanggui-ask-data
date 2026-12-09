<script setup lang="ts">
import { nextTick, ref } from 'vue'
import Icon from '../Icon.vue'

defineEmits<{ close: [] }>()
const showingSource = ref(false)
const sourceButton = ref<HTMLButtonElement>()
const backButton = ref<HTMLButtonElement>()
async function showSource() { showingSource.value = true; await nextTick(); backButton.value?.focus({ preventScroll: true }) }
function backFromSource() {
  if (!showingSource.value) return false
  showingSource.value = false
  void nextTick(() => sourceButton.value?.focus({ preventScroll: true }))
  return true
}
defineExpose({ backFromSource })
</script>

<template>
  <header class="copilot-header"><div class="copilot-title-wrap"><span class="copilot-badge" aria-hidden="true"><Icon name="book-open" :size="16" /></span><div><h2 id="catalog-copilot-heading">{{ showingSource ? '原文预览布局样例' : 'Copilot · 伴随助手' }}</h2><small>布局样例 · 不发送业务请求</small></div></div><button type="button" class="icon-btn tactile" aria-label="关闭伴随助手" @click="$emit('close')"><Icon name="x" :size="18" /></button></header>
  <div v-show="!showingSource" class="copilot-messages" tabindex="0" role="region" aria-label="伴随助手布局示例，可滚动">
    <p class="catalog-context-label">当前未绑定商品</p>
    <section class="catalog-scope-note"><h3>当前仅展示空间骨架</h3><p>不会发送业务请求，也不会创建会话或 Run。</p></section>
    <section class="catalog-context-placeholder"><h3>商品咨询将在后续接入</h3><dl><div><dt>当前商品</dt><dd>未绑定</dd></div><div><dt>运行</dt><dd>未发起</dd></div><div><dt>资料</dt><dd>未读取</dd></div></dl></section>
    <button ref="sourceButton" type="button" class="catalog-source-example" @click="showSource"><Icon name="file-text" :size="16" />查看原文预览布局样例<Icon name="chevron-right" :size="15" /></button>
    <p class="catalog-panel-footnote">这里仅验证空间与交互；如需使用现有 AI 能力，请返回原工作台。</p>
  </div>
  <div v-show="showingSource" class="copilot-messages" tabindex="0" role="region" aria-label="合成来源预览布局，可滚动">
    <button ref="backButton" type="button" class="catalog-source-example" @click="backFromSource"><Icon name="arrow-left" :size="16" />返回助手</button>
    <span class="catalog-demo-label">合成内容 · 非技术依据</span>
    <h3>原文区域布局示例</h3>
    <blockquote class="catalog-source-quote">这里仅验证原文区域的换行、滚动与返回交互。未读取任何手册，不提供设备参数、实际来源或 PDF 下载。</blockquote>
    <p class="catalog-panel-footnote">真实引用和原件权限继续使用原有服务，本阶段不接入资料读取。</p>
  </div>
  <div v-show="!showingSource" class="composer"><div class="composer-box"><label for="catalog-inactive-question" class="sr-only">布局样例不发送咨询</label><textarea id="catalog-inactive-question" disabled rows="2" placeholder="布局样例，不发送请求"></textarea><button type="button" disabled class="btn-primary tactile">未开放</button></div><div class="composer-foot"><span>合成布局样例 · 非真实咨询</span></div></div>
</template>
