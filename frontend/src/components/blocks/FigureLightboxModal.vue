<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import type { FigureAsset } from '../../types'
import type { FigureLoadStatus } from '../../services/figures'
import MotionModal from '../ui/MotionModal.vue'
import EvidenceControls from '../workspace/EvidenceControls.vue'
import EvidenceCanvas from '../workspace/EvidenceCanvas.vue'

const props = defineProps<{ open: boolean; figure: FigureAsset | null; status: FigureLoadStatus; version: number; locations: { label: string }[] }>()
const emit = defineEmits<{ close: []; locate: [index: number]; retry: []; loaded: [version: number]; failed: [version: number] }>()
const titleId = useId()
const zoom = ref(100)
const activeFigure = computed(() => props.figure)
watch(() => props.figure?.figureId, () => { zoom.value = 100 })
function imageVersion(event: Event) { return Number((event.currentTarget as HTMLImageElement).dataset.version) }
</script>

<template>
  <Teleport to="body">
    <MotionModal :open="open && !!activeFigure" wide :labelled-by="titleId" @close="emit('close')">
      <section v-if="activeFigure" class="figure-lightbox-card">
        <header>
          <div>
            <h2 :id="titleId">{{ activeFigure.caption }}</h2>
            <p>{{ activeFigure.documentName || '来源手册（未提供文件名）' }} · 物理第 {{ activeFigure.page }} 页</p>
          </div>
          <div class="lightbox-head-tools">
            <EvidenceControls v-if="status === 'ready'" :zoom="zoom" :max="200" @zoom="zoom = $event" />
            <button type="button" class="close" aria-label="关闭原图预览" autofocus @click="emit('close')">×</button>
          </div>
        </header>
        <div class="figure-stage" :aria-busy="status === 'loading' || status === 'resigning'">
          <template v-if="status === 'failed'"><div class="figure-degraded" role="status"><p>图示暂不可读取</p><button type="button" @click="emit('retry')">重新读取</button></div></template>
          <p v-else-if="status === 'resigning'" role="status">正在续签图示…</p>
          <template v-else>
            <div class="figure-canvas" :style="{ width: `${zoom}%` }">
              <EvidenceCanvas :key="version" :version="version" :src="activeFigure.url" :alt="activeFigure.caption" :page="activeFigure.page"
                @loaded="emit('loaded', imageVersion($event))" @failed="emit('failed', imageVersion($event))" />
            </div>
          </template>
        </div>
        <p class="signature-note">图示仅限具有当前资料读取权限的会话访问。</p>
        <footer>
          <p v-if="!locations.length" class="signature-note">缺少可唯一核对的引用，请从答复来源查看手册。</p>
          <p v-else-if="locations.length > 1" class="signature-note">同页存在多处引用，请选择要核对的摘录。</p>
          <button v-for="(item, index) in locations" :key="index" type="button" @click="emit('locate', index)">
            {{ locations.length === 1 ? '定位原手册' : item.label }}
          </button>
        </footer>
      </section>
    </MotionModal>
  </Teleport>
</template>

<style scoped>
.figure-lightbox-card { box-sizing: border-box; padding: 18px 20px; color: var(--color-text); }
header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 12px; }
header > div { min-width: 0; }
.lightbox-head-tools { display: inline-flex; align-items: center; gap: 8px; flex-shrink: 0; }
h2 { margin: 0; font-size: 16px; overflow-wrap: anywhere; }
header p, .signature-note { margin: 6px 0 10px; color: var(--ink-muted); font-size: 12px; overflow-wrap: anywhere; }
.close { flex-shrink: 0; width: 32px; height: 32px; display: inline-grid; place-items: center; padding: 0; font-size: 20px; line-height: 1; color: var(--color-secondary); }
.figure-stage { display: flex; min-height: 180px; max-height: 60dvh; padding: 12px; border: 1px solid var(--color-border); border-radius: var(--radius-control); background: var(--color-surface-subtle); overflow: auto; }
.figure-canvas { flex-shrink: 0; margin: auto; transition: width 160ms var(--ease-micro); }
.figure-degraded { width: 100%; padding: 20px; text-align: center; box-sizing: border-box; background: repeating-linear-gradient(135deg, var(--bg-subtle) 0 8px, var(--bg-surface) 8px 16px); }
.figure-degraded p { color: var(--ink-secondary); }
footer button { overflow-wrap: anywhere; text-align: left; }
footer { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px; }
button { padding: 6px 10px; background: var(--bg-surface); border: 1px solid var(--border); border-radius: var(--r-md); color: var(--accent); font: inherit; font-size: 12px; cursor: pointer; transition: border-color var(--duration-release) var(--ease-tactile), background-color var(--duration-release) var(--ease-tactile), transform var(--duration-release) var(--ease-tactile); }
button:hover, button:focus-visible { border-color: var(--accent); }
button:focus-visible { outline: var(--focus-width) solid var(--focus-color); outline-offset: var(--focus-offset); }
button:disabled { color: var(--ink-muted); cursor: not-allowed; }
</style>
