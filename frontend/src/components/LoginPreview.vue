<script setup lang="ts">
import { onMounted, onScopeDispose, ref } from 'vue'

const scenes = [
  {
    num: '01',
    nav: 'AI 工作台',
    title: 'AI 联合问答',
    desc: '意图路由与手册溯源',
    route: 'ask.takagihub.online/#/workspace',
  },
  {
    num: '02',
    nav: '智能问数',
    title: '智能问数 BI',
    desc: '受控只读 SQL 与图表',
    route: 'ask.takagihub.online/#/analytics',
  },
  {
    num: '03',
    nav: '商品目录',
    title: '商品目录选型',
    desc: '规格对比与清单导出',
    route: 'ask.takagihub.online/#/catalog',
  },
] as const

const active = ref(0)
const paused = ref(false)
const reduced = ref(false)
let timer: ReturnType<typeof setInterval> | undefined
let media: MediaQueryList | undefined

function cycle() {
  if (timer) clearInterval(timer)
  if (!paused.value && !reduced.value) {
    timer = setInterval(() => {
      active.value = (active.value + 1) % scenes.length
    }, 5500)
  }
}
function select(index: number) {
  active.value = index
  cycle()
}
function toggle() {
  paused.value = !paused.value
  cycle()
}
function motionChange() {
  reduced.value = !!media?.matches
  cycle()
}

onMounted(() => {
  media = window.matchMedia('(prefers-reduced-motion: reduce)')
  media.addEventListener('change', motionChange)
  motionChange()
})
onScopeDispose(() => {
  if (timer) clearInterval(timer)
  media?.removeEventListener('change', motionChange)
})
</script>

<template>
  <aside class="preview-pane" aria-label="工作台核心能力预览">
    <header class="preview-top">
      <a class="brand-lockup" href="#/login">
        <img class="brand-logo" src="/zhanggui-icon.png" width="30" height="30" alt="" />
        <span class="brand-name">掌柜智元</span>
      </a>
      <span class="version-pill">V2.0 工作台</span>
      <button type="button" class="autoplay-btn" :aria-pressed="paused || reduced" @click="toggle">
        <span :class="['autoplay-dot', { 'is-paused': paused || reduced }]" aria-hidden="true"></span>
        <span>{{ reduced ? '手动切换' : paused ? '已暂停' : '自动轮播' }}</span>
      </button>
    </header>

    <h2 class="preview-headline">一次登录，连接知识溯源、<br />经营问数与商品选型</h2>
    <p class="preview-sub">统一只读边界与证据引用，让每一次回答与决策都有出处。</p>

    <div class="mini-workbench">
      <div class="mini-chrome">
        <nav class="mini-nav" aria-label="微缩工作台导航">
          <button
            v-for="(scene, index) in scenes"
            :key="scene.nav"
            type="button"
            class="mini-nav-btn"
            :aria-pressed="active === index"
            @click="select(index)"
          >{{ scene.nav }}</button>
        </nav>
        <span class="mini-route">{{ scenes[active]?.route }}</span>
      </div>

      <div :key="active" class="mini-body">
        <template v-if="active === 0">
          <div class="chat-user-bubble">设备启动前需要核对哪些手册检查项？顺便查下我最近一笔订单状态</div>
          <div class="trace-strip">
            <span class="trace-step is-done">✓ 意图路由</span>
            <span class="trace-arrow" aria-hidden="true">→</span>
            <span class="trace-step is-done">✓ 混合检索</span>
            <span class="trace-arrow" aria-hidden="true">→</span>
            <span class="trace-step is-done">✓ 证据与订单核对</span>
          </div>
          <div class="mini-answer-card">
            <div class="mini-answer-head">
              <span>已定位对应型号手册与本人授权订单</span>
              <span class="chip is-neutral">联合服务</span>
            </div>
            <p>已依据产品操作手册第 14 页整理启动前 3 项安全检查要点，并在只读范围内关联本人近期物流进度，所有结论均附可核验原文出处。</p>
            <div class="chip-row">
              <span class="chip">手册引用 · P.14</span>
              <span class="chip is-green">只读订单已联动</span>
              <span class="chip is-neutral">原图证据可展开</span>
            </div>
          </div>
        </template>

        <template v-else-if="active === 1">
          <div class="bi-summary"><strong>核心结论：</strong>华东与华南大区贡献主要订单增量，指标口径已通过只读数仓校验。</div>
          <div class="bi-kpi-row">
            <div class="bi-kpi"><span>统计维度</span><strong>4 大区</strong></div>
            <div class="bi-kpi"><span>校验状态</span><strong class="is-green-text">只读通过</strong></div>
            <div class="bi-kpi"><span>SQL 护栏</span><strong class="is-blue-text">SELECT</strong></div>
          </div>
          <div class="bi-bars" aria-label="图表布局示意">
            <div class="bi-bar-item">
              <span>华东区域</span>
              <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 86%"></div></div>
              <span class="bi-bar-val">示意</span>
            </div>
            <div class="bi-bar-item">
              <span>华南区域</span>
              <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 64%"></div></div>
              <span class="bi-bar-val">示意</span>
            </div>
            <div class="bi-bar-item">
              <span>华北区域</span>
              <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 45%"></div></div>
              <span class="bi-bar-val">示意</span>
            </div>
          </div>
          <div class="chip-row">
            <span class="chip is-green">✓ 只读 SQL 口径可展开核对</span>
            <span class="chip is-neutral">图表与明细联动导出</span>
          </div>
        </template>

        <template v-else>
          <div class="cat-toolbar">
            <div class="cat-search-pill">按型号、品牌或关键规格参数检索…</div>
            <span class="chip">已选 2 项对比</span>
          </div>
          <div class="cat-grid">
            <article class="cat-card is-picked">
              <div class="cat-card-top"><span>工业网关</span><span class="chip chip-compact">对比中</span></div>
              <strong>ZG-200 Pro 系列</strong>
              <div class="cat-card-meta">3 份手册已关联 · 规格完整</div>
            </article>
            <article class="cat-card is-picked">
              <div class="cat-card-top"><span>工业网关</span><span class="chip chip-compact">对比中</span></div>
              <strong>ZG-210 Lite 系列</strong>
              <div class="cat-card-meta">2 份手册已关联 · 差异高亮</div>
            </article>
            <article class="cat-card">
              <div class="cat-card-top"><span>传感模块</span><span>目录在库</span></div>
              <strong>SN-45 温湿度节点</strong>
              <div class="cat-card-meta">支持快速预览与选型导出</div>
            </article>
            <article class="cat-card">
              <div class="cat-card-top"><span>边缘终端</span><span>目录在库</span></div>
              <strong>ED-80 采集终端</strong>
              <div class="cat-card-meta">参数口径与知识库同步</div>
            </article>
          </div>
        </template>
      </div>
    </div>

    <div class="scene-tabs" aria-label="切换预览场景">
      <button
        v-for="(scene, index) in scenes"
        :key="scene.num"
        type="button"
        :class="['scene-tab', { 'is-active': active === index }]"
        :aria-pressed="active === index"
        @click="select(index)"
      >
        <span class="scene-tab-num">{{ scene.num }}</span>
        <strong>{{ scene.title }}</strong>
        <small>{{ scene.desc }}</small>
        <span
          v-if="active === index"
          :key="`${index}-${paused}-${reduced}`"
          :class="['scene-progress', paused || reduced ? 'is-still' : 'is-running']"
        ></span>
      </button>
    </div>

    <p class="preview-foot">界面与流程示意 · 实际业务数据与资料依据以登录后授权范围为准。</p>
  </aside>
