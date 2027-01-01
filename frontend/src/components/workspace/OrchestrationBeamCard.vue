<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Icon from '../Icon.vue'
import AnimatedBeam from '../ui/AnimatedBeam.vue'
import BorderBeam from '../ui/BorderBeam.vue'
import { prefersReducedMotion } from '../../services/motion'

const emit = defineEmits<{ choose: [question: string] }>()

const containerRef = ref<HTMLElement | null>(null)
const userNodeRef = ref<HTMLElement | null>(null)
const hubNodeRef = ref<HTMLElement | null>(null)
const kbNodeRef = ref<HTMLElement | null>(null)
const biNodeRef = ref<HTMLElement | null>(null)
const orderNodeRef = ref<HTMLElement | null>(null)
const mcpNodeRef = ref<HTMLElement | null>(null)

const mounted = ref(false)
const beamActive = ref(false)
onMounted(() => {
  mounted.value = true
})

function setBeamActive(active: boolean) {
  beamActive.value = active && !prefersReducedMotion()
}

const targets = [
  {
    key: 'kb',
    title: '知识库溯源',
    desc: '原厂手册与 BBox 框选定位',
    icon: 'book-open' as const,
    accent: 'var(--color-info)',
    question: 'Tenda AC8 V5.0 有几个 WAN/LAN 网口，速率规格分别是什么？',
  },
  {
    key: 'bi',
    title: '经营问数 BI',
    desc: '只读 SQL 校验与图表联动',
    icon: 'chart-column' as const,
    accent: 'var(--color-success)',
    question: '统计近 30 天各地区订单总额与销量排行，并按金额降序展示',
  },
  {
    key: 'order',
    title: '订单与履约',
    desc: '授权隔离查询与售后边界核验',
    icon: 'headset' as const,
    accent: 'var(--color-warning)',
    question: '查询我最近一笔订单的物流进度，并核对当前是否满足售后资格',
  },
  {
    key: 'mcp',
    title: '个人 MCP 工具',
    desc: 'HTTP-Only 加密挂载与动态扩展',
    icon: 'layout-dashboard' as const,
    accent: 'var(--color-danger)',
    question: '对比两款主流千兆双频路由器的核心网口与无线规格，给出选型建议',
  },
] as const

function setTargetRef(key: string, el: unknown) {
  const dom = el instanceof HTMLElement ? el : null
  if (key === 'kb') kbNodeRef.value = dom
  else if (key === 'bi') biNodeRef.value = dom
  else if (key === 'order') orderNodeRef.value = dom
  else if (key === 'mcp') mcpNodeRef.value = dom
}
</script>

