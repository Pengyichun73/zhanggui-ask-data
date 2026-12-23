<script setup lang="ts">
import { onMounted, onScopeDispose, ref } from 'vue'
const scenes = [
  { title: 'AI 联合问答', nav: '工作台', route: 'workspace', question: '如何使用对应型号的手册排查设备问题？', description: '明确型号，沿引用查看依据。' },
  { title: '智能问数 BI', nav: '智能问数', route: 'analytics', question: '不同商品类别的数量如何分布？', description: '只读查询，口径可回读核对。' },
  { title: 'AI 商品选型', nav: '商品目录', route: 'catalog', question: '根据使用需求，筛选有资料可核对的商品。', description: '确认需求，核对规格与手册。' },
]
const active = ref(0), paused = ref(false), reduced = ref(false)
let timer: ReturnType<typeof setInterval> | undefined
let media: MediaQueryList | undefined
function cycle() { if (timer) clearInterval(timer); if (!paused.value && !reduced.value) timer = setInterval(() => { active.value = (active.value + 1) % scenes.length },5500) }
function select(index: number) { active.value = index; cycle() }
function toggle() { paused.value = !paused.value; cycle() }
function motionChange() { reduced.value = !!media?.matches; cycle() }
onMounted(() => { media = window.matchMedia('(prefers-reduced-motion: reduce)'); media.addEventListener('change',motionChange); motionChange() })
onScopeDispose(() => { if (timer) clearInterval(timer); media?.removeEventListener('change',motionChange) })
</script>

<template>
  <aside class="preview-pane" aria-label="工作台功能流程预览">
    <header class="preview-brand"><a href="#/login"><img src="/zhanggui-icon.png" width="30" height="30" alt="" /><strong>掌柜智元</strong></a><span class="version">V2.0 工作台</span><button type="button" class="autoplay" :aria-pressed="paused" @click="toggle"><i :class="{ still: paused || reduced }" />{{ reduced ? '功能预览 · 手动切换' : paused ? '已暂停 · 继续轮播' : '功能预览 · 自动轮播' }}</button></header>
    <h2>一次登录，直达商品选型、<br />手册溯源与数仓问答</h2><p class="intro">从需求到依据，让每一步都有出处。</p>
    <div class="mini-workbench">
      <nav aria-label="预览场景"><button v-for="(scene,index) in scenes" :key="scene.nav" type="button" :aria-pressed="active === index" @click="select(index)">{{ scene.nav }}</button></nav>
      <div class="address">ask.takagihub.online/#/{{ scenes[active]?.route }}</div>
      <div :key="active" class="scene">
        <div class="scene-heading"><span class="assistant-mark">智</span><strong>{{ scenes[active]?.title }}</strong><small>功能流程预览</small></div><p class="question">{{ scenes[active]?.question }}</p>
        <template v-if="active === 0"><div class="steps"><span>意图判别</span><b>→</b><span>手册检索</span><b>→</b><span>证据核对</span></div><div class="answer"><strong>先确定适用型号，再给出操作指引</strong><p>在对应资料范围内检索，回答关联来源与页码；涉及订单时核对本人订单上下文。</p><div class="evidence"><span>▤ 手册引用与物理页码</span><span>只读订单联动</span></div><small>原件与售后资格以实际查询结果为准</small></div></template>
        <template v-else-if="active === 1"><div class="answer"><strong>类别数量对比</strong><p>登录后按实际数仓结果生成图表</p><div class="chart" aria-label="图表布局示意，不代表业务统计"><div v-for="(label,index) in ['类别维度','数量指标','结果核对']" :key="label"><span>{{ label }}</span><i :style="{ '--bar': [0.85,0.62,0.42][index] }" /><small>—</small></div></div><span class="badge">✓ 只读数仓 SQL 口径可核验</span><small>图表为布局示意，不展示虚构统计值</small></div></template>
        <template v-else><span class="badge category">✦ 从需求识别商品类别</span><div class="product-grid"><article v-for="label in ['品牌与型号','核心规格','手册关联','差异依据']" :key="label"><span class="product-symbol">▧</span><strong>{{ label }}</strong><small>按真实目录核对</small></article></div><small class="catalog-note">候选型号与手册数在登录后按实际数据展示</small></template>
      </div>
    </div>
    <div class="scene-options" aria-label="选择预览场景"><button v-for="(scene,index) in scenes" :key="scene.title" type="button" :class="{ active: active === index }" :aria-pressed="active === index" @click="select(index)"><span>0{{ index + 1 }}</span><strong>{{ scene.title }}</strong><small>{{ scene.description }}</small><i v-if="active === index" :key="`${index}-${paused}-${reduced}`" :class="{ moving: !paused && !reduced }" /></button></div><p class="preview-note">功能流程预览，实际回答与商品信息以登录后的查询结果为准。</p>
  </aside>
</template>