</template>

<style scoped>
.preview-pane {
  min-width: 0;
  display: flex;
  flex-direction: column;
  padding: 28px 30px 24px;
  background:
    radial-gradient(circle at 0% 0%, rgba(37, 99, 235, 0.07), transparent 48%),
    radial-gradient(rgba(37, 99, 235, 0.08) 1px, transparent 1px) 0 0 / 20px 20px,
    #f4f7fb;
  border-right: 1px solid rgba(15, 23, 42, 0.09);
}

.preview-top {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.brand-lockup {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  color: #0f172a;
  text-decoration: none;
}
.brand-logo {
  display: block;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  flex-shrink: 0;
}
.brand-name {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.version-pill {
  font-size: 11px;
  font-weight: 600;
  color: #2563eb;
  background: #ffffff;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  padding: 2px 9px;
}

.autoplay-btn {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #475569;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 150ms ease, color 150ms ease;
}
.autoplay-btn:hover {
  border-color: #bfdbfe;
  color: #2563eb;
}
.autoplay-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #15803d;
}
.autoplay-dot.is-paused {
  background: #94a3b8;
}

.preview-headline {
  margin: 22px 0 6px;
  font-size: clamp(20px, 2vw, 24px);
  line-height: 1.34;
  letter-spacing: -0.03em;
  font-weight: 700;
  color: #0f172a;
}
.preview-sub {
  margin: 0 0 18px;
  font-size: 13px;
  line-height: 1.6;
  color: #64748b;
}

.mini-workbench {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.11);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.mini-chrome {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
  background: #f8fafc;
  border-bottom: 1px solid rgba(15, 23, 42, 0.09);
}
.mini-nav {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.mini-nav-btn {
  border: 1px solid transparent;
  background: transparent;
  color: #64748b;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.mini-nav-btn:hover {
  background: #f1f5f9;
  color: #0f172a;
}
.mini-nav-btn[aria-pressed='true'] {
  background: #eff6ff;
  border-color: #bfdbfe;
  color: #2563eb;
  font-weight: 600;
}
.mini-route {
  font-family: var(--font-mono);
  font-size: 10.5px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mini-body {
  padding: 16px;
  min-height: 268px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  animation: fadeSlide 240ms cubic-bezier(0.16, 1, 0.3, 1);
}
@keyframes fadeSlide {
  from { opacity: 0; transform: translateY(5px); }
  to { opacity: 1; transform: translateY(0); }
}

.chat-user-bubble {
  align-self: flex-end;
  max-width: 88%;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #1e3a8a;
  padding: 8px 12px;
  border-radius: 10px 10px 2px 10px;
  font-size: 12px;
  line-height: 1.5;
  font-weight: 500;
}
.trace-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 11px;
  color: #475569;
}
.trace-step {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 6px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  font-size: 11px;
  color: #475569;
}
.trace-step.is-done {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #15803d;
}
.trace-arrow {
  color: #94a3b8;
  font-size: 10px;
}
.mini-answer-card {
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 10px;
  padding: 12px 14px;
  background: #ffffff;
  display: grid;
  gap: 8px;
}
.mini-answer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: #0f172a;
}
.mini-answer-card p {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: #475569;
}
.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}
.chip.is-green {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #15803d;
}
.chip.is-neutral {
  border-color: rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  font-weight: 500;
}
.chip-compact {
  padding: 1px 6px;
  font-size: 10px;
}

