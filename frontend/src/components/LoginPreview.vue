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
    <div>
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

      <div class="preview-header">
        <h2 class="preview-headline">一次登录，连接知识溯源、<br />经营问数与商品选型</h2>
        <p class="preview-sub">统一只读边界与原文证据引用，让每一次回答、对比与决策都有据可查。</p>
      </div>

      <div class="mini-workbench">
        <div class="mini-chrome">
          <div class="mini-chrome-left">
            <span class="window-dots" aria-hidden="true"><span></span><span></span><span></span></span>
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
          </div>
          <span class="mini-route">{{ scenes[active]?.route }}</span>
        </div>

        <!-- Fixed 316px Stage: all 3 scenes mounted & stacked, zero height jump -->
        <div class="mini-stage">
          <!-- Scene 01: AI Workspace -->
          <div :class="['mini-scene', { 'is-active': active === 0 }]" :aria-hidden="active !== 0">
            <div class="chat-user-bubble">设备启动前需核对哪些手册检查项？顺便查下订单 ORD-8841 售后窗口</div>
            <div class="trace-compact">
              <span class="trace-compact-left">
                <span class="trace-green-dot" aria-hidden="true"></span>
                已完成 4 步协同 · 耗时 2.1s（命中 1 份手册 + 1 条订单）
              </span>
              <span class="trace-tag">已溯源</span>
            </div>
            <div class="mini-answer-card">
              <div class="mini-answer-head">
                <span>已定位《商用洗护规格手册 v3.2》与本人授权订单</span>
                <span class="chip is-neutral">4 合一路由</span>
              </div>
              <p>
                1. 启动前需核对进水压力与不锈钢滤网通畅性<span class="cite-dot">1</span>；<br />
                2. 订单已于 3 天前签收，处于 15 天售后核对窗口内<span class="cite-dot">2</span>。
              </p>
              <div class="mini-verify-strip">
                <div class="mini-kv"><span>履约状态</span><strong>已签收</strong></div>
                <div class="mini-kv"><span>售后剩余</span><strong class="is-green-text">12 天</strong></div>
                <div class="mini-kv"><span>手册定位</span><strong class="is-blue-text">第 14 页</strong></div>
              </div>
            </div>
            <div class="chip-row">
              <span class="chip">手册引用 · P.14</span>
              <span class="chip is-green">只读订单已联动</span>
              <span class="chip is-neutral">原图证据可展开</span>
            </div>
          </div>

          <!-- Scene 02: BI Analytics -->
          <div :class="['mini-scene', { 'is-active': active === 1 }]" :aria-hidden="active !== 1">
            <div class="bi-summary">
              <strong>核心结论：</strong>华东与华南大区贡献主要订单增量，指标口径已通过只读数仓校验。
            </div>
            <div class="bi-kpi-row">
              <div class="bi-kpi"><span>统计维度</span><strong>4 大区</strong></div>
              <div class="bi-kpi"><span>校验状态</span><strong class="is-green-text">只读通过</strong></div>
              <div class="bi-kpi"><span>SQL 护栏</span><strong class="is-blue-text">SELECT</strong></div>
            </div>
            <div class="bi-bars" aria-label="图表布局示意">
              <div class="bi-bar-item">
                <span>华东区域</span>
                <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 86%"></div></div>
                <span class="bi-bar-val">86%</span>
              </div>
              <div class="bi-bar-item">
                <span>华南区域</span>
                <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 64%"></div></div>
                <span class="bi-bar-val">64%</span>
              </div>
              <div class="bi-bar-item">
                <span>华北区域</span>
                <div class="bi-bar-track"><div class="bi-bar-fill" style="width: 45%"></div></div>
                <span class="bi-bar-val">45%</span>
              </div>
            </div>
            <div class="chip-row">
              <span class="chip is-green">✓ 只读 SQL 口径可展开核对</span>
              <span class="chip is-neutral">图表与明细联动导出</span>
            </div>
          </div>

          <!-- Scene 03: Catalog & Compare -->
          <div :class="['mini-scene', { 'is-active': active === 2 }]" :aria-hidden="active !== 2">
            <div class="cat-toolbar">
              <div class="cat-search-pill">
                <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
                <span>按型号、品牌或关键规格参数检索…</span>
              </div>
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
            <div class="cat-compare-bar">
              <span>已锁定 2 项候选 SKU · 3 项核心规格存在差异</span>
              <span>查看规格对比 →</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div>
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
    </div>
  </aside>
