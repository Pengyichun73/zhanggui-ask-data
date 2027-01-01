<script setup lang="ts">
import AnimatedGraphic from './ui/AnimatedGraphic.vue'
defineOptions({ inheritAttrs: false })
defineProps<{ failed?: boolean }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section
    class="page-view page-load-state"
    :class="{ 'is-failed': failed }"
    :aria-busy="!failed"
    aria-label="页面组件加载状态"
  >
    <div v-if="!failed" class="pls-top-bar" aria-hidden="true">
      <span class="pls-top-beam"></span>
    </div>

    <div class="pls-glass-card">
      <template v-if="failed">
        <div class="pls-emblem is-error" aria-hidden="true">
          <span>!</span>
        </div>
        <div class="pls-copy">
          <h1>页面组件暂时无法加载</h1>
          <p role="status">未能读取此页面的代码资源，当前会话和任务记录未因此被删除。</p>
        </div>
        <div class="pls-actions">
          <button type="button" class="button secondary pls-retry-btn" @click="$emit('retry')">
            重新加载页面组件
          </button>
          <a class="button secondary pls-home-btn" href="#/workspace">返回工作台</a>
        </div>
        <p class="pls-footnote">仅重载页面代码，不重新提交任务。若持续失败，请刷新浏览器后读取已有会话状态。</p>
      </template>

      <template v-else>
        <div class="pls-emblem" aria-hidden="true">
          <AnimatedGraphic name="spinner" :size="68" />
        </div>
        <div class="pls-copy">
          <p class="pls-title" role="status">正在加载页面模块</p>
          <p class="pls-sub">正在读取视图资源，不会重新提交任何业务请求。</p>
        </div>
        <div class="pls-bars" aria-hidden="true">
          <span class="pls-bar is-short"></span>
          <span class="pls-bar is-wide"></span>
          <span class="pls-bar is-mid"></span>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.page-load-state {
  position: relative;
  min-height: 0;
  width: 100%;
  height: 100%;
  display: grid;
  place-items: safe center;
  padding: 24px 16px;
  overflow: auto;
  background: var(--color-canvas);
}

.pls-top-bar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2.5px;
  z-index: 60;
  overflow: hidden;
  background: color-mix(in srgb, var(--color-primary) 10%, transparent);
}

.pls-top-beam {
  display: block;
  width: 42%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, transparent 0%, var(--color-primary) 42%, var(--color-secondary) 68%, transparent 100%);
  box-shadow: 0 0 10px color-mix(in srgb, var(--color-primary) 30%, transparent);
  animation: pls-beam-slide 1.35s cubic-bezier(0.4, 0, 0.2, 1) infinite;
}

.pls-glass-card {
  width: min(100%, 420px);
  padding: 32px 28px 26px;
  border-radius: var(--radius-panel);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-card);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 16px;
  animation: pls-card-enter 0.26s cubic-bezier(0.16, 1, 0.3, 1) both;
}

.pls-emblem {
  position: relative;
  width: 54px;
  height: 54px;
  border-radius: 16px;
  display: grid;
  place-items: center;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border-strong);
  box-shadow: var(--shadow-card);
  font-family: var(--font-sans);
}

.pls-emblem.is-error {
  background: var(--color-danger-bg);
  border-color: var(--color-danger-border);
  color: var(--color-danger);
  font-size: 22px;
  font-weight: 800;
  box-shadow: none;
}

.pls-ring {
  position: absolute;
  inset: -4px;
  border-radius: 20px;
  border: 2px solid transparent;
  border-top-color: var(--color-primary, var(--color-link));
  border-right-color: color-mix(in srgb, var(--color-primary, var(--color-link)) 45%, transparent);
  animation: pls-orbit 1.15s linear infinite;
}

.pls-core {
  font-size: 19px;
  font-weight: 800;
  color: var(--color-primary, var(--color-link));
  animation: pls-breathe 2.2s ease-in-out infinite;
}

.pls-copy {
  display: grid;
  gap: 6px;
}

.pls-copy h1,
.pls-title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--color-text);
}

.pls-copy p:not(.pls-title),
.pls-sub {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--color-secondary);
}

.pls-bars {
  width: 100%;
  display: grid;
  gap: 8px;
  margin-top: 4px;
  padding-top: 14px;
  border-top: 1px solid color-mix(in srgb, var(--color-border) 75%, transparent);
}

.pls-bar {
  display: block;
  height: 8px;
  border-radius: 999px;
  background: var(--skeleton-fill) 0 0 / 200% 100%;
  animation: var(--skeleton-motion);
}

.pls-bar.is-short { width: 46%; }
.pls-bar.is-wide { width: 100%; }
.pls-bar.is-mid { width: 72%; }

.pls-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
}

.pls-footnote {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--color-secondary);
}

@keyframes pls-beam-slide {
  0% { transform: translateX(-110%); }
  100% { transform: translateX(260%); }
}

@keyframes pls-card-enter {
  from { opacity: 0; transform: translateY(8px) scale(0.98); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

@keyframes pls-orbit {
  to { transform: rotate(360deg); }
}

@keyframes pls-breathe {
  0%, 100% { opacity: 0.85; transform: scale(1); }
  50% { opacity: 1; transform: scale(1.06); }
}


@media (prefers-reduced-motion: reduce) {
  .pls-top-beam,
  .pls-glass-card,
  .pls-ring,
  .pls-core,
  .pls-bar {
    animation: none;
  }
}
</style>