.bi-summary {
  padding: 10px 12px;
  border: 1px solid #bfdbfe;
  border-left: 3px solid #2563eb;
  border-radius: 8px;
  background: #eff6ff;
  font-size: 12px;
  line-height: 1.5;
  color: #0f172a;
}
.bi-kpi-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.bi-kpi {
  padding: 10px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  display: grid;
  gap: 4px;
}
.bi-kpi span {
  font-size: 11px;
  color: #64748b;
}
.bi-kpi strong {
  font-size: 15px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: #0f172a;
}
.is-green-text { color: #15803d !important; }
.is-blue-text { color: #2563eb !important; }
.bi-bars {
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  padding: 10px 12px;
  display: grid;
  gap: 8px;
}
.bi-bar-item {
  display: grid;
  grid-template-columns: 74px minmax(0, 1fr) 44px;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: #475569;
}
.bi-bar-track {
  height: 8px;
  border-radius: 999px;
  background: #f1f5f9;
  overflow: hidden;
}
.bi-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: #2563eb;
}
.bi-bar-val {
  text-align: right;
  font-family: var(--font-mono);
  color: #64748b;
  font-size: 11px;
}

.cat-toolbar {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.cat-search-pill {
  flex: 1;
  min-width: 140px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  font-size: 11px;
  color: #64748b;
}
.cat-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.cat-card {
  padding: 10px 11px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #ffffff;
  display: grid;
  gap: 5px;
}
.cat-card.is-picked {
  border-color: #bfdbfe;
  background: #f8fbff;
}
.cat-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 10.5px;
  color: #64748b;
}
.cat-card strong {
  font-size: 12px;
  color: #0f172a;
}
.cat-card-meta {
  font-size: 11px;
  color: #475569;
}

.scene-tabs {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-top: 14px;
}
.scene-tab {
  position: relative;
  overflow: hidden;
  text-align: left;
  padding: 10px 11px;
  border-radius: 10px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: rgba(255, 255, 255, 0.72);
  cursor: pointer;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.scene-tab:hover {
  background: #ffffff;
  border-color: #cbd5e1;
}
.scene-tab.is-active {
  background: #ffffff;
  border-color: #bfdbfe;
}
.scene-tab-num {
  display: block;
  font-family: var(--font-mono);
  font-size: 10px;
  color: #94a3b8;
  margin-bottom: 3px;
}
.scene-tab.is-active .scene-tab-num {
  color: #2563eb;
  font-weight: 600;
}
.scene-tab strong {
  display: block;
  font-size: 12px;
  color: #0f172a;
  margin-bottom: 2px;
}
.scene-tab small {
  display: block;
  font-size: 11px;
  color: #64748b;
  line-height: 1.4;
}
.scene-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  background: #2563eb;
  transform-origin: left;
  transform: scaleX(0);
}
.scene-tab.is-active .scene-progress.is-running {
  animation: barFill 5.5s linear forwards;
}
.scene-tab.is-active .scene-progress.is-still {
  transform: scaleX(1);
}
@keyframes barFill {
  from { transform: scaleX(0); }
  to { transform: scaleX(1); }
}

.preview-foot {
  margin: 12px 0 0;
  font-size: 11px;
  color: #94a3b8;
}

button:focus-visible,
a:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation: none !important;
    transition: none !important;
  }
}
@media (max-width: 920px) {
  .preview-pane {
    display: none;
  }
}
</style>
