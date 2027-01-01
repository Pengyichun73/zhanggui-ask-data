<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import AppSelect from '../../../components/AppSelect.vue'
import type { PlanRequirement } from '../selection-plans'
import { specLabel, type CatalogAttribute, type CatalogCategory, type CatalogDetail, type SpecFilter } from '../types'

const props = defineProps<{
  details: CatalogDetail[]
  categories: CatalogCategory[]
  activeCategoryId: string
  requirements: PlanRequirement[]
}>()

const emit = defineEmits<{
  'update:activeCategoryId': [categoryId: string]
  'update:requirements': [items: PlanRequirement[]]
}>()

const aiPrompt = ref('')
const aiBusy = ref(false)
const aiError = ref('')
const aiNotice = ref('')
let aiController: AbortController | undefined

const manualAttrId = ref('')
const manualPriority = ref<'required' | 'excluded' | 'preferred'>('preferred')
const manualOperator = ref<'eq' | 'gte' | 'lte'>('eq')
const manualValue = ref('')
const manualBoolValue = ref<'true' | 'false'>('true')
const manualWeight = ref(3)
const manualError = ref('')

const categoryGroups = computed(() => {
  const map = new Map<string, { id: string; name: string; count: number }>()
  for (const item of props.details) {
    const cur = map.get(item.category_id)
    if (cur) cur.count += 1
    else map.set(item.category_id, { id: item.category_id, name: item.category_name, count: 1 })
  }
  return [...map.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name))
})

const activeCategory = computed<CatalogCategory | undefined>(() =>
  props.categories.find(c => c.id === props.activeCategoryId),
)

const categoryDetails = computed(() =>
  props.details.filter(item => item.category_id === props.activeCategoryId),
)

interface AttributeCandidateMeta {
  attr: CatalogAttribute
  verifiedCount: number
  knownCount: number
  sampleValues: Array<{ raw: string | boolean; unit: string | null; label: string }>
}

const availableAttributes = computed<AttributeCandidateMeta[]>(() => {
  const attrMap = new Map<string, CatalogAttribute>()
  for (const attr of activeCategory.value?.attributes ?? []) {
    attrMap.set(attr.id, attr)
  }
  for (const detail of categoryDetails.value) {
    for (const spec of detail.specifications) {
      if (!attrMap.has(spec.id)) attrMap.set(spec.id, spec)
    }
  }
  const list: AttributeCandidateMeta[] = []
  for (const attr of attrMap.values()) {
    let verifiedCount = 0
    let knownCount = 0
    const seen = new Set<string>()
    const sampleValues: Array<{ raw: string | boolean; unit: string | null; label: string }> = []
    for (const detail of categoryDetails.value) {
      const spec = detail.specifications.find(s => s.id === attr.id)
      if (!spec || spec.quality !== 'known' || spec.value === null) continue
      knownCount += 1
      if (spec.evidence_status === 'verified' && spec.evidence_origin === 'published_document') {
        verifiedCount += 1
      }
      const key = `${typeof spec.value}:${String(spec.value)}:${spec.canonical_unit ?? ''}`
      if (!seen.has(key)) {
        seen.add(key)
        sampleValues.push({
          raw: spec.value,
          unit: spec.canonical_unit ?? spec.raw_unit ?? null,
          label: specLabel(spec),
        })
      }
    }
    list.push({ attr, verifiedCount, knownCount, sampleValues })
  }
  return list.sort(
    (a, b) =>
      b.verifiedCount - a.verifiedCount ||
      b.knownCount - a.knownCount ||
      a.attr.display_order - b.attr.display_order,
  )
})

const selectedAttrMeta = computed(() =>
  availableAttributes.value.find(item => item.attr.id === manualAttrId.value) ?? null,
)

const attrSelectOptions = computed(() => [
  { value: '', label: '请选择品类属性…', disabled: true },
  ...availableAttributes.value.map(item => ({
    value: item.attr.id,
    label: `${item.attr.label}（原件核验 ${item.verifiedCount}/${categoryDetails.value.length}）`,
  })),
])