</template>

<style scoped>
.preview-pane {
  container-type: inline-size;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 28px 32px 24px;
  background:
    radial-gradient(circle at 0% 0%, color-mix(in srgb, var(--color-primary) 10%, transparent), transparent 48%),
    radial-gradient(circle at 100% 100%, color-mix(in srgb, var(--color-info) 7%, transparent), transparent 46%),
    radial-gradient(color-mix(in srgb, var(--color-primary) 8%, transparent) 1px, transparent 1px) 0 0 / 20px 20px,
    var(--color-canvas);
  border-right: 1px solid var(--color-border);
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
  color: var(--color-text);
  text-decoration: none;
}
.brand-logo {
  display: block;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  flex-shrink: 0;
  box-shadow: var(--shadow-card);
}
.brand-name {
  font-size: 15.5px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.version-pill {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  color: var(--color-primary);
  background: var(--color-surface);
  border: 1px solid var(--color-primary-border);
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
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.autoplay-btn:hover {
  border-color: var(--color-primary-border);
  color: var(--color-primary);
}
.autoplay-btn:active {
  transform: scale(var(--press-scale-sm));
}
.autoplay-btn:focus-visible {
  outline: var(--focus-width) solid var(--focus-color);
  outline-offset: 2px;
}
.autoplay-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-success);
}
.autoplay-dot.is-paused {
  background: var(--color-secondary);
}

.preview-header {
  margin: 20px 0 16px;
}
.preview-headline {
  margin: 0 0 6px;
  font-size: clamp(21px, 2vw, 25px);
  line-height: 1.32;
  letter-spacing: -0.025em;
  font-weight: 700;
  color: var(--color-text);
}
.preview-sub {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--color-secondary);
}

.mini-workbench {
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: var(--shadow-card), var(--rim-light);
}
.mini-chrome {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  height: 42px;
  padding: 0 12px;
  background: var(--color-surface-subtle);
  border-bottom: 1px solid var(--color-border);
  flex-shrink: 0;
}
.mini-chrome-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.window-dots {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}
.window-dots span {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--color-border-strong);
}
.mini-nav {
  display: flex;
  align-items: center;
  gap: 3px;
}
.mini-nav-btn {
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-secondary);
  padding: 4px 9px;
  border-radius: 6px;
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color var(--duration-release) var(--ease-tactile), color var(--duration-release) var(--ease-tactile), border-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile);
}
.mini-nav-btn:hover {
  background: var(--color-surface-subtle);
  color: var(--color-text);
}
.mini-nav-btn[aria-pressed='true'] {
  background: var(--color-selected);
  border-color: var(--color-primary-border);
  color: var(--color-primary);
  font-weight: 600;
}
.mini-nav-btn:active {
  transform: scale(var(--press-scale-sm));
}
.mini-nav-btn:focus-visible {
  outline: var(--focus-width) solid var(--focus-color);
  outline-offset: 1px;
}
.mini-route {
  font-family: var(--font-mono);
  font-size: 10.5px;
  color: var(--color-secondary);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 220px;
}

/* Strictly Fixed-Height Stage (Zero Layout Shift) */
.mini-stage {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: stretch;
  overflow: hidden;
  min-height: 316px;
  background: var(--color-surface);
}
.mini-scene {
  grid-area: 1 / 1;
  min-width: 0;
  min-height: 316px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  opacity: 0;
  transform: translateY(6px);
  pointer-events: none;
  transition: opacity var(--duration-panel) var(--ease-panel), transform var(--duration-panel) var(--ease-panel);
}
.mini-scene.is-active {
  opacity: 1;
  transform: translateY(0);
  pointer-events: auto;
}
.mini-scene > * {
  min-width: 0;
}

