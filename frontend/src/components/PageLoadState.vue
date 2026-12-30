<script setup lang="ts">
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
          <span class="pls-ring"></span>
          <span class="pls-core">掌</span>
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
  min-height: calc(100dvh - var(--header-height, 56px));
  width: 100%;
  display: grid;
  place-items: center;
  padding: 24px 16px;
  overflow: hidden;
  background:
    radial-gradient(circle at 22% 18%, color-mix(in srgb, var(--color-primary, #2563eb) 8%, transparent), transparent 44%),
    radial-gradient(circle at 78% 82%, color-mix(in srgb, var(--color-primary, #2563eb) 6%, transparent), transparent 48%),
    var(--color-canvas, #f8fafc);
}

.pls-top-bar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  z-index: 60;
  overflow: hidden;
  background: color-mix(in srgb, var(--color-primary, #2563eb) 14%, transparent);
}

.pls-top-beam {
  display: block;
  width: 42%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, transparent 0%, #3b82f6 38%, #60a5fa 68%, transparent 100%);
  box-shadow: 0 0 12px rgba(59, 130, 246, 0.55);
  animation: pls-beam-slide 1.35s cubic-bezier(0.4, 0, 0.2, 1) infinite;
}

.pls-glass-card {
  width: min(100%, 420px);
  padding: 32px 28px 26px;
  border-radius: 20px;
  background: color-mix(in srgb, var(--color-surface, #ffffff) 78%, transparent);
  backdrop-filter: blur(18px) saturate(145%);
  -webkit-backdrop-filter: blur(18px) saturate(145%);
  border: 1px solid color-mix(in srgb, var(--color-border-strong, #cbd5e1) 70%, #ffffff 30%);
  box-shadow:
    0 20px 44px -20px rgba(15, 23, 42, 0.18),
    0 4px 14px -6px rgba(37, 99, 235, 0.1),
    inset 0 1px 0 rgba(255, 255, 255, 0.72);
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
  background: linear-gradient(145deg, color-mix(in srgb, var(--color-primary, #2563eb) 14%, #ffffff), color-mix(in srgb, var(--color-primary, #2563eb) 6%, #ffffff));
  border: 1px solid color-mix(in srgb, var(--color-primary, #2563eb) 22%, transparent);
  box-shadow: 0 8px 20px -10px rgba(37, 99, 235, 0.4);
}

.pls-emblem.is-error {
  background: var(--color-danger-bg, #fef2f2);
  border-color: var(--color-danger-border, #fecaca);
  color: var(--color-danger, #dc2626);
  font-size: 22px;
  font-weight: 800;
  box-shadow: none;
}

.pls-ring {
  position: absolute;
  inset: -4px;
  border-radius: 20px;
  border: 2px solid transparent;
  border-top-color: var(--color-primary, #2563eb);
  border-right-color: color-mix(in srgb, var(--color-primary, #2563eb) 45%, transparent);
  animation: pls-orbit 1.15s linear infinite;
}

.pls-core {
  font-size: 19px;
  font-weight: 800;
  color: var(--color-primary, #2563eb);
  letter-spacing: -0.02em;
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
  color: var(--color-text, #0f172a);
  letter-spacing: -0.01em;
}

.pls-copy p:not(.pls-title),
.pls-sub {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--color-secondary, #64748b);
}

.pls-bars {
  width: 100%;
  display: grid;
  gap: 8px;
  margin-top: 4px;
  padding-top: 14px;
  border-top: 1px solid color-mix(in srgb, var(--color-border, #e2e8f0) 75%, transparent);
}

.pls-bar {
  display: block;
  height: 8px;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--color-border, #e2e8f0) 75%, transparent) 0%,
    color-mix(in srgb, var(--color-primary, #2563eb) 18%, #ffffff) 50%,
    color-mix(in srgb, var(--color-border, #e2e8f0) 75%, transparent) 100%
  );
  background-size: 200% 100%;
  animation: pls-shimmer 1.6s linear infinite;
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
  color: var(--color-secondary, #64748b);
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

@keyframes pls-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: 0% 0; }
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