const operatorOptions = computed(() => {
  const type = selectedAttrMeta.value?.attr.value_type ?? 'text'
  if (type === 'number') {
    return [
      { value: 'gte', label: '≥ 不少于' },
      { value: 'lte', label: '≤ 不超过' },
      { value: 'eq', label: '= 等于' },
    ]
  }
  return [{ value: 'eq', label: '= 匹配' }]
})

watch(
  () => props.activeCategoryId,
  () => {
    manualAttrId.value = availableAttributes.value[0]?.attr.id ?? ''
    aiError.value = ''
    aiNotice.value = ''
    manualError.value = ''
  },
  { immediate: true },
)

watch(selectedAttrMeta, meta => {
  if (!meta) return
  if (meta.attr.value_type === 'boolean') {
    manualOperator.value = 'eq'
    manualBoolValue.value = 'true'
  } else if (meta.attr.value_type === 'number') {
    manualOperator.value = 'gte'
    const sample = meta.sampleValues[0]
    manualValue.value = sample ? String(sample.raw) : ''
  } else {
    manualOperator.value = 'eq'
    const sample = meta.sampleValues[0]
    manualValue.value = sample ? String(sample.raw) : ''
  }
})

interface QuickChip {
  key: string
  label: string
  req: PlanRequirement
}

const quickSuggestions = computed<QuickChip[]>(() => {
  if (!props.activeCategoryId) return []
  const chips: QuickChip[] = []
  for (const meta of availableAttributes.value) {
    if (chips.length >= 6) break
    if (!meta.sampleValues.length) continue
    const sample = meta.sampleValues[0]!
    const operator: SpecFilter['operator'] = meta.attr.value_type === 'number' ? 'gte' : 'eq'
    const opSign = operator === 'gte' ? '≥' : '='
    const valueText =
      typeof sample.raw === 'boolean'
        ? sample.raw
          ? '是'
          : '否'
        : `${sample.raw}${sample.unit ?? ''}`
    const condition: SpecFilter = {
      attribute_id: meta.attr.id,
      operator,
      value: sample.raw,
      unit: sample.unit,
    }
    chips.push({
      key: `${meta.attr.id}:${operator}:${String(sample.raw)}`,
      label: `${meta.attr.label} ${opSign} ${valueText}`,
      req: {
        priority: meta.verifiedCount > 0 ? 'preferred' : 'preferred',
        weight: 3,
        text: `${meta.attr.label} ${opSign} ${valueText}`,
        categoryId: props.activeCategoryId,
        condition,
      },
    })
  }
  return chips
})

function conditionKey(req: PlanRequirement): string {
  const c = req.condition
  return c
    ? JSON.stringify([req.categoryId, c.attribute_id, c.operator, c.value, c.unit ?? null])
    : JSON.stringify([req.categoryId, req.priority, req.text])
}

function addRequirements(incoming: PlanRequirement[]) {
  const merged = [...props.requirements]
  const keys = new Set(merged.map(conditionKey))
  let added = 0
  for (const item of incoming) {
    const k = conditionKey(item)
    if (keys.has(k)) continue
    keys.add(k)
    merged.push(item)
    added += 1
  }
  if (added > 0) emit('update:requirements', merged)
  return added
}

function addManualCondition() {
  manualError.value = ''
  const meta = selectedAttrMeta.value
  if (!meta || !props.activeCategoryId) {
    manualError.value = '请先选择需要核对的商品属性。'
    return
  }
  let parsedValue: string | boolean
  if (meta.attr.value_type === 'boolean') {
    parsedValue = manualBoolValue.value === 'true'
  } else {
    const raw = manualValue.value.trim()
    if (!raw) {
      manualError.value = '请输入期望取值，或点击下方候选值快速填入。'
      return
    }
    if (meta.attr.value_type === 'number' && !/^-?\d+(?:\.\d+)?$/.test(raw)) {
      manualError.value = '数值类属性请输入合法数字。'
      return
    }
    parsedValue = raw
  }
  const unit = meta.attr.canonical_unit ?? null
  const opSign = { eq: '=', gte: '≥', lte: '≤' }[manualOperator.value]
  const valLabel = typeof parsedValue === 'boolean' ? (parsedValue ? '是' : '否') : `${parsedValue}${unit ?? ''}`
  const added = addRequirements([
    {
      priority: manualPriority.value,
      weight: manualPriority.value === 'preferred' ? manualWeight.value : 1,
      text: `${meta.attr.label} ${opSign} ${valLabel}`,
      categoryId: props.activeCategoryId,
      condition: {
        attribute_id: meta.attr.id,
        operator: manualOperator.value,
        value: parsedValue,
        unit,
      },
    },
  ])
  if (!added) manualError.value = '该条件已在当前排序列表中。'
}

