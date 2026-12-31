<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { catalogClient } from '../../../services/catalog'
import AppSelect from '../../../components/AppSelect.vue'
import { scaledDecimal } from '../comparison'
import { catalogHref } from '../catalog-query'
import { confirmedRequirements, requirementsForQuery, sameFilter as same } from '../requirement-selection'
import type { CatalogCategory, CatalogMetadata, CatalogQuery, RequirementDraftResponse, RequirementItem, SpecFilter } from '../types'

const props = defineProps<{ categories: CatalogCategory[]; query: CatalogQuery; metadata?: CatalogMetadata | null }>()
const emit = defineEmits<{ applied: [] }>()
const collapsed = ref(false)
const description = ref('')
const rows = ref<RequirementItem[]>([])
const response = ref<RequirementDraftResponse | null>(null)
const chosenCategoryId = ref<string | null>(props.query.category_id)
const selectedBrands = ref<string[]>([])
const applyBrands = ref(false)
const busy = ref(false)
const stage = ref('')
const error = ref('')

const quickExamples = [
  '碳板跑鞋有哪些，优先轻量化竞速款',
  '想找适合小户型的双频千兆路由器，最好支持 Mesh',
  '防滑加厚 10mm 瑜伽垫，材质优选 NBR',
  '工业控制柜用 24V 导轨开关电源',
]

const priorityMeta: Record<RequirementItem['priority'], { label: string; tone: string }> = {
  required: { label: '必需', tone: 'is-required' },
  excluded: { label: '排除', tone: 'is-excluded' },
  preferred: { label: '偏好', tone: 'is-preferred' },
  review: { label: '参考', tone: 'is-review' },
}

const category = computed(() => props.categories.find(item => item.id === chosenCategoryId.value))
const saved = computed(() => requirementsForQuery(props.query))
const categoryOptions = computed(() => props.categories.map(item => ({ value: item.id, label: item.name })))
const identifiedCategory = computed(() => response.value?.classification.category_id
  ? props.categories.find(item => item.id === response.value?.classification.category_id) : undefined)
let request: AbortController | undefined
let generation = 0

function reset(clearResponse = true) {
  generation += 1
  request?.abort()
  request = undefined
  busy.value = false
  stage.value = ''
  rows.value = []
  error.value = ''
  if (clearResponse) response.value = null
}
watch(() => props.query.category_id, value => { chosenCategoryId.value = value }, { flush: 'sync' })
onBeforeUnmount(() => reset())

function useExample(prompt: string) {
  description.value = prompt
  collapsed.value = false
  void extract()
}

function onKeydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    event.preventDefault()
    void extract()
  }
}