<style scoped>
.preview-pane { min-width: 0; padding: 28px 30px 22px; background: radial-gradient(#2563eb12 .8px,transparent .8px) 0 0/20px 20px,linear-gradient(145deg,#f1f5f9,#eff6ff 56%,#f8fafc); border-right: 1px solid #0f172a16; } .preview-brand { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; } .preview-brand a { display: flex; align-items: center; gap: 8px; font-size: 16px; color: #0f172a; text-decoration: none; } .version { font-size: 10px; background: #fff; border: 1px solid #bfdbfe; color: #2563eb; border-radius: 20px; padding: 4px 8px; }
.autoplay { display: flex; align-items: center; gap: 5px; margin-left: auto; padding: 5px 7px; font-size: 10px; border: 1px solid #dbe5ef; background: #ffffffbf; border-radius: 20px; color: #64748b; cursor: pointer; } .autoplay i { width: 5px; height: 5px; border-radius: 50%; background: #15803d; animation: breathe 2s infinite; } .autoplay i.still { animation: none; }
h2 { font-size: clamp(22px,2.2vw,27px); letter-spacing: -.04em; line-height: 1.6; margin: 32px 0 8px; font-weight: 700; color: #0f172a; } .intro { margin: 0 0 25px; color: #64748b; font-size: 13px; } .mini-workbench { border: 1px solid #dbe4ef; border-radius: 16px; background: #ffffffeb; box-shadow: 0 12px 24px #1e3a8a0a; overflow: hidden; }
nav { display: flex; gap: 5px; padding: 12px 14px 7px; } nav button { border: 0; border-radius: 20px; padding: 6px 12px; font-size: 11px; background: transparent; color: #64748b; cursor: pointer; } nav button[aria-pressed='true'] { background: #eff6ff; color: #2563eb; font-weight: 600; } .address { font: 9px/1.5 monospace; color: #94a3b8; padding: 0 20px 10px; border-bottom: 1px solid #edf2f7; }
.scene { min-height: 286px; padding: 18px; box-sizing: border-box; animation: reveal .3s ease; } .scene-heading { display: flex; gap: 7px; align-items: center; font-size: 11px; } .scene-heading small { margin-left: auto; color: #94a3b8; font-size: 9px; } .assistant-mark { display: grid; place-items: center; width: 24px; height: 24px; border-radius: 7px; background: #2563eb; color: #fff; font-size: 10px; } .question { font-size: 11px; padding: 10px 12px; margin: 14px 0; color: #1e40af; background: #eff6ff; border-radius: 10px 10px 2px 10px; line-height: 1.7; }
.steps { display: flex; gap: 6px; align-items: center; margin-bottom: 12px; color: #64748b; font-size: 9px; } .steps span { background: #f8fafc; padding: 5px 8px; border-radius: 5px; border: 1px solid #e2e8f0; } .steps b { color: #94a3b8; } .answer { padding: 12px; border: 1px solid #e2e8f0; border-radius: 12px; color: #334155; } .answer strong { font-size: 11px; } .answer p { font-size: 10px; color: #64748b; line-height: 1.8; margin: 6px 0 10px; } .answer small,.catalog-note { display: block; color: #94a3b8; font-size: 9px; margin-top: 9px; line-height: 1.6; } .evidence { display: flex; flex-wrap: wrap; gap: 5px; } .evidence span,.badge { display: inline-block; padding: 4px 6px; background: #eff6ff; border-radius: 5px; font-size: 9px; color: #2563eb; } .evidence span + span { background: #f0fdf4; color: #15803d; }
.chart { display: grid; gap: 12px; margin: 14px 0; } .chart div { display: flex; align-items: center; gap: 8px; font-size: 9px; } .chart span { width: 48px; flex-shrink: 0; color: #64748b; } .chart i { height: 9px; width: 60%; transform: scaleX(var(--bar)); transform-origin: left; background: #2563eb; border-radius: 3px; animation: grow .6s ease; } .chart small { margin: 0; font-variant-numeric: tabular-nums; } .category { margin-bottom: 10px; }
.product-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .product-grid article { display: grid; grid-template-columns: 27px 1fr; gap: 4px 7px; padding: 10px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; } .product-symbol { grid-row: span 2; color: #2563eb; background: #eff6ff; border-radius: 6px; display: grid; place-items: center; } .product-grid strong { font-size: 10px; color: #334155; } .product-grid small { font-size: 9px; color: #94a3b8; }
.scene-options { display: grid; grid-template-columns: repeat(3,1fr); gap: 8px; margin-top: 18px; } .scene-options button { position: relative; overflow: hidden; padding: 11px 10px; border-radius: 12px; background: #ffffffbd; border: 1px solid #dbe4ef; text-align: left; cursor: pointer; transition: transform .2s; } .scene-options button:hover { transform: translateY(-1px); } .scene-options button.active { border-color: #93b8f6; background: #fff; } .scene-options span { display: block; font: 10px monospace; color: #94a3b8; margin-bottom: 6px; } .scene-options strong { display: block; color: #334155; font-size: 10px; } .scene-options small { display: block; color: #94a3b8; font-size: 9px; line-height: 1.7; margin-top: 5px; } .scene-options i { position: absolute; bottom: 0; left: 0; right: 0; height: 2px; background: #2563eb; transform-origin: left; } .scene-options i.moving { animation: progress 5.5s linear; } .preview-note { color: #94a3b8; font-size: 9px; margin: 15px 0 0; }
button:focus-visible,a:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; } @keyframes progress { from { transform: scaleX(0); } to { transform: scaleX(1); } } @keyframes reveal { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } } @keyframes breathe { 50% { opacity: .4; } } @keyframes grow { from { transform: scaleX(0); } to { transform: scaleX(var(--bar)); } }
@media(prefers-reduced-motion:reduce) { *,*::before,*::after { animation: none !important; transition: none !important; } } @media(max-width:920px) { .preview-pane { display: none; } }
</style>