async function parseWithAi() {
  const prompt = aiPrompt.value.trim()
  if (!prompt || aiBusy.value || !props.activeCategoryId) return
  aiController?.abort()
  const controller = new AbortController()
  aiController = controller
  aiBusy.value = true
  aiError.value = ''
  aiNotice.value = ''
  try {
    const brands = [...new Set(categoryDetails.value.map(d => d.brand))]
    const result = await catalogClient.draftRequirements(
      {
        category: activeCategory.value,
        domainId: null,
        description: prompt,
      },
      props.categories,
      brands,
      controller.signal,
    )
    if (controller.signal.aborted) return
    const structured: PlanRequirement[] = []
    const reviewNotes: string[] = []
    for (const item of result.items) {
      if (item.priority !== 'review' && item.condition) {
        const attr = availableAttributes.value.find(a => a.attr.id === item.condition?.attribute_id)?.attr
        const opSign = { eq: '=', gte: '≥', lte: '≤' }[item.condition.operator]
        const valText =
          typeof item.condition.value === 'boolean'
            ? item.condition.value
              ? '是'
              : '否'
            : `${item.condition.value}${item.condition.unit ?? ''}`
        structured.push({
          priority: item.priority,
          weight: item.priority === 'preferred' ? 3 : 1,
          text: `${item.quote} · ${attr?.label ?? item.condition.attribute_id} ${opSign} ${valText}`,
          categoryId: props.activeCategoryId,
          condition: item.condition,
        })
      } else {
        reviewNotes.push(item.quote)
      }
    }
    const added = addRequirements(structured)
    if (added > 0) {
      aiNotice.value = `已解析并添加 ${added} 条结构化排序条件${reviewNotes.length ? `；另有 ${reviewNotes.length} 项语义参考（${reviewNotes.join('、')}）未强行转为硬规则` : ''}。`
      aiPrompt.value = ''
    } else if (reviewNotes.length) {
      aiNotice.value = `已识别关键词「${reviewNotes.join('、')}」，但当前品类未对应到结构化数值/布尔属性，可直接使用下方手动属性添加。`
    } else {
      aiNotice.value = '未提取到新的结构化属性条件，请尝试包含具体参数或直接从下方属性选择。'
    }
  } catch (failure) {
    if (!controller.signal.aborted) {
      aiError.value = failure instanceof Error ? failure.message : 'AI 需求解析暂不可用，请改用下方手动添加属性条件。'
    }
  } finally {
    if (aiController === controller) {
      aiBusy.value = false
      aiController = undefined
    }
  }
}

function updatePriority(index: number, nextPriority: 'required' | 'excluded' | 'preferred') {
  const next = props.requirements.map((item, idx) =>
    idx === index
      ? { ...item, priority: nextPriority, weight: nextPriority === 'preferred' ? item.weight ?? 3 : 1 }
      : item,
  )
  emit('update:requirements', next)
}

function updateWeight(index: number, weight: number) {
  const next = props.requirements.map((item, idx) => (idx === index ? { ...item, weight } : item))
  emit('update:requirements', next)
}

function removeCondition(index: number) {
  emit(
    'update:requirements',
    props.requirements.filter((_, idx) => idx !== index),
  )
}

function clearConditions() {
  emit(
    'update:requirements',
    props.requirements.filter(item => item.categoryId !== props.activeCategoryId),
  )
}

const activeRequirements = computed(() =>
  props.requirements
    .map((item, globalIndex) => ({ item, globalIndex }))
    .filter(({ item }) => item.categoryId === props.activeCategoryId && item.priority !== 'review' && item.condition),
)