async function extract(categoryId: string | null = props.query.category_id) {
  if (busy.value || !description.value.trim()) return
  reset()
  const current = generation
  const controller = new AbortController()
  request = controller
  busy.value = true
  stage.value = categoryId ? '正在结合所选类目语义提炼筛选条件…' : '正在由大模型识别类目并过滤口语冗余词…'
  try {
    const result = await catalogClient.draftRequirements({
      category: categoryId ? props.categories.find(item => item.id === categoryId) : undefined,
      domainId: props.query.domain,
      description: description.value.trim(),
    }, props.categories, props.metadata?.brands ?? [], controller.signal)
    if (controller.signal.aborted || generation !== current) return
    response.value = result
    if (result.classification.category_id) {
      chosenCategoryId.value = result.classification.category_id
      rows.value = result.items
      selectedBrands.value = [...result.suggested_brands]
      applyBrands.value = result.suggested_brands.length > 0
      stage.value = '语义解析完成，核对下方条件后一键应用到商品目录。'
    } else {
      chosenCategoryId.value = null
      rows.value = result.items
      selectedBrands.value = []
      applyBrands.value = false
      stage.value = '类目指向较宽泛，请点选下方候选类目或手动指定。'
    }
  } catch (failure) {
    if (!controller.signal.aborted && generation === current) error.value = failure instanceof Error ? failure.message : '需求整理失败，可继续手动筛选。'
  } finally {
    if (request === controller) { request = undefined; busy.value = false }
  }
}
function selectCandidate(categoryId: string) {
  chosenCategoryId.value = categoryId
  void extract(categoryId)
}
function label(filter: SpecFilter) { return category.value?.attributes.find(item => item.id === filter.attribute_id)?.label ?? filter.attribute_id }
function valueText(filter: SpecFilter) {
  return `${label(filter)} ${({ eq: '=', gte: '≥', lte: '≤' })[filter.operator]} ${typeof filter.value === 'boolean' ? (filter.value ? '是' : '否') : filter.value}${filter.unit ?? ''}`
}
function editSaved() {
  if (!saved.value) return
  reset()
  collapsed.value = false
  description.value = saved.value.description
  chosenCategoryId.value = saved.value.categoryId
  rows.value = structuredClone(saved.value.items)
  response.value = saved.value.response
  selectedBrands.value = [...saved.value.brands]
  applyBrands.value = saved.value.applyBrands
}
function confirm() {
  if (!category.value || !response.value || response.value.classification.confidence === 'low') return
  if (!rows.value.length && !response.value.suggested_q && !(applyBrands.value && selectedBrands.value.length)) return
  error.value = ''
  const sameCategory = saved.value?.categoryId === category.value.id
  const previous = sameCategory ? saved.value?.added ?? [] : []
  const filters = sameCategory ? props.query.filters.filter(item => !previous.some(old => same(item, old))) : []
  const added: SpecFilter[] = []
  try {
    for (const row of rows.value) {
      const condition = row.condition
      if (!condition || row.priority === 'review') continue
      const attr = category.value.attributes.find(item => item.id === condition.attribute_id && item.filterable)
      if (!attr || condition.unit !== attr.canonical_unit || (attr.value_type === 'number' && !/^-?\d{1,16}(?:\.\d{1,8})?$/.test(String(condition.value))) || (attr.value_type === 'text' && !String(condition.value).trim())) throw new Error('请核对规格值和单位。')
      if (row.priority !== 'required') continue
      const existing = filters.find(item => item.attribute_id === condition.attribute_id && item.operator === condition.operator)
      if (existing && !same(existing, condition)) throw new Error(`「${attr.label}」与已有条件冲突，请修改或移除其中一项。`)
      if (!existing) { filters.push(condition); added.push(condition) }
    }
    for (const attribute of category.value.attributes.filter(item => item.value_type === 'number')) {
      const bounds = filters.filter(item => item.attribute_id === attribute.id)
      let minimum: bigint | null = null
      let maximum: bigint | null = null
      for (const bound of bounds) {
        const value = scaledDecimal(bound.value)
        if (value === null) throw new Error(`请核对「${attribute.label}」的数值。`)
        if (bound.operator !== 'lte' && (minimum === null || value > minimum)) minimum = value
        if (bound.operator !== 'gte' && (maximum === null || value < maximum)) maximum = value
      }
      if (minimum !== null && maximum !== null && minimum > maximum) throw new Error(`「${attribute.label}」的必需条件范围互相冲突，请调整后确认。`)
    }
    const brands = applyBrands.value ? selectedBrands.value.filter(value => props.metadata?.brands.includes(value)) : []
    const brand = brands.length === 1 ? brands[0]! : null
    const target = catalogHref({
      ...props.query,
      domain: response.value.classification.domain_id,
      category_id: category.value.id,
      brand,
      brands: brands.length > 1 ? brands : [],
      q: response.value.suggested_q || props.query.q,
      filters,
      offset: 0,
    })
    confirmedRequirements.value = JSON.parse(JSON.stringify({
      categoryId: category.value.id,
      domainId: response.value.classification.domain_id!,
      description: description.value,
      items: rows.value,
      added,
      response: response.value,
      brands,
      applyBrands: applyBrands.value,
    }))
    rows.value = []
    window.location.hash = target.slice(1)
    emit('applied')
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '请核对筛选条件。' }
}
</script>