/* Scene 01 */
.chat-user-bubble {
  align-self: flex-end;
  max-width: 86%;
  background: var(--color-primary);
  color: var(--color-on-primary);
  padding: 8px 13px;
  border-radius: 10px 10px 2px 10px;
  font-size: 12px;
  line-height: 1.5;
  font-weight: 500;
  box-shadow: var(--shadow-card);
}
.trace-compact {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  font-size: 11px;
  color: var(--color-secondary);
}
.trace-compact-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  color: var(--color-text);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trace-green-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-success);
}
.trace-tag {
  color: var(--color-primary);
  font-weight: 600;
}
.mini-answer-card {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  padding: 11px 13px;
  background: var(--color-surface);
  display: grid;
  gap: 8px;
  box-shadow: var(--shadow-card);
}
.mini-answer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--color-text);
  min-width: 0;
}
.mini-answer-head > span:first-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mini-answer-card p {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--color-secondary);
}
.cite-dot {
  display: inline-grid;
  place-items: center;
  width: 15px;
  height: 15px;
  border-radius: 50%;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 700;
  vertical-align: middle;
  margin: 0 2px;
}
.mini-verify-strip {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.mini-kv {
  padding: 7px 10px;
  border-radius: 8px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
  display: grid;
  gap: 2px;
}
.mini-kv span { font-size: 10.5px; color: var(--color-secondary); }
.mini-kv strong { font-size: 12.5px; font-weight: 700; color: var(--color-text); font-variant-numeric: tabular-nums; }

/* Chips */
.chip-row { display: flex; flex-wrap: wrap; gap: 6px; }
.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary);
}
.chip.is-green { border-color: var(--color-success-border); background: var(--color-success-bg); color: var(--color-success); }
.chip.is-neutral { border-color: var(--color-border); background: var(--color-surface-subtle); color: var(--color-secondary); font-weight: 500; }
.chip-compact { padding: 1px 6px; font-size: 10px; }

/* Scene 02 */
.bi-summary {
  padding: 9px 12px;
  border: 1px solid var(--color-primary-border);
  border-left: 3px solid var(--color-primary);
  border-radius: 8px;
  background: var(--color-selected);
  font-size: 12px;
  line-height: 1.5;
  color: var(--color-text);
}
.bi-kpi-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.bi-kpi {
  padding: 9px 11px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface-subtle);
  display: grid;
  gap: 3px;
}
.bi-kpi span { font-size: 11px; color: var(--color-secondary); }
.bi-kpi strong { font-size: 15px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--color-text); }
.is-green-text { color: var(--color-success) !important; }
.is-blue-text { color: var(--color-primary) !important; }
.bi-bars {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 11px 13px;
  display: grid;
  gap: 9px;
  background: var(--color-surface);
}
.bi-bar-item {
  display: grid;
  grid-template-columns: 66px minmax(0, 1fr) 40px;
  align-items: center;
  gap: 10px;
  font-size: 11.5px;
  color: var(--color-secondary);
  min-width: 0;
}
.bi-bar-item > span:first-child {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.bi-bar-track { height: 8px; border-radius: 999px; background: var(--color-surface-subtle); overflow: hidden; }
.bi-bar-fill { height: 100%; border-radius: 999px; background: var(--color-primary); transform-origin: left center; animation: preview-bar-enter 520ms var(--ease-panel) backwards; }
@keyframes preview-bar-enter { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@media (prefers-reduced-motion: reduce) { .bi-bar-fill { animation: none; } }
.bi-bar-val { text-align: right; font-family: var(--font-mono); color: var(--color-secondary); font-size: 11px; }

/* Scene 03 */
.cat-toolbar { display: flex; align-items: center; gap: 8px; }
.cat-search-pill {
  flex: 1;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  font-size: 11.5px;
  color: var(--color-secondary);
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
}
.cat-search-pill > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.cat-card {
  padding: 10px 11px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-surface);
  display: grid;
  gap: 4px;
  min-width: 0;
}
.cat-card.is-picked { border-color: var(--color-primary-border); background: var(--color-surface-subtle); }
.cat-card-top { display: flex; justify-content: space-between; align-items: center; font-size: 10.5px; color: var(--color-secondary); }
.cat-card strong { font-size: 12px; color: var(--color-text); }
.cat-card strong,
.cat-card-meta {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cat-card-meta { font-size: 11px; color: var(--color-secondary); }
.cat-compare-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 11px;
  border-radius: 8px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  font-size: 11.5px;
  color: var(--color-primary-hover);
  font-weight: 500;
}

/* Bottom Scene Switcher Cards */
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
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: color-mix(in srgb, var(--color-surface) 78%, transparent);
  font-family: inherit;
  cursor: pointer;
  transition:
    border-color var(--duration-release) var(--ease-tactile),
    background-color var(--duration-release) var(--ease-tactile),
    box-shadow var(--duration-release) var(--ease-tactile),
    transform var(--duration-release) var(--ease-tactile);
}
.scene-tab:hover {
  background: var(--color-surface);
  border-color: var(--color-border-strong);
  box-shadow: var(--shadow-card);
}
.scene-tab.is-active {
  background: var(--color-surface);
  border-color: var(--color-primary-border);
  box-shadow: var(--shadow-card), var(--rim-light);
}
.scene-tab:active {
  transform: scale(var(--press-scale-sm));
}
.scene-tab:focus-visible {
  outline: var(--focus-width) solid var(--focus-color);
  outline-offset: 2px;
}
.scene-tab-num {
  display: block;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-secondary);
  margin-bottom: 3px;
}
.scene-tab.is-active .scene-tab-num { color: var(--color-primary); font-weight: 600; }
.scene-tab strong { display: block; font-size: 12px; color: var(--color-text); margin-bottom: 2px; }
.scene-tab small { display: block; font-size: 11px; color: var(--color-secondary); line-height: 1.4; }
.scene-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  background: var(--color-primary);
  transform-origin: left;
  transform: scaleX(0);
}
.scene-tab.is-active .scene-progress.is-running { animation: barFill 5.5s linear forwards; }
.scene-tab.is-active .scene-progress.is-still { transform: scaleX(1); }
@keyframes barFill {
  from { transform: scaleX(0); }
  to { transform: scaleX(1); }
}
.preview-foot {
  margin: 12px 0 0;
  font-size: 11px;
  color: var(--color-text-muted);
}