onBeforeUnmount(() => aiController?.abort())
</script>

<template>
  <section class="cond-builder" aria-label="多属性选型条件构建器">
    <div class="cond-head">
      <div>
        <span class="cond-eyebrow">RQ3 CONTROLLED MULTI-ATTRIBUTE BUILDER</span>
        <h3>选型条件与偏好权重</h3>
        <p>直接在清单内构建必需、排除与偏好权重，实时驱动 Equal / Weighted / TOPSIS 三算法受控排序。</p>
      </div>
      <div v-if="categoryGroups.length > 1" class="cat-tabs" role="tablist" aria-label="切换参与排序的商品品类">
        <button
          v-for="group in categoryGroups"
          :key="group.id"
          type="button"
          role="tab"
          :aria-selected="group.id === activeCategoryId"
          :class="['cat-tab-pill', { active: group.id === activeCategoryId }]"
          @click="emit('update:activeCategoryId', group.id)"
        >
          <span>{{ group.name }}</span>
          <small>{{ group.count }}</small>
        </button>
      </div>
    </div>

    <div v-if="categoryGroups.length > 1" class="cat-isolation-note">
      当前清单包含 {{ categoryGroups.length }} 个品类；为防止跨品类属性错配，排序仅针对「{{ categoryGroups.find(g => g.id === activeCategoryId)?.name }}」的 {{ categoryDetails.length }} 款候选执行。
    </div>

    <div class="builder-grid">
      <div class="builder-box">
        <div class="builder-box-title">
          <strong>方式一 · AI 一句解析需求</strong>
          <span>自动映射至当前品类结构化属性</span>
        </div>
        <form class="ai-parse-row" @submit.prevent="parseWithAi">
          <input
            v-model="aiPrompt"
            type="text"
            maxlength="300"
            placeholder="例如：必需支持千兆端口，优先 Wi-Fi 6 与高性价比…"
            :disabled="aiBusy || !activeCategoryId"
          />
          <button type="submit" class="btn-parse" :disabled="aiBusy || !aiPrompt.trim()">
            {{ aiBusy ? '解析中…' : 'AI 解析' }}
          </button>
        </form>
        <p v-if="aiNotice" class="builder-feedback is-info" role="status">{{ aiNotice }}</p>
        <p v-if="aiError" class="builder-feedback is-error" role="alert">{{ aiError }}</p>

        <div v-if="quickSuggestions.length" class="quick-attrs">
          <span class="quick-label">本品类快捷偏好：</span>
          <button
            v-for="chip in quickSuggestions"
            :key="chip.key"
            type="button"
            class="quick-chip"
            @click="addRequirements([chip.req])"
          >
            + {{ chip.label }}
          </button>
        </div>
      </div>

      <div class="builder-box">
        <div class="builder-box-title">
          <strong>方式二 · 手动添加结构化条件</strong>
          <span>精准指定必需 / 排除 / 偏好与权重</span>
        </div>
        <div class="manual-row">
          <AppSelect
            v-model="manualAttrId"
            aria-label="选择商品属性"
            :options="attrSelectOptions"
          />
          <AppSelect
            v-model="manualPriority"
            aria-label="条件优先级"
            :options="[
              { value: 'required', label: '必需 (硬约束)' },
              { value: 'excluded', label: '排除 (硬约束)' },
              { value: 'preferred', label: '偏好 (参与打分)' },
            ]"
          />
          <AppSelect
            v-model="manualOperator"
            aria-label="比较运算符"
            :options="operatorOptions"
          />
          <AppSelect
            v-if="selectedAttrMeta?.attr.value_type === 'boolean'"
            v-model="manualBoolValue"
            aria-label="布尔取值"
            :options="[
              { value: 'true', label: '是 / 支持' },
              { value: 'false', label: '否 / 不支持' },
            ]"
          />
          <input
            v-else
            v-model="manualValue"
            type="text"
            class="manual-val-input"
            :placeholder="selectedAttrMeta?.attr.canonical_unit ? `输入数值 (${selectedAttrMeta.attr.canonical_unit})` : '输入期望值'"
          />
          <button type="button" class="btn-add-cond" @click="addManualCondition">+ 添加</button>
        </div>

        <div v-if="selectedAttrMeta && selectedAttrMeta.sampleValues.length && selectedAttrMeta.attr.value_type !== 'boolean'" class="sample-vals">
          <span>候选中已有取值：</span>
          <button
            v-for="sample in selectedAttrMeta.sampleValues.slice(0, 5)"
            :key="sample.label"
            type="button"
            class="sample-val-btn"
            @click="manualValue = String(sample.raw)"
          >
            {{ sample.label }}
          </button>
        </div>
        <p v-if="manualError" class="builder-feedback is-error" role="alert">{{ manualError }}</p>
      </div>
    </div>

    <div class="active-conds">
      <div class="active-conds-head">
        <div class="active-conds-title">
          <strong>当前生效条件（{{ activeRequirements.length }} 项）</strong>
          <span class="policy-pill">保守策略：硬约束仅认可已发布原件已核验值，未知项绝不按满足计分</span>
        </div>
        <button v-if="activeRequirements.length" type="button" class="btn-clear-conds" @click="clearConditions">
          清空本品类条件
        </button>
      </div>

      <div v-if="activeRequirements.length" class="cond-list">
        <div v-for="{ item, globalIndex } in activeRequirements" :key="conditionKey(item)" class="cond-row">
          <div class="cond-row-main">
            <select
              class="cond-priority-select"
              :class="`is-${item.priority}`"
              :value="item.priority"
              aria-label="切换条件优先级"
              @change="updatePriority(globalIndex, ($event.target as HTMLSelectElement).value as 'required' | 'excluded' | 'preferred')"
            >
              <option value="required">必需</option>
              <option value="excluded">排除</option>
              <option value="preferred">偏好</option>
            </select>
            <span class="cond-text">{{ item.text }}</span>
          </div>
          <div class="cond-row-controls">
            <label v-if="item.priority === 'preferred'" class="inline-weight">
              <span>权重 <strong>{{ item.weight ?? 1 }}</strong></span>
              <input
                type="range"
                min="1"
                max="5"
                step="1"
                :value="item.weight ?? 1"
                :aria-label="item.text + '，偏好权重 1 到 5'"
                @input="updateWeight(globalIndex, Number(($event.target as HTMLInputElement).value))"
              />
            </label>
            <span v-else class="hard-rule-tag">{{ item.priority === 'required' ? '不满足即淘汰' : '命中或未知保守暂缓' }}</span>
            <button type="button" class="cond-remove" aria-label="删除条件" @click="removeCondition(globalIndex)">×</button>
          </div>
        </div>
      </div>
      <div v-else class="cond-empty">
        尚未设定排序条件。你可以点击上方「本品类快捷偏好」、输入一句 AI 需求，或手动添加 1–3 条属性条件，立即查看 Equal / Weighted / TOPSIS 三算法受控排序结果。
      </div>
    </div>
  </section>