<template>
  <section class="req-card" :class="{ 'is-collapsed': collapsed }" aria-label="AI 描述需求选型">
    <header class="req-card-head">
      <div class="req-head-left">
        <span class="req-ai-badge">AI 智能选型</span>
        <div class="req-head-copy">
          <h2>用一句话描述需求，自动提炼目录筛选条件</h2>
          <p>大模型自动识别类目、核心特征与排除项，过滤口语虚词；确认前不会改动当前列表。</p>
        </div>
      </div>
      <button
        type="button"
        class="req-collapse-btn"
        :aria-expanded="!collapsed"
        @click="collapsed = !collapsed"
      >
        {{ collapsed ? '展开需求工作卡 ▾' : '收起 ▴' }}
      </button>
    </header>

    <div v-show="!collapsed" class="req-card-body">
      <div class="req-quick-pills" aria-label="快捷示例需求">
        <span class="req-quick-label">试试这样问：</span>
        <button
          v-for="example in quickExamples"
          :key="example"
          type="button"
          class="req-pill"
          :disabled="busy"
          @click="useExample(example)"
        >
          {{ example }}
        </button>
      </div>

      <div class="req-composer">
        <textarea
          v-model="description"
          class="req-textarea"
          maxlength="1000"
          rows="2"
          placeholder="例如：碳板跑鞋有哪些？或者：想找适合小户型的双频千兆路由器，最好支持 Mesh 组网"
          aria-label="选型需求描述"
          @keydown="onKeydown"
        />
        <div class="req-composer-bar">
          <span class="req-shortcut-hint">支持自然语言提问 · <kbd>Ctrl</kbd>+<kbd>Enter</kbd> 快速解析</span>
          <div class="req-composer-actions">
            <button v-if="busy" type="button" class="req-btn-ghost" @click="reset()">取消</button>
            <button
              v-else-if="description || response"
              type="button"
              class="req-btn-ghost"
              @click="description = ''; reset()"
            >
              清空
            </button>
            <button
              type="button"
              class="req-btn-primary"
              :disabled="busy || !description.trim()"
              @click="extract()"
            >
              <span v-if="busy" class="req-spinner" aria-hidden="true"></span>
              <span>{{ busy ? '语义解析中…' : 'AI 识别并提炼条件' }}</span>
            </button>
          </div>
        </div>
      </div>

      <div v-if="busy" class="req-progress" role="status">
        <div class="req-progress-track"><span class="req-progress-beam"></span></div>
        <span>{{ stage }}</span>
      </div>

      <p v-else-if="stage" role="status" class="req-stage-note">{{ stage }}</p>

      <div v-if="response" class="req-result-panel">
        <section class="req-class-banner" aria-label="类目识别结果">
          <div class="req-class-head">
            <div class="req-class-title">
              <span class="req-class-eyebrow">目标类目</span>
              <strong v-if="identifiedCategory">{{ response.classification.domain_name }} · {{ identifiedCategory.name }}</strong>
              <strong v-else>请选择最贴合的商品类目</strong>
            </div>
            <span class="req-conf-pill" :data-confidence="response.classification.confidence">
              {{ response.classification.confidence === 'high' ? '高置信匹配' : response.classification.confidence === 'medium' ? '建议核对' : '待手动确认' }}
            </span>
          </div>
          <p class="req-class-reason">{{ response.classification.reason }}</p>

          <div v-if="response.classification.candidates.length" class="req-candidates">
            <button
              v-for="item in response.classification.candidates"
              :key="item.categoryId"
              type="button"
              class="req-candidate-chip"
              :disabled="busy"
              @click="selectCandidate(item.categoryId)"
            >
              {{ item.domainName }} · {{ item.categoryName }}
            </button>
          </div>

          <label v-if="response.classification.confidence === 'low'" class="req-manual-select">
            <span>手动指定类目</span>
            <AppSelect
              :model-value="chosenCategoryId ?? ''"
              :options="categoryOptions"
              aria-label="手动指定类目"
              @update:model-value="selectCandidate"
            />
          </label>
        </section>

        <template v-if="identifiedCategory">
          <div v-if="response.suggested_brands.length || response.suggested_q" class="req-meta-strip">
            <div v-if="response.suggested_brands.length" class="req-brand-box">
              <label class="req-brand-master">
                <input v-model="applyBrands" type="checkbox" />
                <span>同时限定品牌</span>
              </label>
              <div class="req-brand-chips">
                <label v-for="brand in response.suggested_brands" :key="brand" :class="['req-brand-chip', { 'is-active': applyBrands && selectedBrands.includes(brand) }]">
                  <input v-model="selectedBrands" type="checkbox" :value="brand" :disabled="!applyBrands" />
                  <span>{{ brand }}</span>
                </label>
              </div>
            </div>

            <label v-if="response.suggested_q !== undefined" class="req-keyword-box">
              <span>提炼核心检索词</span>
              <input v-model="response.suggested_q" type="text" maxlength="200" placeholder="留空则按类目全量浏览" />
            </label>
          </div>

          <div v-if="rows.length" class="req-conditions">
            <div class="req-conditions-head">
              <strong>已提炼选型条件（{{ rows.length }} 项）</strong>
              <span>「必需」项将直接参与硬条件筛选；「偏好」「参考」项用于排序与人工核对。</span>
            </div>

            <div class="req-condition-list">
              <article
                v-for="(row, index) in rows"
                :key="`${row.quote}-${index}`"
                :class="['req-condition-item', priorityMeta[row.priority].tone]"
              >
                <div class="req-cond-top">
                  <span :class="['req-priority-tag', priorityMeta[row.priority].tone]">
                    {{ priorityMeta[row.priority].label }}
                  </span>
                  <strong class="req-cond-quote">{{ row.quote }}</strong>
                  <button
                    type="button"
                    class="req-cond-remove"
                    aria-label="移除该条件"
                    @click="rows.splice(index, 1)"
                  >
                    移除
                  </button>
                </div>

                <div class="req-cond-controls">
                  <label class="req-ctrl-field">
                    <span>级别</span>
                    <AppSelect
                      :model-value="row.priority"
                      :options="[
                        { value: 'required', label: '必需' },
                        { value: 'excluded', label: '排除' },
                        { value: 'preferred', label: '偏好' },
                        { value: 'review', label: '参考' },
                      ]"
                      :disabled="!row.condition"
                      aria-label="条件级别"
                      @update:model-value="value => row.priority = value as RequirementItem['priority']"
                    />
                  </label>

                  <template v-if="row.condition && row.priority !== 'review'">
                    <label class="req-ctrl-field is-spec">
                      <span>{{ label(row.condition) }}</span>
                      <div class="req-spec-input-group">
                        <AppSelect
                          v-if="typeof row.condition.value === 'boolean'"
                          :model-value="String(row.condition.value)"
                          :options="[{ value: 'true', label: '是' }, { value: 'false', label: '否' }]"
                          aria-label="布尔规格值"
                          @update:model-value="value => row.condition!.value = value === 'true'"
                        />
                        <template v-else>
                          <AppSelect
                            v-if="category?.attributes.find(a => a.id === row.condition?.attribute_id)?.value_type === 'number'"
                            :model-value="row.condition.operator"
                            :options="[{ value: 'eq', label: '等于' }, { value: 'gte', label: '至少' }, { value: 'lte', label: '至多' }]"
                            aria-label="比较方式"
                            @update:model-value="value => row.condition!.operator = value as SpecFilter['operator']"
                          />
                          <input v-model="row.condition.value" class="req-spec-val" maxlength="255" />
                          <span v-if="row.condition.unit" class="req-spec-unit">{{ row.condition.unit }}</span>
                        </template>
                      </div>
                    </label>
                  </template>
                  <span v-else class="req-cond-hint">已作为核心语义关键词保留，不强制限定单一数值规格</span>
                </div>
              </article>
            </div>
          </div>

          <div class="req-apply-bar">
            <button
              type="button"
              class="req-btn-apply"
              :disabled="!rows.length && !response.suggested_q && !(applyBrands && selectedBrands.length)"
              @click="confirm"
            >
              确认并应用到商品目录 →
            </button>
          </div>
        </template>
      </div>

      <div v-if="saved && !rows.length" class="req-saved-summary">
        <div class="req-saved-head">
          <strong>当前生效的 AI 选型条件</strong>
          <button type="button" class="req-btn-ghost" @click="editSaved">重新编辑</button>
        </div>
        <div class="req-saved-tags">
          <span
            v-for="(item, index) in saved.items"
            :key="index"
            :class="['req-saved-pill', priorityMeta[item.priority].tone]"
          >
            {{ priorityMeta[item.priority].label }} · {{ item.condition && item.priority !== 'review' ? valueText(item.condition) : item.quote }}
          </span>
        </div>
      </div>

      <p v-if="error" role="alert" class="req-error">{{ error }}</p>
    </div>
  </section>