<template>
  <section
    ref="containerRef"
    class="relative overflow-hidden rounded-2xl border border-border bg-surface/95 p-5 shadow-sm transition-colors sm:p-6"
    aria-label="多源协同路由拓扑"
    @pointerenter="setBeamActive(true)"
    @pointerleave="setBeamActive(false)"
    @focusin="setBeamActive(true)"
    @focusout="setBeamActive(false)"
  >
    <div class="mb-4 flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 class="font-sans text-[15px] font-semibold text-text">多源智能路由与证据协同</h3>
        <p class="mt-0.5 text-xs text-secondary">点击右侧任意能力节点，直接发起对应场景提问并实时溯源</p>
      </div>
      <span class="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-[11px] font-medium text-secondary">
        <span class="h-1.5 w-1.5 rounded-full bg-success" aria-hidden="true"></span>
        自动意图路由 · 严格证据门禁
      </span>
    </div>

    <div class="relative z-10 grid grid-cols-1 items-center gap-5 sm:grid-cols-[150px_1fr_240px]">
      <!-- Left: User Prompt Node -->
      <div class="flex justify-center sm:justify-start">
        <div
          ref="userNodeRef"
          class="flex w-full max-w-[168px] items-center gap-2.5 rounded-xl border border-border-strong bg-surface px-3.5 py-3 shadow-xs"
        >
          <span class="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-surface-subtle text-text">
            <Icon name="search" :size="15" />
          </span>
          <div class="min-w-0">
            <strong class="block truncate text-xs font-semibold text-text">自然语言提问</strong>
            <span class="block truncate text-[11px] text-secondary">单句或复合意图</span>
          </div>
        </div>
      </div>

      <!-- Center: Hub Node with BorderBeam -->
      <div class="flex justify-center">
        <div
          ref="hubNodeRef"
          class="relative flex items-center gap-3 rounded-2xl border border-border-strong bg-surface px-4 py-3.5 shadow-md"
        >
          <BorderBeam :active="beamActive" :duration="6.5" :border-width="1.5" color-from="var(--color-primary)" color-to="var(--color-border-strong)" />
          <img src="/zhanggui-icon.png" width="32" height="32" alt="" class="h-8 w-8 shrink-0 rounded-lg" />
          <div class="min-w-0">
            <strong class="block font-sans text-sm font-semibold text-text">掌柜智元中枢</strong>
            <span class="block text-[11px] text-secondary">检索 · 校验 · 协同编排</span>
          </div>
        </div>
      </div>

      <!-- Right: 4 Capability Nodes -->
      <div class="grid grid-cols-2 gap-2.5 sm:grid-cols-1">
        <button
          v-for="item in targets"
          :key="item.key"
          :ref="el => setTargetRef(item.key, el)"
          type="button"
          class="group flex w-full items-center gap-2.5 rounded-xl border border-border bg-surface px-3 py-2.5 text-left transition-all hover:-translate-y-0.5 hover:border-border-strong hover:bg-surface-subtle hover:shadow-xs"
          @click="emit('choose', item.question)"
        >
          <span
            class="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-surface-subtle text-text transition-colors group-hover:bg-primary group-hover:text-on-primary"
          >
            <Icon :name="item.icon" :size="14" />
          </span>
          <span class="min-w-0 flex-1">
            <strong class="block truncate text-xs font-semibold text-text">{{ item.title }}</strong>
            <span class="block truncate text-[11px] text-secondary">{{ item.desc }}</span>
          </span>
          <span class="text-xs text-secondary opacity-0 transition-opacity group-hover:opacity-100" aria-hidden="true">→</span>
        </button>
      </div>
    </div>

    <!-- Animated SVG Beams (Desktop / Tablet >= 640px) -->
    <div v-if="mounted && beamActive" class="pointer-events-none hidden sm:block">
      <AnimatedBeam
        :container-ref="containerRef"
        :from-ref="userNodeRef"
        :to-ref="hubNodeRef"
        :duration="3.2"
        gradient-start-color="var(--color-text)"
        gradient-stop-color="var(--color-primary)"
      />
      <AnimatedBeam
        :container-ref="containerRef"
        :from-ref="hubNodeRef"
        :to-ref="kbNodeRef"
        :curvature="-28"
        :duration="3.6"
        :delay="0.2"
        gradient-start-color="var(--color-primary)"
        gradient-stop-color="var(--color-info)"
      />
      <AnimatedBeam
        :container-ref="containerRef"
        :from-ref="hubNodeRef"
        :to-ref="biNodeRef"
        :curvature="-10"
        :duration="3.8"
        :delay="0.55"
        gradient-start-color="var(--color-primary)"
        gradient-stop-color="var(--color-success)"
      />
      <AnimatedBeam
        :container-ref="containerRef"
        :from-ref="hubNodeRef"
        :to-ref="orderNodeRef"
        :curvature="10"
        :duration="4.0"
        :delay="0.9"
        gradient-start-color="var(--color-info)"
        gradient-stop-color="var(--color-warning)"
      />
      <AnimatedBeam
        :container-ref="containerRef"
        :from-ref="hubNodeRef"
        :to-ref="mcpNodeRef"
        :curvature="28"
        :duration="4.2"
        :delay="1.25"
        gradient-start-color="var(--color-success)"
        gradient-stop-color="var(--color-danger)"
      />
    </div>
  </section>
</template>