</template>

<style scoped>
.cond-builder {
  display: grid;
  gap: 14px;
  padding: 18px 20px;
  border-radius: 14px;
  border: 1px solid var(--color-border);
  background: linear-gradient(180deg, var(--color-surface) 0%, var(--color-surface-subtle) 100%);
}
.cond-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.cond-eyebrow {
  display: block;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--color-primary);
  margin-bottom: 3px;
}
.cond-head h3 { margin: 0; font-size: 16px; color: var(--color-text); }
.cond-head p { margin: 4px 0 0; font-size: 12.5px; color: var(--color-secondary); }
.cat-tabs { display: flex; flex-wrap: wrap; gap: 6px; }
.cat-tab-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.cat-tab-pill small {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--color-surface-subtle);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.cat-tab-pill.active {
  border-color: var(--color-primary);
  background: var(--color-selected);
  color: var(--color-primary-hover);
}
.cat-tab-pill.active small {
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
}
.cat-isolation-note {
  padding: 8px 12px;
  border-radius: 9px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  color: var(--color-primary-hover);
  font-size: 12px;
}

.builder-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr));
  gap: 12px;
}
.builder-box {
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  display: grid;
  gap: 10px;
  align-content: start;
}
.builder-box-title { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 6px; }
.builder-box-title strong { font-size: 13.5px; color: var(--color-text); }
.builder-box-title span { font-size: 11.5px; color: var(--color-secondary); }