</template>

<style scoped>
.req-card {
  position: relative;
  min-width: 0;
  overflow-wrap: anywhere;
  grid-template-columns: minmax(0, 1fr);
  border-radius: var(--radius-panel);
  border: 1px solid var(--color-border);
  background: var(--color-surface-subtle);
  padding: 16px;
  display: grid;
  gap: 14px;
}

.req-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.req-head-left {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}
.req-ai-badge {
  flex-shrink: 0;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--color-on-primary);
  background: var(--color-primary);
  box-shadow: 0 4px 12px -4px color-mix(in srgb, var(--color-link) calc(0.5 * 100%), transparent);
  margin-top: 2px;
}
.req-head-copy h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: var(--color-text);
}
.req-head-copy p {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: var(--color-secondary);
}
.req-collapse-btn {
  padding: 5px 11px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.req-collapse-btn:hover { color: var(--color-primary); border-color: var(--color-primary-border); }

.req-card-body { display: grid; gap: 14px; }

.req-quick-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}
.req-quick-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-secondary);
}
.req-pill {
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--color-primary) 20%, var(--color-border));
  background: color-mix(in srgb, var(--color-surface) 88%, var(--color-selected));
  color: var(--color-text);
  font-size: 12px;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease, transform 0.16s ease;
}
.req-pill:hover:not(:disabled) {
  border-color: var(--color-primary);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  transform: translateY(-1px);
}