@container (max-width: 760px) {
  .preview-pane {
    padding-inline: 22px;
  }
  .mini-route {
    display: none;
  }
  .mini-nav {
    max-width: 100%;
    overflow-x: auto;
    scrollbar-width: none;
  }
  .mini-nav::-webkit-scrollbar {
    display: none;
  }
  .mini-nav-btn {
    flex: 0 0 auto;
  }
  .mini-stage {
    min-height: 332px;
  }
  .mini-scene {
    min-height: 332px;
    padding: 14px;
  }
  .mini-verify-strip,
  .bi-kpi-row {
    grid-template-columns: 1fr;
  }
  .cat-grid {
    grid-template-columns: 1fr;
  }
  .cat-grid .cat-card:nth-child(n + 3) {
    display: none;
  }
  .cat-compare-bar {
    align-items: flex-start;
    flex-direction: column;
    gap: 3px;
  }
}

@container (max-width: 470px) {
  .preview-pane {
    padding-inline: 16px;
  }
  .preview-top {
    gap: 7px;
  }
  .brand-name {
    font-size: 14px;
  }
  .version-pill {
    font-size: 10px;
    padding-inline: 7px;
  }
  .autoplay-btn {
    margin-left: 0;
  }
  .preview-headline {
    font-size: 20px;
  }
  .mini-chrome {
    padding-inline: 9px;
  }
  .window-dots {
    display: none;
  }
  .mini-nav-btn {
    padding-inline: 7px;
    font-size: 10.5px;
  }
  .mini-stage {
    min-height: 356px;
  }
  .mini-scene {
    min-height: 356px;
    padding: 12px;
  }
  .trace-compact {
    align-items: flex-start;
  }
  .trace-tag {
    flex: 0 0 auto;
  }
  .bi-bar-item {
    grid-template-columns: 58px minmax(0, 1fr) 34px;
    gap: 7px;
  }
  .scene-tabs {
    gap: 6px;
  }
  .scene-tab {
    padding: 9px;
  }
  .scene-tab small {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .mini-scene {
    transition: none;
    transform: none;
  }
  .autoplay-btn:active,
  .mini-nav-btn:active,
  .scene-tab:active {
    transform: none;
  }
}
</style>