.ai-parse-row { display: flex; gap: 8px; }
.ai-parse-row input,
.manual-val-input {
  flex: 1 1 140px;
  min-width: 0;
  height: 36px;
  padding: 0 10px;
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
}
.ai-parse-row input:focus,
.manual-val-input:focus {
  outline: none;
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent);
}
.btn-parse,
.btn-add-cond {
  flex: none;
  height: 36px;
  padding: 0 14px;
  border: 0;
  border-radius: 8px;
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.btn-parse:disabled { opacity: 0.5; cursor: not-allowed; }

.manual-row {
  display: grid;
  grid-template-columns: minmax(150px, 1.3fr) minmax(110px, 0.9fr) minmax(88px, 0.7fr) minmax(96px, 0.9fr) auto;
  gap: 8px;
  align-items: center;
}
@media (max-width: 720px) {
  .manual-row { grid-template-columns: 1fr 1fr; }
  .manual-row .btn-add-cond { grid-column: 1 / -1; }
}
.quick-attrs,
.sample-vals {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--color-secondary);
}
.quick-chip,
.sample-val-btn {
  padding: 4px 9px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  font-size: 11.5px;
  cursor: pointer;
}
.quick-chip:hover,
.sample-val-btn:hover {
  border-color: var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
}
.builder-feedback { margin: 0; font-size: 12px; padding: 7px 10px; border-radius: 8px; }
.builder-feedback.is-info { background: var(--color-selected); color: var(--color-primary-hover); }
.builder-feedback.is-error { background: var(--color-danger-bg); color: var(--color-danger); }

.active-conds { display: grid; gap: 10px; }
.active-conds-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.active-conds-title { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.active-conds-title strong { font-size: 13.5px; color: var(--color-text); }
.policy-pill {
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  background: var(--color-success-bg);
  border: 1px solid var(--color-success-border);
  color: var(--color-success);
}
.btn-clear-conds {
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 6px;
}
.btn-clear-conds:hover { background: var(--color-danger-bg); color: var(--color-danger); }
.cond-list { display: grid; gap: 8px; }
.cond-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
}
.cond-row-main { display: flex; align-items: center; gap: 8px; flex: 1 1 240px; min-width: 0; }
.cond-priority-select {
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  cursor: pointer;
}
.cond-priority-select.is-required { background: var(--color-selected); border-color: var(--color-primary-border); color: var(--color-primary-hover); }
.cond-priority-select.is-excluded { background: var(--color-danger-bg); border-color: var(--color-danger-border); color: var(--color-danger); }
.cond-priority-select.is-preferred { background: var(--color-success-bg); border-color: var(--color-success-border); color: var(--color-success); }
.cond-text { font-size: 13px; color: var(--color-text); font-weight: 500; overflow-wrap: anywhere; }
.cond-row-controls { display: flex; align-items: center; gap: 10px; }
.inline-weight { display: inline-flex; align-items: center; gap: 8px; font-size: 12px; color: var(--color-secondary); font-variant-numeric: tabular-nums; }
.inline-weight strong { color: var(--color-primary-hover); }
.inline-weight input[type='range'] { width: 108px; accent-color: var(--color-primary); cursor: pointer; }
.hard-rule-tag { font-size: 11.5px; color: var(--color-secondary); padding: 2px 8px; border-radius: 6px; background: var(--color-surface-subtle); }
.cond-remove {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  color: var(--color-secondary);
  cursor: pointer;
  line-height: 1;
}
.cond-remove:hover { border-color: var(--color-danger-border); background: var(--color-danger-bg); color: var(--color-danger); }
.cond-empty {
  padding: 14px 16px;
  border-radius: 10px;
  border: 1px dashed var(--color-border-strong);
  background: var(--color-surface);
  font-size: 12.5px;
  color: var(--color-secondary);
  line-height: 1.6;
}
</style>