.req-composer {
  border-radius: 12px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  padding: 10px 12px;
  display: grid;
  gap: 8px;
  transition: border-color 0.18s ease, box-shadow 0.18s ease;
}
.req-composer:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 14%, transparent);
}
.req-textarea {
  width: 100%;
  border: 0;
  outline: none;
  resize: vertical;
  min-height: 48px;
  max-height: 160px;
  background: transparent;
  color: var(--color-text);
  font: inherit;
  font-size: 13.5px;
  line-height: 1.55;
}
.req-composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--color-border);
}
.req-shortcut-hint { font-size: 11.5px; color: var(--color-secondary); }
.req-shortcut-hint kbd {
  padding: 1px 5px;
  border-radius: 4px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-subtle);
  font-family: var(--font-mono);
  font-size: 10.5px;
}
.req-composer-actions { display: flex; align-items: center; gap: 8px; }
.req-btn-ghost {
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}
.req-btn-primary, .req-btn-apply {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 15px;
  border: 0;
  border-radius: 9px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 4px 12px -4px color-mix(in srgb, var(--color-link) calc(0.45 * 100%), transparent);
}
.req-btn-primary:disabled, .req-btn-apply:disabled { opacity: 0.48; cursor: not-allowed; box-shadow: none; }
.req-spinner {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #fff;
  animation: req-spin 0.8s linear infinite;
}

.req-progress {
  display: grid;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-primary-hover);
}
.req-progress-track {
  height: 4px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--color-primary) 14%, transparent);
  overflow: hidden;
}
.req-progress-beam {
  display: block;
  width: 38%;
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, transparent, var(--color-link), var(--color-info), transparent);
  animation: req-beam 1.2s ease-in-out infinite;
}
.req-stage-note { margin: 0; font-size: 12.5px; color: var(--color-secondary); }

.req-result-panel {
  display: grid;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
}
.req-class-banner { display: grid; gap: 8px; }
.req-class-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.req-class-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.req-class-eyebrow { font-size: 11px; font-weight: 700; color: var(--color-secondary); text-transform: uppercase; padding: 2px 7px; border-radius: 6px; background: var(--color-surface-subtle); }
.req-class-title strong { font-size: 14.5px; color: var(--color-text); }
.req-conf-pill { padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
.req-conf-pill[data-confidence='high'] { background: var(--color-success-bg, #ecfdf5); color: var(--color-success, #059669); border: 1px solid var(--color-success-border, #a7f3d0); }
.req-conf-pill[data-confidence='medium'] { background: var(--color-selected); color: var(--color-primary-hover); border: 1px solid var(--color-primary-border); }
.req-conf-pill[data-confidence='low'] { background: var(--color-warning-bg, #fffbeb); color: var(--color-warning, #b45309); border: 1px solid var(--color-warning-border, #fde68a); }
.req-class-reason { margin: 0; font-size: 12.5px; color: var(--color-secondary); }
.req-candidates { display: flex; flex-wrap: wrap; gap: 6px; }
.req-candidate-chip {
  padding: 5px 11px;
  border-radius: 999px;
  border: 1px solid var(--color-primary-border);
  background: var(--color-selected);
  color: var(--color-primary-hover);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.req-manual-select { display: grid; gap: 6px; max-width: 320px; font-size: 12.5px; font-weight: 600; color: var(--color-secondary); }

.req-meta-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 12px;
  padding: 12px;
  border-radius: 10px;
  background: var(--color-surface-subtle);
  border: 1px solid var(--color-border);
}
.req-brand-box { display: grid; gap: 8px; }
.req-brand-master { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 600; color: var(--color-text); }
.req-brand-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.req-brand-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  font-size: 12px;
  cursor: pointer;
}
.req-brand-chip.is-active { border-color: var(--color-primary); background: var(--color-selected); color: var(--color-primary-hover); font-weight: 600; }
.req-keyword-box { display: grid; gap: 5px; font-size: 12px; font-weight: 600; color: var(--color-secondary); }
.req-keyword-box input {
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 13px;
}

.req-conditions { display: grid; gap: 10px; }
.req-conditions-head { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 6px; }
.req-conditions-head strong { font-size: 13.5px; color: var(--color-text); }
.req-conditions-head span { font-size: 12px; color: var(--color-secondary); }
.req-condition-list { display: grid; gap: 8px; }
.req-condition-item {
  padding: 11px 14px;
  border-radius: 10px;
  border: 1px solid var(--color-border);
  border-left-width: 3px;
  background: var(--color-surface-subtle);
  display: grid;
  gap: 8px;
}
.req-condition-item.is-required { border-left-color: var(--color-link); }
.req-condition-item.is-excluded { border-left-color: var(--color-danger); }
.req-condition-item.is-preferred { border-left-color: var(--color-success); }
.req-condition-item.is-review { border-left-color: var(--color-warning); }

.req-cond-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.req-priority-tag { padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
.req-priority-tag.is-required { background: var(--color-selected); color: var(--color-primary); }
.req-priority-tag.is-excluded { background: var(--color-danger-bg); color: var(--color-danger); }
.req-priority-tag.is-preferred { background: var(--color-success-bg); color: var(--color-success); }
.req-priority-tag.is-review { background: var(--color-warning-bg); color: var(--color-warning); }
.req-cond-quote { font-size: 13.5px; color: var(--color-text); flex: 1; }
.req-cond-remove {
  border: 0;
  background: transparent;
  color: var(--color-secondary);
  font-size: 12px;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 6px;
}
.req-cond-remove:hover { background: var(--color-danger-bg); color: var(--color-danger); }

.req-cond-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.req-ctrl-field { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--color-secondary); }
.req-spec-input-group { display: inline-flex; align-items: center; gap: 6px; }
.req-spec-val {
  width: 110px;
  height: 30px;
  padding: 0 8px;
  border-radius: 6px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12.5px;
}
.req-spec-unit { font-size: 12px; color: var(--color-secondary); }
.req-cond-hint { font-size: 12px; color: var(--color-secondary); }

.req-apply-bar { display: flex; justify-content: flex-end; padding-top: 4px; }

.req-saved-summary {
  padding: 12px 14px;
  border-radius: 10px;
  background: var(--color-surface);
  border: 1px solid var(--color-primary-border);
  display: grid;
  gap: 8px;
}
.req-saved-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.req-saved-head strong { font-size: 13px; color: var(--color-text); }
.req-saved-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.req-saved-pill { padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; }
.req-saved-pill.is-required { background: var(--color-selected); color: var(--color-primary); }
.req-saved-pill.is-excluded { background: var(--color-danger-bg); color: var(--color-danger); }
.req-saved-pill.is-preferred { background: var(--color-success-bg); color: var(--color-success); }
.req-saved-pill.is-review { background: var(--color-warning-bg); color: var(--color-warning); }

.req-error {
  margin: 0;
  padding: 10px 12px;
  border-radius: 9px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12.5px;
}

@container catalog-results (max-width: 768px) {
  .req-card { padding: 12px; }
  .req-card-body, .req-result-panel, .req-condition-list, .req-condition-item { grid-template-columns: minmax(0, 1fr); }
  .req-head-left, .req-ctrl-field, .req-composer-actions, .req-spec-input-group { max-width: 100%; flex-wrap: wrap; }
  .req-card :is(textarea, input:not([type="checkbox"]), select) { min-width: 0; max-width: 100%; font-size: 16px; }
  .req-card :is(.req-btn-primary, .req-btn-apply, .req-btn-ghost, .req-collapse-btn) { min-height: 44px; }
}
@keyframes req-spin { to { transform: rotate(360deg); } }
@keyframes req-beam {
  0% { transform: translateX(-110%); }
  100% { transform: translateX(280%); }
}
@media (prefers-reduced-motion: reduce) {
  .req-spinner, .req-progress-beam { animation: none; }
}
</style>
